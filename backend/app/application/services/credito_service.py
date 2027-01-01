from decimal import Decimal
from typing import List, Optional
from fastapi import HTTPException
from datetime import datetime, timezone

from app.utils.errors import reintentar_transitorio
from app.domain.models.credito import (
    CuentaCredito, Deuda, TransaccionCredito, PagoCreditoItemInfo,
    EstadoCuenta, EstadoDeuda
)
from app.domain.models.sale import Sale, EstadoPago, PagoItem
from app.domain.models.caja import CajaSesion, CajaMovimiento, EstadoSesion, SubtipoMovimiento
from app.domain.models.user import User, UserRole
from app.domain.models.base import DecimalMoney
from app.schemas.credito import AbonoRequestIn
from app.utils.errors import VentasErrors

class CreditoService:
    @staticmethod
    async def registrar_deuda_desde_venta(sale: Sale, monto_deuda: Decimal, cliente_id: str, session=None):
        """
        Creates or updates a CuentaCredito and creates a Deuda line for a sale that was not fully paid.
        """
        # 1. Fetch or create CuentaCredito
        cuenta = await CuentaCredito.find_one({
            "tenant_id": sale.tenant_id,
            "cliente_id": cliente_id
        }, session=session)
        
        if not cuenta:
            from app.domain.models.cliente import Cliente # Import here to avoid circular imports if needed
            # IMPORTANT: Pass session=session so it can read uncommitted clients in the current transaction!
            cliente = await Cliente.get(cliente_id, session=session)
            cuenta = CuentaCredito(
                tenant_id=sale.tenant_id,
                cliente_id=cliente_id,
                cliente_nombre=cliente.nombre if cliente else "Desconocido",
                cliente_nit=cliente.nit_ci if cliente else None,
                cliente_telefono=cliente.telefono if cliente else None,
                saldo_total=DecimalMoney("0"),
                estado_cuenta=EstadoCuenta.AL_DIA
            )
            await cuenta.insert(session=session)
            
        # 2. Create Deuda
        deuda = Deuda(
            tenant_id=sale.tenant_id,
            sucursal_id=sale.sucursal_id,
            cuenta_id=str(cuenta.id),
            cliente_id=cliente_id,
            sale_id=str(sale.id),
            monto_original=DecimalMoney(str(monto_deuda)),
            saldo_pendiente=DecimalMoney(str(monto_deuda)),
            fecha_emision=sale.created_at,
            estado=EstadoDeuda.PENDIENTE
        )
        await deuda.insert(session=session)
        
        # 3. Update CuentaCredito
        cuenta.saldo_total = DecimalMoney(str(Decimal(str(cuenta.saldo_total)) + monto_deuda))
        cuenta.updated_at = datetime.now(timezone.utc)
        await cuenta.save(session=session)
        
        # 4. Transaccion de Cargo
        transaccion = TransaccionCredito(
            tenant_id=sale.tenant_id,
            sucursal_id=sale.sucursal_id,
            cuenta_id=str(cuenta.id),
            cliente_id=cliente_id,
            tipo="CARGO",
            monto=DecimalMoney(str(monto_deuda)),
            sale_id=str(sale.id),
            cajero_id=sale.cashier_id,
            cajero_nombre=sale.cashier_name,
            notas=f"Deuda por Venta #{str(sale.id)[-6:].upper()}"
        )
        await transaccion.insert(session=session)
        
        return deuda

    @staticmethod
    def _subtipo_ingreso(metodo: str) -> SubtipoMovimiento:
        if metodo == "EFECTIVO":
            return SubtipoMovimiento.INGRESO_EFECTIVO
        if metodo == "TARJETA":
            return SubtipoMovimiento.INGRESO_TARJETA
        return SubtipoMovimiento.INGRESO_QR  # QR y TRANSFERENCIA

    @staticmethod
    async def _deuda_sin_abonos(sale: Sale, session=None) -> Optional[Deuda]:
        """
        Deuda vigente de una venta que se está anulando, o None si no tiene.
        Si el cliente ya abonó, rechaza la anulación: primero hay que anular el abono.
        """
        deuda = await Deuda.find_one({
            "tenant_id": sale.tenant_id,
            "sale_id": str(sale.id)
        }, session=session)
        if not deuda or deuda.estado == EstadoDeuda.ANULADA:
            return None

        abonado = Decimal(str(deuda.monto_original)) - Decimal(str(deuda.saldo_pendiente))
        if abonado > Decimal("0"):
            raise HTTPException(status_code=400, detail=VentasErrors.venta_con_abonos(abonado))
        return deuda

    @staticmethod
    async def trasladar_deuda(sale: Sale, nueva_sale_id: str, session=None) -> Decimal:
        """
        Pasa la deuda de una venta a la que la reemplaza al corregir el método de pago.
        El cliente sigue debiendo lo mismo, desde la misma fecha. Devuelve el monto que debe.
        """
        deuda = await CreditoService._deuda_sin_abonos(sale, session)
        if not deuda:
            return Decimal("0")

        deuda.sale_id = nueva_sale_id
        deuda.updated_at = datetime.now(timezone.utc)
        await deuda.save(session=session)
        await TransaccionCredito.find(
            {"tenant_id": sale.tenant_id, "sale_id": str(sale.id), "tipo": "CARGO"}, session=session
        ).update({"$set": {"sale_id": nueva_sale_id}}, session=session)
        return Decimal(str(deuda.saldo_pendiente))

    @staticmethod
    async def revertir_deuda_por_anulacion(sale: Sale, user: User, motivo: str, session=None) -> Optional[Deuda]:
        """Cancela la deuda originada por una venta que se está anulando."""
        deuda = await CreditoService._deuda_sin_abonos(sale, session)
        if not deuda:
            return None

        pendiente = Decimal(str(deuda.saldo_pendiente))
        ahora = datetime.now(timezone.utc)
        cuenta = await CuentaCredito.get(deuda.cuenta_id, session=session)
        if cuenta:
            nuevo_saldo = max(Decimal("0"), Decimal(str(cuenta.saldo_total)) - pendiente)
            cuenta.saldo_total = DecimalMoney(str(nuevo_saldo))
            if nuevo_saldo <= Decimal("0.01"):
                cuenta.estado_cuenta = EstadoCuenta.AL_DIA
            cuenta.updated_at = ahora
            await cuenta.save(session=session)

        # sale_id distingue este reverso de un abono real (ver anular_abono)
        await TransaccionCredito(
            tenant_id=sale.tenant_id,
            sucursal_id=sale.sucursal_id,
            cuenta_id=deuda.cuenta_id,
            cliente_id=deuda.cliente_id,
            tipo="ABONO",
            monto=DecimalMoney(str(pendiente)),
            sale_id=str(sale.id),
            cajero_id=str(user.id),
            cajero_nombre=user.full_name or user.username,
            notas=f"Reverso por Anulación de Venta #{str(sale.id)[-6:].upper()} — Motivo: {motivo}"
        ).insert(session=session)

        deuda.saldo_pendiente = DecimalMoney("0")
        deuda.estado = EstadoDeuda.ANULADA
        deuda.updated_at = ahora
        await deuda.save(session=session)
        return deuda

    @staticmethod
    async def registrar_abono(cuenta_id: str, request: AbonoRequestIn, user: User):
        return await reintentar_transitorio(
            lambda: CreditoService._registrar_abono_una_vez(cuenta_id, request, user), "registrar_abono"
        )

    @staticmethod
    async def _registrar_abono_una_vez(cuenta_id: str, request: AbonoRequestIn, user: User):
        """
        Registra un abono aplicándolo FIFO a las deudas (o a una deuda específica).
        Deudas, cuenta, movimientos de caja, transacción y asiento contable se
        escriben en UNA transacción: o se registra todo, o nada.
        """
        from app.domain.models.user import UserRole
        from app.application.services.contabilidad.integracion import ContabilidadIntegracion
        from app.infrastructure.db import get_client

        tenant_id = user.tenant_id or "default"

        # 1. Caja abierta (precondición, fuera de la transacción)
        caja = await CajaSesion.find_one(
            CajaSesion.tenant_id == tenant_id,
            CajaSesion.cajero_id == str(user.id),
            CajaSesion.estado == EstadoSesion.ABIERTA
        )
        if not caja:
            raise HTTPException(
                status_code=400,
                detail="No tienes una sesión de caja abierta. Debes abrir caja para recibir pagos."
            )

        # 2. Monto total del abono
        monto_total_abono = sum((Decimal(str(p.monto)) for p in request.pagos), Decimal("0"))
        if monto_total_abono <= Decimal("0") or any(Decimal(str(p.monto)) <= 0 for p in request.pagos):
            raise HTTPException(status_code=400, detail="El monto del abono debe ser mayor a 0.")

        is_global_admin = user.role in [UserRole.SUPERADMIN, UserRole.ADMIN_MATRIZ]
        client = get_client()
        async with await client.start_session() as session:
            async with session.start_transaction():
                # Lecturas dentro de la transacción: evita actualizaciones perdidas.
                cuenta = await CuentaCredito.get(cuenta_id, session=session)
                if not cuenta or cuenta.tenant_id != tenant_id:
                    raise HTTPException(status_code=404, detail="Cuenta de crédito no encontrada.")
                if monto_total_abono > Decimal(str(cuenta.saldo_total)) + Decimal("0.01"):
                    raise HTTPException(status_code=400, detail="El monto de abono no puede exceder la deuda total de la cuenta.")

                # 3. Deudas a cobrar
                if request.deuda_id:
                    deuda_especifica = await Deuda.get(request.deuda_id, session=session)
                    if not deuda_especifica or str(deuda_especifica.cuenta_id) != cuenta_id:
                        raise HTTPException(status_code=404, detail="Deuda específica no encontrada en esta cuenta.")
                    if not is_global_admin and user.sucursal_id and deuda_especifica.sucursal_id != user.sucursal_id:
                        raise HTTPException(status_code=403, detail="No tienes permiso para registrar pagos de deudas de otra sucursal.")
                    if deuda_especifica.estado == EstadoDeuda.PAGADA:
                        raise HTTPException(status_code=400, detail="Esta deuda ya está pagada.")
                    if monto_total_abono > Decimal(str(deuda_especifica.saldo_pendiente)) + Decimal("0.01"):
                        raise HTTPException(status_code=400, detail="El abono excede el monto pendiente de esta deuda específica.")
                    deudas_a_cobrar = [deuda_especifica]
                else:
                    filters = [
                        Deuda.cuenta_id == cuenta_id,
                        Deuda.estado != EstadoDeuda.PAGADA,
                        Deuda.estado != EstadoDeuda.ANULADA,
                    ]
                    if not is_global_admin and user.sucursal_id:
                        filters.append(Deuda.sucursal_id == user.sucursal_id)
                    deudas_a_cobrar = await Deuda.find(*filters, session=session).sort(Deuda.fecha_emision).to_list()

                if not deudas_a_cobrar:
                    raise HTTPException(
                        status_code=400,
                        detail="No hay deudas pendientes en esta cuenta." if is_global_admin
                        else "No hay deudas pendientes en esta cuenta (filtrado por sucursal).",
                    )

                # 4. Aplicar FIFO
                saldo_restante_abono = monto_total_abono
                deudas_afectadas_ids = []
                for deuda in deudas_a_cobrar:
                    if saldo_restante_abono <= Decimal("0"):
                        break
                    deuda_saldo = Decimal(str(deuda.saldo_pendiente))
                    monto_aplicado = min(saldo_restante_abono, deuda_saldo)
                    deuda_saldo_nuevo = deuda_saldo - monto_aplicado
                    deuda.saldo_pendiente = DecimalMoney(str(deuda_saldo_nuevo))
                    deuda.estado = EstadoDeuda.PAGADA if deuda_saldo_nuevo <= Decimal("0.01") else EstadoDeuda.PARCIAL
                    deuda.updated_at = datetime.now(timezone.utc)
                    await deuda.save(session=session)

                    sale = await Sale.get(deuda.sale_id, session=session)
                    if sale:
                        nuevo = EstadoPago.PAGADO if deuda.estado == EstadoDeuda.PAGADA else EstadoPago.PARCIAL
                        if sale.estado_pago != nuevo:
                            sale.estado_pago = nuevo
                            await sale.save(session=session)

                    deudas_afectadas_ids.append(str(deuda.id))
                    saldo_restante_abono -= monto_aplicado

                # 5. Saldo de la cuenta
                cuenta.saldo_total = DecimalMoney(str(Decimal(str(cuenta.saldo_total)) - monto_total_abono))
                if Decimal(str(cuenta.saldo_total)) <= Decimal("0.01"):
                    cuenta.estado_cuenta = EstadoCuenta.AL_DIA
                cuenta.updated_at = datetime.now(timezone.utc)
                await cuenta.save(session=session)

                # 6. Movimientos de caja por cada medio de pago
                pago_infos = []
                for p in request.pagos:
                    pago_infos.append(PagoCreditoItemInfo(
                        metodo=p.metodo,
                        monto=DecimalMoney(str(p.monto)),
                        banco=p.banco,
                        referencia=p.referencia
                    ))
                    await CajaMovimiento(
                        tenant_id=tenant_id,
                        sucursal_id=str(caja.sucursal_id),
                        sesion_id=str(caja.id),
                        cajero_id=str(user.id),
                        cajero_name=user.full_name or user.username,
                        subtipo=CreditoService._subtipo_ingreso(p.metodo),
                        tipo="INGRESO",
                        monto=DecimalMoney(str(p.monto)),
                        descripcion=f"Abono a Crédito Cuenta #{str(cuenta.id)[-6:].upper()}" + (f" - Ref {p.referencia}" if p.referencia else "")
                    ).insert(session=session)

                # 7. Transacción de crédito + asiento contable
                transaccion = TransaccionCredito(
                    tenant_id=tenant_id,
                    sucursal_id=str(caja.sucursal_id),
                    cuenta_id=str(cuenta.id),
                    cliente_id=cuenta.cliente_id,
                    tipo="ABONO",
                    monto=DecimalMoney(str(monto_total_abono)),
                    pagos=pago_infos,
                    deudas_afectadas=deudas_afectadas_ids,
                    cajero_id=str(user.id),
                    cajero_nombre=user.full_name or user.username,
                    sesion_caja_id=str(caja.id),
                    notas=request.notas
                )
                await transaccion.insert(session=session)
                await ContabilidadIntegracion.registrar_abono(transaccion, cuenta.cliente_id, user, session)

                return cuenta

    @staticmethod
    async def anular_abono(
        transaccion_id: str, user: User, motivo: str = "Error en digitación", cuenta_id: str | None = None
    ) -> CuentaCredito:
        return await reintentar_transitorio(
            lambda: CreditoService._anular_abono_una_vez(transaccion_id, user, motivo, cuenta_id), "anular_abono"
        )

    @staticmethod
    def _autorizar_anulacion(transaccion: TransaccionCredito, user: User) -> None:
        """Matriz anula cualquiera; admin de sucursal, los de su sucursal; cajero, solo los suyos."""
        rol = user.role
        if rol in (UserRole.SUPERADMIN, UserRole.ADMIN_MATRIZ):
            return
        misma_sucursal = bool(user.sucursal_id) and transaccion.sucursal_id == user.sucursal_id
        if rol == UserRole.ADMIN_SUCURSAL and misma_sucursal:
            return
        if rol == UserRole.CAJERO and misma_sucursal and transaccion.cajero_id == str(user.id):
            return
        raise HTTPException(status_code=403, detail="No puedes anular un abono registrado por otro usuario o sucursal.")

    @staticmethod
    async def _anular_abono_una_vez(
        transaccion_id: str, user: User, motivo: str, cuenta_id: str | None = None
    ) -> CuentaCredito:
        """
        Revierte un abono: restaura deudas y saldo, registra la salida de caja con
        el mismo subtipo del ingreso original (así el arqueo cuadra por medio de
        pago) y publica el contraasiento. Todo en una transacción.
        """
        from app.application.services.contabilidad.integracion import ContabilidadIntegracion
        from app.infrastructure.db import get_client

        tenant_id = user.tenant_id or "default"
        caja = await CajaSesion.find_one(
            CajaSesion.tenant_id == tenant_id,
            CajaSesion.cajero_id == str(user.id),
            CajaSesion.estado == EstadoSesion.ABIERTA
        )
        if not caja:
            raise HTTPException(
                status_code=400,
                detail="Debes tener una sesión de caja abierta para registrar el egreso reverso de este abono."
            )

        client = get_client()
        async with await client.start_session() as session:
            async with session.start_transaction():
                transaccion = await TransaccionCredito.get(transaccion_id, session=session)
                if not transaccion or transaccion.tenant_id != tenant_id:
                    raise HTTPException(status_code=404, detail="Transacción no encontrada.")
                if cuenta_id is not None and transaccion.cuenta_id != cuenta_id:
                    raise HTTPException(status_code=404, detail="Transacción no encontrada.")
                CreditoService._autorizar_anulacion(transaccion, user)
                if transaccion.tipo != "ABONO":
                    raise HTTPException(status_code=400, detail="Solo se pueden anular transacciones de tipo ABONO.")
                if transaccion.sale_id:
                    raise HTTPException(status_code=400, detail="Este movimiento es el reverso de una venta anulada, no un pago; no se puede anular.")
                if transaccion.anulada:
                    raise HTTPException(status_code=400, detail="Esta transacción ya fue anulada previamente.")

                cuenta = await CuentaCredito.get(transaccion.cuenta_id, session=session)
                if not cuenta or cuenta.tenant_id != tenant_id:
                    raise HTTPException(status_code=404, detail="La cuenta de crédito asociada no existe.")

                # Restaurar deudas (de la más nueva a la más antigua)
                monto_a_restaurar = Decimal(str(transaccion.monto))
                deudas = []
                for d_id in transaccion.deudas_afectadas:
                    d = await Deuda.get(d_id, session=session)
                    if d:
                        deudas.append(d)
                deudas.sort(key=lambda dx: dx.fecha_emision, reverse=True)

                for deuda in deudas:
                    if monto_a_restaurar <= Decimal("0"):
                        break
                    original = Decimal(str(deuda.monto_original))
                    actual = Decimal(str(deuda.saldo_pendiente))
                    espacio = original - actual
                    if espacio <= Decimal("0"):
                        continue
                    restaurable = min(espacio, monto_a_restaurar)
                    deuda.saldo_pendiente = DecimalMoney(str(actual + restaurable))
                    deuda.estado = EstadoDeuda.PENDIENTE if Decimal(str(deuda.saldo_pendiente)) >= original else EstadoDeuda.PARCIAL
                    deuda.updated_at = datetime.now(timezone.utc)
                    await deuda.save(session=session)

                    sale = await Sale.get(deuda.sale_id, session=session)
                    if sale:
                        sale.estado_pago = EstadoPago.PENDIENTE if deuda.estado == EstadoDeuda.PENDIENTE else EstadoPago.PARCIAL
                        await sale.save(session=session)
                    monto_a_restaurar -= restaurable

                cuenta.saldo_total = DecimalMoney(str(Decimal(str(cuenta.saldo_total)) + Decimal(str(transaccion.monto))))
                if Decimal(str(cuenta.saldo_total)) > Decimal("0.01"):
                    cuenta.estado_cuenta = EstadoCuenta.MOROSO
                cuenta.updated_at = datetime.now(timezone.utc)
                await cuenta.save(session=session)

                # Salida de caja con el mismo subtipo del ingreso (antes usaba
                # SubtipoMovimiento.EGRESO_OTROS, que no existe → AttributeError).
                pagos = transaccion.pagos or [PagoCreditoItemInfo(metodo="EFECTIVO", monto=transaccion.monto)]
                for p in pagos:
                    await CajaMovimiento(
                        tenant_id=tenant_id,
                        sucursal_id=str(caja.sucursal_id),
                        sesion_id=str(caja.id),
                        cajero_id=str(user.id),
                        cajero_name=user.full_name or user.username,
                        subtipo=CreditoService._subtipo_ingreso(p.metodo),
                        tipo="EGRESO",
                        monto=DecimalMoney(str(p.monto)),
                        descripcion=f"ANULACIÓN de Abono Crédito Cuenta #{str(cuenta.id)[-6:].upper()} ({motivo})"
                    ).insert(session=session)

                transaccion.anulada = True
                transaccion.anulada_por = user.full_name or user.username
                await transaccion.save(session=session)
                await ContabilidadIntegracion.revertir_abono(transaccion, motivo, user, session)

                return cuenta
