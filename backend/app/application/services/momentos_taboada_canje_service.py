"""Canje de premios de Momentos Taboada en una sola transacción (Fase 3b contable).

Antes el canje hacía cuatro escrituras sueltas: dos canjes simultáneos podían
gastar los mismos sellos o dejar el stock del premio en negativo. Ahora:
1. Se bloquea al cliente (escritura en un documento de bloqueo): dos canjes
   del mismo cliente chocan y el segundo se reintenta con el saldo nuevo.
2. Se recalculan los sellos ya con el bloqueo tomado.
3. El stock del premio se descuenta con un decremento condicionado.
4. Canje, movimiento del fondo de promoción y asiento del copago se escriben
   en la misma transacción (modo estricto).
"""
from datetime import UTC, datetime
from typing import Any

from beanie import PydanticObjectId
from fastapi import HTTPException
from pymongo import ReturnDocument

from app.domain.models.momentos_taboada import (
    CanjeMomentosTaboada,
    MovimientoCajaChicaTaboada,
    PremioMomentosTaboada,
)
from app.domain.models.sucursal import Sucursal
from app.domain.models.user import User
from app.infrastructure.db import get_client
from app.utils.errors import reintentar_transitorio

METODOS_COPAGO = {"EFECTIVO", "QR"}
_COLECCION_BLOQUEOS = "momentos_taboada_bloqueos"


def _nombre(user) -> str:
    return getattr(user, "full_name", None) or getattr(user, "username", None) or "Usuario"


async def _bloquear_cliente(tenant_id: str, clave: str, session) -> None:
    coleccion = CanjeMomentosTaboada.get_pymongo_collection().database[_COLECCION_BLOQUEOS]
    await coleccion.update_one(
        {"_id": f"{tenant_id}:{clave}"},
        {"$set": {"tenant_id": tenant_id, "ultimo_canje_at": datetime.now(UTC)}},
        upsert=True,
        session=session,
    )


async def registrar_canje(tenant_id: str, payload: dict[str, Any], current_user: User) -> dict[str, Any]:
    from app.application.services.momentos_taboada_service import MomentosTaboadaService

    premio_id = payload.get("premio_id")
    sucursal_id = payload.get("sucursal_id")
    cliente_telefono = str(payload.get("cliente_telefono", "")).strip()
    cliente_nombre = str(payload.get("cliente_nombre", "") or "").strip() or "Cliente"
    metodo_pago = str(payload.get("metodo_pago") or "EFECTIVO").upper().strip()
    notas = (payload.get("notas") or "")[:500]

    if not premio_id or not sucursal_id or not cliente_telefono or len(cliente_telefono) > 32:
        raise HTTPException(status_code=400, detail="Faltan datos obligatorios (premio, sucursal, teléfono)")
    if metodo_pago not in METODOS_COPAGO:
        raise HTTPException(status_code=400, detail="Método de pago del copago no permitido")
    if not PydanticObjectId.is_valid(premio_id):
        raise HTTPException(status_code=404, detail="Premio no encontrado")
    sucursal = await Sucursal.get(PydanticObjectId(sucursal_id)) if PydanticObjectId.is_valid(sucursal_id) else None
    if not sucursal or sucursal.tenant_id != tenant_id:
        raise HTTPException(status_code=400, detail="Sucursal no válida para esta empresa")

    previa = await MomentosTaboadaService.buscar_cliente_sellos(tenant_id, cliente_telefono)
    cli = previa["cliente"]
    # El canje exige identificar al cliente de forma exacta (id, teléfono o tarjeta):
    # la búsqueda por nombre parcial podría gastar los sellos de otra persona.
    exactos = {cli["id"], cli.get("telefono"), (cli.get("numero_tarjeta") or "").upper()} - {None, ""}
    if cli["id"] and cliente_telefono not in exactos and cliente_telefono.upper() not in exactos:
        raise HTTPException(status_code=400, detail="Identifica al cliente por su teléfono o número de tarjeta")
    # Los canjes se descuentan del saldo por el teléfono real del cliente: ese es el
    # pool de sellos, así que también es la clave del bloqueo.
    telefono_canonico = cli.get("telefono") or cliente_telefono
    clave_cliente = f"tel:{telefono_canonico}"

    async def _una_vez() -> dict[str, Any]:
        from app.application.services.contabilidad.integracion import (
            ContabilidadIntegracion,
        )

        async with await get_client().start_session() as session:
            async with session.start_transaction():
                await _bloquear_cliente(tenant_id, clave_cliente, session)
                premio = await PremioMomentosTaboada.find_one(
                    {"_id": PydanticObjectId(premio_id), "tenant_id": tenant_id, "is_active": {"$ne": False}},
                    session=session,
                )
                if not premio:
                    raise HTTPException(status_code=404, detail="Premio no encontrado")

                consulta = await MomentosTaboadaService.buscar_cliente_sellos(tenant_id, telefono_canonico)
                disponibles = consulta["balance"]["sellos_disponibles"]
                if disponibles < premio.sellos_requeridos:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Sellos insuficientes. Se requieren {premio.sellos_requeridos} sellos, "
                            f"pero el cliente tiene {disponibles} sellos disponibles."
                        ),
                    )

                campo = f"stock_por_sucursal.{sucursal_id}"
                actualizado = await PremioMomentosTaboada.get_pymongo_collection().find_one_and_update(
                    {"_id": premio.id, "tenant_id": tenant_id, campo: {"$gte": 1}},
                    {"$inc": {campo: -1}, "$set": {"updated_at": datetime.now(UTC)}},
                    return_document=ReturnDocument.AFTER,
                    session=session,
                )
                if not actualizado:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Stock agotado de '{premio.nombre}' en la sucursal seleccionada. Stock disponible: 0",
                    )

                canje = CanjeMomentosTaboada(
                    tenant_id=tenant_id, sucursal_id=sucursal_id, sucursal_nombre=sucursal.nombre,
                    cliente_id=consulta["cliente"]["id"], cliente_nombre=consulta["cliente"]["nombre"] or cliente_nombre,
                    # Teléfono real del cliente: es por el que se descuentan los canjes del saldo de sellos.
                    cliente_telefono=telefono_canonico, premio_id=str(premio.id), premio_codigo=premio.codigo,
                    premio_nombre=premio.nombre, sellos_utilizados=premio.sellos_requeridos,
                    copago_bs=premio.copago_bs, metodo_pago=metodo_pago, cajero_id=str(current_user.id),
                    cajero_nombre=_nombre(current_user), estado="COMPLETADO", notas=notas,
                )
                await canje.insert(session=session)
                await MovimientoCajaChicaTaboada(
                    tenant_id=tenant_id, sucursal_id=sucursal_id, sucursal_nombre=sucursal.nombre,
                    tipo="INGRESO_CANJE", monto=premio.copago_bs, metodo_pago=metodo_pago, canje_id=str(canje.id),
                    descripcion=f"Aporte Canje {premio.nombre} ({premio.sellos_requeridos} sellos + Bs {premio.copago_bs})",
                    usuario_id=str(current_user.id), usuario_nombre=_nombre(current_user),
                ).insert(session=session)
                await ContabilidadIntegracion.registrar_copago_canje(canje, current_user, session)

                return {
                    "status": "success",
                    "message": f"Canje registrado con éxito: {premio.nombre}",
                    "canje_id": str(canje.id),
                    "sellos_descontados": premio.sellos_requeridos,
                    "sellos_restantes": disponibles - premio.sellos_requeridos,
                    "copago_recaudado_bs": premio.copago_bs,
                    "stock_restante_sucursal": actualizado["stock_por_sucursal"].get(sucursal_id, 0),
                }

    return await reintentar_transitorio(_una_vez, "canje_momentos_taboada")
