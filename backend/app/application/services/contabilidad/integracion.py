"""Fachada que usan los módulos operativos (ventas, caja, créditos, compras).

Cada método corre en la `session` de la operación: si el asiento no se puede
publicar, se lanza HTTPException(422) y la transacción completa se aborta
(modo estricto, decisión del 2026-12-18). Nunca se traga un error.
"""
import logging
from datetime import UTC, datetime

from fastapi import HTTPException

from app.application.services.contabilidad import reglas
from app.application.services.contabilidad.borrador import (
    AsientoBorrador,
    ContabilidadError,
    redondear,
)
from app.application.services.contabilidad.fabrica import (
    posting_service,
    repositorio_asientos,
)
from app.domain.models.contabilidad import AsientoContable, EstadoCobroQR

logger = logging.getLogger("ContabilidadIntegracion")


def _usuario(user) -> tuple[str | None, str | None]:
    if user is None:
        return None, "SISTEMA"
    return str(user.id), (getattr(user, "full_name", None) or getattr(user, "username", None))


async def _publicar(tenant_id: str, borrador: AsientoBorrador, user, session) -> AsientoContable | None:
    if not borrador.lineas:
        return None  # operación sin importe (p.ej. venta en cero): no hay hecho contable
    uid, nombre = _usuario(user)
    try:
        return await posting_service().publicar(tenant_id, borrador, uid, nombre, session=session)
    except ContabilidadError as e:
        logger.warning("Asiento rechazado (%s %s): %s", borrador.referencia_tipo, borrador.referencia_id, e)
        raise HTTPException(status_code=422, detail=f"Contabilidad: {e}") from e


async def _revertir_por_clave(tenant_id: str, clave: str, motivo: str, user, session) -> AsientoContable | None:
    original = await repositorio_asientos().por_clave(tenant_id, clave, session=session)
    if not original:
        # Operación anterior a la Fase 1 (sin asiento): no hay nada que revertir.
        logger.info("Sin asiento para %s; reversa omitida.", clave)
        return None
    uid, nombre = _usuario(user)
    try:
        return await posting_service().revertir(tenant_id, original, motivo, uid, nombre, session=session)
    except ContabilidadError as e:
        raise HTTPException(status_code=422, detail=f"Contabilidad: {e}") from e


async def _revertir_vigente(
    tenant_id: str, referencia_tipo: str, referencia_id: str, motivo: str, user, session
) -> AsientoContable | None:
    vigentes = await repositorio_asientos().vigentes_por_referencia(
        tenant_id, referencia_tipo, referencia_id, session=session
    )
    if not vigentes:
        logger.info("Sin asiento vigente para %s %s; reversa omitida.", referencia_tipo, referencia_id)
        return None
    uid, nombre = _usuario(user)
    try:
        return await posting_service().revertir(tenant_id, vigentes[0], motivo, uid, nombre, session=session)
    except ContabilidadError as e:
        raise HTTPException(status_code=422, detail=f"Contabilidad: {e}") from e


async def _deuda_en_apertura(cxp, session) -> bool:
    """La deuda es anterior al libro pero entró con el asiento de apertura: sus pagos sí se contabilizan."""
    aperturas = await repositorio_asientos().vigentes_por_referencia(cxp.tenant_id, "APERTURA", session=session)
    return any(
        ln.tercero_tipo == "PROVEEDOR" and ln.tercero_id == cxp.proveedor_id and ln.haber > 0
        for a in aperturas for ln in a.lineas
    )


async def publicar_confirmacion_qr(
    tenant_id: str, origen: AsientoContable, recibido, banco: str, referencia: str, user, session
) -> AsientoContable:
    """Asiento de confirmación + seguimiento del cobro, en la misma transacción."""
    repo = repositorio_asientos()
    n = await repo.contar_por_referencia(tenant_id, "CONFIRMACION_QR", str(origen.id), session=session)
    ahora = datetime.now(UTC)
    borrador = reglas.asiento_confirmacion_qr(
        origen, recibido, banco, referencia, f"CONFIRMACION_QR:{origen.id}:{n + 1}", ahora
    )
    asiento = await _publicar(tenant_id, borrador, user, session)
    cobro = origen.cobro_qr.model_copy(update={
        "estado": EstadoCobroQR.CONFIRMADO, "monto_recibido": redondear(recibido), "banco": banco,
        "referencia": referencia, "confirmado_at": ahora, "confirmado_por": _usuario(user)[1],
        "asiento_confirmacion_id": str(asiento.id),
    })
    if not await repo.actualizar_cobro_qr(
        tenant_id, str(origen.id), cobro, estado_actual=EstadoCobroQR.PENDIENTE, session=session
    ):
        raise HTTPException(status_code=409, detail="Este cobro ya fue confirmado o anulado.")
    return asiento


class ContabilidadIntegracion:
    @staticmethod
    async def registrar_venta(sale, user, session) -> AsientoContable | None:
        return await _publicar(sale.tenant_id, reglas.asiento_venta(sale), user, session)

    @staticmethod
    async def revertir_venta(sale, motivo: str, user, session) -> AsientoContable | None:
        # Por referencia y no por clave: si a la venta se le cambió la fecha, su asiento
        # vigente ya no es el primero.
        return await _revertir_vigente(sale.tenant_id, "VENTA", str(sale.id), f"Anulación de venta ({motivo})", user, session)

    @staticmethod
    async def refechar_venta(sale, user, session) -> AsientoContable | None:
        """La venta cambió de fecha: revierte su asiento en la fecha vieja y lo registra en la nueva.

        Con cualquiera de las dos fechas en un periodo cerrado se rechaza todo el cambio.
        """
        repo = repositorio_asientos()
        vigentes = await repo.vigentes_por_referencia(sale.tenant_id, "VENTA", str(sale.id), session=session)
        if not vigentes:
            logger.info("Venta %s sin asiento; cambio de fecha no contabilizado.", sale.id)
            return None
        anterior, cobro = vigentes[0], vigentes[0].cobro_qr
        uid, nombre = _usuario(user)
        servicio = posting_service()
        try:
            await servicio.exigir_periodo_abierto(sale.tenant_id, anterior.fecha, session)
            await servicio.revertir(
                sale.tenant_id, anterior, "Cambio de fecha de la venta", uid, nombre, fecha=anterior.fecha, session=session
            )
        except ContabilidadError as e:
            raise HTTPException(status_code=422, detail=f"Contabilidad: {e}") from e
        borrador = reglas.asiento_venta(sale)
        n = await repo.contar_por_referencia(sale.tenant_id, "VENTA", str(sale.id), session=session)
        borrador.clave_idempotencia = f"VENTA:{sale.id}:F{n}"
        nuevo = await _publicar(sale.tenant_id, borrador, user, session)
        if nuevo and cobro and cobro.estado == EstadoCobroQR.CONFIRMADO:
            # El dinero sigue en el banco: la confirmación se conserva sobre el asiento nuevo.
            await publicar_confirmacion_qr(
                sale.tenant_id, nuevo, cobro.monto_recibido, cobro.banco or "", cobro.referencia or "", user, session,
            )
        return nuevo

    @staticmethod
    async def registrar_arqueo(sesion, diferencia, user, session) -> AsientoContable | None:
        return await _publicar(sesion.tenant_id, reglas.asiento_arqueo(sesion, diferencia), user, session)

    @staticmethod
    async def registrar_movimiento_caja(mov, user, session, metodo: str = "EFECTIVO") -> AsientoContable | None:
        return await _publicar(mov.tenant_id, reglas.asiento_movimiento_caja(mov, metodo), user, session)

    @staticmethod
    async def registrar_abono(transaccion, cliente_id: str | None, user, session) -> AsientoContable | None:
        return await _publicar(transaccion.tenant_id, reglas.asiento_abono_cliente(transaccion, cliente_id), user, session)

    @staticmethod
    async def revertir_abono(transaccion, motivo: str, user, session) -> AsientoContable | None:
        return await _revertir_por_clave(transaccion.tenant_id, f"ABONO:{transaccion.id}", f"Anulación de abono ({motivo})", user, session)

    @staticmethod
    async def registrar_recepcion_compra(reception, user, session) -> AsientoContable | None:
        return await _publicar(reception.tenant_id, reglas.asiento_recepcion_compra(reception), user, session)

    # ── Inventario (Fase 3) ────────────────────────────────────────────────
    @staticmethod
    async def registrar_ajuste_inventario(
        tenant_id: str, *, fecha, sucursal_id: str | None, faltante, sobrante, descripcion: str,
        referencia_tipo: str, referencia_id: str, user, session,
    ) -> AsientoContable | None:
        borrador = reglas.asiento_ajuste_inventario(
            fecha=fecha, sucursal_id=sucursal_id, faltante=faltante, sobrante=sobrante,
            descripcion=descripcion, referencia_tipo=referencia_tipo, referencia_id=referencia_id,
        )
        return await _publicar(tenant_id, borrador, user, session)

    @staticmethod
    async def registrar_traslado_despacho(traslado, user, session) -> AsientoContable | None:
        return await _publicar(
            traslado.tenant_id, reglas.asiento_traslado_despacho(traslado, traslado.valor_total_enviado), user, session
        )

    @staticmethod
    async def registrar_traslado_recepcion(traslado, user, session) -> AsientoContable | None:
        # Un traslado despachado antes de la Fase 3 no tiene asiento de salida:
        # acreditar tránsito sin haberlo debitado lo dejaría negativo.
        despacho = await repositorio_asientos().por_clave(traslado.tenant_id, f"TRASLADO:{traslado.id}", session=session)
        if not despacho:
            logger.info("Traslado %s sin asiento de despacho; recepción no contabilizada.", traslado.id)
            return None
        # Mismo redondeo que el despacho: el tránsito debe quedar exactamente en cero.
        enviado = redondear(traslado.valor_total_enviado)
        recibido = redondear(traslado.valor_total_recibido)
        faltante = enviado - recibido
        borrador = reglas.asiento_traslado_recepcion(traslado, recibido, faltante, traslado.completado_at)
        return await _publicar(traslado.tenant_id, borrador, user, session)

    @staticmethod
    async def revertir_traslado(traslado, user, session) -> AsientoContable | None:
        return await _revertir_por_clave(
            traslado.tenant_id, f"TRASLADO:{traslado.id}", "Cancelación de traslado", user, session
        )

    # ── Pedidos internos (Fase 3b) ─────────────────────────────────────────
    @staticmethod
    async def registrar_pedido_despacho(pedido, user, session) -> AsientoContable | None:
        valor = redondear(pedido.valor_costo_enviado or 0)
        return await _publicar(
            pedido.tenant_id, reglas.asiento_pedido_despacho(pedido, valor, pedido.despachado_at), user, session
        )

    @staticmethod
    async def registrar_pedido_recepcion(pedido, recibido_costo, user, session) -> AsientoContable | None:
        # Pedido despachado antes de la Fase 3b: sin asiento de salida no hay tránsito que cerrar.
        despacho = await repositorio_asientos().por_clave(pedido.tenant_id, f"PEDIDO_INTERNO:{pedido.id}", session=session)
        if not despacho:
            logger.info("Pedido %s sin asiento de despacho; recepción no contabilizada.", pedido.id)
            return None
        enviado = redondear(pedido.valor_costo_enviado or 0)
        recibido = redondear(recibido_costo)
        borrador = reglas.asiento_pedido_recepcion(pedido, recibido, enviado - recibido, pedido.recibido_at)
        return await _publicar(pedido.tenant_id, borrador, user, session)

    # ── Proveedores (Fase 3b) ──────────────────────────────────────────────
    @staticmethod
    async def registrar_pago_proveedor(cxp, pago, user, session) -> AsientoContable | None:
        # Una deuda anterior a la Fase 1 o de un ingreso histórico nunca se acreditó en
        # CxP: debitarla la dejaría con saldo deudor. Esa deuda entra al libro con el
        # asiento de apertura del contador; aquí solo se registra el pago operativo.
        compra = await repositorio_asientos().por_clave(
            cxp.tenant_id, f"COMPRA:{cxp.purchase_reception_id}", session=session
        )
        if not compra and not await _deuda_en_apertura(cxp, session):
            logger.info("CxP %s sin asiento de compra; pago no contabilizado.", cxp.id)
            return None
        return await _publicar(cxp.tenant_id, reglas.asiento_pago_proveedor(cxp, pago), user, session)

    @staticmethod
    async def revertir_compra(reception, motivo: str, user, session) -> AsientoContable | None:
        return await _revertir_por_clave(
            reception.tenant_id, f"COMPRA:{reception.id}", f"Anulación de compra ({motivo})", user, session
        )

    # ── Momentos Taboada (Fase 3b) ─────────────────────────────────────────
    @staticmethod
    async def registrar_copago_canje(canje, user, session) -> AsientoContable | None:
        return await _publicar(canje.tenant_id, reglas.asiento_copago_canje(canje), user, session)

    @staticmethod
    async def registrar_egreso_fondo_promocion(mov, user, session) -> AsientoContable | None:
        return await _publicar(mov.tenant_id, reglas.asiento_egreso_fondo_promocion(mov), user, session)

    # ── Planes prepagados (Fase 3b) ────────────────────────────────────────
    @staticmethod
    async def registrar_diferimiento_plan(plan, valor, sucursal_id, user, session) -> AsientoContable | None:
        borrador = reglas.asiento_diferimiento_plan(plan, valor, sucursal_id, plan.fecha_inicio)
        return await _publicar(plan.tenant_id, borrador, user, session)

    @staticmethod
    async def registrar_consumo_plan(plan, schedule_id, monto, fecha, user, session) -> AsientoContable | None:
        borrador = reglas.asiento_consumo_plan(plan, schedule_id, monto, plan.sucursal_id, fecha)
        return await _publicar(plan.tenant_id, borrador, user, session)

    @staticmethod
    async def revertir_diferimiento_plan(plan, motivo: str, user, session) -> AsientoContable | None:
        return await _revertir_por_clave(
            plan.tenant_id, f"PLAN_DIFERIDO:{plan.id}", f"Anulación de plan ({motivo})", user, session
        )
