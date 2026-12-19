"""Objetos de valor para construir asientos antes de publicarlos (Builder simple).

Las reglas de posting (venta, caja, abono, compra) arman un `AsientoBorrador`
con líneas que apuntan a un *rol* contable o a un *código* de cuenta; el
PostingService resuelve las cuentas, valida y publica.
"""
from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from app.domain.models.contabilidad import RolContable, TipoDiario

CENTAVO = Decimal("0.01")
CERO = Decimal("0.00")


class ContabilidadError(ValueError):
    """Violación de una regla contable. El mensaje es apto para mostrar al usuario."""


class RecursoNoEncontrado(Exception):  # noqa: N818 - nombre de dominio
    """Asiento o cuenta inexistente en el tenant (se traduce a 404)."""


class PermisoContableError(Exception):  # noqa: N818
    """La operación contable exige más privilegios (se traduce a 403)."""


def redondear(valor: Decimal | int | float | str) -> Decimal:
    return Decimal(str(valor)).quantize(CENTAVO, rounding=ROUND_HALF_UP)


@dataclass
class LineaBorrador:
    debe: Decimal = CERO
    haber: Decimal = CERO
    rol: RolContable | None = None
    cuenta_codigo: str | None = None
    descripcion: str | None = None
    sucursal_id: str | None = None
    tercero_id: str | None = None
    tercero_tipo: str | None = None

    def __post_init__(self) -> None:
        self.debe = redondear(self.debe)
        self.haber = redondear(self.haber)


@dataclass
class AsientoBorrador:
    diario: TipoDiario
    fecha: datetime
    descripcion: str
    lineas: list[LineaBorrador] = field(default_factory=list)
    sucursal_id: str | None = None
    referencia_tipo: str | None = None
    referencia_id: str | None = None
    clave_idempotencia: str | None = None
    es_automatico: bool = True
    reversa_de_id: str | None = None

    def debe(self, monto, *, rol=None, codigo=None, descripcion=None, tercero_id=None, tercero_tipo=None):
        return self._agregar(monto, CERO, rol, codigo, descripcion, tercero_id, tercero_tipo)

    def haber(self, monto, *, rol=None, codigo=None, descripcion=None, tercero_id=None, tercero_tipo=None):
        return self._agregar(CERO, monto, rol, codigo, descripcion, tercero_id, tercero_tipo)

    def _agregar(self, debe, haber, rol, codigo, descripcion, tercero_id, tercero_tipo) -> "AsientoBorrador":
        linea = LineaBorrador(
            debe=debe,
            haber=haber,
            rol=rol,
            cuenta_codigo=codigo,
            descripcion=descripcion,
            sucursal_id=self.sucursal_id,
            tercero_id=tercero_id,
            tercero_tipo=tercero_tipo,
        )
        # Las líneas en cero se omiten; las negativas se conservan para que
        # validar_forma() las rechace (nunca se descartan en silencio).
        if linea.debe != CERO or linea.haber != CERO:
            self.lineas.append(linea)
        return self

    @property
    def total_debe(self) -> Decimal:
        return sum((ln.debe for ln in self.lineas), CERO)

    @property
    def total_haber(self) -> Decimal:
        return sum((ln.haber for ln in self.lineas), CERO)

    def validar_forma(self) -> None:
        """Validaciones que no requieren base de datos."""
        if not self.descripcion or not self.descripcion.strip():
            raise ContabilidadError("El asiento necesita una glosa (descripción).")
        if len(self.lineas) < 2:
            raise ContabilidadError("Un asiento necesita al menos dos líneas.")
        for i, ln in enumerate(self.lineas, start=1):
            if ln.debe < CERO or ln.haber < CERO:
                raise ContabilidadError(f"Línea {i}: los importes no pueden ser negativos.")
            if ln.debe > CERO and ln.haber > CERO:
                raise ContabilidadError(f"Línea {i}: una línea va al debe o al haber, no a ambos.")
            if ln.debe == CERO and ln.haber == CERO:
                raise ContabilidadError(f"Línea {i}: importe en cero.")
            if not ln.rol and not ln.cuenta_codigo:
                raise ContabilidadError(f"Línea {i}: falta la cuenta.")
        if self.total_debe != self.total_haber:
            raise ContabilidadError(
                f"Asiento descuadrado: debe {self.total_debe} ≠ haber {self.total_haber}."
            )
