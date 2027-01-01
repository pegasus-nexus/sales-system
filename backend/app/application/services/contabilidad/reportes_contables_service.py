"""Reportes contables desde el libro mayor (Fase 2).

Fuente única: `mayor_movimientos`. Los asientos anteriores al núcleo contable
("legado") no tienen movimientos en el mayor y por eso no figuran aquí; los
reportes operativos siguen disponibles para esos periodos.
"""
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from app.application.services.contabilidad import estados_financieros as ef
from app.application.services.contabilidad.borrador import RecursoNoEncontrado
from app.domain.models.contabilidad import CuentaContable
from app.domain.repositories.contabilidad_repository import (
    AsientoContableRepository,
    CuentaContableRepository,
)
from app.utils.date_utils import BOLIVIA_TZ

CERO = Decimal("0.00")
MAX_POR_PAGINA = 500


def inicio_dia(d: date) -> datetime:
    """00:00 de La Paz (aware: Mongo lo compara en UTC)."""
    return datetime.combine(d, time.min, tzinfo=BOLIVIA_TZ)


def fin_dia(d: date) -> datetime:
    """23:59:59.999 de La Paz (Mongo guarda milisegundos)."""
    return datetime.combine(d, time(23, 59, 59, 999000), tzinfo=BOLIVIA_TZ)


class ReportesContablesService:
    def __init__(self, cuentas: CuentaContableRepository, asientos: AsientoContableRepository):
        self._cuentas = cuentas
        self._asientos = asientos

    async def _plan(self, tenant_id: str) -> list[CuentaContable]:
        return await self._cuentas.listar(tenant_id, incluir_inactivas=True)

    async def _movs(
        self, tenant_id: str, desde: date | None, hasta: date | None, sucursal_id: str | None
    ) -> ef.Movimientos:
        return await self._asientos.saldos_por_cuenta(
            tenant_id,
            hasta=fin_dia(hasta) if hasta else None,
            sucursal_id=sucursal_id,
            desde=inicio_dia(desde) if desde else None,
        )

    # ── Sumas y saldos ──────────────────────────────────────────────────────
    async def sumas_y_saldos(
        self, tenant_id: str, desde: date | None, hasta: date | None, sucursal_id: str | None = None
    ) -> ef.SumasYSaldos:
        cuentas = await self._plan(tenant_id)
        return ef.sumas_y_saldos(cuentas, await self._movs(tenant_id, desde, hasta, sucursal_id))

    # ── Estado de resultados ────────────────────────────────────────────────
    async def estado_resultados(
        self, tenant_id: str, desde: date, hasta: date, sucursal_id: str | None = None
    ) -> ef.EstadoResultados:
        cuentas = await self._plan(tenant_id)
        return ef.estado_resultados(cuentas, await self._movs(tenant_id, desde, hasta, sucursal_id))

    # ── Balance general ─────────────────────────────────────────────────────
    async def balance_general(
        self, tenant_id: str, corte: date, sucursal_id: str | None = None
    ) -> ef.BalanceGeneral:
        cuentas = await self._plan(tenant_id)
        al_corte = await self._movs(tenant_id, None, corte, sucursal_id)
        gestion = await self._movs(tenant_id, date(corte.year, 1, 1), corte, sucursal_id)
        return ef.balance_general(cuentas, al_corte, gestion)

    # ── Libro mayor de una cuenta ───────────────────────────────────────────
    async def libro_mayor(
        self,
        tenant_id: str,
        cuenta_id: str,
        desde: date | None,
        hasta: date | None,
        sucursal_id: str | None = None,
        page: int = 1,
        limit: int = 100,
    ) -> dict:
        """Movimientos con saldo acumulado. Una cuenta de grupo incluye a sus subcuentas."""
        plan = await self._plan(tenant_id)
        cuenta = next((c for c in plan if str(c.id) == cuenta_id), None)
        if cuenta is None:
            raise RecursoNoEncontrado("Cuenta no encontrada.")
        ids = [str(c.id) for c in plan if c.codigo == cuenta.codigo or c.codigo.startswith(cuenta.codigo + ".")]
        signo = ef.signo_mayor(cuenta)
        limit = max(1, min(limit, MAX_POR_PAGINA))
        skip = (max(page, 1) - 1) * limit

        saldo_inicial = CERO
        if desde:
            previos = await self._asientos.saldos_por_cuenta(
                tenant_id, hasta=inicio_dia(desde) - timedelta(milliseconds=1), sucursal_id=sucursal_id,
                cuenta_ids=ids,
            )
            d = sum((previos[i][0] for i in ids if i in previos), CERO)
            h = sum((previos[i][1] for i in ids if i in previos), CERO)
            saldo_inicial = signo * (d - h)

        rango = (inicio_dia(desde) if desde else None, fin_dia(hasta) if hasta else None)
        movimientos, total = await self._asientos.movimientos_mayor(
            tenant_id, ids, rango[0], rango[1], sucursal_id, skip, limit
        )
        arr_d, arr_h = await self._asientos.suma_primeros_movimientos(
            tenant_id, ids, rango[0], rango[1], sucursal_id, skip
        )
        saldo = saldo_inicial + signo * (arr_d - arr_h)
        filas = []
        for m in movimientos:
            saldo += signo * (m.debe - m.haber)
            filas.append({
                "fecha": m.fecha,
                "asiento_id": m.asiento_id,
                "asiento_codigo": m.asiento_codigo,
                "cuenta_codigo": m.cuenta_codigo,
                "descripcion": m.descripcion,
                "referencia_tipo": m.referencia_tipo,
                "referencia_id": m.referencia_id,
                "sucursal_id": m.sucursal_id,
                "tercero_id": m.tercero_id,
                "debe": m.debe,
                "haber": m.haber,
                "saldo": saldo.quantize(CERO),
            })

        en_rango = await self._asientos.saldos_por_cuenta(
            tenant_id, hasta=rango[1], sucursal_id=sucursal_id, desde=rango[0], cuenta_ids=ids,
        )
        tot_d = sum((en_rango[i][0] for i in ids if i in en_rango), CERO)
        tot_h = sum((en_rango[i][1] for i in ids if i in en_rango), CERO)
        return {
            "cuenta": {
                "id": str(cuenta.id), "codigo": cuenta.codigo, "nombre": cuenta.nombre,
                "tipo": cuenta.tipo, "naturaleza": cuenta.naturaleza, "es_detalle": cuenta.es_cuenta_de_detalle,
            },
            "saldo_inicial": saldo_inicial.quantize(CERO),
            "total_debe": tot_d.quantize(CERO),
            "total_haber": tot_h.quantize(CERO),
            "saldo_final": (saldo_inicial + signo * (tot_d - tot_h)).quantize(CERO),
            "movimientos": filas,
            "total": total,
            "page": max(page, 1),
            "pages": max(1, -(-total // limit)),
        }
