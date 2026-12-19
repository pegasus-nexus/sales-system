"""Anulación de una recepción de compra (Fase 3b del módulo contable).

Deshace la recepción en una sola transacción: retira del stock lo que entró,
descuenta los lotes, deja el movimiento ANULACION en el kárdex, cancela la
cuenta por pagar, devuelve la cantidad recibida a la orden de compra y publica
el contra-asiento de la compra. La recepción nunca se borra (soft).

Se rechaza (409) si la mercadería ya no está (vendida o trasladada) o si la
deuda tiene pagos: en esos casos corresponde una devolución al proveedor.
El costo y el precio que la compra actualizó en el producto no se revierten.
"""
from datetime import UTC, datetime
from decimal import Decimal

from beanie import PydanticObjectId
from fastapi import HTTPException
from pymongo import ReturnDocument

from app.domain.models.almacen import Almacen
from app.domain.models.base import DecimalMoney
from app.domain.models.caja import (
    CajaMovimiento,
    CajaSesion,
    EstadoSesion,
    SubtipoMovimiento,
)
from app.domain.models.compra import (
    PurchaseOrder,
    PurchaseOrderStatus,
    PurchaseReception,
)
from app.domain.models.cuenta_por_pagar import CuentaPorPagar, EstadoCuentaPorPagar
from app.domain.models.inventario import Inventario, InventoryLog, TipoMovimiento
from app.domain.models.lote import LoteInventario
from app.domain.models.product import Product
from app.infrastructure.db import get_client
from app.utils.errors import reintentar_transitorio
from app.utils.sucursal_scope import exigir_sucursal


def _oid(valor: str) -> PydanticObjectId:
    try:
        return PydanticObjectId(valor)
    except Exception as e:
        raise HTTPException(status_code=404, detail="Recepción no encontrada") from e


def _nombre(user) -> str:
    return getattr(user, "full_name", None) or getattr(user, "username", None) or "Usuario"


async def _producto(tenant_id: str, producto_id: str, session) -> Product | None:
    # Misma resolución que la recepción: por _id o, en datos antiguos, por código corto.
    try:
        prod = await Product.find_one(
            Product.id == PydanticObjectId(producto_id), Product.tenant_id == tenant_id, session=session
        )
        if prod:
            return prod
    except Exception:
        pass
    return await Product.find_one(Product.codigo_corto == producto_id, Product.tenant_id == tenant_id, session=session)


async def _consulta_inventario(reception, producto_id: str, session) -> dict:
    almacen = await Almacen.find_one(
        Almacen.tenant_id == reception.tenant_id,
        Almacen.sucursal_id == reception.sucursal_id,
        Almacen.is_default == True,
        session=session,
    )
    almacen_id = str(almacen.id) if almacen else "default"
    legado = [{"almacen_id": "default"}, {"almacen_id": {"$exists": False}}, {"almacen_id": None}]
    return {
        "tenant_id": reception.tenant_id,
        "sucursal_id": reception.sucursal_id,
        "producto_id": producto_id,
        "$or": legado if almacen_id == "default" else [{"almacen_id": almacen_id}, *legado],
    }


class AnulacionCompraService:
    @staticmethod
    async def anular(tenant_id: str, reception_id: str, motivo: str, user) -> PurchaseReception:
        motivo = (motivo or "").strip()
        if len(motivo) < 3:
            raise HTTPException(status_code=400, detail="Indica el motivo de la anulación")
        motivo = motivo[:300]
        oid = _oid(reception_id)
        return await reintentar_transitorio(
            lambda: AnulacionCompraService._anular_una_vez(tenant_id, oid, motivo, user), "anulacion_compra"
        )

    @staticmethod
    async def _anular_una_vez(tenant_id: str, oid, motivo: str, user) -> PurchaseReception:
        from app.application.services.contabilidad.integracion import (
            ContabilidadIntegracion,
        )

        async with await get_client().start_session() as session:
            async with session.start_transaction():
                rec = await PurchaseReception.find_one({"_id": oid, "tenant_id": tenant_id}, session=session)
                if not rec:
                    raise HTTPException(status_code=404, detail="Recepción no encontrada")
                await exigir_sucursal(user, rec.sucursal_id)
                if rec.estado == "ANULADA":
                    raise HTTPException(status_code=409, detail="La recepción ya está anulada")

                ahora = datetime.now(UTC)
                await AnulacionCompraService._cancelar_deuda(rec, ahora, session)
                # Un ingreso histórico no sumó stock (solo kárdex informativo): no hay qué retirar.
                if not rec.es_historico:
                    await AnulacionCompraService._retirar_stock(rec, user, ahora, session)
                await AnulacionCompraService._devolver_a_orden(rec, ahora, session)
                await AnulacionCompraService._reingreso_caja(rec, user, ahora, session)

                rec.estado = "ANULADA"
                rec.estado_pago = "ANULADO"
                rec.anulada_at = ahora
                rec.anulada_por = str(user.id)
                rec.motivo_anulacion = motivo
                await rec.save(session=session)

                await ContabilidadIntegracion.revertir_compra(rec, motivo, user, session)
                return rec

    @staticmethod
    async def _cancelar_deuda(rec, ahora, session) -> None:
        cxp = await CuentaPorPagar.find_one(
            {"tenant_id": rec.tenant_id, "purchase_reception_id": str(rec.id)}, session=session
        )
        if not cxp:
            return
        if cxp.pagos or Decimal(str(cxp.monto_pagado or 0)) > 0:
            raise HTTPException(
                status_code=409,
                detail="La compra tiene pagos al proveedor registrados; registra una devolución en lugar de anularla.",
            )
        cxp.estado = EstadoCuentaPorPagar.CANCELADO
        cxp.saldo_pendiente = DecimalMoney("0")
        cxp.updated_at = ahora
        await cxp.save(session=session)

    @staticmethod
    async def _retirar_stock(rec, user, ahora, session) -> None:
        coleccion = Inventario.get_pymongo_collection()
        for item in rec.detalles:
            cantidad = float(item.cantidad_recibida or 0)
            if cantidad <= 0:
                continue
            consulta = await _consulta_inventario(rec, item.producto_id, session)
            # Decremento condicionado: si ya se vendió o trasladó, no se puede anular.
            inv = await coleccion.find_one_and_update(
                {**consulta, "cantidad": {"$gte": cantidad}},
                {"$inc": {"cantidad": -cantidad}, "$set": {"updated_at": ahora}},
                return_document=ReturnDocument.AFTER,
                session=session,
            )
            if not inv:
                raise HTTPException(
                    status_code=409,
                    detail=f"Stock insuficiente para anular «{item.nombre_producto}»: parte ya se vendió o trasladó.",
                )
            almacen_id = inv.get("almacen_id") or "default"
            prod = await _producto(rec.tenant_id, item.producto_id, session)
            producto_id = str(prod.id) if prod else item.producto_id

            lote_codigo = (item.lote_codigo or "").strip() or None
            if lote_codigo:
                lote = await LoteInventario.get_pymongo_collection().find_one_and_update(
                    {
                        "tenant_id": rec.tenant_id, "sucursal_id": rec.sucursal_id, "almacen_id": almacen_id,
                        "producto_id": producto_id, "lote_codigo": lote_codigo, "cantidad_actual": {"$gte": cantidad},
                    },
                    {"$inc": {"cantidad_actual": -cantidad, "cantidad_inicial": -cantidad}, "$set": {"updated_at": ahora}},
                    return_document=ReturnDocument.AFTER,
                    session=session,
                )
                if not lote:
                    raise HTTPException(
                        status_code=409, detail=f"El lote {lote_codigo} ya no tiene la cantidad recibida para anular."
                    )
                if lote["cantidad_actual"] <= 0:
                    await LoteInventario.get_pymongo_collection().update_one(
                        {"_id": lote["_id"]}, {"$set": {"estado": "AGOTADO"}}, session=session
                    )

            await InventoryLog(
                tenant_id=rec.tenant_id, sucursal_id=rec.sucursal_id, almacen_id=almacen_id,
                producto_id=producto_id, descripcion=(prod.descripcion if prod else item.nombre_producto),
                tipo_movimiento=TipoMovimiento.ANULACION, cantidad_movida=-cantidad,
                stock_resultante=inv["cantidad"], costo_unitario_momento=item.costo_unitario_real,
                usuario_id=str(user.id), usuario_nombre=_nombre(user), referencia_id=str(rec.id),
                lote_codigo=lote_codigo, notas=f"Anulación de compra. Doc: {rec.numero_documento}",
                created_at=ahora,
            ).insert(session=session)

    @staticmethod
    async def _devolver_a_orden(rec, ahora, session) -> None:
        if not rec.purchase_order_id:
            return
        try:
            order = await PurchaseOrder.find_one(
                {"_id": PydanticObjectId(rec.purchase_order_id), "tenant_id": rec.tenant_id}, session=session
            )
        except Exception:
            order = None
        if not order or order.estado == PurchaseOrderStatus.CANCELADO:
            return
        for r_item in rec.detalles:
            for o_item in order.detalles:
                if o_item.producto_id == r_item.producto_id:
                    o_item.cantidad_recibida = max(0, o_item.cantidad_recibida - r_item.cantidad_recibida)
        if all(i.cantidad_recibida >= i.cantidad_pedida for i in order.detalles):
            order.estado = PurchaseOrderStatus.COMPLETADO
        elif any(i.cantidad_recibida > 0 for i in order.detalles):
            order.estado = PurchaseOrderStatus.PARCIAL
        else:
            order.estado = PurchaseOrderStatus.ENVIADO
        order.updated_at = ahora
        await order.save(session=session)

    @staticmethod
    async def _reingreso_caja(rec, user, ahora, session) -> None:
        # Solo se devuelve a la caja lo que la compra sacó de ella: el egreso original
        # (referenciado a la recepción) y solo si su sesión sigue abierta. Si ya se
        # cerró, el arqueo de ese día es definitivo y el contra-asiento basta.
        # Sin asiento propio: lo cubre el contra-asiento de la compra.
        egreso = await CajaMovimiento.find_one(
            {"tenant_id": rec.tenant_id, "referencia_id": str(rec.id), "subtipo": SubtipoMovimiento.EGRESO_COMPRA.value,
             "tipo": "EGRESO"},
            session=session,
        )
        if not egreso:
            return
        sesion = await CajaSesion.find_one(
            {"_id": PydanticObjectId(egreso.sesion_id), "tenant_id": rec.tenant_id, "estado": EstadoSesion.ABIERTA.value},
            session=session,
        )
        if not sesion:
            return
        await CajaMovimiento(
            tenant_id=rec.tenant_id, sucursal_id=rec.sucursal_id, sesion_id=str(sesion.id),
            cajero_id=str(user.id), cajero_name=_nombre(user), subtipo=SubtipoMovimiento.AJUSTE,
            tipo="INGRESO", monto=egreso.monto, referencia_id=str(rec.id),
            descripcion=f"Devolución por anulación de compra Doc {rec.numero_documento} ({rec.proveedor_nombre})",
            fecha=ahora,
        ).insert(session=session)
