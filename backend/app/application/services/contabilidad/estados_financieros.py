"""Estados financieros calculados desde el libro mayor (funciones puras).

Entrada común:
- `cuentas`: plan de cuentas del tenant (grupo y detalle), ordenado por código.
- `movs`: {cuenta_id: (total_debe, total_haber)} agregado desde `mayor_movimientos`.

Nada se "cuadra" a la fuerza: si el libro está bien, la ecuación contable se
cumple por partida doble; si no, la diferencia se informa en lugar de taparse.

Convención de signo por tipo de cuenta (no por naturaleza), para que las
cuentas regularizadoras resten solas: p. ej. 4.3 Descuentos (INGRESO deudora)
da saldo negativo dentro de Ingresos.
"""
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal

from app.domain.models.contabilidad import CuentaContable, NaturalezaCuenta, TipoCuenta

CERO = Decimal("0.00")
_DEUDORAS_POR_TIPO = {TipoCuenta.ACTIVO, TipoCuenta.COSTO, TipoCuenta.GASTO}
_RESULTADOS = {TipoCuenta.INGRESO, TipoCuenta.COSTO, TipoCuenta.GASTO}

Movimientos = dict[str, tuple[Decimal, Decimal]]


def _q(v: Decimal) -> Decimal:
    return Decimal(v).quantize(CERO)


def saldo_por_tipo(tipo: TipoCuenta, debe: Decimal, haber: Decimal) -> Decimal:
    """Saldo con el signo natural de la sección del estado financiero."""
    return debe - haber if tipo in _DEUDORAS_POR_TIPO else haber - debe


@dataclass
class FilaCuenta:
    cuenta_id: str
    codigo: str
    nombre: str
    tipo: TipoCuenta
    nivel: int
    es_detalle: bool
    debe: Decimal = CERO
    haber: Decimal = CERO

    @property
    def saldo(self) -> Decimal:
        return _q(saldo_por_tipo(self.tipo, self.debe, self.haber))

    @property
    def saldo_deudor(self) -> Decimal:
        return _q(max(self.debe - self.haber, CERO))

    @property
    def saldo_acreedor(self) -> Decimal:
        return _q(max(self.haber - self.debe, CERO))

    def con_movimiento(self) -> bool:
        return self.debe != CERO or self.haber != CERO


def _orden(c: CuentaContable) -> tuple:
    """Orden natural por código (1.2 antes que 1.10); a igual código, la activa primero."""
    partes = tuple((0, int(p)) if p.isascii() and p.isdigit() else (1, p) for p in c.codigo.split("."))
    return partes, not getattr(c, "is_active", True)


def _es_descendiente(codigo: str, padre: str) -> bool:
    return codigo == padre or codigo.startswith(padre + ".")


def arbol(cuentas: Iterable[CuentaContable], movs: Movimientos) -> list[FilaCuenta]:
    """Una fila por código; las de grupo acumulan a todas sus descendientes.

    Acepta cuentas inactivas (pueden tener historia). Si un código aparece dos
    veces (copia inactivada por la migración), sus movimientos se suman en una
    sola fila, con el nombre de la activa.
    """
    cuentas = sorted(cuentas, key=lambda c: not getattr(c, "is_active", True))  # activas primero
    cuentas = [c for c in cuentas if getattr(c, "is_active", True) or str(c.id) in movs]
    por_codigo: dict[str, tuple[Decimal, Decimal]] = {}
    for c in cuentas:
        d, h = movs.get(str(c.id), (CERO, CERO))
        if d or h:
            acum = por_codigo.get(c.codigo, (CERO, CERO))
            por_codigo[c.codigo] = (acum[0] + d, acum[1] + h)

    filas: list[FilaCuenta] = []
    vistos: set[str] = set()
    for c in sorted(cuentas, key=_orden):
        if c.codigo in vistos:
            continue
        vistos.add(c.codigo)
        debe = sum((d for cod, (d, _) in por_codigo.items() if _es_descendiente(cod, c.codigo)), CERO)
        haber = sum((h for cod, (_, h) in por_codigo.items() if _es_descendiente(cod, c.codigo)), CERO)
        filas.append(
            FilaCuenta(
                cuenta_id=str(c.id), codigo=c.codigo, nombre=c.nombre, tipo=c.tipo,
                nivel=c.nivel or c.codigo.count(".") + 1, es_detalle=c.es_cuenta_de_detalle,
                debe=_q(debe), haber=_q(haber),
            )
        )
    return filas


# ── Balance de comprobación de sumas y saldos ──────────────────────────────

@dataclass
class SumasYSaldos:
    filas: list[FilaCuenta]
    total_debe: Decimal
    total_haber: Decimal
    total_saldo_deudor: Decimal
    total_saldo_acreedor: Decimal
    # Movimientos en cuentas de grupo o ajenas al plan: no deberían existir; si existen, no cuadra.
    no_clasificado_debe: Decimal = CERO
    no_clasificado_haber: Decimal = CERO

    @property
    def cuadra(self) -> bool:
        return (
            self.total_debe == self.total_haber
            and self.total_saldo_deudor == self.total_saldo_acreedor
            and self.no_clasificado_debe == 0
            and self.no_clasificado_haber == 0
        )


def sumas_y_saldos(cuentas: Iterable[CuentaContable], movs: Movimientos) -> SumasYSaldos:
    """Solo cuentas de detalle con movimiento: los totales no duplican a los grupos."""
    cuentas = list(cuentas)
    filas = [f for f in arbol(cuentas, movs) if f.es_detalle and f.con_movimiento()]
    de_detalle = {str(c.id) for c in cuentas if c.es_cuenta_de_detalle}
    fuera = [v for k, v in movs.items() if k not in de_detalle]
    return SumasYSaldos(
        no_clasificado_debe=_q(sum((d for d, _ in fuera), CERO)),
        no_clasificado_haber=_q(sum((h for _, h in fuera), CERO)),
        filas=filas,
        total_debe=_q(sum((f.debe for f in filas), CERO)),
        total_haber=_q(sum((f.haber for f in filas), CERO)),
        total_saldo_deudor=_q(sum((f.saldo_deudor for f in filas), CERO)),
        total_saldo_acreedor=_q(sum((f.saldo_acreedor for f in filas), CERO)),
    )


# ── Estado de resultados ────────────────────────────────────────────────────

@dataclass
class Seccion:
    titulo: str
    filas: list[FilaCuenta] = field(default_factory=list)
    total: Decimal = CERO


def _seccion(titulo: str, filas: list[FilaCuenta], tipos: set[TipoCuenta]) -> Seccion:
    """Detalle del tipo pedido + subtotales de grupo recalculados solo con ese detalle.

    Un grupo puede mezclar tipos (p. ej. "5 Costos y gastos" contiene 5.1 COSTO y
    5.2+ GASTO): su subtotal en cada sección suma solo las cuentas de esa sección.
    """
    detalle = [f for f in filas if f.es_detalle and f.tipo in tipos and f.con_movimiento()]
    resultado: list[FilaCuenta] = []
    for f in filas:
        if f.es_detalle:
            if f in detalle:
                resultado.append(f)
            continue
        hijos = [d for d in detalle if _es_descendiente(d.codigo, f.codigo)]
        if not hijos:
            continue
        tipo = f.tipo if f.tipo in tipos else hijos[0].tipo
        resultado.append(
            FilaCuenta(
                cuenta_id=f.cuenta_id, codigo=f.codigo, nombre=f.nombre, tipo=tipo, nivel=f.nivel,
                es_detalle=False,
                debe=_q(sum((d.debe for d in hijos), CERO)),
                haber=_q(sum((d.haber for d in hijos), CERO)),
            )
        )
    total = sum((f.saldo for f in detalle), CERO)
    return Seccion(titulo=titulo, filas=resultado, total=_q(total))


@dataclass
class EstadoResultados:
    ingresos: Seccion
    costos: Seccion
    gastos: Seccion

    @property
    def utilidad_bruta(self) -> Decimal:
        return _q(self.ingresos.total - self.costos.total)

    @property
    def resultado(self) -> Decimal:
        return _q(self.utilidad_bruta - self.gastos.total)


def estado_resultados(cuentas: Iterable[CuentaContable], movs: Movimientos) -> EstadoResultados:
    filas = arbol(cuentas, movs)
    return EstadoResultados(
        ingresos=_seccion("Ingresos", filas, {TipoCuenta.INGRESO}),
        costos=_seccion("Costos", filas, {TipoCuenta.COSTO}),
        gastos=_seccion("Gastos", filas, {TipoCuenta.GASTO}),
    )


def resultado_neto(cuentas: Iterable[CuentaContable], movs: Movimientos) -> Decimal:
    return estado_resultados(cuentas, movs).resultado


# ── Balance general ─────────────────────────────────────────────────────────

@dataclass
class BalanceGeneral:
    activo: Seccion
    pasivo: Seccion
    patrimonio: Seccion
    resultado_gestion: Decimal
    resultados_anteriores: Decimal

    @property
    def total_patrimonio(self) -> Decimal:
        return _q(self.patrimonio.total + self.resultado_gestion + self.resultados_anteriores)

    @property
    def total_pasivo_patrimonio(self) -> Decimal:
        return _q(self.pasivo.total + self.total_patrimonio)

    @property
    def diferencia(self) -> Decimal:
        """Activo − (Pasivo + Patrimonio). Cero si el libro está bien; no se oculta."""
        return _q(self.activo.total - self.total_pasivo_patrimonio)

    @property
    def cuadra(self) -> bool:
        return self.diferencia == 0


def balance_general(
    cuentas: Iterable[CuentaContable], movs_al_corte: Movimientos, movs_gestion: Movimientos
) -> BalanceGeneral:
    """Situación al corte.

    `movs_al_corte`: todo el mayor hasta la fecha de corte.
    `movs_gestion`: solo desde el inicio de la gestión del corte (resultado del año).
    Los resultados de gestiones anteriores aún no cerradas a 3.3 se muestran aparte
    (el asiento de cierre de gestión llega en la Fase 4).
    """
    cuentas = list(cuentas)
    filas = arbol(cuentas, movs_al_corte)
    resultado_total = resultado_neto(cuentas, movs_al_corte)
    resultado_gestion = resultado_neto(cuentas, movs_gestion)
    return BalanceGeneral(
        activo=_seccion("Activo", filas, {TipoCuenta.ACTIVO}),
        pasivo=_seccion("Pasivo", filas, {TipoCuenta.PASIVO}),
        patrimonio=_seccion("Patrimonio", filas, {TipoCuenta.PATRIMONIO}),
        resultado_gestion=resultado_gestion,
        resultados_anteriores=_q(resultado_total - resultado_gestion),
    )


# ── Libro mayor de una cuenta ───────────────────────────────────────────────

def signo_mayor(cuenta: CuentaContable) -> int:
    """+1 si el saldo crece con el debe (naturaleza deudora), −1 si con el haber."""
    return 1 if cuenta.naturaleza == NaturalezaCuenta.DEUDORA else -1


def es_cuenta_de_resultado(cuenta: CuentaContable) -> bool:
    return cuenta.tipo in _RESULTADOS
