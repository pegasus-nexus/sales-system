"""Contabilización de pedidos internos entre sucursales (Fase 3b del módulo contable).

Un pedido interno mueve mercadería dentro de la misma empresa: se contabiliza
como un traslado, al COSTO (nunca al precio mayorista o público del pedido).
El costo se congela al despachar en cada ítem, para que la recepción saque de
tránsito exactamente lo que entró.
"""
import logging
from decimal import Decimal

from beanie import PydanticObjectId

from app.application.services.contabilidad.borrador import CERO
from app.domain.models.base import DecimalMoney
from app.domain.models.product import Product


logger = logging.getLogger("PedidosContabilidad")


def _decimal(valor) -> Decimal:
    if valor is None:
        return CERO
    if hasattr(valor, "to_decimal"):
        return valor.to_decimal()
    return Decimal(str(valor))


async def costear_pedido(pedido, session) -> None:
    """Fija el costo unitario de cada ítem (costo del producto al despachar) y el total enviado."""
    ids = [PydanticObjectId(i.producto_id) for i in pedido.items if PydanticObjectId.is_valid(i.producto_id)]
    productos = await Product.find({"_id": {"$in": ids}, "tenant_id": pedido.tenant_id}, session=session).to_list()
    costos = {str(p.id): _decimal(p.costo_producto) for p in productos}
    total = CERO
    for item in pedido.items:
        costo = costos.get(item.producto_id, CERO)
        if costo <= CERO:
            # Sin costo la salida no tiene valor contable: se avisa para que el contador lo revise.
            logger.warning("Pedido %s: producto %s sin costo; se contabiliza en 0.", pedido.id, item.producto_id)
        item.costo_unitario = DecimalMoney(str(costo))
        total += costo * item.cantidad
    pedido.valor_costo_enviado = DecimalMoney(str(total))


def valor_recibido(pedido) -> Decimal:
    total = CERO
    for item in pedido.items:
        recibida = item.cantidad if item.cantidad_recibida is None else item.cantidad_recibida
        total += _decimal(item.costo_unitario) * recibida
    return total
