"""Estados financieros desde el mayor: funciones puras (sin base de datos)."""
from decimal import Decimal
from types import SimpleNamespace as NS

from app.application.services.contabilidad import estados_financieros as ef
from app.application.services.contabilidad.plan_cuentas_bo import cuentas_plan_base
from app.domain.models.contabilidad import NaturalezaCuenta, TipoCuenta

D = Decimal


def _plan():
    """Plan base boliviano con ids = código (suficiente para las funciones puras)."""
    return [
        NS(id=c["codigo"], is_active=True, **{k: c[k] for k in ("codigo", "nombre", "tipo", "naturaleza", "nivel", "es_cuenta_de_detalle")})
        for c in cuentas_plan_base()
    ]


# Venta 100 contado (costo 40), descuento 10, gasto 15, aporte de capital 500.
MOVS = {
    "1.1.1": (D("600.00"), D("15.00")),   # caja: +100 venta +500 capital −15 gasto
    "1.1.3": (D("0.00"), D("40.00")),     # inventario
    "3.1": (D("0.00"), D("500.00")),      # capital
    "4.1": (D("0.00"), D("110.00")),      # ventas brutas
    "4.3": (D("10.00"), D("0.00")),       # descuentos (regularizadora deudora)
    "5.1": (D("40.00"), D("0.00")),       # costo de ventas
    "5.2": (D("15.00"), D("0.00")),       # gasto de sucursal
}


def test_sumas_y_saldos_cuadra_y_omite_grupos():
    r = ef.sumas_y_saldos(_plan(), MOVS)
    assert r.cuadra
    assert r.total_debe == r.total_haber == D("665.00")
    assert all(f.es_detalle for f in r.filas)
    assert {f.codigo for f in r.filas} == set(MOVS)
    caja = next(f for f in r.filas if f.codigo == "1.1.1")
    assert (caja.saldo_deudor, caja.saldo_acreedor) == (D("585.00"), D("0.00"))


def test_estado_resultados_regularizadora_resta_y_grupo_mixto_no_mezcla():
    r = ef.estado_resultados(_plan(), MOVS)
    assert r.ingresos.total == D("100.00")          # 110 − 10 de descuentos
    assert r.costos.total == D("40.00")
    assert r.gastos.total == D("15.00")
    assert r.utilidad_bruta == D("60.00")
    assert r.resultado == D("45.00")
    # El grupo "5" es COSTO pero contiene gastos: en cada sección suma solo lo suyo.
    g5_costos = next(f for f in r.costos.filas if f.codigo == "5")
    g5_gastos = next(f for f in r.gastos.filas if f.codigo == "5")
    assert g5_costos.saldo == D("40.00") and g5_gastos.saldo == D("15.00")
    # Subtotal del grupo 4 = neto de ingresos.
    assert next(f for f in r.ingresos.filas if f.codigo == "4").saldo == D("100.00")


def test_balance_cumple_ecuacion_sin_plug():
    b = ef.balance_general(_plan(), MOVS, MOVS)
    assert b.activo.total == D("545.00")            # 585 caja − 40 inventario
    assert b.pasivo.total == D("0.00")
    assert b.patrimonio.total == D("500.00")
    assert b.resultado_gestion == D("45.00") and b.resultados_anteriores == D("0.00")
    assert b.total_pasivo_patrimonio == D("545.00")
    assert b.diferencia == D("0.00")


def test_balance_informa_descuadre_en_lugar_de_ocultarlo():
    roto = dict(MOVS)
    roto["1.1.1"] = (D("601.00"), D("15.00"))       # un debe sin su haber
    b = ef.balance_general(_plan(), roto, roto)
    assert b.diferencia == D("1.00")


def test_balance_separa_resultado_de_gestiones_anteriores():
    gestion_actual = {"1.1.1": (D("20.00"), D("0.00")), "4.1": (D("0.00"), D("20.00"))}
    acumulado = {"1.1.1": (D("120.00"), D("0.00")), "4.1": (D("0.00"), D("120.00"))}
    b = ef.balance_general(_plan(), acumulado, gestion_actual)
    assert b.resultado_gestion == D("20.00")
    assert b.resultados_anteriores == D("100.00")
    assert b.diferencia == D("0.00")


def test_depreciacion_acumulada_resta_del_activo():
    movs = {"1.2.1": (D("1000.00"), D("0.00")), "1.2.2": (D("0.00"), D("200.00")),
            "3.1": (D("0.00"), D("1000.00")), "5.3": (D("200.00"), D("0.00"))}
    b = ef.balance_general(_plan(), movs, movs)
    assert b.activo.total == D("800.00")
    assert b.diferencia == D("0.00")


def test_cuenta_inactiva_con_movimientos_se_suma_una_sola_vez():
    plan = _plan()
    copia = NS(id="copia-1.1.1", is_active=False, codigo="1.1.1", nombre="Caja (copia)",
               tipo=TipoCuenta.ACTIVO, naturaleza=NaturalezaCuenta.DEUDORA, nivel=3, es_cuenta_de_detalle=True)
    movs = {"1.1.1": (D("10.00"), D("0.00")), "copia-1.1.1": (D("5.00"), D("0.00")), "3.1": (D("0.00"), D("15.00"))}
    r = ef.sumas_y_saldos([*plan, copia], movs)
    cajas = [f for f in r.filas if f.codigo == "1.1.1"]
    assert len(cajas) == 1 and cajas[0].debe == D("15.00") and cajas[0].nombre == "Caja"
    assert r.cuadra


def test_orden_natural_de_codigos():
    plan = _plan()
    plan.append(NS(id="1.1.10", is_active=True, codigo="1.1.10", nombre="Otra", tipo=TipoCuenta.ACTIVO,
                   naturaleza=NaturalezaCuenta.DEUDORA, nivel=3, es_cuenta_de_detalle=True))
    codigos = [f.codigo for f in ef.arbol(plan, {})]
    assert codigos.index("1.1.7") < codigos.index("1.1.10") < codigos.index("1.2")


def test_movimiento_en_cuenta_de_grupo_no_cuadra():
    # Un movimiento imputado a un grupo (o a una cuenta ajena al plan) se reporta, no se esconde.
    movs = dict(MOVS)
    movs["1.1"] = (D("5.00"), D("0"))
    movs["9.9.9"] = (D("0"), D("5.00"))
    r = ef.sumas_y_saldos(_plan(), movs)
    assert r.no_clasificado_debe == D("5.00") and r.no_clasificado_haber == D("5.00")
    assert not r.cuadra
