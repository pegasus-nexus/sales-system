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

_ROL_POR_METODO = {
    "EFECTIVO": R.CAJA_EFECTIVO,
    "QR": R.BANCO_QR,
    "TRANSFERENCIA": R.BANCO_QR,
    "TARJETA": R.TARJETAS_POR_COBRAR,
}

_ROL_POR_PAGO_COMPRA = {
    "CONTADO_EFECTIVO": R.CAJA_EFECTIVO,
    "CONTADO_QR": R.BANCO_QR,
    "CONTADO_BANCO": R.BANCO_QR,
    "CREDITO": R.CXP_PROVEEDORES,
    "CONSIGNACION": R.CXP_PROVEEDORES,
}


def _ref(doc_id) -> str:
    return str(doc_id)[-6:].upper()


def rol_por_metodo(metodo: str) -> R:
    rol = _ROL_POR_METODO.get(str(metodo).upper().strip())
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
    medio = rol_por_metodo(metodo)
    if es_gasto:
        b.debe(monto, rol=R.GASTOS_CAJA, descripcion=glosa)
        b.haber(monto, rol=medio, descripcion="Salida de caja")
    else:
        # El contador reclasifica (aporte, venta externa, préstamo…) desde la transitoria.
        b.debe(monto, rol=medio, descripcion="Ingreso a caja")
        b.haber(monto, rol=R.INGRESOS_CAJA_POR_CLASIFICAR, descripcion=glosa)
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


def asiento_traslado_despacho(traslado, valor: Decimal) -> AsientoBorrador:
    """La mercadería sale de la sucursal de origen y queda en tránsito."""
    b = AsientoBorrador(
        diario=TipoDiario.INVENTARIO,
        fecha=traslado.created_at,
        descripcion=f"Traslado {_ref(traslado.id)} despachado a sucursal destino",
        sucursal_id=traslado.sucursal_origen_id,
        referencia_tipo="TRASLADO",
        referencia_id=str(traslado.id),
        clave_idempotencia=f"TRASLADO:{traslado.id}",
    )
    valor = redondear(valor)
    b.debe(valor, rol=R.INVENTARIO_EN_TRANSITO, descripcion="Mercadería en tránsito")
    b.haber(valor, rol=R.INVENTARIO, descripcion="Salida por traslado")
    return b


def asiento_traslado_recepcion(traslado, recibido: Decimal, faltante: Decimal, fecha) -> AsientoBorrador:
    """La destino recibe: sale de tránsito; lo no recibido es merma del traslado."""
    b = AsientoBorrador(
        diario=TipoDiario.INVENTARIO,
        fecha=fecha,
        descripcion=f"Traslado {_ref(traslado.id)} recibido",
        sucursal_id=traslado.sucursal_destino_id,
        referencia_tipo="TRASLADO_RECEPCION",
        referencia_id=str(traslado.id),
        clave_idempotencia=f"TRASLADO_RECEPCION:{traslado.id}",
    )
    recibido, faltante = redondear(recibido), redondear(faltante)
    b.debe(recibido, rol=R.INVENTARIO, descripcion="Ingreso por traslado")
    b.debe(faltante, rol=R.MERMAS_INVENTARIO, descripcion="Faltante en traslado")
    b.haber(recibido + faltante, rol=R.INVENTARIO_EN_TRANSITO, descripcion="Salida de tránsito")
    return b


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
