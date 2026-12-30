"""Libros auxiliares: cuánto debe cada cliente y cuánto se le debe a cada proveedor."""
from datetime import UTC, datetime
from decimal import Decimal

from app.application.services.contabilidad.plan_cuentas_service import (
    PlanCuentasService,
)
from app.domain.models.contabilidad import RolContable as R
from app.domain.repositories.contabilidad_repository import CuentaContableRepository

CERO = Decimal("0.00")
TRAMOS = (30, 60, 90)


def _d(v) -> Decimal:
    if v is None:
        return CERO
    return v.to_decimal() if hasattr(v, "to_decimal") else Decimal(str(v))


def tramo(dias: int) -> int:
    """0: hasta 30 días, 1: 31-60, 2: 61-90, 3: más de 90."""
    return next((i for i, tope in enumerate(TRAMOS) if dias <= tope), len(TRAMOS))


class AuxiliaresService:
    def __init__(self, plan: PlanCuentasService, cuentas: CuentaContableRepository, control):
        self._plan = plan
        self._cuentas = cuentas
        self._control = control

    async def por_tercero(self, tenant_id: str, clientes: bool) -> dict:
        """Saldo por antigüedad según las deudas abiertas, al lado del saldo del libro."""
        rol = R.CXC_CLIENTES if clientes else R.CXP_PROVEEDORES
        codigo = (await self._plan.obtener_config(tenant_id)).cuentas_por_rol[rol.value]
        ids = [str(c.id) for c in await self._cuentas.listar(tenant_id, incluir_inactivas=True) if c.codigo == codigo]
        libro = await self._control.mayor_agrupado(tenant_id, ids, "tercero_id")
        signo = 1 if clientes else -1
        campo = "cliente_id" if clientes else "proveedor_id"

        nombres: dict[str, str | None] = {}
        if clientes:
            nombres = {str(c.get("cliente_id")): c.get("cliente_nombre") for c in await self._control.cuentas_credito(tenant_id)}
        tramos: dict[str, list[Decimal]] = {}
        ahora = datetime.now(UTC)
        for doc in await self._control.documentos_abiertos(tenant_id, clientes):
            tercero = doc.get(campo)
            if not clientes:
                nombres[tercero] = doc.get("proveedor_nombre")
            emision = doc.get("fecha_emision") or ahora
            emision = emision if emision.tzinfo else emision.replace(tzinfo=UTC)
            fila = tramos.setdefault(tercero, [CERO] * (len(TRAMOS) + 1))
            fila[tramo((ahora - emision).days)] += _d(doc.get("saldo_pendiente"))

        filas = []
        for tercero in set(tramos) | set(libro):
            montos = tramos.get(tercero, [CERO] * (len(TRAMOS) + 1))
            saldo, en_libro = sum(montos, CERO), signo * libro.get(tercero, CERO)
            if saldo == CERO and en_libro == CERO:
                continue
            filas.append({
                "tercero_id": tercero, "nombre": nombres.get(tercero) or "Sin nombre registrado", "tramos": montos,
                "saldo": saldo, "saldo_libro": en_libro, "diferencia": saldo - en_libro,
            })
        filas.sort(key=lambda f: -f["saldo"])
        return {
            "cuenta_codigo": codigo,
            "cuenta_id": ids[0] if ids else None,
            "filas": filas,
            "total": sum((f["saldo"] for f in filas), CERO),
            "total_libro": sum((f["saldo_libro"] for f in filas), CERO),
        }
