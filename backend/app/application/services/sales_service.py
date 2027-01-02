import logging
import random
import string
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.domain.models.base import DecimalMoney
from app.domain.models.caja import (
    CajaMovimiento,
    CajaSesion,
    EstadoSesion,
    SubtipoMovimiento,
)
from app.domain.models.cliente import Cliente
from app.domain.models.inventario import Inventario, InventoryLog, TipoMovimiento
from app.domain.models.product import Product
from app.domain.models.sale import (
    ClienteInfo,
    EstadoPago,
    PagoItem,
    QRInfo,
    Sale,
    SaleItem,
)
from app.domain.models.user import User, UserRole
from app.domain.schemas.sale import SaleCreate
from app.infrastructure.db import get_client
from app.utils.errors import CajaErrors, retry_on_write_conflict
from app.utils.pricing import resolver_precio

logger = logging.getLogger("SalesService")

class SalesService:
    @staticmethod
    def _get_sale_repo():
        from app.infrastructure.repositories.mongo_sale_repository import (
            MongoSaleRepository,
        )
        return MongoSaleRepository()

    @staticmethod
    async def update_sale_date(tenant_id: str, sale_id: str, nueva_fecha: datetime, current_user: User):
        from fastapi import HTTPException

        from app.infrastructure.db import get_client
        sale = await Sale.get(sale_id)
        if not sale or sale.tenant_id != tenant_id:
            raise HTTPException(status_code=404, detail="Venta no encontrada")

        client = get_client()
        async with await client.start_session() as session:
            async with session.start_transaction():
                sale.created_at = nueva_fecha
                await sale.save(session=session)

                await InventoryLog.find(InventoryLog.referencia_id == sale_id, session=session).update({"$set": {"created_at": nueva_fecha}}, session=session)

                await CajaMovimiento.find(CajaMovimiento.sale_id == sale_id, session=session).update({"$set": {"fecha": nueva_fecha, "created_at": nueva_fecha}}, session=session)

        return sale

    @staticmethod
    async def create_sale(sale_in: SaleCreate, current_user: User) -> Sale:
        if current_user.role == UserRole.FACTURADOR:
            raise HTTPException(status_code=403, detail="Un facturador no tiene permisos para crear ventas")
        tenant_id = current_user.tenant_id or "default"
        sucursal_id = current_user.sucursal_id or sale_in.sucursal_id or "CENTRAL"

        # ── Lock Anti-Duplicado por Idempotency Key (Enterprise Standard) ─────
        if sale_in.idempotency_key:
            existing_sale = await Sale.find_one({
                "tenant_id": tenant_id,
                "idempotency_key": sale_in.idempotency_key
            })
            if existing_sale:
                logger.warning(
                    f"🔒 Anti-Duplicado: Venta duplicada interceptada pre-transacción por Idempotency Key. "
                    f"Cajero={current_user.username}, IdempotencyKey={sale_in.idempotency_key}"
                )
                return existing_sale

        # ── Lock Anti-Duplicado Secundario (Ventana de 5 segundos) ──────────────
        five_sec_ago = datetime.now(UTC) - timedelta(seconds=5)
        new_items_summary = sorted([(i.producto_id, i.cantidad) for i in sale_in.items])

        recent_sales = await Sale.find({
            "tenant_id": tenant_id,
            "cashier_id": str(current_user.id),
            "created_at": {"$gte": five_sec_ago},
            "anulada": False
        }).to_list()

        for recent in recent_sales:
            recent_items_summary = sorted([(i.producto_id, i.cantidad) for i in recent.items])
            if recent_items_summary == new_items_summary:
                if not getattr(sale_in, "confirm_duplicate", False):
                    logger.warning(
                        f"🔒 Anti-Duplicado: Venta idéntica bloqueada en ventana de 5s sin confirmación. "
                        f"Cajero={current_user.username}, SaleID={recent.id}"
                    )
                    raise HTTPException(
                        status_code=409,
                        detail="Se detectó una venta idéntica realizada recientemente. Confirma si deseas registrar una nueva venta igual."
                    )

        client = get_client()

        async def _run_transaction() -> Sale:
            fecha_transaccion = sale_in.fecha_venta if sale_in.fecha_venta else datetime.now(UTC)
            async with await client.start_session() as session:
                async with session.start_transaction():
                    sale_items: list[SaleItem] = []
                    computed_total = Decimal("0.0")
                    meal_plans_to_create = []

                    for item in sale_in.items:
                        product = await Product.get(item.producto_id, session=session)
                        if not product or product.tenant_id != tenant_id:
                            raise HTTPException(status_code=404, detail=f"Producto {item.producto_id} no encontrado")

                        if getattr(product, "meal_plan_template_id", None):
                            meal_plans_to_create.append((product.meal_plan_template_id, item.cantidad))

                        # Resolver almacen_id: el ítem tiene precedencia sobre el global de la venta
                        item_almacen_id = item.almacen_id or sale_in.almacen_id or "default"

                        es_fisico = product.tipo_item == "FISICO"
                        updated_inv = None

                        if es_fisico:
                            inv_query = {
                                "tenant_id": tenant_id,
                                "sucursal_id": sucursal_id,
                                "producto_id": item.producto_id,
                            }
                            if item_almacen_id == "default":
                                inv_query["$or"] = [
                                    {"almacen_id": "default"},
                                    {"almacen_id": {"$exists": False}},
                                    {"almacen_id": None},
                                ]
                            else:
                                inv_query["almacen_id"] = item_almacen_id

                            update_query = dict(inv_query)
                            update_query["cantidad"] = {"$gte": item.cantidad}

                            updated_inv = await Inventario.get_pymongo_collection().find_one_and_update(
                                update_query,
                                {
                                    "$inc": {"cantidad": -item.cantidad}
                                },
                                return_document=ReturnDocument.AFTER,
                                session=session.client_session if hasattr(session, "client_session") else session
                            )

                            if not updated_inv:
                                # For the error message, just check what we have
                                inv_check = await Inventario.get_pymongo_collection().find_one(
                                    inv_query,
                                    session=session.client_session if hasattr(session, "client_session") else session
                                )
                                available = inv_check["cantidad"] if inv_check else 0
                                raise HTTPException(
                                    status_code=400,
                                    detail=f"Stock insuficiente para '{product.descripcion}'. Disponible: {available}, solicitado: {item.cantidad}",
                                )

                        unit_price_base = DecimalMoney(item.precio_unitario)
                        if unit_price_base == Decimal("0"):
                            if updated_inv and updated_inv.get("precio_sucursal") is not None:
                                unit_price_base = updated_inv["precio_sucursal"].to_decimal() if type(updated_inv["precio_sucursal"]).__name__ == "Decimal128" else DecimalMoney(updated_inv["precio_sucursal"])
                            else:
                                unit_price_base = product.precio_venta

                        unit_price = DecimalMoney(await resolver_precio(
                            producto_id=str(product.id),
                            precio_base=float(unit_price_base),
                            cliente_id=sale_in.cliente_id,
                            cantidad=item.cantidad,
                            tenant_id=tenant_id
                        ))

                        desc = DecimalMoney(item.descuento_unitario)
                        final_unit_price = max(Decimal("0.0"), unit_price - desc)
                        subtotal = final_unit_price * Decimal(item.cantidad)
                        computed_total += subtotal

                        # Descuento de lotes (FEFO / FIFO) si existen lotes activos
                        lot_code_used = getattr(item, "lote_codigo", None)
                        if es_fisico:
                            from app.domain.models.lote import LoteInventario
                            lote_query = {
                                "tenant_id": tenant_id,
                                "sucursal_id": sucursal_id,
                                "producto_id": str(product.id),
                                "cantidad_actual": {"$gt": 0},
                                "estado": "ACTIVO"
                            }
                            if lot_code_used:
                                lote_query["lote_codigo"] = lot_code_used

                            lotes_disponibles = await LoteInventario.find(
                                lote_query, session=session
                            ).sort("+fecha_vencimiento", "+created_at").to_list()

                            cant_restante = float(item.cantidad)
                            for lote in lotes_disponibles:
                                if cant_restante <= 0:
                                    break
                                desc_lote = min(lote.cantidad_actual, cant_restante)
                                lote.cantidad_actual -= desc_lote
                                cant_restante -= desc_lote
                                if lote.cantidad_actual <= 0:
                                    lote.cantidad_actual = 0.0
                                    lote.estado = "AGOTADO"
                                lote.updated_at = datetime.now(UTC)
                                await lote.save(session=session)
                                if not lot_code_used:
                                    lot_code_used = lote.lote_codigo

                        sale_items.append(SaleItem(
                            producto_id=str(product.id),
                            descripcion=product.descripcion,
                            cantidad=item.cantidad,
                            precio_unitario=unit_price,
                            costo_unitario=product.costo_producto,
                            descuento_unitario=desc,
                            subtotal=subtotal,
                            almacen_id=item_almacen_id,  # Snapshot del almacén real usado
                            lote_codigo=lot_code_used,
                        ))

                        if es_fisico:
                            await InventoryLog(
                                tenant_id=tenant_id,
                                sucursal_id=sucursal_id,
                                almacen_id=item_almacen_id,  # Almacén real por ítem
                                producto_id=item.producto_id,
                                descripcion=product.descripcion,
                                tipo_movimiento=TipoMovimiento.VENTA,
                                cantidad_movida=-item.cantidad,
                                stock_resultante=updated_inv["cantidad"],
                                costo_unitario_momento=product.costo_producto,
                                precio_venta_momento=unit_price,
                                usuario_id=str(current_user.id),
                                usuario_nombre=current_user.full_name or current_user.username,
                                notas="Salida por Venta POS" + (f" | Lote: {lot_code_used}" if lot_code_used else ""),
                                referencia_id="PENDING",
                                lote_codigo=lot_code_used,
                                created_at=fecha_transaccion
                            ).create(session=session)



                    if sale_in.descuento:
                        val = DecimalMoney(sale_in.descuento.valor)
                        if sale_in.descuento.tipo == 'MONTO':
                            computed_total -= val
                        elif sale_in.descuento.tipo == 'PORCENTAJE':
                            computed_total -= (computed_total * val / Decimal("100"))
                        computed_total = max(Decimal("0.0"), computed_total)

                    # Se eliminó el redondeo comercial a moneda física para permitir centavos exactos
                    computed_total = Decimal(str(computed_total)).quantize(Decimal("0.00"), rounding="ROUND_HALF_UP")

                    has_credit = any(p.metodo == "CREDITO" for p in sale_in.pagos)
                    if has_credit:
                        if not sale_in.cliente_id and not (sale_in.cliente and sale_in.cliente.razon_social):
                            raise HTTPException(status_code=400, detail="Ventas a crédito requieren un cliente registrado")

                        # Validar estado crediticio si el cliente ya existe
                        if sale_in.cliente_id:
                            from app.domain.models.credito import (
                                CuentaCredito,
                                EstadoCuenta,
                            )
                            cuenta_existente = await CuentaCredito.find_one(
                                CuentaCredito.tenant_id == tenant_id,
                                CuentaCredito.cliente_id == sale_in.cliente_id,
                                session=session
                            )
                            if cuenta_existente:
                                if cuenta_existente.estado_cuenta == EstadoCuenta.MOROSO:
                                    logger.warning(f"Venta a crédito rechazada: Cliente {sale_in.cliente_id} está MOROSO.")
                                    raise HTTPException(status_code=400, detail="Este cliente tiene estado MOROSO en su cuenta y no puede comprar a crédito hasta regularizar sus deudas.")

                                if cuenta_existente.limite_credito is not None:
                                    # Cuanto adeuda ahorita + Cuanto endeudará en esta venta (total de la venta menos los pagos parciales hechos)
                                    actual_pagos_validar = [p.monto for p in sale_in.pagos if p.metodo != "CREDITO"]
                                    pagado_ahora = sum((p for p in actual_pagos_validar), Decimal("0"))
                                    nueva_deuda = computed_total - pagado_ahora
                                    if Decimal(str(cuenta_existente.saldo_total)) + nueva_deuda > Decimal(str(cuenta_existente.limite_credito)):
                                        raise HTTPException(
                                            status_code=400,
                                            detail=f"Esta venta excede el límite de crédito del cliente (Límite: Bs. {cuenta_existente.limite_credito}, Nuevo total proyectado: Bs. {Decimal(str(cuenta_existente.saldo_total)) + nueva_deuda})."
                                        )

                    actual_pagos = [PagoItem(metodo=p.metodo, monto=DecimalMoney(p.monto)) for p in sale_in.pagos if p.metodo != "CREDITO"]
                    total_pagado = sum((p.monto for p in actual_pagos), Decimal("0"))

                    if has_credit:
                        if total_pagado <= Decimal("0"):
                            estado_pago = EstadoPago.PENDIENTE
                        elif total_pagado < computed_total:
                            estado_pago = EstadoPago.PARCIAL
                        else:
                            estado_pago = EstadoPago.PAGADO
                    else:
                        if total_pagado < computed_total:
                            raise HTTPException(
                                status_code=400,
                                detail=f"El total pagado (Bs. {total_pagado}) es menor al total de la venta (Bs. {computed_total}). Faltan pagos por Bs. {computed_total - total_pagado} y no se solicitó crédito."
                            )
                        estado_pago = EstadoPago.PAGADO

                    cliente_snap = ClienteInfo(**sale_in.cliente.model_dump()) if sale_in.cliente else None
                    has_qr = any(p.metodo == "QR" for p in actual_pagos)
                    qr_init = QRInfo() if has_qr else None

                    sale = Sale(
                        tenant_id=tenant_id,
                        sucursal_id=sucursal_id,
                        almacen_id=sale_in.almacen_id,
                        items=sale_items,
                        total=computed_total,
                        pagos=actual_pagos,
                        estado_pago=estado_pago,
                        descuento=sale_in.descuento,
                        cliente_id=sale_in.cliente_id,
                        cliente=cliente_snap,
                        qr_info=qr_init,
                        cashier_id=str(current_user.id),
                        cashier_name=current_user.full_name or current_user.username,
                        vendedor_id=sale_in.vendedor_id,
                        vendedor_name=sale_in.vendedor_name,
                        created_at=fecha_transaccion,
                        idempotency_key=sale_in.idempotency_key,
                    )
                    await SalesService._get_sale_repo().add(sale, session=session)

                    await InventoryLog.find(
                        InventoryLog.tenant_id == tenant_id,
                        InventoryLog.referencia_id == "PENDING",
                        session=session
                    ).update({"$set": {"referencia_id": str(sale.id)}}, session=session)

                    # --- Resolución de cliente_id ---
                    # Si la venta tiene datos del cliente (por crédito, factura, comunidad o datos ingresados),
                    # guardamos o actualizamos al cliente en la base de datos para fidelización y recurrencia.
                    if sale.cliente:
                        es_credito = sale.estado_pago in [EstadoPago.PENDIENTE, EstadoPago.PARCIAL]
                        es_factura = sale.cliente.es_factura
                        tiene_nit = bool(sale.cliente.nit)
                        tiene_razon_social = bool(sale.cliente.razon_social)
                        tiene_telefono = bool(sale.cliente.telefono)
                        tiene_email = bool(sale.cliente.email)

                        if sale.cliente.is_miembro_comunidad:
                            if not tiene_telefono and not tiene_email and not sale.cliente_id:
                                raise HTTPException(
                                    status_code=400,
                                    detail="Se requiere un número de teléfono o correo electrónico para registrar un miembro de la comunidad."
                                )

                        # Guardamos si hay cualquier tipo de intención o datos de contacto provistos
                        if es_credito or es_factura or tiene_nit or tiene_razon_social or tiene_telefono or tiene_email or sale.cliente_id:
                            raw_nombre = (sale.cliente.razon_social or "").strip()
                            nombre = raw_nombre if raw_nombre else ("CONSUMIDOR FINAL" if not tiene_nit else f"Cliente NIT {sale.cliente.nit.strip()}")
                            telf = (sale.cliente.telefono or "").strip() or None
                            nit_val = (sale.cliente.nit or "").strip() or None

                            cliente_existente = None

                            # 0. Priorizar si el cliente_id ya fue provisto desde el frontend
                            if sale.cliente_id:
                                try:
                                    from bson import ObjectId
                                    cid_obj = ObjectId(sale.cliente_id) if ObjectId.is_valid(sale.cliente_id) else None
                                    if cid_obj:
                                        c_by_id = await Cliente.get(cid_obj, session=session)
                                        if c_by_id and c_by_id.tenant_id == sale.tenant_id and c_by_id.is_active:
                                            cliente_existente = c_by_id
                                except Exception:
                                    cliente_existente = None

                            # 1. Buscar por NIT/CI si está provisto (clave identificadora única)
                            if not cliente_existente and nit_val:
                                cliente_existente = await Cliente.find_one({
                                    "tenant_id": sale.tenant_id,
                                    "nit_ci": nit_val,
                                    "is_active": True
                                }, session=session)

                            # 2. Si no se encontró por NIT/CI, buscar por teléfono si está provisto
                            if not cliente_existente and telf:
                                cliente_existente = await Cliente.find_one({
                                    "tenant_id": sale.tenant_id,
                                    "telefono": telf,
                                    "is_active": True
                                }, session=session)

                            # 3. Solo si no tiene NI NIT NI TELÉFONO, buscar por nombre exacto (evita colisión de homónimos)
                            if not cliente_existente and raw_nombre and raw_nombre.upper() not in ["CONSUMIDOR FINAL", "SIN NOMBRE"] and not nit_val and not telf:
                                import re
                                cliente_existente = await Cliente.find_one({
                                    "tenant_id": sale.tenant_id,
                                    "nombre": {"$regex": f"^{re.escape(raw_nombre)}$", "$options": "i"},
                                    "is_active": True
                                }, session=session)

                            if not cliente_existente:
                                random_code = ''.join(random.choices(string.digits, k=6))
                                is_miembro = sale.cliente.is_miembro_comunidad
                                num_tarj = f"TAB-{random_code}" if is_miembro else None
                                cliente_existente = Cliente(
                                    tenant_id=sale.tenant_id,
                                    nombre=nombre,
                                    telefono=telf,
                                    nit_ci=nit_val,
                                    email=sale.cliente.email,
                                    is_miembro_comunidad=is_miembro,
                                    numero_tarjeta=num_tarj,
                                    fecha_afiliacion=datetime.now(UTC) if is_miembro else None
                                )
                                await cliente_existente.insert(session=session)
                            else:
                                # Actualizar datos únicamente si eran nulos o genéricos (nunca sobreescribir datos de otra persona)
                                updated = False
                                if raw_nombre and raw_nombre.upper() not in ["CONSUMIDOR FINAL", "SIN NOMBRE"]:
                                    if cliente_existente.nombre.upper() in ["CONSUMIDOR FINAL", "SIN NOMBRE"] or cliente_existente.nombre.startswith("Cliente NIT"):
                                        cliente_existente.nombre = raw_nombre
                                        updated = True

                                if sale.cliente.is_miembro_comunidad and not cliente_existente.is_miembro_comunidad:
                                    cliente_existente.is_miembro_comunidad = True
                                    if not cliente_existente.fecha_afiliacion:
                                        cliente_existente.fecha_afiliacion = datetime.now(UTC)
                                    if not cliente_existente.numero_tarjeta:
                                        random_code = ''.join(random.choices(string.digits, k=6))
                                        cliente_existente.numero_tarjeta = f"TAB-{random_code}"
                                    updated = True

                                # Si no tenía NIT y ahora se ingresó, asignarlo
                                if nit_val and not cliente_existente.nit_ci:
                                    cliente_existente.nit_ci = nit_val
                                    updated = True
                                # Si no tenía teléfono y ahora se ingresó, asignarlo
                                if telf and not cliente_existente.telefono:
                                    cliente_existente.telefono = telf
                                    updated = True
                                # Si no tenía email y ahora se ingresó, asignarlo
                                if sale.cliente.email and not cliente_existente.email:
                                    cliente_existente.email = sale.cliente.email
                                    updated = True
                                if updated:
                                    await cliente_existente.save(session=session)

                            # Vincular el cliente a la venta
                            sale.cliente_id = str(cliente_existente.id)
                            await SalesService._get_sale_repo().update(sale, session=session)

                    if sale.cliente_id:
                        from beanie.operators import Inc, Set
                        from bson import ObjectId
                        cid_obj = ObjectId(sale.cliente_id) if ObjectId.is_valid(sale.cliente_id) else sale.cliente_id
                        await Cliente.find_one(Cliente.id == cid_obj, session=session).update(
                            Inc({Cliente.total_compras: sale.total}),
                            Inc({Cliente.cantidad_compras: 1}),
                            Set({Cliente.ultima_compra_at: sale.created_at}),
                            session=session
                        )

                        if sale.estado_pago in [EstadoPago.PENDIENTE, EstadoPago.PARCIAL]:
                            from app.application.services.credito_service import (
                                CreditoService,
                            )
                            monto_deuda = computed_total - total_pagado
                            await CreditoService.registrar_deuda_desde_venta(sale, monto_deuda, sale.cliente_id, session=session)

                    if meal_plans_to_create:
                        if not sale.cliente_id:
                            raise HTTPException(status_code=400, detail="No puedes vender un Plan sin asignar la venta a un cliente.")
                        from app.domain.models.client_meal_plan import ClientMealPlan
                        from app.domain.models.meal_plan_template import (
                            MealPlanTemplate,
                        )
                        for template_id, cantidad_vendida in meal_plans_to_create:
                            template = await MealPlanTemplate.get(template_id, session=session)
                            if not template:
                                raise HTTPException(status_code=404, detail=f"Plantilla de Plan {template_id} no encontrada.")

                            for _ in range(cantidad_vendida):
                                new_plan = ClientMealPlan(
                                    tenant_id=tenant_id,
                                    cliente_id=sale.cliente_id,
                                    template_id=template_id,
                                    sale_id=str(sale.id),
                                    fecha_inicio=datetime.now(UTC),
                                    fecha_fin_estimada=datetime.now(UTC) + timedelta(days=template.dias_vigencia),
                                    comidas_totales=template.cantidad_comidas,
                                    comidas_consumidas=0
                                )
                                await new_plan.insert(session=session)

                    _SUBTIPO_MAP = {
                        "EFECTIVO": SubtipoMovimiento.VENTA_EFECTIVO,
                        "QR":       SubtipoMovimiento.VENTA_QR,
                        "TARJETA":  SubtipoMovimiento.VENTA_TARJETA,
                        "TRANSFERENCIA": SubtipoMovimiento.VENTA_QR,
                    }

                    caja_sesion = await CajaSesion.find_one(
                        CajaSesion.tenant_id   == tenant_id,
                        # Misma regla que /caja/sesion/abrir: la caja vive en la sucursal del usuario.
                        CajaSesion.sucursal_id == (current_user.sucursal_id or "CENTRAL"),
                        CajaSesion.cajero_id   == str(current_user.id),
                        CajaSesion.estado      == EstadoSesion.ABIERTA,
                        session=session
                    )

                    # Una caja por cajera: si entra dinero, debe quedar en la caja de quien cobra.
                    # Sin esto la venta queda fuera de todo arqueo (no aparece en ningún reporte de caja).
                    if not caja_sesion and any(p.monto > 0 for p in actual_pagos):
                        raise HTTPException(status_code=409, detail=CajaErrors.SIN_CAJA_PARA_COBRAR)

                    cajero_id   = str(current_user.id)
                    cajero_name = current_user.full_name or current_user.username
                    sale_id_str = str(sale.id)

                    if caja_sesion:
                        _total_pagado = Decimal("0")
                        for pago in actual_pagos:
                            metodo  = str(pago.metodo).upper()
                            monto_p = pago.monto
                            _total_pagado += monto_p
                            subtipo = _SUBTIPO_MAP.get(metodo, SubtipoMovimiento.VENTA_EFECTIVO)
                            label = {"EFECTIVO": "Efectivo", "QR": "QR", "TARJETA": "Tarjeta"}.get(metodo, metodo)

                            await CajaMovimiento(
                                tenant_id   = tenant_id,
                                sucursal_id = sucursal_id,
                                sesion_id   = str(caja_sesion.id),
                                cajero_id   = cajero_id,
                                cajero_name = cajero_name,
                                subtipo     = subtipo,
                                tipo        = "INGRESO",
                                monto       = monto_p,
                                descripcion = f"Venta #{sale_id_str[-6:]} — {label}",
                                sale_id     = sale_id_str,
                                fecha       = fecha_transaccion,
                                created_at  = fecha_transaccion
                            ).create(session=session)

                        cambio = _total_pagado - computed_total
                        if cambio > Decimal("0.005"):
                            await CajaMovimiento(
                                tenant_id   = tenant_id,
                                sucursal_id = sucursal_id,
                                sesion_id   = str(caja_sesion.id),
                                cajero_id   = cajero_id,
                                cajero_name = cajero_name,
                                subtipo     = SubtipoMovimiento.CAMBIO,
                                tipo        = "EGRESO",
                                monto       = cambio,
                                descripcion = f"Venta #{sale_id_str[-6:]} — Cambio entregado",
                                sale_id     = sale_id_str,
                                fecha       = fecha_transaccion,
                                created_at  = fecha_transaccion
                            ).create(session=session)

                    # Generar Asiento Contable Automático (ERP General Ledger)
                    try:
                        from app.application.services.contabilidad_auto_posting_service import (
                            ContabilidadAutoPostingService,
                        )
                        await ContabilidadAutoPostingService.post_sale(
                            sale=sale,
                            usuario_nombre=current_user.full_name or current_user.username,
                            session=session
                        )
                    except Exception as e:
                        logger.warning(f"Error generando asiento contable de venta: {e}")

                    return sale

        # ── Ejecutar con reintento automático ante WriteConflict ──────────────
        es_nueva = True

        async def _registrar_una_vez() -> Sale:
            """Registra la venta o, si otro envío con la misma clave ganó, devuelve esa."""
            nonlocal es_nueva
            try:
                return await _run_transaction()
            except (DuplicateKeyError, HTTPException) as exc:
                # HTTPException también: el envío gemelo pudo llevarse el último stock.
                existente = await Sale.find_one({
                    "tenant_id": tenant_id,
                    "idempotency_key": sale_in.idempotency_key
                }) if sale_in.idempotency_key else None
                if existente:
                    logger.warning(
                        f"🔒 Anti-Duplicado: envío simultáneo bloqueado. "
                        f"Cajero={current_user.username}, IdempotencyKey={sale_in.idempotency_key}"
                    )
                    es_nueva = False
                    return existente
                if isinstance(exc, HTTPException):
                    raise
                raise HTTPException(status_code=409, detail="Venta duplicada detectada y bloqueada.") from exc

        sale = await retry_on_write_conflict(_registrar_una_vez)
        if not es_nueva:
            return sale

        from app.application.services.sales_sync_service import SalesSyncService
        SalesSyncService.sync_sale_to_historical_background(sale)

        return sale


    @staticmethod
    async def anular_sale(
        sale_id: str,
        current_user: User,
        motivo: str,
        notas: str | None = None,
        metodo_pago_correcto: str | None = None,
        afectar_caja: bool = True,
        caja_sesion_id: str | None = None,
    ) -> Sale:
        from app.application.services.sales_anulacion_service import (
            SalesAnulacionService,
        )
        return await SalesAnulacionService.anular_sale(
            sale_id=sale_id,
            current_user=current_user,
            motivo=motivo,
            notas=notas,
            metodo_pago_correcto=metodo_pago_correcto,
            afectar_caja=afectar_caja,
            caja_sesion_id=caja_sesion_id,
        )
