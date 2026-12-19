"""Cuentas por pagar a proveedores (Fase 3b del módulo contable)."""

from fastapi import APIRouter, Depends, Query

from app.application.services.cuentas_por_pagar_service import CuentasPorPagarService
from app.domain.models.cuenta_por_pagar import CuentaPorPagar
from app.domain.models.user import User, UserRole
from app.domain.schemas.cuentas_por_pagar import PagoProveedorRequest
from app.infrastructure.auth import require_roles

router = APIRouter()

_ROLES = [UserRole.SUPERADMIN, UserRole.ADMIN_MATRIZ, UserRole.ADMIN_SUCURSAL]


@router.get("", response_model=list[CuentaPorPagar])
async def listar_cuentas_por_pagar(
    sucursal_id: str | None = None,
    estado: str | None = Query(None, pattern="^(ABIERTAS|PENDIENTE|PARCIAL|PAGADO|CANCELADO)$"),
    proveedor_id: str | None = None,
    limit: int = Query(200, ge=1, le=500),
    current_user: User = Depends(require_roles(_ROLES)),
):
    return await CuentasPorPagarService.listar(
        current_user.tenant_id or "", current_user,
        sucursal_id=sucursal_id, estado=estado, proveedor_id=proveedor_id, limit=limit,
    )


@router.post("/{cxp_id}/pagos", response_model=CuentaPorPagar)
async def registrar_pago_proveedor(
    cxp_id: str,
    body: PagoProveedorRequest,
    current_user: User = Depends(require_roles(_ROLES)),
):
    return await CuentasPorPagarService.registrar_pago(
        current_user.tenant_id or "", cxp_id,
        monto=body.monto, metodo=body.metodo, referencia=body.referencia, user=current_user,
    )
