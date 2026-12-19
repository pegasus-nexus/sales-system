"""Cuentas por pagar a proveedores: consulta y pagos (Fase 3b del módulo contable).

Cada pago corre en una transacción: actualiza la cuenta, deja el egreso en la
caja abierta (si es en efectivo) y publica el asiento Debe CxP / Haber caja o
banco. Si el asiento falla, el pago no queda registrado (modo estricto).
"""
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from beanie import PydanticObjectId
from fastapi import HTTPException

from app.application.services.contabilidad.borrador import CERO, redondear
from app.application.services.contabilidad.reglas import METODOS_PAGO_PROVEEDOR
from app.domain.models.base import DecimalMoney
from app.domain.models.caja import (
    CajaMovimiento,
    CajaSesion,
    EstadoSesion,
    SubtipoMovimiento,
)
from app.domain.models.compra import PurchaseReception
from app.domain.models.cuenta_por_pagar import (
    CuentaPorPagar,
    EstadoCuentaPorPagar,
    TransaccionPagoProveedor,
)
from app.infrastructure.db import get_client
from app.utils.errors import reintentar_transitorio
from app.utils.sucursal_scope import es_global, exigir_sucursal

_ESTADOS_CERRADOS = {EstadoCuentaPorPagar.PAGADO, EstadoCuentaPorPagar.CANCELADO}
_MONTO_MAXIMO = Decimal("100000000")


def _oid(valor: str) -> PydanticObjectId:
    try:
        return PydanticObjectId(valor)
    except Exception as e:
        raise HTTPException(status_code=404, detail="Cuenta por pagar no encontrada") from e


def _monto_valido(monto) -> Decimal:
    try:
        valor = Decimal(str(monto))
    except (InvalidOperation, ValueError) as e:
        raise HTTPException(status_code=400, detail="Monto inválido") from e
    if not valor.is_finite():
        raise HTTPException(status_code=400, detail="Monto inválido")
    valor = redondear(valor)
    if valor <= CERO or valor > _MONTO_MAXIMO:
        raise HTTPException(status_code=400, detail="El monto debe ser mayor a cero")
    return valor


def _nombre(user) -> str:
    return getattr(user, "full_name", None) or getattr(user, "username", None) or "Usuario"


class CuentasPorPagarService:
    @staticmethod
    async def listar(
        tenant_id: str, user, *, sucursal_id: str | None = None, estado: str | None = None,
        proveedor_id: str | None = None, limit: int = 200,
    ) -> list[CuentaPorPagar]:
        filtro: dict = {"tenant_id": tenant_id}
        if not es_global(user):
            # Roles de sucursal solo ven las deudas de su propia sucursal.
            sucursal_id = getattr(user, "sucursal_id", None) or "__ninguna__"
        if sucursal_id:
            filtro["sucursal_id"] = sucursal_id
        if estado == "ABIERTAS":
            filtro["estado"] = {"$in": [EstadoCuentaPorPagar.PENDIENTE.value, EstadoCuentaPorPagar.PARCIAL.value]}
        elif estado:
            filtro["estado"] = estado
        if proveedor_id:
            filtro["proveedor_id"] = proveedor_id
        return await CuentaPorPagar.find(filtro).sort("fecha_vencimiento", "-created_at").limit(limit).to_list()

    @staticmethod
    async def registrar_pago(
        tenant_id: str, cxp_id: str, *, monto, metodo: str, referencia: str | None, user,
    ) -> CuentaPorPagar:
        metodo = str(metodo or "").upper().strip()
        if metodo not in METODOS_PAGO_PROVEEDOR:
            raise HTTPException(status_code=400, detail=f"Método de pago no permitido: {metodo or '—'}")
        valor = _monto_valido(monto)
        referencia = (referencia or "").strip()[:120] or None
        oid = _oid(cxp_id)
        return await reintentar_transitorio(
            lambda: CuentasPorPagarService._pagar_una_vez(tenant_id, oid, valor, metodo, referencia, user),
            "pago_proveedor",
        )

    @staticmethod
    async def _pagar_una_vez(tenant_id, oid, valor: Decimal, metodo: str, referencia, user) -> CuentaPorPagar:
        from app.application.services.contabilidad.integracion import (
            ContabilidadIntegracion,
        )

        async with await get_client().start_session() as session:
            async with session.start_transaction():
                cxp = await CuentaPorPagar.find_one({"_id": oid, "tenant_id": tenant_id}, session=session)
                if not cxp:
                    raise HTTPException(status_code=404, detail="Cuenta por pagar no encontrada")
                await exigir_sucursal(user, cxp.sucursal_id)
                if cxp.estado in _ESTADOS_CERRADOS:
                    raise HTTPException(status_code=409, detail=f"La cuenta ya está {cxp.estado.value.lower()}")
                saldo = redondear(cxp.saldo_pendiente)
                if valor > saldo:
                    raise HTTPException(status_code=400, detail=f"El pago ({valor}) supera el saldo pendiente ({saldo})")

                ahora = datetime.now(UTC)
                pago = TransaccionPagoProveedor(
                    fecha_pago=ahora, monto=DecimalMoney(str(valor)), metodo_pago=metodo,
                    referencia=referencia, registrado_por=str(user.id),
                )
                nuevo_saldo = saldo - valor
                cxp.pagos.append(pago)
                cxp.monto_pagado = DecimalMoney(str(redondear(cxp.monto_pagado) + valor))
                cxp.saldo_pendiente = DecimalMoney(str(nuevo_saldo))
                cxp.estado = EstadoCuentaPorPagar.PAGADO if nuevo_saldo == CERO else EstadoCuentaPorPagar.PARCIAL
                cxp.updated_at = ahora
                # Dos pagos simultáneos escriben el mismo documento: la transacción
                # perdedora recibe WriteConflict y se reintenta leyendo el saldo nuevo.
                await cxp.save(session=session)

                await PurchaseReception.get_pymongo_collection().update_one(
                    {"_id": _oid_o_none(cxp.purchase_reception_id), "tenant_id": tenant_id},
                    {"$set": {"estado_pago": "PAGADO" if nuevo_saldo == CERO else "PARCIAL"}},
                    session=session,
                )

                if metodo == "EFECTIVO":
                    sesion = await CajaSesion.find_one(
                        CajaSesion.tenant_id == tenant_id,
                        CajaSesion.sucursal_id == cxp.sucursal_id,
                        CajaSesion.estado == EstadoSesion.ABIERTA,
                        session=session,
                    )
                    if not sesion:
                        # Sin caja abierta el asiento bajaría el efectivo y el arqueo no se enteraría.
                        raise HTTPException(
                            status_code=409,
                            detail="No hay caja abierta en la sucursal: ábrela o paga por transferencia/QR.",
                        )
                    # El asiento lo publica el pago; este movimiento solo cuadra el arqueo.
                    await CajaMovimiento(
                        tenant_id=tenant_id, sucursal_id=cxp.sucursal_id, sesion_id=str(sesion.id),
                        cajero_id=str(user.id), cajero_name=_nombre(user),
                        subtipo=SubtipoMovimiento.EGRESO_COMPRA, tipo="EGRESO", monto=DecimalMoney(str(valor)),
                        descripcion=f"Pago a proveedor {cxp.proveedor_nombre} (Doc {cxp.numero_documento})",
                        referencia_id=str(cxp.id), fecha=ahora,
                    ).insert(session=session)

                await ContabilidadIntegracion.registrar_pago_proveedor(cxp, pago, user, session)
                return cxp


def _oid_o_none(valor: str):
    try:
        return PydanticObjectId(valor)
    except Exception:
        return None
