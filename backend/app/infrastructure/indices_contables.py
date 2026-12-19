"""Índices de las colecciones contables.

`init_beanie` corre con `skip_indexes=True`, así que los índices declarados en
los modelos no se crean solos. Los únicos de contabilidad son parte de las
garantías del libro (idempotencia, correlatividad, una config por tenant), por
eso se crean aquí de forma explícita e idempotente al arrancar.
"""
import logging

from pymongo import IndexModel

from app.domain.models.contabilidad import (
    AsientoContable,
    ConfigContable,
    CuentaContable,
    MayorMovimiento,
    SecuenciaContable,
)

logger = logging.getLogger("contabilidad.indices")

_MODELOS = (CuentaContable, AsientoContable, MayorMovimiento, SecuenciaContable, ConfigContable)


def _a_index_model(spec) -> IndexModel:
    return spec if isinstance(spec, IndexModel) else IndexModel(spec)


async def asegurar_indices_contables() -> list[str]:
    """Crea los índices que falten. Devuelve los errores (vacío si todo quedó bien)."""
    errores: list[str] = []
    for modelo in _MODELOS:
        coleccion = modelo.get_pymongo_collection()
        for spec in modelo.Settings.indexes:
            indice = _a_index_model(spec)
            try:
                await coleccion.create_indexes([indice])
            except Exception as e:  # p. ej. duplicados previos: lo resuelve la migración
                nombre = indice.document.get("name")
                errores.append(f"{coleccion.name}.{nombre}: {e}")
                logger.critical("No se pudo crear el índice contable %s.%s: %s", coleccion.name, nombre, e)
    return errores
