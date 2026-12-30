"""Reglas de contabilización y validaciones de forma (sin base de datos).

Invariante central: todo borrador generado por una regla cuadra (debe == haber)
y usa los roles correctos según el medio de pago.
"""
from datetime import UTC, datetime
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
from app.domain.models.contabilidad import RolContable as R
from app.domain.models.contabilidad import TipoDiario

D = Decimal
AHORA = datetime(2026, 12, 18, 15, 0, tzinfo=UTC)


def _sale(total, pagos, items=None, cliente_id=None):
    return NS(
        id=ObjectId(), tenant_id="t", sucursal_id="SUC1", total=D(str(total)),
        pagos=[NS(metodo=m, monto=D(str(v))) for m, v in pagos],
        items=items if items is not None else [NS(costo_unitario=D("4.00"), cantidad=2)],
        cliente_id=cliente_id, created_at=AHORA,
    )


def _por_rol(b: AsientoBorrador) -> dict:
    out: dict = {}
    for ln in b.lineas:
        d, h = out.get(ln.rol, (D("0"), D("0")))
        out[ln.rol] = (d + ln.debe, h + ln.haber)
    return out


def _cuadra(b: AsientoBorrador):
    b.validar_forma()
    assert b.total_debe == b.total_haber


# ── Ventas ────────────────────────────────────────────────────────────────────

def test_venta_contado_efectivo_con_costo():
    b = reglas.asiento_venta(_sale("20.00", [("EFECTIVO", "20.00")]))
    _cuadra(b)
    r = _por_rol(b)
    assert r[R.CAJA_EFECTIVO] == (D("20.00"), D("0"))
    assert r[R.VENTAS] == (D("0"), D("20.00"))
    assert r[R.COSTO_VENTAS] == (D("8.00"), D("0"))
    assert r[R.INVENTARIO] == (D("0"), D("8.00"))
    assert b.diario == TipoDiario.VENTAS
    assert b.clave_idempotencia.startswith("VENTA:")


def test_venta_con_cambio_solo_registra_lo_que_queda_en_caja():
    b = reglas.asiento_venta(_sale("85.00", [("EFECTIVO", "100.00")]))
    _cuadra(b)
    assert _por_rol(b)[R.CAJA_EFECTIVO] == (D("85.00"), D("0"))


def test_venta_mixta_qr_y_efectivo_con_cambio():
    b = reglas.asiento_venta(_sale("50.00", [("QR", "30.00"), ("EFECTIVO", "30.00")]))
    _cuadra(b)
    r = _por_rol(b)
    assert r[R.QR_POR_CONFIRMAR] == (D("30.00"), D("0"))
    assert r[R.CAJA_EFECTIVO] == (D("20.00"), D("0"))


def test_venta_tarjeta_va_a_cobros_por_acreditar():
    b = reglas.asiento_venta(_sale("15.50", [("TARJETA", "15.50")], items=[]))
    _cuadra(b)
    assert _por_rol(b)[R.TARJETAS_POR_COBRAR] == (D("15.50"), D("0"))


def test_venta_credito_parcial_genera_cxc_con_tercero():
    """Bug C5: los pagos CREDITO se eliminan de sale.pagos; el crédito se deriva."""
    b = reglas.asiento_venta(_sale("100.00", [("EFECTIVO", "30.00")], cliente_id="CLI1"))
    _cuadra(b)
    r = _por_rol(b)
    assert r[R.CAJA_EFECTIVO] == (D("30.00"), D("0"))
    assert r[R.CXC_CLIENTES] == (D("70.00"), D("0"))
    cxc = next(ln for ln in b.lineas if ln.rol == R.CXC_CLIENTES)
    assert cxc.tercero_id == "CLI1" and cxc.tercero_tipo == "CLIENTE"


def test_venta_totalmente_a_credito():
    b = reglas.asiento_venta(_sale("40.00", [], items=[], cliente_id="CLI1"))
    _cuadra(b)
    assert _por_rol(b)[R.CXC_CLIENTES] == (D("40.00"), D("0"))
    assert R.CAJA_EFECTIVO not in _por_rol(b)


def test_venta_en_cero_no_genera_lineas():
    b = reglas.asiento_venta(_sale("0", [], items=[]))
    assert b.lineas == []


def test_venta_redondea_costos_a_centavos():
    items = [NS(costo_unitario=D("0.333"), cantidad=3)]
    b = reglas.asiento_venta(_sale("5.00", [("EFECTIVO", "5")], items=items))
    _cuadra(b)
    assert _por_rol(b)[R.COSTO_VENTAS][0] == D("1.00")


# ── Caja, abonos, compras ─────────────────────────────────────────────────────

def test_gasto_de_caja():
    mov = NS(id=ObjectId(), tipo="EGRESO", monto=D("12.30"), descripcion="Limpieza",
             fecha=AHORA, sucursal_id="SUC1")
    b = reglas.asiento_movimiento_caja(mov)
    _cuadra(b)
    r = _por_rol(b)
    assert r[R.GASTOS_CAJA] == (D("12.30"), D("0"))
    assert r[R.CAJA_EFECTIVO] == (D("0"), D("12.30"))


def test_ingreso_manual_qr_va_a_transitoria():
    mov = NS(id=ObjectId(), tipo="INGRESO", monto=D("50"), descripcion="Aporte",
             fecha=AHORA, sucursal_id="SUC1")
    b = reglas.asiento_movimiento_caja(mov, "QR")
    _cuadra(b)
    r = _por_rol(b)
    assert r[R.QR_POR_CONFIRMAR] == (D("50.00"), D("0"))
    assert r[R.INGRESOS_CAJA_POR_CLASIFICAR] == (D("0"), D("50.00"))


def test_gasto_negativo_es_rechazado():
    mov = NS(id=ObjectId(), tipo="EGRESO", monto=D("-5"), descripcion="x",
             fecha=AHORA, sucursal_id="SUC1")
    with pytest.raises(ContabilidadError):
        reglas.asiento_movimiento_caja(mov).validar_forma()


def test_abono_mixto_contra_cxc():
    trans = NS(id=ObjectId(), cuenta_id="CTA123456", sucursal_id="SUC1", created_at=AHORA,
               monto=D("60"), pagos=[NS(metodo="EFECTIVO", monto=D("40")), NS(metodo="QR", monto=D("20"))])
    b = reglas.asiento_abono_cliente(trans, "CLI1")
    _cuadra(b)
    r = _por_rol(b)
    assert r[R.CXC_CLIENTES] == (D("0"), D("60.00"))
    assert r[R.CAJA_EFECTIVO] == (D("40.00"), D("0"))
    assert r[R.QR_POR_CONFIRMAR] == (D("20.00"), D("0"))


@pytest.mark.parametrize(
    ("metodo", "rol_haber", "tercero"),
    [
        ("CREDITO", R.CXP_PROVEEDORES, "PROV1"),
        ("CONSIGNACION", R.CXP_PROVEEDORES, "PROV1"),
        ("CONTADO_EFECTIVO", R.CAJA_EFECTIVO, None),
        ("CONTADO_QR", R.BANCO_QR, None),
    ],
)
def test_recepcion_compra(metodo, rol_haber, tercero):
    rec = NS(id=ObjectId(), total_real=D("300"), metodo_pago=metodo, fecha_recepcion=AHORA,
             proveedor_nombre="Prov", proveedor_id="PROV1", numero_documento="F-1", sucursal_id="SUC1")
    b = reglas.asiento_recepcion_compra(rec)
    _cuadra(b)
    assert _por_rol(b)[R.INVENTARIO] == (D("300.00"), D("0"))
    haber = next(ln for ln in b.lineas if ln.haber > 0)
    assert haber.rol == rol_haber and haber.tercero_id == tercero


# ── Validación de forma ───────────────────────────────────────────────────────

def _b(*lineas):
    b = AsientoBorrador(diario=TipoDiario.GENERAL, fecha=AHORA, descripcion="Prueba")
    b.lineas = list(lineas)
    return b


@pytest.mark.parametrize(
    "lineas",
    [
        [LineaBorrador(debe=D("10"), cuenta_codigo="1.1.1")],  # una sola línea
        [LineaBorrador(debe=D("10"), cuenta_codigo="1.1.1"), LineaBorrador(haber=D("9.99"), cuenta_codigo="4.1")],
        [LineaBorrador(debe=D("10"), haber=D("10"), cuenta_codigo="1.1.1"), LineaBorrador(haber=D("0"), cuenta_codigo="4.1")],
        [LineaBorrador(debe=D("-10"), cuenta_codigo="1.1.1"), LineaBorrador(haber=D("-10"), cuenta_codigo="4.1")],
        [LineaBorrador(debe=D("10")), LineaBorrador(haber=D("10"), cuenta_codigo="4.1")],  # sin cuenta
    ],
)
def test_borradores_invalidos(lineas):
    with pytest.raises(ContabilidadError):
        _b(*lineas).validar_forma()


def test_borrador_sin_glosa():
    b = _b(LineaBorrador(debe=D("1"), cuenta_codigo="1.1.1"), LineaBorrador(haber=D("1"), cuenta_codigo="4.1"))
    b.descripcion = "   "
    with pytest.raises(ContabilidadError):
        b.validar_forma()


def test_redondeo_evita_descuadre_por_flotantes():
    b = _b(
        LineaBorrador(debe=0.1, cuenta_codigo="1.1.1"),
        LineaBorrador(debe=0.2, cuenta_codigo="1.1.1"),
        LineaBorrador(haber=0.3, cuenta_codigo="4.1"),
    )
    b.validar_forma()
