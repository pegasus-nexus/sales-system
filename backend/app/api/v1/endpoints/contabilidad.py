"""Endpoints del módulo contable.

Acceso: solo administración de la matriz (ADMIN_MATRIZ) y SUPERADMIN. El
cajero nunca toca contabilidad (segregación de funciones). Los roles
Contador/Auditor dedicados llegan en la Fase 4.
"""
import math
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query

from app.application.services.contabilidad.borrador import (
    ContabilidadError,
    LineaBorrador,
    PermisoContableError,
    RecursoNoEncontrado,
)
from app.application.services.contabilidad.plan_cuentas_service import fin_de_dia_bolivia
from app.application.services.contabilidad.fabrica import (
    libro_diario_service,
    plan_cuentas_service,
)
from app.application.services.contabilidad_reportes_service import (
    ContabilidadReportesService,
)
from app.domain.models.contabilidad import TipoDiario
from app.domain.models.user import User, UserRole
from app.domain.repositories.contabilidad_repository import FiltroAsientos
from app.domain.schemas.contabilidad import (
    AsientoManualIn,
    AsientoOut,
    AsientosPaginaOut,
    ConfigIn,
    ConfigOut,
    CuentaIn,
    CuentaOut,
    CuentaUpdateIn,
    ReversaIn,
    SaldoCuentaOut,
)
from app.infrastructure.auth import get_current_active_user

router = APIRouter()

_ROLES_CONTABLES = {UserRole.SUPERADMIN, UserRole.ADMIN_MATRIZ}


def require_contabilidad(current_user: User = Depends(get_current_active_user)) -> User:
    if current_user.role not in _ROLES_CONTABLES:
        raise HTTPException(status_code=403, detail="No tienes acceso al módulo de contabilidad.")
    if not current_user.tenant_id:
        raise HTTPException(status_code=400, detail="El usuario no pertenece a una empresa.")
    return current_user


def _nombre(u: User) -> str:
    return u.full_name or u.username


def _error(e: Exception) -> HTTPException:
    if isinstance(e, RecursoNoEncontrado):
        return HTTPException(status_code=404, detail=str(e))
    if isinstance(e, PermisoContableError):
        return HTTPException(status_code=403, detail=str(e))
    return HTTPException(status_code=422, detail=str(e))


# ── Plan de cuentas ──────────────────────────────────────────────────────────

@router.get("/plan-cuentas", response_model=list[CuentaOut])
async def get_plan_cuentas(current_user: User = Depends(require_contabilidad)):
    svc = plan_cuentas_service()
    await svc.asegurar_plan(current_user.tenant_id)
    return [CuentaOut.de(c) for c in await svc.listar(current_user.tenant_id)]


@router.post("/plan-cuentas/seed", response_model=list[CuentaOut])
async def seed_plan_cuentas(current_user: User = Depends(require_contabilidad)):
    """Idempotente: agrega las cuentas base que falten, sin tocar las existentes."""
    return await get_plan_cuentas(current_user)


@router.get("/saldos", response_model=list[SaldoCuentaOut])
async def get_saldos(
    fecha_corte: datetime | None = None,
    sucursal_id: str | None = None,
    current_user: User = Depends(require_contabilidad),
):
    """Saldos por cuenta derivados del libro mayor (fuente única)."""
    cuentas = await plan_cuentas_service().listar(current_user.tenant_id)
    hasta = fin_de_dia_bolivia(fecha_corte) if fecha_corte else None  # el día de corte entra completo
    return await libro_diario_service().saldos(current_user.tenant_id, cuentas, hasta, sucursal_id)


@router.post("/cuentas", response_model=CuentaOut, status_code=201)
async def create_cuenta(data: CuentaIn, current_user: User = Depends(require_contabilidad)):
    try:
        cuenta = await plan_cuentas_service().crear_cuenta(
            current_user.tenant_id, data.codigo, data.nombre, data.tipo,
            data.es_cuenta_de_detalle, data.descripcion, data.naturaleza,
        )
    except (ContabilidadError, RecursoNoEncontrado) as e:
        raise _error(e) from e
    return CuentaOut.de(cuenta)


@router.put("/cuentas/{cuenta_id}", response_model=CuentaOut)
async def update_cuenta(cuenta_id: str, data: CuentaUpdateIn, current_user: User = Depends(require_contabilidad)):
    try:
        cuenta = await plan_cuentas_service().editar_cuenta(
            current_user.tenant_id, cuenta_id, data.nombre, data.descripcion, data.es_cuenta_de_detalle
        )
    except (ContabilidadError, RecursoNoEncontrado) as e:
        raise _error(e) from e
    return CuentaOut.de(cuenta)


# ── Configuración y periodos ─────────────────────────────────────────────────

@router.get("/configuracion", response_model=ConfigOut)
async def get_config(current_user: User = Depends(require_contabilidad)):
    return ConfigOut.de(await plan_cuentas_service().obtener_config(current_user.tenant_id))


@router.put("/configuracion", response_model=ConfigOut)
async def update_config(data: ConfigIn, current_user: User = Depends(require_contabilidad)):
    try:
        config = await plan_cuentas_service().actualizar_config(
            current_user.tenant_id, str(current_user.id), _nombre(current_user),
            puede_reabrir=current_user.role == UserRole.SUPERADMIN,
            cuentas_por_rol=data.cuentas_por_rol,
            fecha_bloqueo=data.fecha_bloqueo,
            quitar_bloqueo=data.quitar_bloqueo,
            motivo=data.motivo,
        )
    except (ContabilidadError, PermisoContableError, RecursoNoEncontrado) as e:
        raise _error(e) from e
    return ConfigOut.de(config)


# ── Libro diario ─────────────────────────────────────────────────────────────

@router.get("/asientos", response_model=AsientosPaginaOut)
async def get_asientos(
    fecha_inicio: datetime | None = None,
    fecha_fin: datetime | None = None,
    referencia_tipo: str | None = None,
    diario: TipoDiario | None = None,
    sucursal_id: str | None = None,
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(require_contabilidad),
):
    filtro = FiltroAsientos(fecha_inicio, fecha_fin, referencia_tipo, diario, sucursal_id)
    items, total = await libro_diario_service().listar(current_user.tenant_id, filtro, page, limit)
    return AsientosPaginaOut(
        items=[AsientoOut.de(a) for a in items],
        total=total,
        page=page,
        pages=max(1, math.ceil(total / limit)),
    )


@router.get("/asientos/{asiento_id}", response_model=AsientoOut)
async def get_asiento(asiento_id: str, current_user: User = Depends(require_contabilidad)):
    try:
        return AsientoOut.de(await libro_diario_service().obtener(current_user.tenant_id, asiento_id))
    except RecursoNoEncontrado as e:
        raise _error(e) from e


@router.post("/asientos", response_model=AsientoOut, status_code=201)
async def create_asiento_manual(data: AsientoManualIn, current_user: User = Depends(require_contabilidad)):
    lineas = [
        LineaBorrador(
            debe=ln.debe, haber=ln.haber, cuenta_codigo=ln.cuenta_codigo.strip(),
            descripcion=ln.descripcion, sucursal_id=ln.sucursal_id,
            tercero_id=ln.tercero_id, tercero_tipo=ln.tercero_tipo,
        )
        for ln in data.lineas
    ]
    try:
        asiento = await libro_diario_service().registrar_manual(
            current_user.tenant_id, data.fecha, data.descripcion, lineas,
            str(current_user.id), _nombre(current_user), data.sucursal_id, data.diario,
        )
    except (ContabilidadError, RecursoNoEncontrado) as e:
        raise _error(e) from e
    return AsientoOut.de(asiento)


@router.post("/asientos/{asiento_id}/revertir", response_model=AsientoOut, status_code=201)
async def revertir_asiento(asiento_id: str, data: ReversaIn, current_user: User = Depends(require_contabilidad)):
    try:
        reversa = await libro_diario_service().revertir(
            current_user.tenant_id, asiento_id, data.motivo,
            str(current_user.id), _nombre(current_user), data.fecha,
        )
    except (ContabilidadError, RecursoNoEncontrado) as e:
        raise _error(e) from e
    return AsientoOut.de(reversa)


@router.get("/integridad")
async def verificar_integridad(
    gestion: int = Query(..., ge=2000, le=2100),
    current_user: User = Depends(require_contabilidad),
):
    """Recalcula la cadena de hashes y la numeración de cada diario de la gestión."""
    return await libro_diario_service().verificar_integridad(current_user.tenant_id, gestion)


# ── Reportes operativos (Fase 0; pasan al mayor en la Fase 2) ────────────────

@router.get("/estado-resultados")
async def get_estado_resultados(
    fecha_inicio: datetime,
    fecha_fin: datetime,
    sucursal_id: str | None = None,
    current_user: User = Depends(require_contabilidad),
):
    return await ContabilidadReportesService.get_estado_resultados(
        current_user.tenant_id, fecha_inicio, fecha_fin, sucursal_id
    )


@router.get("/balance-general")
async def get_balance_general(
    fecha_corte: datetime,
    sucursal_id: str | None = None,
    current_user: User = Depends(require_contabilidad),
):
    return await ContabilidadReportesService.get_balance_general(current_user.tenant_id, fecha_corte, sucursal_id)


@router.get("/flujo-efectivo")
async def get_flujo_efectivo(
    fecha_inicio: datetime,
    fecha_fin: datetime,
    sucursal_id: str | None = None,
    current_user: User = Depends(require_contabilidad),
):
    return await ContabilidadReportesService.get_flujo_efectivo(
        current_user.tenant_id, fecha_inicio, fecha_fin, sucursal_id
    )
