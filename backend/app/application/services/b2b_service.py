from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime, timezone
from fastapi import HTTPException
from app.domain.models.b2b import (
    NotaDevolucionMerma, ItemMovimientoB2B, EstadoReclamo,
    NotaTraspaso, EstadoTraspaso, InventarioMovil, InventarioMovilItem
)
from app.domain.models.product import Product
from app.domain.models.inventario import Inventario, InventoryLog, TipoMovimiento
from app.domain.models.cliente import Cliente
from app.domain.models.user import User
from app.domain.models.base import DecimalMoney
from decimal import Decimal

from beanie import PydanticObjectId

from app.infrastructure.db import get_client
from app.utils.errors import retry_on_write_conflict

class MermaInputItem(BaseModel):
    producto_id: str
    cantidad: int

class B2BService:
    @staticmethod
    async def registrar_merma(
        tenant_id: str,
        sucursal_id: str,
        supermercado_id: str,
        items_input: List[MermaInputItem],
        registrado_por: User,
        notas: Optional[str] = None
    ) -> NotaDevolucionMerma:
        """
        Registra la devolución de vencidos. 
        Calcula la deuda de Fábrica Matriz en Costo Base.
        Automáticamente resta los productos frescos de la sucursal como 'reposición'.
        """
        supermercado = await Cliente.get(supermercado_id)
        if not supermercado or supermercado.tenant_id != tenant_id:
            raise HTTPException(status_code=404, detail="Supermercado no encontrado")

        validos = [i for i in items_input if i.cantidad > 0]
        if not validos:
            raise HTTPException(status_code=400, detail="Debe enviar al menos 1 producto válido para la merma.")
        productos = {}
        for i in validos:
            producto = await Product.get(i.producto_id) if PydanticObjectId.is_valid(i.producto_id) else None
            if not producto or producto.tenant_id != tenant_id:
                raise HTTPException(status_code=404, detail=f"Producto {i.producto_id} no encontrado")
            productos[i.producto_id] = producto

        return await retry_on_write_conflict(
            lambda: B2BService._registrar_merma_una_vez(
                tenant_id, sucursal_id, supermercado, validos, productos, registrado_por, notas
            )
        )

    @staticmethod
    async def _registrar_merma_una_vez(
        tenant_id, sucursal_id, supermercado, validos, productos, registrado_por, notas
    ) -> NotaDevolucionMerma:
        from app.application.services.contabilidad.integracion import ContabilidadIntegracion

        nota_id = PydanticObjectId()  # id fijo: el kárdex se vincula sin el marcador "PENDING"
        ahora = datetime.now(timezone.utc)
        items_registrados = []
        costo_total = Decimal("0")
        costo_descontado = Decimal("0")
        async with await get_client().start_session() as session:
            async with session.start_transaction():
                for input_item in validos:
                    producto = productos[input_item.producto_id]
                    costo = Decimal(str(producto.costo_producto))
                    precio = Decimal(str(producto.precio_venta))
                    items_registrados.append(ItemMovimientoB2B(
                        producto_id=str(producto.id),
                        producto_nombre=producto.descripcion,
                        codigo_corto=producto.codigo_corto,
                        cantidad=input_item.cantidad,
                        costo_unitario=DecimalMoney(str(costo)),
                        precio_venta=DecimalMoney(str(precio)),
                    ))
                    costo_total += costo * input_item.cantidad

                    # Reposición con producto fresco: sale del stock de la sucursal.
                    inv = await Inventario.find_one(
                        Inventario.tenant_id == tenant_id,
                        Inventario.sucursal_id == sucursal_id,
                        Inventario.producto_id == str(producto.id),
                        session=session,
                    )
                    if inv:
                        # Puede quedar negativo: es un cambio de emergencia.
                        inv.cantidad -= input_item.cantidad
                        costo_descontado += costo * input_item.cantidad
                        inv.updated_at = ahora
                        await inv.save(session=session)
                        await InventoryLog(
                            tenant_id=tenant_id,
                            sucursal_id=sucursal_id,
                            producto_id=str(producto.id),
                            descripcion=producto.descripcion,
                            tipo_movimiento=TipoMovimiento.SALIDA_MANUAL,
                            cantidad_movida=-input_item.cantidad,
                            stock_resultante=inv.cantidad,
                            costo_unitario_momento=DecimalMoney(str(costo)),
                            precio_venta_momento=DecimalMoney(str(precio)),
                            usuario_id=str(registrado_por.id),
                            usuario_nombre=registrado_por.full_name or registrado_por.username,
                            notas=f"Devolución/Merma Supermercado: {notas or ''}",
                            referencia_id=str(nota_id),
                        ).insert(session=session)

                nota_merma = NotaDevolucionMerma(
                    id=nota_id,
                    tenant_id=tenant_id,
                    sucursal_id=sucursal_id,
                    supermercado_id=str(supermercado.id),
                    supermercado_nombre=supermercado.nombre or supermercado.razon_social or "Desconocido",
                    items=items_registrados,
                    costo_total_merma=DecimalMoney(str(costo_total)),
                    estado_reclamo=EstadoReclamo.PENDIENTE,
                    notas_agente=notas,
                    registrado_por_user_id=str(registrado_por.id),
                    registrado_por_nombre=registrado_por.full_name or registrado_por.username,
                )
                await nota_merma.insert(session=session)

                # La mercadería entregada en reposición es una pérdida al costo.
                await ContabilidadIntegracion.registrar_ajuste_inventario(
                    tenant_id,
                    fecha=ahora,
                    sucursal_id=sucursal_id,
                    faltante=costo_descontado,  # sin registro de stock no hubo salida que contabilizar
                    sobrante=Decimal("0"),
                    descripcion=f"Merma B2B: reposición de vencidos a {nota_merma.supermercado_nombre}",
                    referencia_tipo="MERMA_B2B",
                    referencia_id=str(nota_id),
                    user=registrado_por,
                    session=session,
                )
                return nota_merma

    @staticmethod
    async def compensar_reclamo(
        merma_id: str,
        tenant_id: str,
        user: User
    ) -> NotaDevolucionMerma:
        """
        Marca un reclamo como pagado/compensado por la Fábrica Matriz.
        """
        nota = await NotaDevolucionMerma.get(merma_id)
        if not nota or nota.tenant_id != tenant_id:
            raise HTTPException(status_code=404, detail="Nota de merma no encontrada")
            
        if nota.estado_reclamo == EstadoReclamo.COMPENSADO:
            raise HTTPException(status_code=400, detail="El reclamo ya ha sido compensado.")
            
        nota.estado_reclamo = EstadoReclamo.COMPENSADO
        nota.fecha_compensacion = datetime.now(timezone.utc)
        await nota.save()
        return nota
