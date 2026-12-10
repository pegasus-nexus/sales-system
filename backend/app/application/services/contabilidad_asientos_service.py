"""Consulta paginada del Libro Diario (asientos contables) vía Beanie."""
import math
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.domain.models.contabilidad import AsientoContable, LineaAsiento


def _money(v: Any) -> float:
    """Decimal/Decimal128/None -> float con 2 decimales (contrato actual del frontend)."""
    if v is None:
        return 0.0
    if type(v).__name__ == "Decimal128":
        v = v.to_decimal()
    return float(round(Decimal(str(v)), 2))


def _serialize_linea(linea: LineaAsiento) -> dict[str, Any]:
    return {
        "cuenta_id": linea.cuenta_id,
        "cuenta_codigo": linea.cuenta_codigo,
        "cuenta_nombre": linea.cuenta_nombre,
        "debe": _money(linea.debe),
        "haber": _money(linea.haber),
        "descripcion": linea.descripcion,
    }


def serialize_asiento(a: AsientoContable) -> dict[str, Any]:
    return {
        "id": str(a.id),
        "numero": a.numero,
        "fecha": a.fecha,
        "descripcion": a.descripcion,
        "lineas": [_serialize_linea(linea) for linea in a.lineas],
        "total_debe": _money(a.total_debe),
        "total_haber": _money(a.total_haber),
        "referencia_tipo": a.referencia_tipo,
        "referencia_id": a.referencia_id,
        "es_automatico": a.es_automatico,
        "anulado": a.anulado,
        "creado_por": a.creado_por,
        "created_at": a.created_at,
    }


class ContabilidadAsientosService:
    @staticmethod
    def build_query(
        tenant_id: str,
        fecha_inicio: datetime | None = None,
        fecha_fin: datetime | None = None,
        referencia_tipo: str | None = None,
    ) -> dict[str, Any]:
        query: dict[str, Any] = {"tenant_id": tenant_id}
        rango: dict[str, Any] = {}
        if fecha_inicio:
            rango["$gte"] = fecha_inicio
        if fecha_fin:
            rango["$lte"] = fecha_fin
        if rango:
            query["fecha"] = rango
        if referencia_tipo:
            query["referencia_tipo"] = referencia_tipo
        return query

    @classmethod
    async def listar_asientos(
        cls,
        tenant_id: str,
        fecha_inicio: datetime | None = None,
        fecha_fin: datetime | None = None,
        referencia_tipo: str | None = None,
        page: int = 1,
        limit: int = 50,
    ) -> dict[str, Any]:
        query = cls.build_query(tenant_id, fecha_inicio, fecha_fin, referencia_tipo)
        skip = (page - 1) * limit
        total = await AsientoContable.find(query).count()
        asientos = (
            await AsientoContable.find(query)
            .sort([("fecha", -1), ("numero", -1)])
            .skip(skip)
            .limit(limit)
            .to_list()
        )
        return {
            "items": [serialize_asiento(a) for a in asientos],
            "total": total,
            "page": page,
            "pages": math.ceil(total / limit) if limit > 0 else 1,
        }
