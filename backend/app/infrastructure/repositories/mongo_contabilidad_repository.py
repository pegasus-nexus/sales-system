"""Implementación MongoDB/Beanie de los repositorios contables."""
from datetime import datetime
from decimal import Decimal

from bson import Decimal128, ObjectId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.domain.models.contabilidad import (
    AsientoContable,
    CobroQR,
    ConfigContable,
    CuentaContable,
    EstadoAsiento,
    EstadoCobroQR,
    MayorMovimiento,
    SecuenciaContable,
    TipoDiario,
)
from app.domain.repositories.contabilidad_repository import (
    AsientoContableRepository,
    ConfigContableRepository,
    CuentaContableRepository,
    FiltroAsientos,
    SecuenciaContableRepository,
)
from app.utils.errors import ConflictoTransitorio


def _filtro_mayor(
    tenant_id: str, cuenta_ids: list[str] | None, desde: datetime | None, hasta: datetime | None,
    sucursal_id: str | None,
) -> dict:
    filtro: dict = {"tenant_id": tenant_id}
    if cuenta_ids is not None:
        # Igualdad para una sola cuenta: el índice (tenant, cuenta, fecha, _id) entrega el orden sin SORT.
        filtro["cuenta_id"] = cuenta_ids[0] if len(cuenta_ids) == 1 else {"$in": cuenta_ids}
    rango: dict = {}
    if desde:
        rango["$gte"] = desde
    if hasta:
        rango["$lte"] = hasta
    if rango:
        filtro["fecha"] = rango
    if sucursal_id:
        filtro["sucursal_id"] = sucursal_id
    return filtro


def _a_decimal(v) -> Decimal:
    if isinstance(v, Decimal128):
        return v.to_decimal()
    return Decimal(str(v or 0))


def _clave_orden_codigo(cuenta: CuentaContable) -> list[tuple[int, int | str]]:
    """Orden natural de códigos: 1.2 antes que 1.10.

    Cada parte va como (0, número) o (1, texto): nunca se comparan int con str,
    aunque exista un código legado con letras.
    """
    return [(0, int(p)) if p.isascii() and p.isdigit() else (1, p) for p in cuenta.codigo.split(".")]


def _filtro_referencia(tenant_id: str, referencia_tipo: str, referencia_id: str | None) -> dict:
    filtro: dict = {
        "tenant_id": tenant_id, "referencia_tipo": referencia_tipo, "reversa_de_id": None,
        "gestion": {"$type": "int"},  # sin asientos legados
    }
    if referencia_id is not None:
        filtro["referencia_id"] = referencia_id
    return filtro


class MongoCuentaContableRepository(CuentaContableRepository):
    async def listar(
        self, tenant_id: str, session=None, incluir_inactivas: bool = False
    ) -> list[CuentaContable]:
        filtro: dict = {"tenant_id": tenant_id}
        if not incluir_inactivas:
            filtro["is_active"] = True
        cuentas = await CuentaContable.find(filtro, session=session).to_list()
        return sorted(cuentas, key=_clave_orden_codigo)

    async def por_codigos(self, tenant_id: str, codigos: list[str], session=None) -> dict[str, CuentaContable]:
        if not codigos:
            return {}
        cuentas = await CuentaContable.find(
            {"tenant_id": tenant_id, "codigo": {"$in": list(set(codigos))}, "is_active": True},
            session=session,
        ).to_list()
        return {c.codigo: c for c in cuentas}

    async def por_id(self, tenant_id: str, cuenta_id: str, session=None) -> CuentaContable | None:
        if not ObjectId.is_valid(cuenta_id):
            return None
        return await CuentaContable.find_one(
            {"_id": ObjectId(cuenta_id), "tenant_id": tenant_id, "is_active": True},
            session=session,
        )

    async def insertar_faltantes(self, tenant_id: str, cuentas: list[CuentaContable], session=None) -> int:
        existentes = await CuentaContable.find(
            {"tenant_id": tenant_id, "codigo": {"$in": [c.codigo for c in cuentas]}, "is_active": True},
            session=session,
        ).to_list()
        ya = {c.codigo for c in existentes}
        nuevas = [c for c in cuentas if c.codigo not in ya and c.tenant_id == tenant_id]
        if nuevas:
            await CuentaContable.insert_many(nuevas, session=session)
        return len(nuevas)

    async def guardar(self, cuenta: CuentaContable, session=None) -> CuentaContable:
        await cuenta.save(session=session)
        return cuenta

    async def tiene_movimientos(self, tenant_id: str, cuenta_id: str, session=None) -> bool:
        mov = await MayorMovimiento.find_one(
            {"tenant_id": tenant_id, "cuenta_id": cuenta_id}, session=session
        )
        return mov is not None


class MongoConfigContableRepository(ConfigContableRepository):
    async def obtener(self, tenant_id: str, session=None) -> ConfigContable | None:
        return await ConfigContable.find_one({"tenant_id": tenant_id}, session=session)

    async def guardar(self, config: ConfigContable, session=None) -> ConfigContable:
        try:
            await config.save(session=session)
        except DuplicateKeyError as e:
            # Dos siembras simultáneas del mismo tenant: repetir; la segunda verá la config.
            raise ConflictoTransitorio("configuración contable creada en paralelo") from e
        return config


class MongoSecuenciaContableRepository(SecuenciaContableRepository):
    async def siguiente(
        self, tenant_id: str, diario: TipoDiario, gestion: int, session=None
    ) -> tuple[int, str | None]:
        try:
            doc = await SecuenciaContable.get_pymongo_collection().find_one_and_update(
                {"tenant_id": tenant_id, "diario": diario.value, "gestion": gestion},
                {"$inc": {"ultimo_numero": 1}},
                upsert=True,
                return_document=ReturnDocument.AFTER,
                session=session,
            )
        except DuplicateKeyError as e:
            # Dos transacciones crearon la secuencia a la vez: repetir la operación entera.
            raise ConflictoTransitorio("secuencia contable creada en paralelo") from e
        return int(doc["ultimo_numero"]), doc.get("ultimo_hash")

    async def registrar_hash(
        self, tenant_id: str, diario: TipoDiario, gestion: int, numero: int, hash_: str, session=None
    ) -> None:
        await SecuenciaContable.get_pymongo_collection().update_one(
            {"tenant_id": tenant_id, "diario": diario.value, "gestion": gestion, "ultimo_numero": numero},
            {"$set": {"ultimo_hash": hash_}},
            session=session,
        )


    async def estado(self, tenant_id: str, diario: TipoDiario, gestion: int) -> tuple[int, str | None]:
        doc = await SecuenciaContable.get_pymongo_collection().find_one(
            {"tenant_id": tenant_id, "diario": diario.value, "gestion": gestion}
        )
        if not doc:
            return 0, None
        return int(doc.get("ultimo_numero") or 0), doc.get("ultimo_hash")


class MongoAsientoContableRepository(AsientoContableRepository):
    async def por_id(self, tenant_id: str, asiento_id: str, session=None) -> AsientoContable | None:
        if not ObjectId.is_valid(asiento_id):
            return None
        return await AsientoContable.find_one(
            {"_id": ObjectId(asiento_id), "tenant_id": tenant_id}, session=session
        )

    async def por_clave(self, tenant_id: str, clave: str, session=None) -> AsientoContable | None:
        return await AsientoContable.find_one(
            {"tenant_id": tenant_id, "clave_idempotencia": clave}, session=session
        )

    async def insertar(
        self, asiento: AsientoContable, movimientos: list[MayorMovimiento], session=None
    ) -> AsientoContable:
        try:
            await asiento.insert(session=session)
        except DuplicateKeyError as e:
            # Misma clave de idempotencia en paralelo: al repetir, por_clave devuelve el existente.
            raise ConflictoTransitorio("asiento duplicado en paralelo") from e
        for m in movimientos:
            m.asiento_id = str(asiento.id)
        if movimientos:
            await MayorMovimiento.insert_many(movimientos, session=session)
        return asiento

    async def marcar_revertido(
        self, tenant_id: str, asiento_id: str, reversa_id: str, motivo: str, session=None
    ) -> bool:
        res = await AsientoContable.get_pymongo_collection().update_one(
            {
                "_id": ObjectId(asiento_id),
                "tenant_id": tenant_id,
                "estado": {"$ne": EstadoAsiento.REVERTIDO.value},
                "revertido_por_id": None,
            },
            {
                "$set": {
                    "estado": EstadoAsiento.REVERTIDO.value,
                    "revertido_por_id": reversa_id,
                    "motivo_reversa": motivo,
                    "anulado": True,
                }
            },
            session=session,
        )
        return res.modified_count == 1

    async def listar(
        self, tenant_id: str, filtro: FiltroAsientos, skip: int, limit: int, session=None
    ) -> tuple[list[AsientoContable], int]:
        query: dict = {"tenant_id": tenant_id}
        rango: dict = {}
        if filtro.fecha_inicio:
            rango["$gte"] = filtro.fecha_inicio
        if filtro.fecha_fin:
            rango["$lte"] = filtro.fecha_fin
        if rango:
            query["fecha"] = rango
        if filtro.referencia_tipo:
            query["referencia_tipo"] = filtro.referencia_tipo
        if filtro.diario:
            query["diario"] = filtro.diario.value
        if filtro.sucursal_id:
            query["sucursal_id"] = filtro.sucursal_id

        total = await AsientoContable.find(query, session=session).count()
        items = (
            await AsientoContable.find(query, session=session)
            .sort([("fecha", -1), ("numero", -1)])
            .skip(skip)
            .limit(limit)
            .to_list()
        )
        return items, total

    async def saldos_por_cuenta(
        self, tenant_id: str, hasta: datetime | None = None, sucursal_id: str | None = None,
        desde: datetime | None = None, cuenta_ids: list[str] | None = None,
    ) -> dict[str, tuple]:
        match = _filtro_mayor(tenant_id, cuenta_ids, desde, hasta, sucursal_id)
        pipeline = [
            {"$match": match},
            {"$group": {"_id": "$cuenta_id", "debe": {"$sum": "$debe"}, "haber": {"$sum": "$haber"}}},
        ]
        filas = await MayorMovimiento.get_pymongo_collection().aggregate(pipeline).to_list(length=None)
        return {
            f["_id"]: (_a_decimal(f["debe"]), _a_decimal(f["haber"]))
            for f in filas
        }

    async def movimientos_mayor(
        self, tenant_id: str, cuenta_ids: list[str], desde: datetime | None, hasta: datetime | None,
        sucursal_id: str | None, skip: int, limit: int,
    ) -> tuple[list[MayorMovimiento], int]:
        filtro = _filtro_mayor(tenant_id, cuenta_ids, desde, hasta, sucursal_id)
        total = await MayorMovimiento.find(filtro).count()
        items = (
            await MayorMovimiento.find(filtro)
            .sort([("fecha", 1), ("_id", 1)])
            .skip(skip)
            .limit(limit)
            .to_list()
        )
        return items, total

    async def suma_primeros_movimientos(
        self, tenant_id: str, cuenta_ids: list[str], desde: datetime | None, hasta: datetime | None,
        sucursal_id: str | None, n: int,
    ) -> tuple:
        if n <= 0:
            return Decimal("0"), Decimal("0")
        pipeline = [
            {"$match": _filtro_mayor(tenant_id, cuenta_ids, desde, hasta, sucursal_id)},
            {"$sort": {"fecha": 1, "_id": 1}},
            {"$limit": n},
            {"$group": {"_id": None, "debe": {"$sum": "$debe"}, "haber": {"$sum": "$haber"}}},
        ]
        filas = await MayorMovimiento.get_pymongo_collection().aggregate(pipeline).to_list(length=1)
        if not filas:
            return Decimal("0"), Decimal("0")
        return _a_decimal(filas[0]["debe"]), _a_decimal(filas[0]["haber"])

    async def cadena(
        self, tenant_id: str, diario: TipoDiario, gestion: int, desde_numero: int, hasta_numero: int, limite: int
    ) -> list[AsientoContable]:
        return (
            await AsientoContable.find({
                "tenant_id": tenant_id, "diario": diario.value, "gestion": gestion,
                "numero": {"$gt": desde_numero, "$lte": hasta_numero},
            })
            .sort([("numero", 1)])
            .limit(limite)
            .to_list()
        )

    async def vigentes_por_referencia(
        self, tenant_id: str, referencia_tipo: str, referencia_id: str | None = None, session=None
    ) -> list[AsientoContable]:
        filtro = _filtro_referencia(tenant_id, referencia_tipo, referencia_id)
        filtro["estado"] = EstadoAsiento.PUBLICADO.value
        return await AsientoContable.find(filtro, session=session).sort([("_id", 1)]).to_list()

    async def contar_por_referencia(
        self, tenant_id: str, referencia_tipo: str, referencia_id: str | None = None, session=None
    ) -> int:
        return await AsientoContable.get_pymongo_collection().count_documents(
            _filtro_referencia(tenant_id, referencia_tipo, referencia_id), session=session
        )

    async def actualizar_cobro_qr(
        self, tenant_id: str, asiento_id: str, cobro: CobroQR, estado_actual: EstadoCobroQR, session=None
    ) -> bool:
        datos = cobro.model_dump()
        datos["estado"] = cobro.estado.value
        for campo in ("monto", "monto_recibido"):
            if datos[campo] is not None:
                datos[campo] = Decimal128(str(datos[campo]))
        res = await AsientoContable.get_pymongo_collection().update_one(
            {"_id": ObjectId(asiento_id), "tenant_id": tenant_id, "cobro_qr.estado": estado_actual.value},
            {"$set": {"cobro_qr": datos}},
            session=session,
        )
        return res.matched_count == 1

    async def listar_cobros_qr(
        self, tenant_id: str, estado: EstadoCobroQR, sucursal_id: str | None, skip: int, limit: int
    ) -> tuple[list[AsientoContable], int, Decimal]:
        filtro: dict = {"tenant_id": tenant_id, "cobro_qr.estado": estado.value}
        if sucursal_id:
            filtro["sucursal_id"] = sucursal_id
        # Pendientes: primero los más antiguos (los que más urge buscar en el banco).
        orden = 1 if estado == EstadoCobroQR.PENDIENTE else -1
        items = await AsientoContable.find(filtro).sort([("fecha", orden)]).skip(skip).limit(limit).to_list()
        resumen = await AsientoContable.get_pymongo_collection().aggregate([
            {"$match": filtro},
            {"$group": {"_id": None, "n": {"$sum": 1}, "monto": {"$sum": "$cobro_qr.monto"}}},
        ]).to_list(length=1)
        if not resumen:
            return items, 0, Decimal("0")
        return items, int(resumen[0]["n"]), _a_decimal(resumen[0]["monto"])

    async def totales_mayor(self, tenant_id: str, asiento_ids: list[str]) -> dict[str, tuple]:
        if not asiento_ids:
            return {}
        pipeline = [
            {"$match": {"tenant_id": tenant_id, "asiento_id": {"$in": asiento_ids}}},
            {"$group": {"_id": "$asiento_id", "debe": {"$sum": "$debe"},
                        "haber": {"$sum": "$haber"}, "n": {"$sum": 1}}},
        ]
        filas = await MayorMovimiento.get_pymongo_collection().aggregate(pipeline).to_list(length=None)
        return {f["_id"]: (_a_decimal(f["debe"]), _a_decimal(f["haber"]), int(f["n"])) for f in filas}
