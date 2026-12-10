import logging
from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal
from typing import Any

from bson import ObjectId

from app.application.services.contabilidad_desglose import calcular_desglose_venta
from app.domain.models.caja import CajaMovimiento, SubtipoMovimiento
from app.domain.models.compra import PurchaseReception
from app.domain.models.credito import Deuda, EstadoDeuda, TransaccionCredito
from app.domain.models.cuenta_por_pagar import CuentaPorPagar, EstadoCuentaPorPagar
from app.domain.models.inventario import Inventario
from app.domain.models.product import Product
from app.domain.models.sale import Sale

logger = logging.getLogger(__name__)

# Nota Fase 0: ninguno de estos modelos (Sale, Inventario, Deuda, CuentaPorPagar,
# CajaMovimiento, TransaccionCredito, PurchaseReception) hereda SoftDeleteMixin,
# por eso no se filtra por `is_active` (antes devolvía siempre vacío).

_ZERO = Decimal("0")


def _dec(v: Any) -> Decimal:
    return Decimal(str(v)) if v is not None else _ZERO


def _with_sucursal(query: dict[str, Any], sucursal_id: str | None) -> dict[str, Any]:
    if sucursal_id:
        query["sucursal_id"] = sucursal_id
    return query


def _query_gastos(
    tenant_id: str, fecha_inicio: datetime, fecha_fin: datetime, sucursal_id: str | None
) -> dict[str, Any]:
    """Solo gastos operativos reales: excluye CAMBIO (vuelto), EGRESO_COMPRA y reversas."""
    return _with_sucursal({
        "tenant_id": tenant_id,
        "fecha": {"$gte": fecha_inicio, "$lte": fecha_fin},
        "tipo": "EGRESO",
        "subtipo": SubtipoMovimiento.GASTO.value,
    }, sucursal_id)


async def _costos_por_producto(tenant_id: str, producto_ids: Iterable[str]) -> dict[str, Decimal]:
    """Una sola consulta: {producto_id(str): costo_producto}. Ignora ids no-ObjectId."""
    oids = []
    for pid in set(producto_ids):
        if pid and ObjectId.is_valid(str(pid)):
            oids.append(ObjectId(str(pid)))
        else:
            logger.warning("Valorización inventario: producto_id inválido ignorado: %r", pid)
    if not oids:
        return {}
    productos = await Product.find({"_id": {"$in": oids}, "tenant_id": tenant_id}).to_list()
    return {str(p.id): _dec(p.costo_producto) for p in productos}


class ContabilidadReportesService:
    @staticmethod
    async def get_estado_resultados(
        tenant_id: str,
        fecha_inicio: datetime,
        fecha_fin: datetime,
        sucursal_id: str | None = None
    ) -> dict[str, Any]:
        # Ventas (anuladas incluidas para informar el monto de anulaciones)
        query_sales = _with_sucursal({
            "tenant_id": tenant_id,
            "created_at": {"$gte": fecha_inicio, "$lte": fecha_fin},
        }, sucursal_id)

        ventas = await Sale.find(query_sales).to_list()
        ventas_brutas = sum((_dec(v.total) for v in ventas if not v.anulada), _ZERO)
        anulaciones = sum((_dec(v.total) for v in ventas if v.anulada), _ZERO)
        descuentos = _ZERO  # Not provided in schema directly
        ventas_netas = ventas_brutas - descuentos

        costo_ventas = _ZERO
        for v in ventas:
            if not v.anulada:
                for item in v.items:
                    costo_ventas += _dec(item.costo_unitario) * _dec(item.cantidad)

        utilidad_bruta = ventas_netas - costo_ventas

        # Gastos operativos (solo subtipo GASTO de caja)
        gastos = await CajaMovimiento.find(
            _query_gastos(tenant_id, fecha_inicio, fecha_fin, sucursal_id)
        ).to_list()
        gastos_operativos = sum((_dec(g.monto) for g in gastos), _ZERO)

        utilidad_operativa = utilidad_bruta - gastos_operativos
        utilidad_neta = utilidad_operativa

        return {
            "ventas_brutas": float(ventas_brutas),
            "descuentos": float(descuentos),
            "anulaciones": float(anulaciones),
            "ventas_netas": float(ventas_netas),
            "costo_ventas": float(costo_ventas),
            "utilidad_bruta": float(utilidad_bruta),
            "gastos_operativos": float(gastos_operativos),
            "utilidad_operativa": float(utilidad_operativa),
            "utilidad_neta": float(utilidad_neta)
        }

    @staticmethod
    async def get_balance_general(
        tenant_id: str,
        fecha_corte: datetime,
        sucursal_id: str | None = None
    ) -> dict[str, Any]:
        # Inventario: stock actual (no hay histórico a fecha de corte en Fase 0)
        inventarios = await Inventario.find(_with_sucursal({"tenant_id": tenant_id}, sucursal_id)).to_list()
        costos = await _costos_por_producto(tenant_id, (inv.producto_id for inv in inventarios))
        valor_inventario = _ZERO
        for inv in inventarios:
            costo = costos.get(str(inv.producto_id))
            if costo is not None:
                valor_inventario += _dec(inv.cantidad) * costo

        # Cuentas por Cobrar (saldo pendiente actual de deudas vigentes)
        deudas = await Deuda.find(_with_sucursal({
            "tenant_id": tenant_id,
            "estado": {"$nin": [EstadoDeuda.PAGADA.value, EstadoDeuda.ANULADA.value]},
        }, sucursal_id)).to_list()
        cuentas_cobrar = sum((_dec(d.saldo_pendiente) for d in deudas), _ZERO)

        # Efectivo (saldo de caja simple hasta la fecha de corte)
        movimientos = await CajaMovimiento.find(_with_sucursal({
            "tenant_id": tenant_id,
            "fecha": {"$lte": fecha_corte},
        }, sucursal_id)).to_list()
        efectivo = sum((_dec(m.monto) if m.tipo == "INGRESO" else -_dec(m.monto) for m in movimientos), _ZERO)

        total_activos = valor_inventario + cuentas_cobrar + efectivo

        # Pasivos
        cuentas_pagar_docs = await CuentaPorPagar.find(_with_sucursal({
            "tenant_id": tenant_id,
            "estado": {"$nin": [EstadoCuentaPorPagar.PAGADO.value, EstadoCuentaPorPagar.CANCELADO.value]},
        }, sucursal_id)).to_list()
        cuentas_pagar = sum((_dec(c.saldo_pendiente) for c in cuentas_pagar_docs), _ZERO)

        total_pasivos = cuentas_pagar

        # TODO(Fase2): patrimonio por diferencia (cuadra por construcción); derivarlo del mayor.
        capital = _ZERO
        resultados_acumulados = total_activos - total_pasivos - capital
        total_patrimonio = capital + resultados_acumulados

        return {
            "activos": {
                "efectivo": float(efectivo),
                "inventario": float(valor_inventario),
                "cuentas_cobrar": float(cuentas_cobrar),
                "total": float(total_activos)
            },
            "pasivos": {
                "cuentas_pagar": float(cuentas_pagar),
                "total": float(total_pasivos)
            },
            "patrimonio": {
                "capital": float(capital),
                "resultados_acumulados": float(resultados_acumulados),
                "total": float(total_patrimonio)
            }
        }

    @staticmethod
    async def get_flujo_efectivo(
        tenant_id: str,
        fecha_inicio: datetime,
        fecha_fin: datetime,
        sucursal_id: str | None = None
    ) -> dict[str, Any]:
        # Cobros de ventas (no anuladas): solo la parte de contado; la parte a
        # crédito entra como cobro cuando se abona (cobros_creditos).
        query_sales = _with_sucursal({
            "tenant_id": tenant_id,
            "created_at": {"$gte": fecha_inicio, "$lte": fecha_fin},
            "anulada": False
        }, sucursal_id)
        ventas = await Sale.find(query_sales).to_list()
        cobros_ventas = sum((calcular_desglose_venta(v)[0] for v in ventas), _ZERO)

        # Cobros de créditos (TransaccionCredito no tiene `fecha`: se usa created_at)
        creditos = await TransaccionCredito.find(_with_sucursal({
            "tenant_id": tenant_id,
            "created_at": {"$gte": fecha_inicio, "$lte": fecha_fin},
            "tipo": "ABONO",
            "anulada": {"$ne": True},
        }, sucursal_id)).to_list()
        cobros_creditos = sum((_dec(c.monto) for c in creditos), _ZERO)

        # Gastos operativos
        gastos = await CajaMovimiento.find(
            _query_gastos(tenant_id, fecha_inicio, fecha_fin, sucursal_id)
        ).to_list()
        gastos_operativos = sum((_dec(g.monto) for g in gastos), _ZERO)

        # Pagos a proveedores (estado_pago es str en PurchaseReception; no hay enum)
        compras = await PurchaseReception.find(_with_sucursal({
            "tenant_id": tenant_id,
            "fecha_recepcion": {"$gte": fecha_inicio, "$lte": fecha_fin},
            "estado_pago": "PAGADO",
        }, sucursal_id)).to_list()
        pagos_proveedores = sum((_dec(c.total_real) for c in compras if c.total_real), _ZERO)

        flujo_neto_operativo = cobros_ventas + cobros_creditos - gastos_operativos - pagos_proveedores

        total_inversion = _ZERO
        total_financiamiento = _ZERO

        variacion_neta = flujo_neto_operativo + total_inversion + total_financiamiento

        return {
            "operativas": {
                "cobros_ventas": float(cobros_ventas),
                "cobros_creditos": float(cobros_creditos),
                "pagos_proveedores": float(pagos_proveedores),
                "gastos_operativos": float(gastos_operativos),
                "flujo_neto": float(flujo_neto_operativo)
            },
            "inversion": {
                "total": float(total_inversion)
            },
            "financiamiento": {
                "total": float(total_financiamiento)
            },
            "variacion_neta": float(variacion_neta)
        }
