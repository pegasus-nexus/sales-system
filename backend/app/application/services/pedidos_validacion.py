"""Reglas de autorización al crear un pedido interno.

Una transferencia directa mueve stock y publica asientos en el acto, sin que la
sucursal de origen la acepte ni la despache: por eso solo puede salir de la
sucursal propia (o la hace un rol de matriz). Origen y destino deben existir en
el tenant y ser distintos.
"""
from beanie import PydanticObjectId
from fastapi import HTTPException

from app.domain.models.sucursal import Sucursal
from app.utils.sucursal_scope import es_global

_ROLES_DESTINO_PROPIO = {"ADMIN_SUCURSAL", "VENDEDOR", "CAJERO"}


def _rol(user) -> str:
    rol = getattr(user, "role", None)
    return str(getattr(rol, "value", rol))


async def _existe(tenant_id: str, sucursal_id: str) -> bool:
    if sucursal_id == "CENTRAL":
        return True
    if not PydanticObjectId.is_valid(sucursal_id):
        return False
    suc = await Sucursal.get(PydanticObjectId(sucursal_id))
    return bool(suc and suc.tenant_id == tenant_id)


async def validar_creacion_pedido(data, user) -> None:
    rol, propia = _rol(user), getattr(user, "sucursal_id", None)
    origen, destino = data.sucursal_origen_id or "CENTRAL", data.sucursal_destino_id
    if origen == destino:
        raise HTTPException(status_code=400, detail="El origen y el destino del pedido deben ser distintos")
    if origen == "CENTRAL" and rol == "SUPERVISOR":
        raise HTTPException(status_code=403, detail="Los Supervisores no pueden pedir directo a Matriz, solo a Sucursales Físicas")
    if rol in _ROLES_DESTINO_PROPIO and destino != propia:
        raise HTTPException(status_code=403, detail="No puedes crear solicitudes de entrada para otras sucursales")
    if data.transferencia_directa and not es_global(user) and origen != propia:
        raise HTTPException(status_code=403, detail="La transferencia directa solo puede salir de tu propia sucursal")
    tenant_id = user.tenant_id or ""
    for sucursal_id in (origen, destino):
        if not await _existe(tenant_id, sucursal_id):
            raise HTTPException(status_code=404, detail="Sucursal no encontrada")
