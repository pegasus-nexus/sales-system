from typing import List, Optional
from datetime import datetime, timezone
import pytz
from fastapi import HTTPException
from app.domain.models.conteo_fisico import ConteoFisico, ConteoItem, EstadoConteo
from app.domain.models.category import Category
from app.domain.models.inventario import Inventario
from app.domain.models.product import Product
from app.domain.repositories.conteo_fisico_repository import ConteoFisicoRepository
from app.domain.schemas.conteo_fisico import (
    ConteoFisicoResponse, 
    ConteoFisicoListResponse, 
    IniciarConteoRequest,
    GuardarConteoRequest,
    ConteoItemSchema
)

class ConteoFisicoService:
    def __init__(self, repository: ConteoFisicoRepository):
        self.repository = repository

    async def list_conteos(self, tenant_id: str, sucursal_id: Optional[str] = None) -> List[ConteoFisicoListResponse]:
        conteos = await self.repository.list_by_tenant_and_sucursal(tenant_id, sucursal_id)
        result = []
        for c in conteos:
            total_items = len(c.items)
            diff_items = sum(i.diferencia for i in c.items)
            diff_money = sum(i.valor_diferencia for i in c.items)
            result.append(ConteoFisicoListResponse(
                id=str(c.id),
                tenant_id=c.tenant_id,
                sucursal_id=c.sucursal_id,
                estado=c.estado,
                fecha_inicio=c.fecha_inicio,
                fecha_cierre=c.fecha_cierre,
                creado_por_nombre=c.creado_por_nombre,
                notas=c.notas,
                total_items=total_items,
                total_diferencia_items=diff_items,
                total_diferencia_monetaria=diff_money
            ))
        return result

    async def get_conteo(self, conteo_id: str, tenant_id: str) -> ConteoFisicoResponse:
        conteo = await self.repository.get_by_id(conteo_id, tenant_id)
        if not conteo:
            raise HTTPException(status_code=404, detail="Conteo no encontrado")
        
        items_schema = [
            ConteoItemSchema(
                producto_id=i.producto_id,
                codigo_corto=i.codigo_corto,
                descripcion=i.descripcion,
                categoria_id=i.categoria_id,
                categoria_nombre=i.categoria_nombre,
                proveedores=i.proveedores,
                stock_sistema=i.stock_sistema,
                stock_fisico=i.stock_fisico,
                diferencia=i.diferencia,
                costo_unitario=i.costo_unitario,
                valor_diferencia=i.valor_diferencia
            ) for i in conteo.items
        ]
        
        return ConteoFisicoResponse(
            id=str(conteo.id),
            tenant_id=conteo.tenant_id,
            sucursal_id=conteo.sucursal_id,
            estado=conteo.estado,
            fecha_inicio=conteo.fecha_inicio,
            fecha_cierre=conteo.fecha_cierre,
            creado_por=conteo.creado_por,
            creado_por_nombre=conteo.creado_por_nombre,
            notas=conteo.notas,
            items=items_schema
        )

    async def iniciar_conteo(self, req: IniciarConteoRequest, tenant_id: str, user_id: str, user_name: str) -> ConteoFisicoResponse:
        # Prevent starting if there is already an active draft for this branch
        active_conteos = await ConteoFisico.find(
            ConteoFisico.tenant_id == tenant_id,
            ConteoFisico.sucursal_id == req.sucursal_id,
            ConteoFisico.estado == EstadoConteo.BORRADOR
        ).to_list()
        
        if active_conteos:
            raise HTTPException(status_code=400, detail="Ya existe un conteo en borrador para esta sucursal. Ciérralo o elimínalo primero.")

        # Snapshot current system stock
        productos = await Product.find(Product.tenant_id == tenant_id, Product.is_active == True).to_list()
        
        categorias = await Category.find(Category.tenant_id == tenant_id).to_list()
        cat_map = {str(c.id): c.name for c in categorias}
        
        # Load inventory for this branch
        inventarios = await Inventario.find(
            Inventario.tenant_id == tenant_id,
            Inventario.sucursal_id == req.sucursal_id
        ).to_list()
        
        inv_map = {
            str(i.producto_id): i.cantidad for i in inventarios if (i.almacen_id or "default") == "default"
        }
        
        conteo_items = []
        for p in productos:
            qty = inv_map.get(str(p.id), 0.0)
            costo = float(p.costo_producto) if p.costo_producto else 0.0
            
            conteo_items.append(ConteoItem(
                producto_id=str(p.id),
                codigo_corto=p.codigo_corto,
                descripcion=p.descripcion,
                categoria_id=p.categoria_id,
                categoria_nombre=cat_map.get(str(p.categoria_id), "Sin Categoría"),
                proveedores=p.proveedores or [],
                stock_sistema=qty,
                stock_fisico=None,
                diferencia=0.0,
                costo_unitario=costo,
                valor_diferencia=0.0
            ))
            
        nuevo_conteo = ConteoFisico(
            tenant_id=tenant_id,
            sucursal_id=req.sucursal_id,
            estado=EstadoConteo.BORRADOR,
            creado_por=user_id,
            creado_por_nombre=user_name,
            notas=req.notas,
            items=conteo_items
        )
        
        conteo_db = await self.repository.create(nuevo_conteo)
        return await self.get_conteo(str(conteo_db.id), tenant_id)

    async def guardar_progreso(self, conteo_id: str, req: GuardarConteoRequest, tenant_id: str) -> ConteoFisicoResponse:
        conteo = await self.repository.get_by_id(conteo_id, tenant_id)
        if not conteo:
            raise HTTPException(status_code=404, detail="Conteo no encontrado")
        
        if conteo.estado == EstadoConteo.FINALIZADO:
            raise HTTPException(status_code=400, detail="El conteo ya está finalizado y no se puede modificar")
            
        if req.notas is not None:
            conteo.notas = req.notas
            
        # Solo el stock físico viene del cliente. El stock de sistema y el costo
        # salen del snapshot tomado al iniciar: definen el ajuste y su asiento.
        contado = {i.producto_id: i.stock_fisico for i in req.items}
        for item in conteo.items:
            if item.producto_id not in contado:
                continue
            fisico = contado[item.producto_id]
            if fisico is not None and fisico < 0:
                raise HTTPException(status_code=400, detail=f"Stock físico negativo para {item.descripcion}.")
            item.stock_fisico = fisico
            item.diferencia = (float(fisico) - item.stock_sistema) if fisico is not None else 0.0
            item.valor_diferencia = item.diferencia * item.costo_unitario
        await self.repository.update(conteo)
        return await self.get_conteo(conteo_id, tenant_id)

    async def finalizar_conteo(self, conteo_id: str, tenant_id: str, user=None) -> ConteoFisicoResponse:
        """Cierra el conteo, aplica las diferencias al stock y contabiliza el neto.

        Se aplica la diferencia (físico − snapshot) al stock actual, no el físico
        absoluto: las ventas hechas mientras se contaba no se pierden.
        """
        from app.utils.errors import retry_on_write_conflict

        await retry_on_write_conflict(lambda: self._finalizar_una_vez(conteo_id, tenant_id, user))
        return await self.get_conteo(conteo_id, tenant_id)

    async def _finalizar_una_vez(self, conteo_id: str, tenant_id: str, user) -> None:
        from decimal import Decimal

        from beanie import PydanticObjectId

        from app.application.services.contabilidad.integracion import ContabilidadIntegracion
        from app.domain.models.inventario import InventoryLog, TipoMovimiento
        from app.infrastructure.db import get_client

        if not PydanticObjectId.is_valid(conteo_id):
            raise HTTPException(status_code=404, detail="Conteo no encontrado")
        async with await get_client().start_session() as session:
            async with session.start_transaction():
                conteo = await ConteoFisico.find_one(
                    {"_id": PydanticObjectId(conteo_id), "tenant_id": tenant_id, "is_active": {"$ne": False}},
                    session=session,
                )
                if not conteo:
                    raise HTTPException(status_code=404, detail="Conteo no encontrado")
                if conteo.estado == EstadoConteo.FINALIZADO:
                    raise HTTPException(status_code=400, detail="El conteo ya está finalizado")
                if user is not None:
                    from app.utils.sucursal_scope import exigir_sucursal

                    await exigir_sucursal(user, conteo.sucursal_id)

                ahora = datetime.now(timezone.utc)
                coll = Inventario.get_pymongo_collection()
                ids = [PydanticObjectId(i.producto_id) for i in conteo.items if PydanticObjectId.is_valid(i.producto_id)]
                costos = {
                    str(p.id): Decimal(str(p.costo_producto or 0))
                    for p in await Product.find({"_id": {"$in": ids}, "tenant_id": tenant_id}, session=session).to_list()
                }
                faltante = sobrante = Decimal("0")
                ajustados = 0
                for item in conteo.items:
                    if item.stock_fisico is None or item.diferencia == 0 or item.producto_id not in costos:
                        continue
                    filtro = {
                        "tenant_id": tenant_id, "sucursal_id": conteo.sucursal_id, "producto_id": item.producto_id,
                        "$or": [{"almacen_id": "default"}, {"almacen_id": {"$exists": False}}, {"almacen_id": None}],
                    }
                    doc = await coll.find_one(filtro, session=session)
                    actual = float(doc["cantidad"]) if doc else 0.0
                    nuevo = max(0.0, actual + item.diferencia)
                    if doc:
                        await coll.update_one({"_id": doc["_id"]}, {"$set": {"cantidad": nuevo, "updated_at": ahora, "almacen_id": "default"}}, session=session)
                    else:
                        await coll.insert_one({
                            "tenant_id": tenant_id, "sucursal_id": conteo.sucursal_id, "producto_id": item.producto_id,
                            "almacen_id": "default", "cantidad": nuevo, "created_at": ahora, "updated_at": ahora,
                        }, session=session)
                    movido = nuevo - actual
                    if movido == 0:
                        continue
                    ajustados += 1
                    await InventoryLog(
                        tenant_id=tenant_id,
                        sucursal_id=conteo.sucursal_id,
                        almacen_id="default",
                        producto_id=item.producto_id,
                        descripcion=item.descripcion or "",
                        tipo_movimiento=TipoMovimiento.AJUSTE_FISICO,
                        cantidad_movida=movido,
                        stock_resultante=nuevo,
                        costo_unitario_momento=costos[item.producto_id],
                        usuario_id=str(user.id) if user else conteo.creado_por,
                        usuario_nombre=(getattr(user, "username", None) if user else conteo.creado_por_nombre),
                        notas=f"[Conteo físico {conteo_id[-6:].upper()}: snapshot {item.stock_sistema} u., contado {item.stock_fisico} u.]",
                        referencia_id=conteo_id,
                    ).create(session=session)
                    valor = abs(Decimal(str(movido))) * costos[item.producto_id]
                    if movido < 0:
                        faltante += valor
                    else:
                        sobrante += valor

                if ajustados:
                    await ContabilidadIntegracion.registrar_ajuste_inventario(
                        tenant_id,
                        fecha=ahora,
                        sucursal_id=conteo.sucursal_id,
                        faltante=faltante,
                        sobrante=sobrante,
                        descripcion=f"Conteo físico {conteo_id[-6:].upper()} ({ajustados} productos con diferencia)",
                        referencia_tipo="CONTEO_FISICO",
                        referencia_id=conteo_id,
                        user=user,
                        session=session,
                    )

                conteo.estado = EstadoConteo.FINALIZADO
                conteo.fecha_cierre = ahora
                await conteo.save(session=session)

    async def eliminar_conteo(self, conteo_id: str, tenant_id: str) -> bool:
        conteo = await self.repository.get_by_id(conteo_id, tenant_id)
        if not conteo:
            raise HTTPException(status_code=404, detail="Conteo no encontrado")
            
        # Soft delete
        conteo.is_active = False
        conteo.deleted_at = datetime.now(timezone.utc)
        await self.repository.update(conteo)
        return True
