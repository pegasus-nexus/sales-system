"""Alcance por sucursal: quién puede operar sobre el stock de qué sucursal.

Los roles globales (matriz) operan cualquier sucursal del tenant; el resto solo
la propia. Toda operación que mueve stock también mueve el libro contable, así
que esta verificación va antes de cualquier escritura.
"""
from beanie import PydanticObjectId
from fastapi import HTTPException

ROLES_GLOBALES = {"SUPERADMIN", "ADMIN_MATRIZ", "ADMIN"}


def _rol(user) -> str:
    rol = getattr(user, "role", None)
    return str(getattr(rol, "value", rol))


def es_global(user) -> bool:
    return _rol(user) in ROLES_GLOBALES


async def exigir_sucursal(user, sucursal_id: str | None) -> None:
    """403 si el usuario no puede operar esa sucursal; 404 si no es del tenant."""
    if not sucursal_id:
        raise HTTPException(status_code=400, detail="Debe indicar la sucursal.")
    if not es_global(user) and sucursal_id != user.sucursal_id:
        raise HTTPException(status_code=403, detail="No puedes operar sobre otra sucursal.")
    if sucursal_id == "CENTRAL":
        return
    from app.domain.models.sucursal import Sucursal

    suc = await Sucursal.get(sucursal_id) if PydanticObjectId.is_valid(sucursal_id) else None
    if not suc or suc.tenant_id != user.tenant_id:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada.")
