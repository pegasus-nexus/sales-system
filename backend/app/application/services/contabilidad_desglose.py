"""Helpers puros de contabilidad sin dependencias de servicios (evita imports circulares)."""
from decimal import Decimal

from app.domain.models.sale import EstadoPago, Sale

_ZERO = Decimal("0")
_CENT = Decimal("0.01")


def _q(v: Decimal) -> Decimal:
    return Decimal(str(v)).quantize(_CENT)


def calcular_desglose_venta(sale: Sale, monto_credito: Decimal | None = None) -> tuple[Decimal, Decimal]:
    """
    Devuelve (monto_contado, monto_credito) de una venta, ambos en [0, total] y
    con contado + crédito == total.

    create_sale NO persiste los pagos "CREDITO" en sale.pagos: el crédito se
    deduce de lo persistido (estado_pago PENDIENTE/PARCIAL => total - pagos).
    Los pagos en efectivo pueden exceder el total (vuelto): el contado nunca
    supera el total, así el debe a Caja es lo efectivamente cobrado neto.
    """
    total = _q(sale.total)
    if total <= _ZERO:
        return _ZERO, _ZERO

    if monto_credito is None:
        pagos = list(getattr(sale, "pagos", None) or [])
        credito_explicito = sum((Decimal(str(p.monto)) for p in pagos if str(p.metodo).upper() == "CREDITO"), _ZERO)
        if credito_explicito > _ZERO:
            monto_credito = credito_explicito
        elif getattr(sale, "estado_pago", None) in (EstadoPago.PENDIENTE, EstadoPago.PARCIAL):
            pagado = sum((Decimal(str(p.monto)) for p in pagos if str(p.metodo).upper() != "CREDITO"), _ZERO)
            monto_credito = total - pagado
        else:
            monto_credito = _ZERO

    credito = min(max(_q(monto_credito), _ZERO), total)
    return total - credito, credito
