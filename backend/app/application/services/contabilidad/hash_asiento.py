"""Hash encadenado de asientos (evidencia de inalterabilidad).

hash_n = SHA-256(hash_{n-1} + contenido canónico del asiento n)

Solo entran campos inmutables (los que definen el hecho contable). El cambio
de estado a REVERTIDO no altera el hash: la reversa es otro asiento de la
cadena. Cualquier edición directa en la base rompe la cadena desde ese punto.
"""
import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal

from app.domain.models.contabilidad import AsientoContable

GENESIS = "0" * 64


def _fecha(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    # Mongo guarda milisegundos: se normaliza para que el hash sea estable.
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def _monto(v) -> str:
    return f"{Decimal(str(v)):.2f}"


def contenido_canonico(asiento: AsientoContable) -> str:
    data = {
        "v": 2,  # versión del contenido canónico
        "tenant": asiento.tenant_id,
        "diario": asiento.diario.value if hasattr(asiento.diario, "value") else str(asiento.diario),
        "gestion": asiento.gestion,
        "numero": asiento.numero,
        "fecha": _fecha(asiento.fecha),
        "glosa": asiento.descripcion,
        "ref": [asiento.referencia_tipo, asiento.referencia_id, asiento.reversa_de_id],
        "origen": [asiento.clave_idempotencia, bool(asiento.es_automatico), asiento.creado_por_id],
        "sucursal": asiento.sucursal_id,
        "lineas": [
            [
                ln.cuenta_id, ln.cuenta_codigo, _monto(ln.debe), _monto(ln.haber),
                ln.sucursal_id, ln.tercero_tipo, ln.tercero_id, ln.descripcion,
            ]
            for ln in asiento.lineas
        ],
    }
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def calcular_hash(hash_previo: str | None, asiento: AsientoContable) -> str:
    base = (hash_previo or GENESIS) + contenido_canonico(asiento)
    return hashlib.sha256(base.encode("utf-8")).hexdigest()
