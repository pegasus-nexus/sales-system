"""
Índice que impide registrar dos veces la misma venta.

`init_beanie` corre con `skip_indexes=True`, así que los índices declarados en los
modelos no se crean solos. Este no es una optimización: sin él, dos envíos
simultáneos de la misma venta crean dos ventas y descuentan el stock dos veces.
"""
import logging

from pymongo import ASCENDING

logger = logging.getLogger("indices.criticos")

_CLAVE = [("tenant_id", ASCENDING), ("idempotency_key", ASCENDING)]


async def asegurar_indice_ventas_unicas(col_sales) -> bool:
    """Crea el índice si falta. Devuelve False (sin frenar el arranque) si no se pudo."""
    try:
        for indice in (await col_sales.index_information()).values():
            if indice.get("unique") and list(indice["key"]) == _CLAVE:
                return True
        await col_sales.create_index(
            _CLAVE,
            unique=True,
            name="uq_tenant_idempotency_key",
            partialFilterExpression={"idempotency_key": {"$type": "string"}},
        )
        return True
    except Exception as e:
        logger.critical(
            "SIN protección contra ventas duplicadas: no se pudo crear el índice único de sales. "
            "Ejecuta 'python run_script.py check_integridad_ventas_creditos'. Error: %s", e
        )
        return False
