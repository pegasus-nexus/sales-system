"""PostingService contra MongoDB real (repositorios Mongo, BD de pruebas).

Cubre los principios no negociables de la auditoría: partida doble,
correlatividad, inalterabilidad (hash), idempotencia, periodo cerrado,
reversa enlazada, aislamiento de tenant y atomicidad transaccional.
"""
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest
from bson import ObjectId

from app.application.services.contabilidad import reglas
from app.application.services.contabilidad.borrador import (
    AsientoBorrador,
    ContabilidadError,
    LineaBorrador,
)
from app.application.services.contabilidad.fabrica import (
    plan_cuentas_service,
    posting_service,
    repositorio_asientos,
)
from app.domain.models.contabilidad import (
    AsientoContable,
    ConfigContable,
    CuentaContable,
    EstadoAsiento,
    MayorMovimiento,
    SecuenciaContable,
    TipoCuenta,
    TipoDiario,
)
from app.infrastructure.uow.mongo_uow import MongoUnitOfWork

D = Decimal


async def _es_replica_set() -> bool:
    from app.infrastructure.db import get_client

    hello = await get_client().admin.command("hello")
    return bool(hello.get("setName"))


@pytest.fixture(autouse=True)
async def require_replica_set():
    import tests.conftest as tc

    if not tc.MONGODB_AVAILABLE:
        pytest.skip("MongoDB no disponible en este entorno")
    if not await _es_replica_set():
        pytest.skip("El posting corre siempre en transacción: requiere replica set")


@pytest.fixture
async def tenant():
    t = f"tenant_contab_{uuid.uuid4().hex[:10]}"
    yield t
    for model in (AsientoContable, MayorMovimiento, SecuenciaContable, ConfigContable, CuentaContable):
        await model.get_pymongo_collection().delete_many({"tenant_id": t})


def _venta(tenant: str, total="20.00", pagos=(("EFECTIVO", "20.00"),), fecha=None):
    return NS(
        id=ObjectId(), tenant_id=tenant, sucursal_id="SUC1", total=D(total),
        pagos=[NS(metodo=m, monto=D(v)) for m, v in pagos],
        items=[NS(costo_unitario=D("4.00"), cantidad=2)], cliente_id=None,
        created_at=fecha or datetime.now(UTC),
    )


async def _publicar(tenant, borrador, session=None):
    if session is not None:
        return await posting_service().publicar(tenant, borrador, "U1", "Tester", session=session)
    async with MongoUnitOfWork() as uow:
        return await posting_service().publicar(tenant, borrador, "U1", "Tester", session=uow.session)


async def _revertir(tenant, asiento, motivo, usuario="U1", nombre="T", fecha=None):
    async with MongoUnitOfWork() as uow:
        return await posting_service().revertir(
            tenant, asiento, motivo, usuario, nombre, fecha=fecha, session=uow.session
        )


async def _config(tenant, puede_reabrir=False, **kw):
    return await plan_cuentas_service().actualizar_config(tenant, "U1", "Tester", puede_reabrir, **kw)


async def _saldo_mayor(tenant: str) -> tuple[Decimal, Decimal]:
    movs = await MayorMovimiento.find({"tenant_id": tenant}).to_list()
    return sum((m.debe for m in movs), D("0")), sum((m.haber for m in movs), D("0"))


# ── Publicación ───────────────────────────────────────────────────────────────

async def test_publicar_siembra_plan_numera_y_escribe_mayor(tenant):
    a = await _publicar(tenant, reglas.asiento_venta(_venta(tenant)))

    assert a.numero == 1
    assert a.codigo == f"VTA-{a.gestion}-000001"
    assert a.estado == EstadoAsiento.PUBLICADO
    assert a.total_debe == a.total_haber == D("28.00")
    assert a.hash and len(a.hash) == 64

    cuentas = await CuentaContable.find({"tenant_id": tenant}).count()
    assert cuentas >= 30  # plan base sembrado automáticamente
    movs = await MayorMovimiento.find({"tenant_id": tenant, "asiento_id": str(a.id)}).count()
    assert movs == len(a.lineas) == 4
    assert await _saldo_mayor(tenant) == (D("28.00"), D("28.00"))


async def test_correlativo_por_diario(tenant):
    v1 = await _publicar(tenant, reglas.asiento_venta(_venta(tenant)))
    v2 = await _publicar(tenant, reglas.asiento_venta(_venta(tenant)))
    gasto = NS(id=ObjectId(), tipo="EGRESO", monto=D("5"), descripcion="Té",
               fecha=datetime.now(UTC), sucursal_id="SUC1")
    c1 = await _publicar(tenant, reglas.asiento_movimiento_caja(gasto))
    assert (v1.numero, v2.numero, c1.numero) == (1, 2, 1)
    assert c1.codigo.startswith("CAJ-")
    assert v2.hash_previo == v1.hash


async def test_idempotencia_misma_operacion_un_solo_asiento(tenant):
    venta = _venta(tenant)
    a1 = await _publicar(tenant, reglas.asiento_venta(venta))
    a2 = await _publicar(tenant, reglas.asiento_venta(venta))
    assert a1.id == a2.id
    assert await AsientoContable.find({"tenant_id": tenant}).count() == 1


async def test_periodo_cerrado_rechaza(tenant):
    await _config(tenant, fecha_bloqueo=datetime.now(UTC) - timedelta(days=1))
    anteayer = datetime.now(UTC) - timedelta(days=2)
    with pytest.raises(ContabilidadError, match="periodo está cerrado"):
        await _publicar(tenant, reglas.asiento_venta(_venta(tenant, fecha=anteayer)))


async def test_cuenta_de_grupo_no_recibe_movimientos(tenant):
    b = AsientoBorrador(diario=TipoDiario.GENERAL, fecha=datetime.now(UTC), descripcion="Manual")
    b.lineas = [LineaBorrador(debe=D("10"), cuenta_codigo="1.1"), LineaBorrador(haber=D("10"), cuenta_codigo="3.1")]
    with pytest.raises(ContabilidadError, match="de grupo"):
        await _publicar(tenant, b)


async def test_cuenta_inexistente(tenant):
    b = AsientoBorrador(diario=TipoDiario.GENERAL, fecha=datetime.now(UTC), descripcion="Manual")
    b.lineas = [LineaBorrador(debe=D("10"), cuenta_codigo="9.9.9"), LineaBorrador(haber=D("10"), cuenta_codigo="3.1")]
    with pytest.raises(ContabilidadError, match="no existe"):
        await _publicar(tenant, b)


async def test_config_no_acepta_cuenta_de_grupo(tenant):
    with pytest.raises(ContabilidadError):
        await _config(tenant, cuentas_por_rol={"VENTAS": "4"})


# ── Reversa ───────────────────────────────────────────────────────────────────

async def test_reversa_enlazada_y_mayor_en_cero(tenant):
    original = await _publicar(tenant, reglas.asiento_venta(_venta(tenant)))
    reversa = await _revertir(tenant, original, "Devolución", "U1", "Tester")

    assert reversa.reversa_de_id == str(original.id)
    assert reversa.total_debe == original.total_haber
    recargado = await repositorio_asientos().por_id(tenant, str(original.id))
    assert recargado.estado == EstadoAsiento.REVERTIDO
    assert recargado.revertido_por_id == str(reversa.id)
    # El original sigue intacto (inmutabilidad): mismo hash y mismas líneas.
    assert recargado.hash == original.hash
    debe, haber = await _saldo_mayor(tenant)
    assert debe == haber == D("56.00")
    for cuenta in {ln.cuenta_codigo for ln in original.lineas}:
        movs = await MayorMovimiento.find({"tenant_id": tenant, "cuenta_codigo": cuenta}).to_list()
        assert sum((m.debe - m.haber for m in movs), D("0")) == D("0")


async def test_reversa_es_idempotente_y_no_se_revierte_un_contraasiento(tenant):
    original = await _publicar(tenant, reglas.asiento_venta(_venta(tenant)))
    r1 = await _revertir(tenant, original, "x1", "U1", "T")
    recargado = await repositorio_asientos().por_id(tenant, str(original.id))
    r2 = await _revertir(tenant, recargado, "x2", "U1", "T")
    assert r1.id == r2.id
    with pytest.raises(ContabilidadError):
        await _revertir(tenant, r1, "x3", "U1", "T")


async def test_reversa_de_periodo_cerrado_se_fecha_hoy(tenant):
    hace_un_mes = datetime.now(UTC) - timedelta(days=30)
    original = await _publicar(tenant, reglas.asiento_venta(_venta(tenant, fecha=hace_un_mes)))
    await _config(tenant, fecha_bloqueo=datetime.now(UTC) - timedelta(days=1))
    reversa = await _revertir(tenant, original, "Error", "U1", "T", fecha=hace_un_mes)
    assert reversa.fecha.replace(tzinfo=UTC) > datetime.now(UTC) - timedelta(minutes=1)


# ── Integridad ────────────────────────────────────────────────────────────────

async def test_cadena_de_hash_detecta_alteracion_directa(tenant):
    for _ in range(3):
        a = await _publicar(tenant, reglas.asiento_venta(_venta(tenant)))
    ok = await posting_service().verificar_cadena(tenant, TipoDiario.VENTAS, a.gestion)
    assert ok["ok"] and ok["asientos"] == 3

    # Alguien edita el importe del asiento N° 2 directamente en la base.
    col = AsientoContable.get_pymongo_collection()
    doc = await col.find_one({"tenant_id": tenant, "numero": 2})
    lineas = doc["lineas"]
    from bson.decimal128 import Decimal128
    lineas[0]["debe"] = Decimal128("999.00")
    await col.update_one({"_id": doc["_id"]}, {"$set": {"lineas": lineas}})

    roto = await posting_service().verificar_cadena(tenant, TipoDiario.VENTAS, a.gestion)
    assert not roto["ok"] and roto["numero"] == 2


async def test_aislamiento_de_tenant(tenant):
    a = await _publicar(tenant, reglas.asiento_venta(_venta(tenant)))
    otro = f"{tenant}_otro"
    try:
        assert await repositorio_asientos().por_id(otro, str(a.id)) is None
        b = await _publicar(otro, reglas.asiento_venta(_venta(otro)))
        assert b.numero == 1  # secuencia independiente
    finally:
        for model in (AsientoContable, MayorMovimiento, SecuenciaContable, ConfigContable, CuentaContable):
            await model.get_pymongo_collection().delete_many({"tenant_id": otro})


# ── Atomicidad (requiere replica set para transacciones) ─────────────────────

async def test_asiento_fallido_aborta_la_operacion_completa(tenant):
    if not await _es_replica_set():
        pytest.skip("Transacciones requieren replica set")
    from app.infrastructure.uow.mongo_uow import MongoUnitOfWork

    await plan_cuentas_service().asegurar_plan(tenant)
    marcador = ObjectId()
    with pytest.raises(ContabilidadError):
        async with MongoUnitOfWork() as uow:
            await AsientoContable.get_pymongo_collection().database["contab_test_marcadores"].insert_one(
                {"_id": marcador, "tenant_id": tenant}, session=uow.session
            )
            await _publicar(tenant, reglas.asiento_venta(_venta(tenant)), session=uow.session)
            b = AsientoBorrador(diario=TipoDiario.GENERAL, fecha=datetime.now(UTC), descripcion="Malo")
            b.lineas = [LineaBorrador(debe=D("1"), cuenta_codigo="1.1"), LineaBorrador(haber=D("1"), cuenta_codigo="3.1")]
            await _publicar(tenant, b, session=uow.session)

    db = AsientoContable.get_pymongo_collection().database
    assert await db["contab_test_marcadores"].find_one({"_id": marcador}) is None
    assert await AsientoContable.find({"tenant_id": tenant}).count() == 0
    assert await MayorMovimiento.find({"tenant_id": tenant}).count() == 0
    # El correlativo tampoco avanzó: no quedan huecos.
    sec = await SecuenciaContable.find_one({"tenant_id": tenant, "diario": "VENTAS"})
    assert sec is None or sec.ultimo_numero == 0


# ── Correcciones de la revisión (Bruno + Sara) ───────────────────────────────

async def test_publicar_sin_transaccion_se_rechaza(tenant):
    with pytest.raises(RuntimeError, match="transacción"):
        await posting_service().publicar(tenant, reglas.asiento_venta(_venta(tenant)), "U1", "T", session=None)


async def test_bloqueo_no_acepta_hoy_ni_futuro(tenant):
    for fecha in (datetime.now(UTC), datetime.now(UTC) + timedelta(days=30)):
        with pytest.raises(ContabilidadError, match="días ya terminados"):
            await _config(tenant, fecha_bloqueo=fecha)


async def test_reabrir_periodo_exige_superadmin_y_motivo_y_queda_en_bitacora(tenant):
    from app.application.services.contabilidad.borrador import PermisoContableError

    await _config(tenant, fecha_bloqueo=datetime.now(UTC) - timedelta(days=5))
    with pytest.raises(PermisoContableError):
        await _config(tenant, quitar_bloqueo=True, motivo="Ajuste de auditoría")
    with pytest.raises(PermisoContableError):  # retroceder el cierre también es reabrir
        await _config(tenant, fecha_bloqueo=datetime.now(UTC) - timedelta(days=10))
    with pytest.raises(ContabilidadError, match="motivo"):
        await _config(tenant, puede_reabrir=True, quitar_bloqueo=True)

    config = await _config(tenant, puede_reabrir=True, quitar_bloqueo=True, motivo="Ajuste de auditoría")
    assert config.fecha_bloqueo is None
    assert [h.tipo for h in config.historial] == ["BLOQUEO", "REAPERTURA"]
    assert config.historial[-1].motivo == "Ajuste de auditoría"


async def test_bloqueo_cubre_el_dia_completo_en_bolivia(tenant):
    from app.utils.date_utils import utc_to_bolivia

    config = await _config(tenant, fecha_bloqueo=datetime.now(UTC) - timedelta(days=3))
    fin = utc_to_bolivia(config.fecha_bloqueo)
    assert (fin.hour, fin.minute, fin.second) == (23, 59, 59)


async def test_rol_rechaza_cuenta_de_tipo_incorrecto(tenant):
    await plan_cuentas_service().asegurar_plan(tenant)
    with pytest.raises(ContabilidadError, match="debe ser de INGRESO"):
        await _config(tenant, cuentas_por_rol={"VENTAS": "1.1.1"})


async def test_codigo_de_cuenta_solo_digitos_ascii(tenant):
    await plan_cuentas_service().asegurar_plan(tenant)
    with pytest.raises(ContabilidadError, match="forma"):
        await plan_cuentas_service().crear_cuenta(tenant, "1.1.\u00b2", "Rara", TipoCuenta.ACTIVO)


async def test_reversa_funciona_aunque_la_cuenta_este_inactiva(tenant):
    original = await _publicar(tenant, reglas.asiento_venta(_venta(tenant)))
    await CuentaContable.get_pymongo_collection().update_one(
        {"tenant_id": tenant, "codigo": "1.1.1"}, {"$set": {"is_active": False}}
    )
    reversa = await _revertir(tenant, original, "Devolución")
    assert [ln.cuenta_id for ln in reversa.lineas] == [ln.cuenta_id for ln in original.lineas]


async def test_reversa_no_puede_ser_anterior_al_original(tenant):
    original = await _publicar(tenant, reglas.asiento_venta(_venta(tenant)))
    with pytest.raises(ContabilidadError, match="anterior al asiento original"):
        await _revertir(tenant, original, "Error", fecha=datetime.now(UTC) - timedelta(days=2))


async def test_asiento_legado_no_se_revierte(tenant):
    legado = AsientoContable(
        tenant_id=tenant, numero=1, fecha=datetime.now(UTC), descripcion="Asiento viejo",
        lineas=[], total_debe=D("0"), total_haber=D("0"),
    )
    await legado.insert()
    with pytest.raises(ContabilidadError, match="legado"):
        await _revertir(tenant, legado, "Limpieza")


async def test_integridad_detecta_mayor_alterado_y_borrado_final(tenant):
    from bson.decimal128 import Decimal128

    for _ in range(3):
        a = await _publicar(tenant, reglas.asiento_venta(_venta(tenant)))
    gestion = a.gestion

    # Alguien edita un movimiento del mayor (lo que leen los saldos).
    col_mayor = MayorMovimiento.get_pymongo_collection()
    mov = await col_mayor.find_one({"tenant_id": tenant, "asiento_id": str(a.id), "debe": {"$gt": Decimal128("0")}})
    await col_mayor.update_one({"_id": mov["_id"]}, {"$set": {"debe": Decimal128("1.00")}})
    roto = await posting_service().verificar_cadena(tenant, TipoDiario.VENTAS, gestion)
    assert not roto["ok"] and "mayor" in roto["error"]

    # Alguien borra el último asiento y su mayor: la secuencia lo delata.
    await col_mayor.delete_many({"tenant_id": tenant, "asiento_id": str(a.id)})
    await AsientoContable.get_pymongo_collection().delete_one({"_id": a.id})
    roto = await posting_service().verificar_cadena(tenant, TipoDiario.VENTAS, gestion)
    assert not roto["ok"] and "faltan asientos" in roto["error"]


async def test_ventas_concurrentes_numeran_sin_huecos(tenant):
    import asyncio

    from app.utils.errors import reintentar_transitorio

    await plan_cuentas_service().asegurar_plan(tenant)

    async def una_venta():
        return await reintentar_transitorio(lambda: _publicar(tenant, reglas.asiento_venta(_venta(tenant))))

    asientos = await asyncio.gather(*(una_venta() for _ in range(6)))
    assert sorted(a.numero for a in asientos) == [1, 2, 3, 4, 5, 6]
    ok = await posting_service().verificar_cadena(tenant, TipoDiario.VENTAS, asientos[0].gestion)
    assert ok["ok"], ok


async def test_primera_venta_concurrente_de_un_tenant_nuevo(tenant):
    """Siembra del plan y creación de la secuencia en paralelo: las carreras se reintentan."""
    import asyncio

    from app.utils.errors import reintentar_transitorio

    async def una_venta():
        return await reintentar_transitorio(lambda: _publicar(tenant, reglas.asiento_venta(_venta(tenant))))

    asientos = await asyncio.gather(*(una_venta() for _ in range(4)))
    assert sorted(a.numero for a in asientos) == [1, 2, 3, 4]
    assert await CuentaContable.find({"tenant_id": tenant, "codigo": "1.1.1", "is_active": True}).count() == 1
