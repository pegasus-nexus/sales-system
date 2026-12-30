"""Plan de cuentas base para PyME comercial en Bolivia (NC / NIIF para PyMEs).

Es un superconjunto del plan anterior (códigos 1.1.1, 4.1, 5.1, …): los
tenants que ya tenían ese plan solo reciben las cuentas faltantes, y sus
asientos históricos siguen apuntando a cuentas válidas. Las cuentas nuevas
se agregan como hermanas, nunca como hijas de una cuenta de detalle.

Estructura por grupos (alineada a los grupos del Plan Único de Cuentas
Tributario del SIN para el balance de comprobación):
1 Activo · 2 Pasivo · 3 Patrimonio · 4 Ingresos · 5 Costos y gastos.
"""
from app.domain.models.contabilidad import (
    NaturalezaCuenta as N,
    RolContable as R,
    TipoCuenta as T,
)

VERSION_PLAN = "bo-pyme-comercial-2026.4"

# (codigo, nombre, tipo, naturaleza, es_detalle)
_CUENTAS: list[tuple[str, str, T, N, bool]] = [
    ("1", "ACTIVO", T.ACTIVO, N.DEUDORA, False),
    ("1.1", "Activo corriente", T.ACTIVO, N.DEUDORA, False),
    ("1.1.1", "Caja", T.ACTIVO, N.DEUDORA, True),
    ("1.1.2", "Cuentas por cobrar clientes", T.ACTIVO, N.DEUDORA, True),
    ("1.1.3", "Inventario de mercaderías", T.ACTIVO, N.DEUDORA, True),
    ("1.1.4", "Bancos y billeteras QR", T.ACTIVO, N.DEUDORA, True),
    ("1.1.5", "Cobros con tarjeta por acreditar", T.ACTIVO, N.DEUDORA, True),
    ("1.1.6", "Crédito fiscal IVA", T.ACTIVO, N.DEUDORA, True),
    ("1.1.7", "Anticipos a proveedores", T.ACTIVO, N.DEUDORA, True),
    ("1.1.8", "Mercadería en tránsito entre sucursales", T.ACTIVO, N.DEUDORA, True),
    ("1.1.9", "Cobros QR y transferencias por confirmar", T.ACTIVO, N.DEUDORA, True),
    ("1.2", "Activo no corriente", T.ACTIVO, N.DEUDORA, False),
    ("1.2.1", "Propiedad, planta y equipo", T.ACTIVO, N.DEUDORA, True),
    ("1.2.2", "Depreciación acumulada", T.ACTIVO, N.ACREEDORA, True),
    ("2", "PASIVO", T.PASIVO, N.ACREEDORA, False),
    ("2.1", "Pasivo corriente", T.PASIVO, N.ACREEDORA, False),
    ("2.1.1", "Cuentas por pagar proveedores", T.PASIVO, N.ACREEDORA, True),
    ("2.1.2", "Obligaciones laborales", T.PASIVO, N.ACREEDORA, True),
    ("2.1.3", "Obligaciones fiscales (IVA DF, IT)", T.PASIVO, N.ACREEDORA, True),
    ("2.1.4", "Ingresos diferidos (planes prepagados)", T.PASIVO, N.ACREEDORA, True),
    ("2.1.5", "Ingresos de caja por clasificar", T.PASIVO, N.ACREEDORA, True),
    ("2.2", "Pasivo no corriente", T.PASIVO, N.ACREEDORA, False),
    ("2.2.1", "Préstamos bancarios a largo plazo", T.PASIVO, N.ACREEDORA, True),
    ("3", "PATRIMONIO", T.PATRIMONIO, N.ACREEDORA, False),
    ("3.1", "Capital social", T.PATRIMONIO, N.ACREEDORA, True),
    ("3.2", "Resultados acumulados", T.PATRIMONIO, N.ACREEDORA, True),
    ("3.3", "Resultado de la gestión", T.PATRIMONIO, N.ACREEDORA, True),
    ("4", "INGRESOS", T.INGRESO, N.ACREEDORA, False),
    ("4.1", "Ventas", T.INGRESO, N.ACREEDORA, True),
    ("4.2", "Otros ingresos", T.INGRESO, N.ACREEDORA, True),
    ("4.3", "Descuentos y devoluciones sobre ventas", T.INGRESO, N.DEUDORA, True),
    ("5", "COSTOS Y GASTOS", T.COSTO, N.DEUDORA, False),
    ("5.1", "Costo de ventas", T.COSTO, N.DEUDORA, True),
    ("5.2", "Gastos operativos de sucursal", T.GASTO, N.DEUDORA, True),
    ("5.3", "Gastos administrativos", T.GASTO, N.DEUDORA, True),
    ("5.4", "Gastos financieros y comisiones", T.GASTO, N.DEUDORA, True),
    ("5.5", "Mermas y diferencias de inventario", T.GASTO, N.DEUDORA, True),
    ("5.6", "Faltantes y sobrantes de caja", T.GASTO, N.DEUDORA, True),
]

ROLES_POR_DEFECTO: dict[str, str] = {
    R.CAJA_EFECTIVO.value: "1.1.1",
    R.CXC_CLIENTES.value: "1.1.2",
    R.INVENTARIO.value: "1.1.3",
    R.BANCO_QR.value: "1.1.4",
    R.TARJETAS_POR_COBRAR.value: "1.1.5",
    R.CXP_PROVEEDORES.value: "2.1.1",
    R.INGRESOS_CAJA_POR_CLASIFICAR.value: "2.1.5",
    R.VENTAS.value: "4.1",
    R.OTROS_INGRESOS.value: "4.2",
    R.COSTO_VENTAS.value: "5.1",
    R.GASTOS_CAJA.value: "5.2",
    R.MERMAS_INVENTARIO.value: "5.5",
    R.INVENTARIO_EN_TRANSITO.value: "1.1.8",
    R.INGRESOS_DIFERIDOS.value: "2.1.4",
    R.QR_POR_CONFIRMAR.value: "1.1.9",
    R.DIFERENCIAS_CAJA.value: "5.6",
    R.COMISIONES_FINANCIERAS.value: "5.4",
    R.CAPITAL.value: "3.1",
}


def _padre(codigo: str) -> str | None:
    return codigo.rsplit(".", 1)[0] if "." in codigo else None


def cuentas_plan_base() -> list[dict]:
    """Devuelve el plan como dicts listos para construir CuentaContable."""
    return [
        {
            "codigo": codigo,
            "nombre": nombre,
            "tipo": tipo,
            "naturaleza": naturaleza,
            "padre_id": _padre(codigo),
            "nivel": codigo.count(".") + 1,
            "es_cuenta_de_detalle": detalle,
        }
        for codigo, nombre, tipo, naturaleza, detalle in _CUENTAS
    ]
