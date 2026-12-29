"""Anular una venta a crédito debe cancelar su deuda, o rechazarse si ya tiene abonos."""
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.application.services import credito_service, planes_contabilidad, sales_anulacion_service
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
    # El contraasiento y los planes se prueban contra MongoDB en test_contabilidad_*.
    for metodo in ("revertir_venta", "registrar_venta"):
        monkeypatch.setattr(ContabilidadIntegracion, metodo, AsyncMock())
    for funcion in ("anular_planes_de_venta", "reasignar_planes"):
        monkeypatch.setattr(planes_contabilidad, funcion, AsyncMock())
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
async def test_el_reverso_no_se_puede_anular_como_abono(user, credito, monkeypatch):
    client = MagicMock()
    client.start_session = AsyncMock(return_value=_Ctx())
    monkeypatch.setattr("app.infrastructure.db.get_client", lambda: client)
    caja = MagicMock()
    caja.find_one = AsyncMock(return_value=SimpleNamespace(id="caja1", sucursal_id="s1"))
    monkeypatch.setattr(credito_service, "CajaSesion", caja)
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
