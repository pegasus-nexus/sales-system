"""Lecturas de solo control: compara los documentos operativos con el libro.

MongoDB no tiene claves foráneas ni restricciones entre colecciones; estas
consultas son el sustituto: buscan lo que una base relacional habría impedido.
Nada de este archivo modifica operaciones ni asientos.
"""
from datetime import datetime
from decimal import Decimal

from bson import Decimal128, ObjectId
from pymongo.errors import DuplicateKeyError

from app.domain.models.contabilidad import (
    AsientoContable,
    ConfigContable,
    MayorMovimiento,
    RevisionContable,
    SecuenciaContable,
)
from app.domain.models.credito import CuentaCredito, Deuda
from app.domain.models.cuenta_por_pagar import CuentaPorPagar
from app.domain.models.inventario import Inventario
from app.domain.models.product import Product
from app.infrastructure.indices_contables import indices_unicos_faltantes

CERO = Decimal("0")


def dec(v) -> Decimal:
    if v is None:
        return CERO
    return v.to_decimal() if isinstance(v, Decimal128) else Decimal(str(v))


async def _sumar(coleccion, match: dict, campo_clave, campo_valor, session=None) -> dict:
    filas = await coleccion.aggregate(
        [{"$match": match}, {"$group": {"_id": campo_clave, "v": {"$sum": campo_valor}}}], session=session
    ).to_list(length=None)
    return {f["_id"]: dec(f["v"]) for f in filas}


class MongoControlContableRepository:
    # ── Auxiliares: lo que dicen los módulos operativos ─────────────────────
    async def inventario_valorado(self, tenant_id: str, session=None) -> dict[str, Decimal]:
        """{sucursal: valor al costo}. El stock negativo resta: así lo registra el libro al vender."""
        costos = {
            str(p["_id"]): dec(p.get("costo_producto"))
            async for p in Product.get_pymongo_collection().find(
                {"tenant_id": tenant_id}, {"costo_producto": 1}, session=session
            )
        }
        total: dict[str, Decimal] = {}
        async for inv in Inventario.get_pymongo_collection().find(
            {"tenant_id": tenant_id, "cantidad": {"$ne": 0}}, {"sucursal_id": 1, "producto_id": 1, "cantidad": 1},
            session=session,
        ):
            valor = dec(inv.get("cantidad")) * costos.get(inv.get("producto_id"), CERO)
            total[inv.get("sucursal_id")] = total.get(inv.get("sucursal_id"), CERO) + valor
        return {k: v.quantize(Decimal("0.01")) for k, v in total.items()}

    async def deudas_por_cliente(self, tenant_id: str, session=None) -> dict[str, Decimal]:
        return await _sumar(
            Deuda.get_pymongo_collection(),
            {"tenant_id": tenant_id, "estado": {"$nin": ["PAGADA", "ANULADA"]}}, "$cliente_id", "$saldo_pendiente", session,
        )

    async def deudas_por_cuenta(self, tenant_id: str, session=None) -> dict[str, Decimal]:
        return await _sumar(
            Deuda.get_pymongo_collection(),
            {"tenant_id": tenant_id, "estado": {"$nin": ["PAGADA", "ANULADA"]}}, "$cuenta_id", "$saldo_pendiente", session,
        )

    async def cuentas_credito(self, tenant_id: str, session=None) -> list[dict]:
        return await CuentaCredito.get_pymongo_collection().find(
            {"tenant_id": tenant_id}, {"cliente_id": 1, "cliente_nombre": 1, "saldo_total": 1}, session=session
        ).to_list(length=None)

    async def deudas_a_proveedores(self, tenant_id: str, session=None) -> dict[str, Decimal]:
        return await _sumar(
            CuentaPorPagar.get_pymongo_collection(),
            {"tenant_id": tenant_id, "estado": {"$nin": ["PAGADO", "CANCELADO"]}},
            "$proveedor_id", "$saldo_pendiente", session,
        )

    async def documentos_abiertos(self, tenant_id: str, rol_cliente: bool) -> list[dict]:
        """Deudas pendientes con su antigüedad (clientes o proveedores)."""
        if rol_cliente:
            col, campos = Deuda.get_pymongo_collection(), {"cliente_id": 1}
            estados = ["PAGADA", "ANULADA"]
        else:
            col, campos = CuentaPorPagar.get_pymongo_collection(), {"proveedor_id": 1, "proveedor_nombre": 1}
            estados = ["PAGADO", "CANCELADO"]
        return await col.find(
            {"tenant_id": tenant_id, "estado": {"$nin": estados}},
            {**campos, "saldo_pendiente": 1, "fecha_emision": 1},
        ).to_list(length=None)

    async def stock_negativo(self, tenant_id: str) -> int:
        return await Inventario.get_pymongo_collection().count_documents({"tenant_id": tenant_id, "cantidad": {"$lt": 0}})

    # ── Lo que dice el libro ────────────────────────────────────────────────
    async def mayor_agrupado(
        self, tenant_id: str, cuenta_ids: list[str], campo: str, session=None, hasta: datetime | None = None
    ) -> dict:
        """{valor de `campo`: debe − haber} de las cuentas indicadas."""
        match: dict = {"tenant_id": tenant_id, "cuenta_id": {"$in": cuenta_ids}}
        if hasta:
            match["fecha"] = {"$lte": hasta}
        return await _sumar(
            MayorMovimiento.get_pymongo_collection(), match, f"${campo}", {"$subtract": ["$debe", "$haber"]}, session
        )

    async def totales_globales(self, tenant_id: str, session=None) -> dict[str, Decimal]:
        async def _total(col, match, campo):
            return (await _sumar(col, match, None, campo, session)).get(None, CERO)

        mayor, asientos = MayorMovimiento.get_pymongo_collection(), AsientoContable.get_pymongo_collection()
        return {
            "mayor_debe": await _total(mayor, {"tenant_id": tenant_id}, "$debe"),
            "mayor_haber": await _total(mayor, {"tenant_id": tenant_id}, "$haber"),
            "diario_debe": await _total(asientos, {"tenant_id": tenant_id, "gestion": {"$type": "int"}}, "$total_debe"),
        }

    async def cobros_pendientes(self, tenant_id: str, session=None) -> dict[str, Decimal]:
        return await _sumar(
            AsientoContable.get_pymongo_collection(), {"tenant_id": tenant_id, "cobro_qr.estado": "PENDIENTE"},
            "$cobro_qr.cuenta_codigo", "$cobro_qr.monto", session,
        )

    async def cobros_pendientes_antes_de(self, tenant_id: str, limite: datetime) -> int:
        return await AsientoContable.get_pymongo_collection().count_documents(
            {"tenant_id": tenant_id, "cobro_qr.estado": "PENDIENTE", "fecha": {"$lt": limite}}
        )

    async def numeracion(self, tenant_id: str) -> tuple[list[dict], dict[tuple, int]]:
        """Asientos por secuencia y el contador de cada una (leído después: nunca puede ir atrás)."""
        grupos = await AsientoContable.get_pymongo_collection().aggregate([
            {"$match": {"tenant_id": tenant_id, "gestion": {"$type": "int"}}},
            {"$group": {"_id": {"d": "$diario", "g": "$gestion"}, "ultimo": {"$max": "$numero"}, "n": {"$sum": 1}}},
        ]).to_list(length=None)
        secuencias = await SecuenciaContable.get_pymongo_collection().find({"tenant_id": tenant_id}).to_list(length=None)
        return grupos, {(s["diario"], s["gestion"]): int(s.get("ultimo_numero") or 0) for s in secuencias}

    async def inicio_del_libro(self, tenant_id: str) -> datetime | None:
        doc = await AsientoContable.get_pymongo_collection().find_one(
            {"tenant_id": tenant_id, "gestion": {"$type": "int"}, "es_automatico": True}, {"_id": 1}, sort=[("_id", 1)]
        )
        return doc["_id"].generation_time if doc else None

    # ── Documento ↔ asiento ─────────────────────────────────────────────────
    async def documentos(
        self, coleccion: str, tenant_id: str, filtro: dict, campos: list[str], desde: datetime | None = None,
        ids: list[ObjectId] | None = None,
    ):
        """Lotes de documentos creados desde `desde` (por _id: no depende de fechas editables)."""
        col = AsientoContable.get_pymongo_collection().database[coleccion]
        condicion: dict = {}
        if desde:
            condicion["$gte"] = ObjectId.from_datetime(desde)
        if ids is not None:
            condicion["$in"] = ids
        query = {"tenant_id": tenant_id, **filtro, **({"_id": condicion} if condicion else {})}
        lote: list[dict] = []
        async for d in col.find(query, dict.fromkeys(campos, 1)).sort("_id", 1):
            lote.append(d)
            if len(lote) == 500:
                yield lote
                lote = []
        if lote:
            yield lote

    async def asientos_vigentes(self, tenant_id: str, referencia_tipo: str, ids: list[str]) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        async for a in AsientoContable.get_pymongo_collection().find(
            {
                "tenant_id": tenant_id, "referencia_tipo": referencia_tipo, "referencia_id": {"$in": ids},
                "estado": "PUBLICADO", "reversa_de_id": None, "gestion": {"$type": "int"},
            },
            {"referencia_id": 1, "codigo": 1, "fecha": 1, "total_debe": 1, "lineas.cuenta_id": 1, "lineas.haber": 1},
        ):
            out.setdefault(a["referencia_id"], []).append(a)
        return out

    async def indices_faltantes(self) -> list[str]:
        return await indices_unicos_faltantes()

    # ── Revisiones guardadas ────────────────────────────────────────────────
    async def tenants_con_contabilidad(self) -> list[str]:
        return await ConfigContable.get_pymongo_collection().distinct("tenant_id")

    async def crear_revision(self, revision: RevisionContable) -> RevisionContable:
        await revision.insert()
        return revision

    async def reservar_automatica(self, revision: RevisionContable, vencida_antes_de: datetime) -> RevisionContable | None:
        """Reserva la revisión del día. None si otra instancia ya la hizo o la está haciendo."""
        try:
            await revision.insert()
            return revision
        except DuplicateKeyError:
            pass
        # Quedó a medias (el servidor se reinició) o falló: se retoma pasado un rato.
        doc = await RevisionContable.get_pymongo_collection().find_one_and_update(
            {
                "tenant_id": revision.tenant_id, "dia": revision.dia, "automatica": True,
                "estado": {"$in": ["EN_CURSO", "ERROR"]}, "created_at": {"$lt": vencida_antes_de},
            },
            {"$set": {"estado": "EN_CURSO", "created_at": revision.created_at}},
        )
        return await RevisionContable.get(doc["_id"]) if doc else None

    async def guardar_revision(self, revision: RevisionContable) -> None:
        await revision.save()

    async def revisiones(self, tenant_id: str, limite: int) -> list[RevisionContable]:
        return await RevisionContable.find({"tenant_id": tenant_id}).sort([("created_at", -1)]).limit(limite).to_list()
