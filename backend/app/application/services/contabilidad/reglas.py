"""Reglas de contabilización: evento de negocio → AsientoBorrador.

Funciones puras (sin I/O): reciben el documento operativo ya construido y
devuelven el borrador. Así cada regla se prueba con unit tests sin base de datos.
Las cuentas se expresan por *rol*; el PostingService las resuelve con la
configuración contable del tenant.
"""
from decimal import Decimal

from app.application.services.contabilidad.borrador import (
    CERO,
    AsientoBorrador,
    ContabilidadError,
    redondear,
)
from app.domain.models.contabilidad import RolContable as R, TipoDiario

# Dinero que ENTRA. Sin integración bancaria, un QR o transferencia solo es una
# promesa hasta que alguien lo ve en la cuenta: espera en QR_POR_CONFIRMAR y la
# confirmación manual lo pasa a BANCO_QR (ver cobros_qr_service).
_ROL_POR_METODO = {
    "EFECTIVO": R.CAJA_EFECTIVO,
    "QR": R.QR_POR_CONFIRMAR,
    "TRANSFERENCIA": R.QR_POR_CONFIRMAR,
    "TARJETA": R.TARJETAS_POR_COBRAR,
}

# Dinero que SALE: lo ordena la empresa, así que baja directo del banco.
_ROL_SALIDA_POR_METODO = {**_ROL_POR_METODO, "QR": R.BANCO_QR, "TRANSFERENCIA": R.BANCO_QR}

_ROL_POR_PAGO_COMPRA = {
    "CONTADO_EFECTIVO": R.CAJA_EFECTIVO,
    "CONTADO_QR": R.BANCO_QR,
    "CONTADO_BANCO": R.BANCO_QR,
    "CREDITO": R.CXP_PROVEEDORES,
    "CONSIGNACION": R.CXP_PROVEEDORES,
}


def _ref(doc_id) -> str:
    return str(doc_id)[-6:].upper()


def rol_por_metodo(metodo: str, *, salida: bool = False) -> R:
    rol = (_ROL_SALIDA_POR_METODO if salida else _ROL_POR_METODO).get(str(metodo).upper().strip())
    if rol is None:
        # Un método nuevo sin mapear no debe contabilizarse como efectivo en silencio.
        raise ContabilidadError(f"Método de pago sin cuenta contable asignada: {metodo}.")
    return rol


def cobros_por_rol(pagos, total: Decimal) -> tuple[dict[R, Decimal], Decimal]:
    """Agrupa los pagos reales por rol y descuenta el cambio entregado.

    Devuelve (cobrado_por_rol, saldo_a_credito). El cambio sale del efectivo;
    si el efectivo no alcanza, del resto de medios en orden.
    """
    por_rol: dict[R, Decimal] = {}
    for p in pagos:
        if str(p.metodo).upper() == "CREDITO":
            continue
        rol = rol_por_metodo(p.metodo)
        por_rol[rol] = por_rol.get(rol, CERO) + redondear(p.monto)

    cobrado = sum(por_rol.values(), CERO)
    cambio = cobrado - total
    if cambio > CERO:
        orden = [R.CAJA_EFECTIVO] + [r for r in por_rol if r != R.CAJA_EFECTIVO]
        for rol in orden:
            if cambio <= CERO:
                break
            disponible = por_rol.get(rol, CERO)
            usar = min(disponible, cambio)
            por_rol[rol] = disponible - usar
            cambio -= usar
        cobrado = sum(por_rol.values(), CERO)

    credito = total - cobrado if total > cobrado else CERO
    return {r: m for r, m in por_rol.items() if m > CERO}, credito


def asiento_venta(sale) -> AsientoBorrador:
    """Venta POS: cobros (+ CxC por la parte a crédito) contra ventas; costo contra inventario.

    `sale.pagos` ya no contiene la parte a crédito (se elimina al crear la
    venta), por eso el crédito se deriva como total - cobrado.
    """
    total = redondear(sale.total)
    ref = _ref(sale.id)
    b = AsientoBorrador(
        diario=TipoDiario.VENTAS,
        fecha=sale.created_at,
        descripcion=f"Venta POS #{ref}",
        sucursal_id=sale.sucursal_id,
        referencia_tipo="VENTA",
        referencia_id=str(sale.id),
        clave_idempotencia=f"VENTA:{sale.id}",
    )
    cobros, credito = cobros_por_rol(sale.pagos or [], total)
    for rol, monto in cobros.items():
        b.debe(monto, rol=rol, descripcion=f"Cobro venta #{ref}")
    if credito > CERO:
        b.debe(
            credito,
            rol=R.CXC_CLIENTES,
            descripcion=f"Venta al crédito #{ref}",
            tercero_id=sale.cliente_id,
            tercero_tipo="CLIENTE" if sale.cliente_id else None,
        )
    b.haber(total, rol=R.VENTAS, descripcion=f"Ingreso por venta #{ref}")

    costo = sum(
        (redondear(Decimal(str(i.costo_unitario)) * Decimal(str(i.cantidad))) for i in sale.items),
        CERO,
    )
    if costo > CERO:
        b.debe(costo, rol=R.COSTO_VENTAS, descripcion=f"Costo de mercadería #{ref}")
        b.haber(costo, rol=R.INVENTARIO, descripcion=f"Salida de inventario #{ref}")
    return b


def asiento_movimiento_caja(mov, metodo: str = "EFECTIVO") -> AsientoBorrador:
    """Gasto o ingreso manual registrado por el cajero."""
    monto = redondear(mov.monto)
    es_gasto = mov.tipo == "EGRESO"
    glosa = (mov.descripcion or "").strip() or ("Gasto de caja" if es_gasto else "Ingreso de caja")
    b = AsientoBorrador(
        diario=TipoDiario.CAJA,
        fecha=mov.fecha,
        descripcion=f"{'Gasto' if es_gasto else 'Ingreso'} de caja: {glosa}",
        sucursal_id=mov.sucursal_id,
        referencia_tipo="CAJA",
        referencia_id=str(mov.id),
        clave_idempotencia=f"CAJA:{mov.id}",
    )
    medio = rol_por_metodo(metodo, salida=es_gasto)
    if es_gasto:
        b.debe(monto, rol=R.GASTOS_CAJA, descripcion=glosa)
        b.haber(monto, rol=medio, descripcion="Salida de caja")
    else:
        # El contador reclasifica (aporte, venta externa, préstamo…) desde la transitoria.
        b.debe(monto, rol=medio, descripcion="Ingreso a caja")
        b.haber(monto, rol=R.INGRESOS_CAJA_POR_CLASIFICAR, descripcion=glosa)
    return b


def asiento_arqueo(sesion, diferencia: Decimal) -> AsientoBorrador:
    """Cierre de caja: lo contado menos lo esperado (negativo = faltante)."""
    diferencia = redondear(diferencia)
    b = AsientoBorrador(
        diario=TipoDiario.CAJA,
        fecha=sesion.cerrada_at,
        descripcion=f"Arqueo de caja de {sesion.cajero_name}: {'faltante' if diferencia < CERO else 'sobrante'}",
        sucursal_id=sesion.sucursal_id,
        referencia_tipo="ARQUEO",
        referencia_id=str(sesion.id),
        clave_idempotencia=f"ARQUEO:{sesion.id}",
    )
    monto = abs(diferencia)
    if diferencia < CERO:
        b.debe(monto, rol=R.DIFERENCIAS_CAJA, descripcion="Faltante de caja")
        b.haber(monto, rol=R.CAJA_EFECTIVO, descripcion="Faltante de caja")
    elif diferencia > CERO:
        b.debe(monto, rol=R.CAJA_EFECTIVO, descripcion="Sobrante de caja")
        b.haber(monto, rol=R.DIFERENCIAS_CAJA, descripcion="Sobrante de caja")
    return b


def asiento_confirmacion_qr(origen, recibido: Decimal, banco: str, referencia: str, clave: str, fecha) -> AsientoBorrador:
    """El dinero se vio en el banco: sale de "por confirmar" y entra a Bancos."""
    esperado = redondear(origen.cobro_qr.monto)
    recibido = redondear(recibido)
    b = AsientoBorrador(
        diario=TipoDiario.BANCO,
        fecha=fecha,
        descripcion=f"Confirmación de cobro {origen.codigo} — {banco}, ref. {referencia}",
        sucursal_id=origen.sucursal_id,
        referencia_tipo="CONFIRMACION_QR",
        referencia_id=str(origen.id),
        clave_idempotencia=clave,
    )
    if recibido > CERO:
        b.debe(recibido, rol=R.BANCO_QR, descripcion=f"{banco} ref. {referencia}")
    if recibido < esperado:
        b.debe(esperado - recibido, rol=R.DIFERENCIAS_CAJA, descripcion="Recibido de menos en el banco")
    b.haber(esperado, codigo=origen.cobro_qr.cuenta_codigo, descripcion=f"Cobro {origen.codigo} confirmado")
    if recibido > esperado:
        b.haber(recibido - esperado, rol=R.DIFERENCIAS_CAJA, descripcion="Recibido de más en el banco")
    return b


def asiento_abono_cliente(transaccion, cliente_id: str | None) -> AsientoBorrador:
    """Cobro de deuda de cliente: medios de pago contra CxC del cliente."""
    ref = _ref(transaccion.cuenta_id)
    b = AsientoBorrador(
        diario=TipoDiario.CAJA,
        fecha=transaccion.created_at,
        descripcion=f"Abono a crédito cuenta #{ref}",
        sucursal_id=transaccion.sucursal_id,
        referencia_tipo="ABONO",
        referencia_id=str(transaccion.id),
        clave_idempotencia=f"ABONO:{transaccion.id}",
    )
    total = CERO
    for p in transaccion.pagos:
        monto = redondear(p.monto)
        total += monto
        b.debe(monto, rol=rol_por_metodo(p.metodo), descripcion=f"Cobro {p.metodo}")
    if not transaccion.pagos:
        total = redondear(transaccion.monto)
        b.debe(total, rol=R.CAJA_EFECTIVO, descripcion="Cobro")
    b.haber(
        total,
        rol=R.CXC_CLIENTES,
        descripcion=f"Abono cuenta #{ref}",
        tercero_id=cliente_id,
        tercero_tipo="CLIENTE" if cliente_id else None,
    )
    return b


def asiento_recepcion_compra(reception) -> AsientoBorrador:
    """Ingreso de mercadería: inventario contra caja/banco (contado) o CxP (crédito)."""
    total = redondear(reception.total_real)
    rol_haber = _ROL_POR_PAGO_COMPRA.get(str(reception.metodo_pago).upper(), R.CAJA_EFECTIVO)
    es_cxp = rol_haber == R.CXP_PROVEEDORES
    b = AsientoBorrador(
        diario=TipoDiario.COMPRAS,
        fecha=reception.fecha_recepcion,
        descripcion=f"Compra a {reception.proveedor_nombre} (Doc {reception.numero_documento})",
        sucursal_id=reception.sucursal_id,
        referencia_tipo="COMPRA",
        referencia_id=str(reception.id),
        clave_idempotencia=f"COMPRA:{reception.id}",
    )
    b.debe(total, rol=R.INVENTARIO, descripcion=f"Ingreso de mercadería Doc {reception.numero_documento}")
    b.haber(
        total,
        rol=rol_haber,
        descripcion=f"Compra {reception.metodo_pago}",
        tercero_id=reception.proveedor_id if es_cxp else None,
        tercero_tipo="PROVEEDOR" if es_cxp else None,
    )
    return b


# ── Inventario (Fase 3) ─────────────────────────────────────────────────────

def asiento_ajuste_inventario(
    *, fecha, sucursal_id: str | None, faltante: Decimal, sobrante: Decimal, descripcion: str,
    referencia_tipo: str, referencia_id: str,
) -> AsientoBorrador:
    """Diferencias de inventario valuadas al costo.

    Faltante (salida, merma, conteo menor): gasto por mermas contra inventario.
    Sobrante (entrada sin compra, conteo mayor): inventario contra la misma cuenta,
    que queda con el neto de diferencias del periodo. Sin valor → sin líneas → sin asiento.
    """
    b = AsientoBorrador(
        diario=TipoDiario.INVENTARIO,
        fecha=fecha,
        descripcion=descripcion,
        sucursal_id=sucursal_id,
        referencia_tipo=referencia_tipo,
        referencia_id=referencia_id,
        clave_idempotencia=f"{referencia_tipo}:{referencia_id}",
    )
    faltante, sobrante = redondear(faltante), redondear(sobrante)
    if faltante > 0:
        b.debe(faltante, rol=R.MERMAS_INVENTARIO, descripcion="Faltante de inventario")
        b.haber(faltante, rol=R.INVENTARIO, descripcion="Baja de mercadería")
    if sobrante > 0:
        b.debe(sobrante, rol=R.INVENTARIO, descripcion="Alta de mercadería")
        b.haber(sobrante, rol=R.MERMAS_INVENTARIO, descripcion="Sobrante de inventario")
    return b


def _envio_a_transito(*, prefijo: str, doc_id, fecha, sucursal_id, valor: Decimal, descripcion: str) -> AsientoBorrador:
    b = AsientoBorrador(
        diario=TipoDiario.INVENTARIO,
        fecha=fecha,
        descripcion=descripcion,
        sucursal_id=sucursal_id,
        referencia_tipo=prefijo,
        referencia_id=str(doc_id),
        clave_idempotencia=f"{prefijo}:{doc_id}",
    )
    valor = redondear(valor)
    b.debe(valor, rol=R.INVENTARIO_EN_TRANSITO, descripcion="Mercadería en tránsito")
    b.haber(valor, rol=R.INVENTARIO, descripcion="Salida a otra sucursal")
    return b


def _salida_de_transito(
    *, prefijo: str, doc_id, fecha, sucursal_id, recibido: Decimal, faltante: Decimal, descripcion: str
) -> AsientoBorrador:
    b = AsientoBorrador(
        diario=TipoDiario.INVENTARIO,
        fecha=fecha,
        descripcion=descripcion,
        sucursal_id=sucursal_id,
        referencia_tipo=f"{prefijo}_RECEPCION",
        referencia_id=str(doc_id),
        clave_idempotencia=f"{prefijo}_RECEPCION:{doc_id}",
    )
    recibido, faltante = redondear(recibido), redondear(faltante)
    b.debe(recibido, rol=R.INVENTARIO, descripcion="Ingreso desde otra sucursal")
    b.debe(faltante, rol=R.MERMAS_INVENTARIO, descripcion="Faltante en el envío")
    b.haber(recibido + faltante, rol=R.INVENTARIO_EN_TRANSITO, descripcion="Salida de tránsito")
    return b


def asiento_traslado_despacho(traslado, valor: Decimal) -> AsientoBorrador:
    """La mercadería sale de la sucursal de origen y queda en tránsito."""
    return _envio_a_transito(
        prefijo="TRASLADO", doc_id=traslado.id, fecha=traslado.created_at, sucursal_id=traslado.sucursal_origen_id,
        valor=valor, descripcion=f"Traslado {_ref(traslado.id)} despachado a sucursal destino",
    )


def asiento_traslado_recepcion(traslado, recibido: Decimal, faltante: Decimal, fecha) -> AsientoBorrador:
    """La destino recibe: sale de tránsito; lo no recibido es merma del traslado."""
    return _salida_de_transito(
        prefijo="TRASLADO", doc_id=traslado.id, fecha=fecha, sucursal_id=traslado.sucursal_destino_id,
        recibido=recibido, faltante=faltante, descripcion=f"Traslado {_ref(traslado.id)} recibido",
    )


def asiento_pedido_despacho(pedido, valor: Decimal, fecha) -> AsientoBorrador:
    """Pedido interno despachado: misma empresa, la mercadería pasa a tránsito al costo."""
    return _envio_a_transito(
        prefijo="PEDIDO_INTERNO", doc_id=pedido.id, fecha=fecha, sucursal_id=pedido.sucursal_origen_id or "CENTRAL",
        valor=valor, descripcion=f"Pedido interno {_ref(pedido.id)} despachado",
    )


def asiento_pedido_recepcion(pedido, recibido: Decimal, faltante: Decimal, fecha) -> AsientoBorrador:
    return _salida_de_transito(
        prefijo="PEDIDO_INTERNO", doc_id=pedido.id, fecha=fecha,
        sucursal_id=pedido.sucursal_destino_id or pedido.sucursal_id,
        recibido=recibido, faltante=faltante, descripcion=f"Pedido interno {_ref(pedido.id)} recibido",
    )


# ── Proveedores (Fase 3b) ───────────────────────────────────────────────────

_ROL_POR_PAGO_PROVEEDOR = {
    "EFECTIVO": R.CAJA_EFECTIVO,
    "QR": R.BANCO_QR,
    "TRANSFERENCIA": R.BANCO_QR,
    "BANCO": R.BANCO_QR,
}

METODOS_PAGO_PROVEEDOR = frozenset(_ROL_POR_PAGO_PROVEEDOR)


def asiento_pago_proveedor(cxp, pago) -> AsientoBorrador:
    """Pago (total o parcial) de una cuenta por pagar: baja la deuda contra caja/banco."""
    rol_medio = _ROL_POR_PAGO_PROVEEDOR.get(str(pago.metodo_pago).upper().strip())
    if rol_medio is None:
        raise ContabilidadError(f"Método de pago a proveedor sin cuenta contable: {pago.metodo_pago}.")
    monto = redondear(pago.monto)
    diario = TipoDiario.CAJA if rol_medio == R.CAJA_EFECTIVO else TipoDiario.BANCO
    b = AsientoBorrador(
        diario=diario,
        fecha=pago.fecha_pago,
        descripcion=f"Pago a {cxp.proveedor_nombre} (Doc {cxp.numero_documento})",
        sucursal_id=cxp.sucursal_id,
        referencia_tipo="PAGO_PROVEEDOR",
        referencia_id=str(cxp.id),
        clave_idempotencia=f"PAGO_PROVEEDOR:{cxp.id}:{pago.id_transaccion}",
    )
    b.debe(
        monto, rol=R.CXP_PROVEEDORES, descripcion=f"Pago Doc {cxp.numero_documento}",
        tercero_id=cxp.proveedor_id, tercero_tipo="PROVEEDOR",
    )
    b.haber(monto, rol=rol_medio, descripcion=f"Pago a proveedor ({pago.metodo_pago})")
    return b


# ── Momentos Taboada (Fase 3b) ──────────────────────────────────────────────

def asiento_copago_canje(canje) -> AsientoBorrador:
    """Copago del cliente al canjear un premio: entra al fondo de la promoción como otro ingreso."""
    b = AsientoBorrador(
        diario=TipoDiario.CAJA,
        fecha=canje.created_at,
        descripcion=f"Copago canje {canje.premio_nombre} ({canje.cliente_nombre})",
        sucursal_id=canje.sucursal_id,
        referencia_tipo="CANJE_MOMENTOS",
        referencia_id=str(canje.id),
        clave_idempotencia=f"CANJE_MOMENTOS:{canje.id}",
    )
    monto = redondear(canje.copago_bs)
    if monto > CERO:
        b.debe(monto, rol=rol_por_metodo(canje.metodo_pago), descripcion="Copago recibido")
        b.haber(monto, rol=R.OTROS_INGRESOS, descripcion="Copago de canje Momentos Taboada")
    return b


def asiento_egreso_fondo_promocion(mov) -> AsientoBorrador:
    """Gasto pagado con el fondo de la promoción (empaques, reposición…)."""
    b = AsientoBorrador(
        diario=TipoDiario.CAJA,
        fecha=mov.created_at,
        descripcion=f"Gasto fondo promoción: {mov.descripcion}",
        sucursal_id=mov.sucursal_id,
        referencia_tipo="FONDO_PROMOCION",
        referencia_id=str(mov.id),
        clave_idempotencia=f"FONDO_PROMOCION:{mov.id}",
    )
    monto = redondear(mov.monto)
    b.debe(monto, rol=R.GASTOS_CAJA, descripcion=mov.descripcion)
    b.haber(monto, rol=rol_por_metodo(mov.metodo_pago, salida=True), descripcion="Salida del fondo de promoción")
    return b


# ── Planes prepagados (Fase 3b) ─────────────────────────────────────────────
# La venta del plan acredita Ventas por el total del ticket; este asiento pasa la
# parte del plan a Ingresos diferidos (pasivo: se le deben comidas al cliente) y
# cada comida entregada la devuelve a Ventas.

def asiento_diferimiento_plan(plan, valor: Decimal, sucursal_id: str | None, fecha) -> AsientoBorrador:
    b = AsientoBorrador(
        diario=TipoDiario.VENTAS,
        fecha=fecha,
        descripcion=f"Plan prepagado {_ref(plan.id)}: ingreso diferido ({plan.comidas_totales} comidas)",
        sucursal_id=sucursal_id,
        referencia_tipo="PLAN_COMIDAS",
        referencia_id=str(plan.id),
        clave_idempotencia=f"PLAN_DIFERIDO:{plan.id}",
    )
    valor = redondear(valor)
    b.debe(valor, rol=R.VENTAS, descripcion="Plan cobrado por adelantado")
    b.haber(valor, rol=R.INGRESOS_DIFERIDOS, descripcion="Comidas por entregar",
            tercero_id=plan.cliente_id, tercero_tipo="CLIENTE")
    return b


def asiento_consumo_plan(plan, schedule_id: str, monto: Decimal, sucursal_id: str | None, fecha) -> AsientoBorrador:
    b = AsientoBorrador(
        diario=TipoDiario.VENTAS,
        fecha=fecha,
        descripcion=f"Comida entregada del plan {_ref(plan.id)}",
        sucursal_id=sucursal_id,
        referencia_tipo="PLAN_CONSUMO",
        referencia_id=str(schedule_id),
        clave_idempotencia=f"PLAN_CONSUMO:{schedule_id}",
    )
    monto = redondear(monto)
    b.debe(monto, rol=R.INGRESOS_DIFERIDOS, descripcion="Comida entregada",
           tercero_id=plan.cliente_id, tercero_tipo="CLIENTE")
    b.haber(monto, rol=R.VENTAS, descripcion="Ingreso reconocido por comida entregada")
    return b
