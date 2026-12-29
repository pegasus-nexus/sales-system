"""Reportes financieros operativos (Fase 0).

Estos reportes todavía se calculan desde las tablas operativas (ventas, caja,
créditos, compras). En la Fase 2 se reemplazan por reportes derivados del
libro mayor (`mayor_movimientos`). Mientras tanto, se corrigen los filtros que
hacían devolver ceros (auditoría C1-C4):

- Ninguno de estos modelos tiene `is_active`: el filtro dejaba los resultados vacíos.
- CxP usa el enum `PAGADO`/`CANCELADO`, no `PAGADA`.
- Las transacciones de crédito se fechan con `created_at`, no `fecha`.
- Inventario se valoriza con una sola consulta `$in` de ObjectId (sin N+1).
- El cambio entregado y la apertura de caja no son gastos ni ingresos.
"""
from datetime import datetime
from decimal import Decimal
from typing import Any

from bson import ObjectId

from app.domain.models.caja import CajaMovimiento, SubtipoMovimiento
from app.domain.models.compra import PurchaseReception
from app.domain.models.credito import Deuda, TransaccionCredito
from app.domain.models.cuenta_por_pagar import CuentaPorPagar
from app.domain.models.inventario import Inventario
from app.domain.models.product import Product
from app.domain.models.sale import Sale

_CERO = Decimal("0")
_GASTO_SUBTIPOS = [SubtipoMovimiento.GASTO.value]
_NO_SON_FLUJO = [SubtipoMovimiento.APERTURA.value]


def _d(v: Any) -> Decimal:
    if v is None:
        return _CERO
    return Decimal(str(v))


def _f(v: Decimal) -> float:
    return float(round(v, 2))


def _con_sucursal(query: dict, sucursal_id: str | None) -> dict:
    if sucursal_id:
        query["sucursal_id"] = sucursal_id
    return query


def _signo_caja(m: CajaMovimiento) -> Decimal:
    return _d(m.monto) if m.tipo == "INGRESO" else -_d(m.monto)


class ContabilidadReportesService:
    @staticmethod
    async def get_estado_resultados(
        tenant_id: str,
        fecha_inicio: datetime,
        fecha_fin: datetime,
        sucursal_id: str | None = None,
    ) -> dict[str, Any]:
        query_sales = _con_sucursal(
            {"tenant_id": tenant_id, "created_at": {"$gte": fecha_inicio, "$lte": fecha_fin}},
            sucursal_id,
        )
        ventas = await Sale.find(query_sales).to_list()
        validas = [v for v in ventas if not v.anulada]

        ventas_netas = sum((_d(v.total) for v in validas), _CERO)
        anulaciones = sum((_d(v.total) for v in ventas if v.anulada), _CERO)
        descuentos = sum((_d(v.get_total_descuento()) for v in validas), _CERO)
        ventas_brutas = ventas_netas + descuentos

        costo_ventas = _CERO
        for v in validas:
            for item in v.items:
                costo_ventas += _d(item.costo_unitario) * _d(item.cantidad)

        utilidad_bruta = ventas_netas - costo_ventas

        query_gastos = _con_sucursal(
            {
                "tenant_id": tenant_id,
                "fecha": {"$gte": fecha_inicio, "$lte": fecha_fin},
                "subtipo": {"$in": _GASTO_SUBTIPOS},
            },
            sucursal_id,
        )
        gastos = await CajaMovimiento.find(query_gastos).to_list()
        # Un gasto revertido se registra con el mismo subtipo y signo opuesto.
        gastos_operativos = sum((-_signo_caja(g) for g in gastos), _CERO)

        utilidad_operativa = utilidad_bruta - gastos_operativos

        return {
            "ventas_brutas": _f(ventas_brutas),
            "descuentos": _f(descuentos),
            "anulaciones": _f(anulaciones),
            "ventas_netas": _f(ventas_netas),
            "costo_ventas": _f(costo_ventas),
            "utilidad_bruta": _f(utilidad_bruta),
            "gastos_operativos": _f(gastos_operativos),
            "utilidad_operativa": _f(utilidad_operativa),
            "utilidad_neta": _f(utilidad_operativa),
        }

    @staticmethod
    async def _valor_inventario(tenant_id: str, sucursal_id: str | None) -> Decimal:
        inventarios = await Inventario.find(_con_sucursal({"tenant_id": tenant_id}, sucursal_id)).to_list()
        ids = {inv.producto_id for inv in inventarios if inv.producto_id and ObjectId.is_valid(inv.producto_id)}
        if not ids:
            return _CERO
        productos = await Product.find(
            {"_id": {"$in": [ObjectId(i) for i in ids]}, "tenant_id": tenant_id}
        ).to_list()
        costo_por_id = {str(p.id): _d(p.costo_producto) for p in productos}
        total = _CERO
        for inv in inventarios:
            cantidad = _d(inv.cantidad)
            if cantidad > 0:
                total += cantidad * costo_por_id.get(inv.producto_id, _CERO)
        return total

    @staticmethod
    async def get_balance_general(
        tenant_id: str,
        fecha_corte: datetime,
        sucursal_id: str | None = None,
    ) -> dict[str, Any]:
        valor_inventario = await ContabilidadReportesService._valor_inventario(tenant_id, sucursal_id)

        deudas = await Deuda.find(
            _con_sucursal(
                {"tenant_id": tenant_id, "estado": {"$nin": ["PAGADA", "ANULADA"]}},
                sucursal_id,
            )
        ).to_list()
        cuentas_cobrar = sum((_d(d.saldo_pendiente) for d in deudas), _CERO)

        movimientos = await CajaMovimiento.find(
            _con_sucursal(
                {
                    "tenant_id": tenant_id,
                    "fecha": {"$lte": fecha_corte},
                    "subtipo": {"$nin": _NO_SON_FLUJO},
                },
                sucursal_id,
            )
        ).to_list()
        efectivo = sum((_signo_caja(m) for m in movimientos), _CERO)

        total_activos = valor_inventario + cuentas_cobrar + efectivo

        cxp_docs = await CuentaPorPagar.find(
            _con_sucursal(
                {"tenant_id": tenant_id, "estado": {"$nin": ["PAGADO", "CANCELADO"]}},
                sucursal_id,
            )
        ).to_list()
        cuentas_pagar = sum((_d(c.saldo_pendiente) for c in cxp_docs), _CERO)
        total_pasivos = cuentas_pagar

        capital = _CERO
        resultados_acumulados = total_activos - total_pasivos - capital

        return {
            "activos": {
                "efectivo": _f(efectivo),
                "inventario": _f(valor_inventario),
                "cuentas_cobrar": _f(cuentas_cobrar),
                "total": _f(total_activos),
            },
            "pasivos": {"cuentas_pagar": _f(cuentas_pagar), "total": _f(total_pasivos)},
            "patrimonio": {
                "capital": _f(capital),
                "resultados_acumulados": _f(resultados_acumulados),
                "total": _f(capital + resultados_acumulados),
            },
            "advertencia": (
                "Balance operativo: el patrimonio se calcula por diferencia. "
                "El balance derivado del libro mayor llega en la Fase 2."
            ),
        }

    @staticmethod
    async def get_flujo_efectivo(
        tenant_id: str,
        fecha_inicio: datetime,
        fecha_fin: datetime,
        sucursal_id: str | None = None,
    ) -> dict[str, Any]:
        rango = {"$gte": fecha_inicio, "$lte": fecha_fin}

        ventas = await Sale.find(
            _con_sucursal({"tenant_id": tenant_id, "created_at": rango, "anulada": False}, sucursal_id)
        ).to_list()
        # Solo lo efectivamente cobrado; la parte a crédito entra cuando se abona.
        cobros_ventas = sum((sum((_d(p.monto) for p in v.pagos), _CERO) for v in ventas), _CERO)

        creditos = await TransaccionCredito.find(
            _con_sucursal(
                {
                    "tenant_id": tenant_id,
                    "created_at": rango,
                    "tipo": "ABONO",
                    "anulada": {"$ne": True},
                    "sale_id": None,  # excluye reversos de ventas anuladas: no son cobros
                },
                sucursal_id,
            )
        ).to_list()
        cobros_creditos = sum((_d(c.monto) for c in creditos), _CERO)

        gastos = await CajaMovimiento.find(
            _con_sucursal({"tenant_id": tenant_id, "fecha": rango, "subtipo": {"$in": _GASTO_SUBTIPOS}}, sucursal_id)
        ).to_list()
        gastos_operativos = sum((-_signo_caja(g) for g in gastos), _CERO)

        compras = await PurchaseReception.find(
            _con_sucursal(
                {"tenant_id": tenant_id, "fecha_recepcion": rango, "estado_pago": "PAGADO"},
                sucursal_id,
            )
        ).to_list()
        pagos_proveedores = sum((_d(c.total_real) for c in compras), _CERO)

        flujo_neto = cobros_ventas + cobros_creditos - gastos_operativos - pagos_proveedores

        return {
            "operativas": {
                "cobros_ventas": _f(cobros_ventas),
                "cobros_creditos": _f(cobros_creditos),
                "pagos_proveedores": _f(pagos_proveedores),
                "gastos_operativos": _f(gastos_operativos),
                "flujo_neto": _f(flujo_neto),
            },
            "inversion": {"total": 0.0},
            "financiamiento": {"total": 0.0},
            "variacion_neta": _f(flujo_neto),
        }
