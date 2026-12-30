"""Cobros QR con confirmación manual, arqueo, cambio de fecha, apertura, fondos y monitor de integridad.

Usa el flujo real de ventas, caja y créditos contra MongoDB en replica set.
"""
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from bson import Decimal128, ObjectId
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from app.application.services.caja_service import CajaService
from app.application.services.contabilidad.apertura_service import SaldosContados
from app.application.services.contabilidad.auxiliares_service import tramo
from app.application.services.contabilidad.borrador import ContabilidadError
from app.application.services.contabilidad.cobros_qr_service import CobrosQRService
from app.application.services.contabilidad.fabrica import (
    apertura_service,
    auxiliares_service,
    fondos_service,
    monitor_contable_service,
    plan_cuentas_service,
)
from app.application.services.credito_service import CreditoService
from app.application.services.sales_service import SalesService
from app.domain.models.caja import CajaSesion, SubtipoMovimiento
from app.domain.models.contabilidad import (
    AsientoContable,
    EstadoCobroQR,
    MayorMovimiento,
    RevisionContable,
    SecuenciaContable,
)
from app.domain.models.credito import CuentaCredito, Deuda, TransaccionCredito
from app.domain.models.cuenta_por_pagar import CuentaPorPagar
from app.domain.models.inventario import Inventario
from app.domain.models.sale import Sale
from app.domain.models.user import User, UserRole
from app.domain.schemas.caja import CerrarCajaIn
from app.infrastructure.auth import get_current_active_user
from app.main import app
from app.schemas.credito import AbonoRequestIn
from tests.test_contabilidad_e2e import (  # noqa: F401 - fixtures compartidas
    _saldos,
    _venta,
    escenario,
    require_replica_set,
)

D = Decimal
QR, BANCO, CAJA, DIFERENCIAS = "1.1.9", "1.1.4", "1.1.1", "5.6"


@pytest.fixture
def esc(escenario):  # noqa: F811
    escenario["admin"] = User.model_construct(
        id=ObjectId(), username="admin", full_name="Admin", tenant_id=escenario["tenant"], sucursal_id=None,
        role=UserRole.ADMIN_MATRIZ, hashed_password="x", is_active=True,
    )
    return escenario


@pytest.fixture(autouse=True)
async def limpiar_revisiones():
    yield
    for m in (RevisionContable, CuentaPorPagar):
        await m.get_pymongo_collection().delete_many({"tenant_id": {"$regex": "^tenant_e2e_"}})


async def _venta_qr(esc, monto=50.0):
    return await SalesService.create_sale(_venta(esc, pagos=(("QR", monto),)), esc["user"])


async def _asiento_venta(esc, sale) -> AsientoContable:
    return await AsientoContable.find_one({
        "tenant_id": esc["tenant"], "referencia_tipo": "VENTA", "referencia_id": str(sale.id),
        "reversa_de_id": None, "estado": "PUBLICADO",
    })


async def _revisar(esc) -> dict:
    r = await monitor_contable_service().revisar(esc["tenant"], "Test")
    return {h.codigo: h for h in r.hallazgos} | {"_estado": r.estado, "_controles": len(r.controles)}


# ── QR: por confirmar → banco ─────────────────────────────────────────────────

async def test_qr_espera_confirmacion_y_luego_entra_al_banco(esc):
    sale = await _venta_qr(esc)
    s = await _saldos(esc["tenant"])
    assert s[QR] == D("50.00") and BANCO not in s

    confirmada = await CobrosQRService.confirmar_venta(esc["tenant"], str(sale.id), "Banco Unión", "REF-1", 50.0, esc["user"])
    assert confirmada.qr_info.confirmado and confirmada.qr_info.confirmado_por == "Cajera E2E"
    s = await _saldos(esc["tenant"])
    assert s[BANCO] == D("50.00") and QR not in s
    cobro = (await _asiento_venta(esc, sale)).cobro_qr
    assert cobro.estado == EstadoCobroQR.CONFIRMADO and cobro.referencia == "REF-1"

    # Repetir no duplica el dinero: solo corrige la referencia.
    await CobrosQRService.confirmar_venta(esc["tenant"], str(sale.id), "Banco Unión", "REF-2", 50.0, esc["user"])
    assert (await _saldos(esc["tenant"]))[BANCO] == D("50.00")
    assert (await _asiento_venta(esc, sale)).cobro_qr.referencia == "REF-2"
    with pytest.raises(HTTPException) as exc:
        await CobrosQRService.confirmar_venta(esc["tenant"], str(sale.id), "Banco Unión", "REF-2", 80.0, esc["user"])
    assert exc.value.status_code == 422


async def test_monto_distinto_solo_lo_acepta_el_administrador(esc):
    sale = await _venta_qr(esc)
    with pytest.raises(HTTPException) as exc:
        await CobrosQRService.confirmar_venta(esc["tenant"], str(sale.id), "BNB", "R", 45.0, esc["user"])
    assert exc.value.status_code == 422
    assert (await Sale.get(sale.id)).qr_info.confirmado is False

    await CobrosQRService.confirmar_venta(esc["tenant"], str(sale.id), "BNB", "R", 45.0, esc["admin"])
    s = await _saldos(esc["tenant"])
    assert s[BANCO] == D("45.00") and s[DIFERENCIAS] == D("5.00") and QR not in s


async def test_anular_venta_qr_confirmada_la_saca_del_banco(esc):
    sale = await _venta_qr(esc)
    await CobrosQRService.confirmar_venta(esc["tenant"], str(sale.id), "BNB", "R", 50.0, esc["user"])
    await SalesService.anular_sale(str(sale.id), esc["user"], motivo="DEVOLUCION_CLIENTE", notas="t")
    assert await _saldos(esc["tenant"]) == {}
    with pytest.raises(HTTPException) as exc:
        await CobrosQRService.confirmar_venta(esc["tenant"], str(sale.id), "BNB", "R", 50.0, esc["user"])
    assert exc.value.status_code == 400


async def test_anular_confirmacion_permite_confirmar_de_nuevo(esc):
    sale = await _venta_qr(esc)
    await CobrosQRService.confirmar_venta(esc["tenant"], str(sale.id), "BNB", "R", 50.0, esc["user"])
    asiento_id = str((await _asiento_venta(esc, sale)).id)
    await CobrosQRService.anular_confirmacion(esc["tenant"], asiento_id, "Se confirmó otro cobro", esc["admin"])
    assert (await _saldos(esc["tenant"]))[QR] == D("50.00")
    assert (await Sale.get(sale.id)).qr_info.confirmado is False
    await CobrosQRService.confirmar(esc["tenant"], asiento_id, "BNB", "R2", 50, esc["admin"])
    s = await _saldos(esc["tenant"])
    assert s[BANCO] == D("50.00") and QR not in s
    assert (await Sale.get(sale.id)).qr_info.referencia == "R2"


async def test_abono_por_transferencia_tambien_se_confirma(esc):
    await SalesService.create_sale(_venta(esc, pagos=(("CREDITO", 50.0),), cliente=True), esc["user"])
    cuenta = await CuentaCredito.find_one({"tenant_id": esc["tenant"]})
    await CreditoService.registrar_abono(
        str(cuenta.id), AbonoRequestIn(pagos=[{"metodo": "TRANSFERENCIA", "monto": 20}]), esc["user"])
    items, total, monto = await CobrosQRService.listar(esc["tenant"], EstadoCobroQR.PENDIENTE, None, 1, 10)
    assert total == 1 and monto == D("20.00") and items[0].referencia_tipo == "ABONO"
    await CobrosQRService.confirmar(esc["tenant"], str(items[0].id), "BNB", "T1", 20, esc["admin"])
    trans = await TransaccionCredito.find_one({"tenant_id": esc["tenant"], "tipo": "ABONO"})
    await CreditoService.anular_abono(str(trans.id), esc["user"], motivo="Error de digitación")
    s = await _saldos(esc["tenant"])
    assert BANCO not in s and QR not in s and s["1.1.2"] == D("50.00")


async def test_venta_anterior_al_libro_se_confirma_sin_asiento(esc):
    sale = await _venta_qr(esc)
    for m in (AsientoContable, MayorMovimiento, SecuenciaContable):
        await m.get_pymongo_collection().delete_many({"tenant_id": esc["tenant"]})
    r = await CobrosQRService.confirmar_venta(esc["tenant"], str(sale.id), "BNB", "R", 50.0, esc["user"])
    assert r.qr_info.confirmado and await AsientoContable.find({"tenant_id": esc["tenant"]}).count() == 0


async def test_no_se_confirma_cobro_de_otra_empresa_ni_sucursal(esc):
    sale = await _venta_qr(esc)
    with pytest.raises(HTTPException) as exc:
        await CobrosQRService.confirmar_venta("otra", str(sale.id), "BNB", "R", 50.0, esc["admin"])
    assert exc.value.status_code == 404
    ajeno = esc["user"].model_copy(update={"sucursal_id": "SUC2"})
    with pytest.raises(HTTPException) as exc:
        await CobrosQRService.confirmar_venta(esc["tenant"], str(sale.id), "BNB", "R", 50.0, ajeno)
    assert exc.value.status_code == 403


# ── Arqueo ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("contado", "diferencia"), [(47.0, "-3.00"), (52.5, "2.50"), (50.0, "0.00")])
async def test_cierre_de_caja_contabiliza_la_diferencia(esc, contado, diferencia):
    await SalesService.create_sale(_venta(esc), esc["user"])
    sesion = await CajaSesion.find_one({"tenant_id": esc["tenant"]})
    cerrada = await CajaService.cerrar_caja(str(sesion.id), CerrarCajaIn(monto_fisico_contado=contado, notas="x"), esc["user"])
    assert cerrada.monto_diferencia == D(diferencia)
    s = await _saldos(esc["tenant"])
    assert s[CAJA] == D(str(contado)) and s.get(DIFERENCIAS, D("0")) == -D(diferencia)
    with pytest.raises(HTTPException):
        await CajaService.cerrar_caja(str(sesion.id), CerrarCajaIn(monto_fisico_contado=1, notas="x"), esc["user"])


# ── Cambio de fecha ───────────────────────────────────────────────────────────

async def test_cambiar_fecha_mueve_el_asiento_y_conserva_la_confirmacion(esc):
    sale = await _venta_qr(esc)
    await CobrosQRService.confirmar_venta(esc["tenant"], str(sale.id), "BNB", "R", 50.0, esc["user"])
    antes = await _saldos(esc["tenant"])
    nueva = (datetime.now(UTC) - timedelta(hours=5)).replace(microsecond=0)
    await SalesService.update_sale_date(esc["tenant"], str(sale.id), nueva, esc["admin"])

    asiento = await _asiento_venta(esc, sale)
    assert asiento.fecha.replace(tzinfo=UTC) == nueva and asiento.cobro_qr.estado == EstadoCobroQR.CONFIRMADO
    assert await _saldos(esc["tenant"]) == antes
    assert not {"VENTA_FECHA_DISTINTA", "VENTA_DUPLICADO", "QR_VS_LIBRO"} & set(await _revisar(esc))

    await SalesService.anular_sale(str(sale.id), esc["user"], motivo="DEVOLUCION_CLIENTE", notas="t")
    assert await _saldos(esc["tenant"]) == {}


async def test_no_se_mueve_una_venta_a_un_periodo_cerrado(esc):
    sale = await SalesService.create_sale(_venta(esc), esc["user"])
    await plan_cuentas_service().actualizar_config(
        esc["tenant"], "U", "T", puede_reabrir=True, fecha_bloqueo=datetime.now(UTC) - timedelta(days=5))
    with pytest.raises(HTTPException) as exc:
        await SalesService.update_sale_date(esc["tenant"], str(sale.id), datetime.now(UTC) - timedelta(days=20), esc["admin"])
    assert exc.value.status_code == 422
    assert abs((await Sale.get(sale.id)).created_at.replace(tzinfo=UTC) - datetime.now(UTC)) < timedelta(minutes=5)


# ── Apertura y fondos ─────────────────────────────────────────────────────────

async def _deudas_previas(esc):
    """Deuda de cliente y con proveedor anteriores al libro."""
    cliente = str(esc["cliente"].id)
    cuenta = CuentaCredito(tenant_id=esc["tenant"], cliente_id=cliente, cliente_nombre="CLIENTE E2E", saldo_total=D("80"))
    await cuenta.insert()
    vieja = datetime.now(UTC) - timedelta(days=70)
    await Deuda(tenant_id=esc["tenant"], sucursal_id="SUC1", cuenta_id=str(cuenta.id), cliente_id=cliente, sale_id="previa",
                monto_original=D("80"), saldo_pendiente=D("80"), fecha_emision=vieja).insert()
    cxp = CuentaPorPagar(tenant_id=esc["tenant"], sucursal_id="SUC1", proveedor_id="PROV1", proveedor_nombre="Cacao SA",
                         purchase_reception_id=str(ObjectId()), numero_documento="F1", monto_total=D("120"), saldo_pendiente=D("120"))
    await cxp.insert()
    return cuenta, cxp


async def test_apertura_deja_libro_igual_a_la_operacion(esc, monkeypatch):
    t = esc["tenant"]
    _, cxp = await _deudas_previas(esc)
    # Hubo una venta antes de la apertura: no debe contarse dos veces.
    await SalesService.create_sale(_venta(esc), esc["user"])
    saldos = SaldosContados(caja={"SUC1": D("300")}, bancos=D("1000"), activos_fijos=D("500"), prestamos=D("200"))
    asiento = await apertura_service().registrar(t, saldos, "U", "Admin")
    s = await _saldos(t)
    assert s[CAJA] == D("300.00") and s[BANCO] == D("1000.00") and s["1.2.1"] == D("500.00") and s["2.2.1"] == D("-200.00")
    assert s["1.1.3"] == D("480.00")  # 48 tortas a Bs 10
    assert s["1.1.2"] == D("80.00") and s["2.1.1"] == D("-120.00")
    r = await _revisar(esc)
    assert r["_estado"] == "OK", r

    with pytest.raises(ContabilidadError, match="ya está registrada"):
        await apertura_service().registrar(t, saldos, "U", "Admin")

    # Después de la apertura, pagar la deuda vieja sí baja el pasivo del libro.
    from app.application.services import cuentas_por_pagar_service as cxp_mod

    async def _permitida(*_a, **_k):  # "SUC1" no existe como sucursal; el permiso se prueba en proveedores
        return None

    monkeypatch.setattr(cxp_mod, "exigir_sucursal", _permitida)
    CuentasPorPagarService = cxp_mod.CuentasPorPagarService
    await CuentasPorPagarService.registrar_pago(t, str(cxp.id), monto=D("50"), metodo="TRANSFERENCIA", referencia="x", user=esc["admin"])
    assert (await _saldos(t))["2.1.1"] == D("-70.00")
    assert (await _revisar(esc))["_estado"] == "OK"

    # Se puede rehacer si se revierte.
    from app.application.services.contabilidad.fabrica import libro_diario_service
    await libro_diario_service().revertir(t, str(asiento.id), "Conteo equivocado", "U", "Admin")
    await apertura_service().registrar(t, SaldosContados(caja={"SUC1": D("310")}, bancos=D("950")), "U", "Admin")
    s = await _saldos(t)
    assert s[CAJA] == D("310.00") and s[BANCO] == D("950.00") and s["2.1.1"] == D("-70.00")


async def test_auxiliar_por_antiguedad(esc):
    await _deudas_previas(esc)
    r = await auxiliares_service().por_tercero(esc["tenant"], clientes=True)
    assert r["filas"][0]["nombre"] == "CLIENTE E2E" and r["filas"][0]["tramos"] == [D("0"), D("0"), D("80.0"), D("0")]
    assert r["filas"][0]["diferencia"] == D("80")  # aún sin apertura
    assert [tramo(d) for d in (0, 30, 31, 90, 91)] == [0, 0, 1, 2, 3]


async def test_fondos(esc):
    t, ahora = esc["tenant"], datetime.now(UTC)
    f = fondos_service()
    await f.registrar(t, "DEPOSITO", 100, ahora, "Boleta 1", "SUC1", 0, "U", "A")
    await f.registrar(t, "ACREDITACION_TARJETA", 100, ahora, "Lote 9", None, 3, "U", "A")
    s = await _saldos(t)
    assert s == {CAJA: D("-100.00"), BANCO: D("197.00"), "1.1.5": D("-100.00"), "5.4": D("3.00")}
    with pytest.raises(ContabilidadError):
        await f.registrar(t, "DEPOSITO", 100, ahora, "x", None, 5, "U", "A")


# ── Monitor: cada daño hecho por fuera del sistema debe detectarse ────────────

async def test_operacion_normal_no_da_falsas_alarmas(esc):
    t, user = esc["tenant"], esc["user"]
    await SalesService.create_sale(_venta(esc), user)
    await _venta_qr(esc)
    await SalesService.create_sale(_venta(esc, pagos=(("EFECTIVO", 10.0), ("CREDITO", 40.0)), cliente=True), user)
    anulada = await SalesService.create_sale(_venta(esc), user)
    await SalesService.anular_sale(str(anulada.id), user, motivo="ERROR_COBRO", notas="t", metodo_pago_correcto="QR")
    assert await Sale.find({"tenant_id": t, "qr_info.confirmado": False}).count() == 2  # la corregida también queda pendiente
    cuenta = await CuentaCredito.find_one({"tenant_id": t})
    await CreditoService.registrar_abono(str(cuenta.id), AbonoRequestIn(pagos=[{"metodo": "QR", "monto": 15}]), user)
    sesion = await CajaSesion.find_one({"tenant_id": t})
    await CajaService.registrar_movimiento_manual(sesion, user, "EGRESO", SubtipoMovimiento.GASTO, 5, "Taxi")
    await apertura_service().registrar(t, SaldosContados(caja={"SUC1": D("55")}), "U", "A")
    await CajaService.cerrar_caja(str(sesion.id), CerrarCajaIn(monto_fisico_contado=50, notas=""), user)
    r = await _revisar(esc)
    assert r["_estado"] == "OK" and r["_controles"] == 6, r


async def _set(modelo, filtro, cambio):
    r = await modelo.get_pymongo_collection().update_one(filtro, {"$set": cambio})
    assert r.modified_count == 1


async def test_detecta_cada_dano(esc):
    t, user = esc["tenant"], esc["user"]
    ventas = [await SalesService.create_sale(_venta(esc), user) for _ in range(4)]
    await _venta_qr(esc)
    await _deudas_previas(esc)
    await apertura_service().registrar(t, SaldosContados(caja={"SUC1": D("200")}), "U", "A")
    assert (await _revisar(esc))["_estado"] == "OK"

    await _set(Sale, {"_id": ventas[0].id}, {"total": Decimal128("70.00")})
    await _set(Sale, {"_id": ventas[1].id}, {"anulada": True})
    await _set(Sale, {"_id": ventas[2].id}, {"created_at": datetime.now(UTC) - timedelta(days=3)})
    copia = await Sale.get_pymongo_collection().find_one({"_id": ventas[3].id})
    copia.update(_id=ObjectId(), idempotency_key=uuid.uuid4().hex)
    await Sale.get_pymongo_collection().insert_one(copia)
    await _set(CuentaCredito, {"tenant_id": t}, {"saldo_total": Decimal128("10.00")})
    await _set(CuentaPorPagar, {"tenant_id": t}, {"saldo_pendiente": Decimal128("1.00")})
    await _set(Inventario, {"tenant_id": t}, {"cantidad": -4})
    await _set(AsientoContable, {"tenant_id": t, "cobro_qr.estado": "PENDIENTE"}, {"cobro_qr.estado": "CONFIRMADO"})
    mov = await MayorMovimiento.get_pymongo_collection().find_one({"tenant_id": t, "cuenta_codigo": CAJA})
    await _set(MayorMovimiento, {"_id": mov["_id"]}, {"debe": Decimal128("999.00")})

    r = await _revisar(esc)
    esperados = {
        "VENTA_MONTO_DISTINTO", "VENTA_ANULADA_CON_ASIENTO", "VENTA_FECHA_DISTINTA", "VENTA_SIN_ASIENTO",
        "CREDITO_INCONSISTENTE", "CXP_VS_LIBRO", "INVENTARIO_VS_LIBRO", "STOCK_NEGATIVO", "QR_VS_LIBRO",
        "MAYOR_DESCUADRADO", "MAYOR_VS_DIARIO", "CADENA_ROTA",
    }
    assert esperados <= set(r), esperados - set(r)
    assert r["_estado"] == "CRITICO"
    assert r["VENTA_SIN_ASIENTO"].cantidad == 1


async def test_detecta_diario_borrado_y_contador_alterado(esc):
    t = esc["tenant"]
    await SalesService.create_sale(_venta(esc), esc["user"])
    await _set(SecuenciaContable, {"tenant_id": t, "diario": "VENTAS"}, {"ultimo_numero": 0})
    assert "SECUENCIA_ALTERADA" in await _revisar(esc)
    await _set(SecuenciaContable, {"tenant_id": t, "diario": "VENTAS"}, {"ultimo_numero": 1})
    await AsientoContable.get_pymongo_collection().delete_many({"tenant_id": t})
    assert "CADENA_ROTA" in await _revisar(esc)


async def test_revision_automatica_una_vez_al_dia_y_retoma_la_interrumpida(esc):
    t = esc["tenant"]
    m = monitor_contable_service()
    assert (await m.revisar_automatica(t)).automatica
    assert await m.revisar_automatica(t) is None
    await _set(RevisionContable, {"tenant_id": t}, {"estado": "EN_CURSO", "created_at": datetime.now(UTC) - timedelta(hours=2)})
    assert (await m.revisar_automatica(t)).estado != "EN_CURSO"
    assert await RevisionContable.find({"tenant_id": t}).count() == 1


async def test_un_control_que_falla_no_pasa_por_ok(esc, monkeypatch):
    m = monitor_contable_service()

    async def roto(*_a, **_k):
        raise RuntimeError("sin conexión")

    monkeypatch.setattr(m._control, "totales_globales", roto)
    r = await m.revisar(esc["tenant"], "T")
    assert r.estado == "CRITICO" and "CONTROL_FALLIDO" in {h.codigo for h in r.hallazgos}


# ── API ───────────────────────────────────────────────────────────────────────

async def test_api_control(esc):
    sale = await _venta_qr(esc)
    base = "/api/v1/contabilidad"
    try:
        app.dependency_overrides[get_current_active_user] = lambda: esc["user"]
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            for url in ("/cobros-qr", "/revisiones", "/apertura", "/auxiliares/clientes"):
                assert (await ac.get(base + url)).status_code == 403
            for url in ("/revisiones", "/apertura", "/fondos"):
                assert (await ac.post(base + url, json={})).status_code == 403
            r = await ac.patch(f"/api/v1/sales/{sale.id}/qr", json={"banco": "BNB", "referencia": "1", "monto_transferido": 50})
            assert r.status_code == 200 and r.json()["qr_info"]["confirmado"] is True

            app.dependency_overrides[get_current_active_user] = lambda: esc["admin"]
            pag = (await ac.get(base + "/cobros-qr", params={"estado": "CONFIRMADO"})).json()
            assert pag["total"] == 1 and pag["items"][0]["monto"] == 50.0
            aid = pag["items"][0]["asiento_id"]
            assert (await ac.post(f"{base}/cobros-qr/{aid}/anular-confirmacion", json={"motivo": "Equivocado"})).status_code == 201
            body = {"banco": "BNB", "referencia": "2", "monto_recibido": 50}
            assert (await ac.post(f"{base}/cobros-qr/{aid}/confirmar", json=body)).status_code == 201
            assert (await ac.post(f"{base}/cobros-qr/{aid}/confirmar", json=body)).status_code == 422
            ap = {"caja": [{"sucursal_id": "SUC1", "monto": 100}], "bancos": 50}
            assert (await ac.post(base + "/apertura", json=ap)).status_code == 201
            assert (await ac.get(base + "/apertura")).json()["registrada"] is True
            rev = await ac.post(base + "/revisiones")
            assert rev.status_code == 201 and rev.json()["estado"] == "OK", rev.text
            assert len((await ac.get(base + "/revisiones")).json()) == 1
            assert (await ac.get(base + "/auxiliares/proveedores")).status_code == 200
            fondos = {"tipo": "RETIRO", "monto": 10, "fecha": datetime.now(UTC).isoformat(), "referencia": "caja chica"}
            assert (await ac.post(base + "/fondos", json=fondos)).status_code == 201
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)
