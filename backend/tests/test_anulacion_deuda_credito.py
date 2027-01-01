"""Anular una venta a crédito debe cancelar su deuda, o rechazarse si ya tiene abonos."""
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.application.services import credito_service, sales_anulacion_service
from app.application.services.contabilidad.integracion import ContabilidadIntegracion
from app.application.services.credito_service import CreditoService
from app.application.services.sales_anulacion_service import SalesAnulacionService
from app.domain.models.credito import EstadoCuenta, EstadoDeuda
from app.domain.models.user import UserRole

SALE_ID = "6500000000000000000000aa"


class _Ctx:
    """Sesión/transacción falsa que registra si se abortó."""

    def __init__(self):
        self.abortada = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, *_):
        self.abortada = self.abortada or exc_type is not None
        return False

    def start_transaction(self):
        return self


@pytest.fixture
def user():
    return SimpleNamespace(id="u1", role=UserRole.ADMIN_MATRIZ, tenant_id="t1", sucursal_id=None,
                           full_name="Ana", username="ana")


@pytest.fixture
def sale():
    # Como se guarda en la realidad: el pago CREDITO no queda en `pagos`.
    return SimpleNamespace(id=SALE_ID, tenant_id="t1", sucursal_id="s1", almacen_id="default", items=[],
                           pagos=[], total=Decimal("100"), cliente_id=None, anulada=False)


@pytest.fixture
def credito(monkeypatch):
    deuda = SimpleNamespace(id="d1", cuenta_id="c1", cliente_id="cli1", estado=EstadoDeuda.PENDIENTE,
                            monto_original=Decimal("100"), saldo_pendiente=Decimal("100"), save=AsyncMock())
    cuenta = SimpleNamespace(id="c1", saldo_total=Decimal("150"), estado_cuenta=EstadoCuenta.MOROSO, save=AsyncMock())
    find_deuda = AsyncMock(return_value=deuda)
    transaccion = MagicMock()
    transaccion.return_value.insert = AsyncMock()
    monkeypatch.setattr(credito_service, "Deuda", SimpleNamespace(find_one=find_deuda))
    monkeypatch.setattr(credito_service, "CuentaCredito", SimpleNamespace(get=AsyncMock(return_value=cuenta)))
    monkeypatch.setattr(credito_service, "TransaccionCredito", transaccion)
    return SimpleNamespace(deuda=deuda, cuenta=cuenta, find_deuda=find_deuda, transaccion=transaccion)


@pytest.fixture
def anulacion(monkeypatch, sale):
    ctx = _Ctx()
    repo = SimpleNamespace(get_by_id=AsyncMock(return_value=sale), update=AsyncMock(), add=AsyncMock())
    client = MagicMock()
    client.start_session = AsyncMock(return_value=ctx)
    client.__getitem__.return_value.ventas_historicas_crudas.delete_many = AsyncMock()
    monkeypatch.setattr(sales_anulacion_service, "get_client", lambda: client)
    monkeypatch.setattr(SalesAnulacionService, "_get_sale_repo", staticmethod(lambda: repo))
    # El asiento contable se prueba aparte; aquí solo interesa la deuda.
    monkeypatch.setattr(ContabilidadIntegracion, "revertir_venta", AsyncMock())
    monkeypatch.setattr(ContabilidadIntegracion, "registrar_venta", AsyncMock())
    return SimpleNamespace(ctx=ctx, repo=repo)


async def _anular(user, motivo="DEVOLUCION_CLIENTE", **kw):
    return await SalesAnulacionService.anular_sale(SALE_ID, user, motivo, afectar_caja=False, **kw)


@pytest.mark.asyncio
async def test_anular_venta_a_credito_cancela_la_deuda(user, sale, credito, anulacion):
    await _anular(user)

    assert sale.anulada is True
    assert credito.deuda.estado == EstadoDeuda.ANULADA
    assert Decimal(str(credito.deuda.saldo_pendiente)) == 0
    assert Decimal(str(credito.cuenta.saldo_total)) == Decimal("50")  # conserva las demás deudas
    assert credito.cuenta.estado_cuenta == EstadoCuenta.MOROSO
    assert credito.find_deuda.await_args.args[0] == {"tenant_id": "t1", "sale_id": SALE_ID}
    datos = credito.transaccion.call_args.kwargs
    assert (datos["tipo"], Decimal(str(datos["monto"])), datos["sale_id"]) == ("ABONO", Decimal("100"), SALE_ID)
    # Todo dentro de la misma transacción
    for op in (credito.find_deuda, credito.deuda.save, credito.cuenta.save, credito.transaccion.return_value.insert):
        assert op.await_args.kwargs["session"] is anulacion.ctx


@pytest.mark.asyncio
@pytest.mark.parametrize("pendiente,estado,abonado", [
    ("60", EstadoDeuda.PARCIAL, "40.00"),
    ("0", EstadoDeuda.PAGADA, "100.00"),
])
@pytest.mark.parametrize("motivo", ["DEVOLUCION_CLIENTE", "ERROR_COBRO"])
async def test_con_abonos_no_deja_anular(user, sale, credito, anulacion, pendiente, estado, abonado, motivo):
    credito.deuda.saldo_pendiente, credito.deuda.estado = Decimal(pendiente), estado

    with pytest.raises(HTTPException) as exc:
        await _anular(user, motivo, metodo_pago_correcto="EFECTIVO")

    assert exc.value.status_code == 400
    assert abonado in exc.value.detail
    assert anulacion.ctx.abortada
    assert sale.anulada is False
    assert credito.deuda.estado == estado
    for op in (anulacion.repo.update, anulacion.repo.add, credito.deuda.save, credito.cuenta.save):
        op.assert_not_awaited()


@pytest.mark.asyncio
async def test_venta_sin_deuda_se_anula_normal(user, sale, credito, anulacion):
    credito.find_deuda.return_value = None
    await _anular(user)
    assert sale.anulada is True
    credito.transaccion.assert_not_called()


@pytest.mark.asyncio
async def test_deuda_ya_anulada_no_se_descuenta_dos_veces(user, sale, credito):
    credito.deuda.estado, credito.deuda.saldo_pendiente = EstadoDeuda.ANULADA, Decimal("0")
    assert await CreditoService.revertir_deuda_por_anulacion(sale, user, "OTRO") is None
    credito.cuenta.save.assert_not_awaited()


@pytest.mark.asyncio
async def test_cuenta_sin_saldo_deja_de_ser_morosa(user, sale, credito):
    credito.cuenta.saldo_total = Decimal("100")
    await CreditoService.revertir_deuda_por_anulacion(sale, user, "OTRO")
    assert Decimal(str(credito.cuenta.saldo_total)) == 0
    assert credito.cuenta.estado_cuenta == EstadoCuenta.AL_DIA


@pytest.mark.asyncio
async def test_el_reverso_no_se_puede_anular_como_abono(user, credito):
    reverso = SimpleNamespace(tenant_id="t1", tipo="ABONO", anulada=False, sale_id=SALE_ID)
    credito.transaccion.get = AsyncMock(return_value=reverso)
    with pytest.raises(HTTPException) as exc:
        await CreditoService.anular_abono("tx1", user)
    assert exc.value.status_code == 400
    assert "reverso" in exc.value.detail


@pytest.mark.asyncio
async def test_el_reverso_no_cuenta_como_abonado_hoy(user, monkeypatch):
    from app.api.v1.endpoints import creditos

    def modelo(docs):
        falso = MagicMock()
        falso.created_at = datetime.min.replace(tzinfo=UTC)
        falso.find.return_value.to_list = AsyncMock(return_value=docs)
        return falso

    monkeypatch.setattr(creditos, "CuentaCredito", modelo([]))
    monkeypatch.setattr(creditos, "TransaccionCredito", modelo([
        SimpleNamespace(monto=Decimal("30"), sale_id=None),
        SimpleNamespace(monto=Decimal("100"), sale_id=SALE_ID),
    ]))
    resumen = await creditos.get_creditos_resumen(current_user=user)
    assert resumen["total_abonado_hoy"] == 30


def _venta_mixta(sale, credito):
    """Venta de 100: 40 cobrados en efectivo y 60 a crédito."""
    sale.pagos = [SimpleNamespace(metodo="EFECTIVO", monto=Decimal("40"))]
    for campo in ("descuento", "cliente", "vendedor_id", "vendedor_name"):
        setattr(sale, campo, None)
    credito.deuda.sale_id = SALE_ID
    credito.deuda.monto_original = credito.deuda.saldo_pendiente = Decimal("60")
    cargos = credito.transaccion.find.return_value
    cargos.update = AsyncMock()
    return cargos


@pytest.fixture
def venta_real(monkeypatch):
    """Sale sin base de datos: guarda los datos con los que se crea."""
    monkeypatch.setattr(sales_anulacion_service, "Sale", lambda **kw: SimpleNamespace(**kw))


@pytest.mark.asyncio
async def test_corregir_metodo_en_venta_mixta_conserva_la_deuda(user, sale, credito, anulacion, venta_real):
    cargos = _venta_mixta(sale, credito)
    await _anular(user, "ERROR_COBRO", metodo_pago_correcto="QR")

    nueva = anulacion.repo.add.await_args.args[0]
    assert [(p.metodo, Decimal(str(p.monto))) for p in nueva.pagos] == [("QR", Decimal("40"))]
    assert Decimal(str(nueva.total)) == Decimal("100")
    assert nueva.estado_pago == "PARCIAL"
    # La misma deuda pasa a la venta nueva; el saldo del cliente no cambia
    assert credito.deuda.sale_id == str(nueva.id) != SALE_ID
    assert credito.deuda.estado == EstadoDeuda.PENDIENTE
    assert credito.deuda.saldo_pendiente == Decimal("60")
    credito.cuenta.save.assert_not_awaited()
    credito.transaccion.assert_not_called()
    assert cargos.update.await_args.args[0] == {"$set": {"sale_id": str(nueva.id)}}


@pytest.mark.asyncio
async def test_corregir_metodo_en_venta_mixta_solo_ingresa_lo_cobrado(
    user, sale, credito, anulacion, venta_real, monkeypatch
):
    _venta_mixta(sale, credito)
    caja, original = MagicMock(), SimpleNamespace(tipo="INGRESO", subtipo="VENTA_EFECTIVO", monto=Decimal("40"))
    caja.return_value.create = AsyncMock()
    caja.find.return_value.to_list = AsyncMock(return_value=[original])
    monkeypatch.setattr(sales_anulacion_service, "CajaMovimiento", caja)
    monkeypatch.setattr(SalesAnulacionService, "_resolver_caja_sesion",
                        staticmethod(AsyncMock(return_value=SimpleNamespace(id="caja1"))))
    await SalesAnulacionService.anular_sale(
        SALE_ID, user, "ERROR_COBRO", metodo_pago_correcto="QR", caja_sesion_id="x")

    movs = [(c.kwargs["tipo"], Decimal(str(c.kwargs["monto"]))) for c in caja.call_args_list]
    assert movs == [("EGRESO", Decimal("40")), ("INGRESO", Decimal("40"))]


@pytest.mark.asyncio
async def test_corregir_metodo_en_venta_mixta_con_abonos_se_rechaza(user, sale, credito, anulacion, venta_real):
    _venta_mixta(sale, credito)
    credito.deuda.saldo_pendiente = Decimal("10")
    with pytest.raises(HTTPException) as exc:
        await _anular(user, "ERROR_COBRO", metodo_pago_correcto="QR")
    assert exc.value.status_code == 400
    assert credito.deuda.sale_id == SALE_ID


@pytest.mark.asyncio
async def test_venta_toda_a_credito_que_si_se_pago_cancela_la_deuda(user, sale, credito, anulacion, venta_real):
    _venta_mixta(sale, credito)
    sale.pagos = []
    credito.deuda.monto_original = credito.deuda.saldo_pendiente = Decimal("100")
    await _anular(user, "ERROR_COBRO", metodo_pago_correcto="EFECTIVO")

    nueva = anulacion.repo.add.await_args.args[0]
    assert credito.deuda.estado == EstadoDeuda.ANULADA
    assert [Decimal(str(p.monto)) for p in nueva.pagos] == [Decimal("100")]
    assert nueva.estado_pago == "PAGADO"
