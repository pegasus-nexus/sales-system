import logging
from datetime import UTC, datetime
from decimal import Decimal

from app.application.services.contabilidad_desglose import (
    _q,
    calcular_desglose_venta,
)
from app.application.services.contabilidad_service import ContabilidadService
from app.domain.models.base import DecimalMoney
from app.domain.models.caja import CajaMovimiento
from app.domain.models.compra import PurchaseReception
from app.domain.models.contabilidad import (
    AsientoContable,
    CuentaContable,
    LineaAsiento,
    NaturalezaCuenta,
)
from app.domain.models.sale import Sale

logger = logging.getLogger(__name__)

_ZERO = Decimal("0")


def asiento_cuadra(lineas: list[LineaAsiento]) -> bool:
    """Partida doble: suma del debe == suma del haber (al centavo) y > 0."""
    debe = sum((Decimal(str(linea.debe)) for linea in lineas), _ZERO)
    haber = sum((Decimal(str(linea.haber)) for linea in lineas), _ZERO)
    return debe > _ZERO and _q(debe) == _q(haber)


class ContabilidadAutoPostingService:
    @staticmethod
    async def _get_next_asiento_numero(tenant_id: str, session=None) -> int:
        col = AsientoContable.get_pymongo_collection()
        last = await col.find(
            {"tenant_id": tenant_id},
            session=session.client_session if hasattr(session, "client_session") else session
        ).sort("numero", -1).limit(1).to_list(length=1)
        if last and "numero" in last[0]:
            return int(last[0]["numero"]) + 1
        return 1

    @staticmethod
    async def _get_or_seed_account(tenant_id: str, codigo: str, session=None) -> CuentaContable | None:
        cuenta = await CuentaContable.find_one(
            CuentaContable.tenant_id == tenant_id,
            CuentaContable.codigo == codigo,
            CuentaContable.is_active == True,
            session=session
        )
        if not cuenta:
            # Intentar inicializar plan de cuentas si no existe
            await ContabilidadService.seed_plan_cuentas(tenant_id, "SYSTEM_AUTOPOSTING")
            cuenta = await CuentaContable.find_one(
                CuentaContable.tenant_id == tenant_id,
                CuentaContable.codigo == codigo,
                CuentaContable.is_active == True,
                session=session
            )
        return cuenta

    @staticmethod
    async def _update_account_balance(cuenta: CuentaContable, delta_debe: Decimal, delta_haber: Decimal, session=None):
        saldo_actual = Decimal(str(cuenta.saldo_actual))
        if cuenta.naturaleza == NaturalezaCuenta.DEUDORA:
            saldo_actual += (delta_debe - delta_haber)
        else:
            saldo_actual += (delta_haber - delta_debe)
        cuenta.saldo_actual = DecimalMoney(str(saldo_actual))
        await cuenta.save(session=session)

    @classmethod
    async def _publicar(
        cls,
        asiento: AsientoContable,
        cuentas: dict[str, CuentaContable],
        session=None,
    ) -> AsientoContable | None:
        """Valida debe == haber, inserta el asiento y recién entonces actualiza saldos."""
        if not asiento_cuadra(asiento.lineas):
            logger.error(
                "Asiento descuadrado NO insertado (tenant=%s ref=%s/%s debe=%s haber=%s)",
                asiento.tenant_id, asiento.referencia_tipo, asiento.referencia_id,
                asiento.total_debe, asiento.total_haber,
            )
            return None
        await asiento.insert(session=session)
        for linea in asiento.lineas:
            cuenta = cuentas.get(linea.cuenta_id)
            if cuenta is not None:
                await cls._update_account_balance(
                    cuenta, Decimal(str(linea.debe)), Decimal(str(linea.haber)), session=session
                )
        return asiento

    @classmethod
    async def post_purchase_reception(
        cls,
        reception: PurchaseReception,
        usuario_nombre: str,
        session=None
    ) -> AsientoContable | None:
        """
        Genera el asiento contable por ingreso de mercadería (Compra):
        DEBE:  1.1.3 Inventarios
        HABER: 1.1.1 Caja y Bancos (si es contado) o 2.1.1 Cuentas por Pagar (si es crédito/consignación)
        """
        total = Decimal(str(reception.total_real))
        if total <= Decimal("0"):
            return None

        tenant_id = reception.tenant_id
        cta_inventario = await cls._get_or_seed_account(tenant_id, "1.1.3", session=session)

        is_credito = reception.metodo_pago in ["CREDITO", "CONSIGNACION"]
        haber_codigo = "2.1.1" if is_credito else "1.1.1"
        cta_haber = await cls._get_or_seed_account(tenant_id, haber_codigo, session=session)

        if not cta_inventario or not cta_haber:
            return None

        total_dm = DecimalMoney(str(total))
        lineas = [
            LineaAsiento(
                cuenta_id=str(cta_inventario.id),
                cuenta_codigo=cta_inventario.codigo,
                cuenta_nombre=cta_inventario.nombre,
                debe=total_dm,
                haber=DecimalMoney("0.00"),
                descripcion=f"Ingreso de mercadería según Doc: {reception.numero_documento}"
            ),
            LineaAsiento(
                cuenta_id=str(cta_haber.id),
                cuenta_codigo=cta_haber.codigo,
                cuenta_nombre=cta_haber.nombre,
                debe=DecimalMoney("0.00"),
                haber=total_dm,
                descripcion=f"Pago/Compromiso compra {reception.proveedor_nombre} ({reception.metodo_pago})"
            )
        ]

        numero = await cls._get_next_asiento_numero(tenant_id, session=session)
        asiento = AsientoContable(
            tenant_id=tenant_id,
            numero=numero,
            fecha=reception.fecha_recepcion or datetime.now(UTC),
            descripcion=f"Compra/Ingreso de mercadería a {reception.proveedor_nombre} (Doc {reception.numero_documento})",
            lineas=lineas,
            total_debe=total_dm,
            total_haber=total_dm,
            referencia_tipo="COMPRA",
            referencia_id=str(reception.id),
            es_automatico=True,
            creado_por=usuario_nombre
        )
        cuentas = {str(cta_inventario.id): cta_inventario, str(cta_haber.id): cta_haber}
        return await cls._publicar(asiento, cuentas, session=session)

    @classmethod
    async def post_sale(
        cls,
        sale: Sale,
        usuario_nombre: str,
        session=None,
        monto_credito: Decimal | None = None,
    ) -> AsientoContable | None:
        """
        Genera el asiento contable por venta y costo de ventas:
          DEBE: 1.1.1 Caja y Bancos (cobrado neto) y/o 1.1.2 Cuentas por Cobrar (crédito)
          HABER: 4.1 Ventas Netas
          DEBE: 5.1 Costo de Ventas / HABER: 1.1.3 Inventarios
        `monto_credito` opcional; si no se pasa se deduce de la venta persistida
        (ver calcular_desglose_venta).
        """
        total_venta = _q(sale.total)
        if total_venta <= _ZERO:
            return None

        tenant_id = sale.tenant_id
        ref = str(sale.id)[-6:]
        monto_contado, monto_credito = calcular_desglose_venta(sale, monto_credito)

        cta_caja = await cls._get_or_seed_account(tenant_id, "1.1.1", session=session)
        cta_ventas = await cls._get_or_seed_account(tenant_id, "4.1", session=session)
        if not cta_caja or not cta_ventas:
            logger.error("post_sale: faltan cuentas 1.1.1/4.1 (tenant=%s venta=%s)", tenant_id, sale.id)
            return None

        cta_cxc = None
        if monto_credito > _ZERO:
            cta_cxc = await cls._get_or_seed_account(tenant_id, "1.1.2", session=session)
            if not cta_cxc:
                # Conservador: sin CxC no se genera un asiento descuadrado ni se carga a Caja.
                logger.error(
                    "post_sale: venta a crédito sin cuenta 1.1.2; asiento NO generado (tenant=%s venta=%s)",
                    tenant_id, sale.id,
                )
                return None

        cuentas: dict[str, CuentaContable] = {str(cta_caja.id): cta_caja, str(cta_ventas.id): cta_ventas}
        lineas: list[LineaAsiento] = []
        if monto_contado > _ZERO:
            lineas.append(cls._linea(cta_caja, debe=monto_contado, descripcion=f"Cobro venta #{ref}"))
        if cta_cxc is not None:
            cuentas[str(cta_cxc.id)] = cta_cxc
            lineas.append(cls._linea(cta_cxc, debe=monto_credito, descripcion=f"Venta al crédito cliente #{ref}"))
        lineas.append(cls._linea(cta_ventas, haber=total_venta, descripcion=f"Ingreso por venta POS #{ref}"))

        # Costo de ventas (si hay productos físicos con costo)
        total_costo = _q(sum(
            (Decimal(str(item.costo_unitario)) * Decimal(str(item.cantidad)) for item in sale.items), _ZERO
        ))
        if total_costo > _ZERO:
            cta_costo = await cls._get_or_seed_account(tenant_id, "5.1", session=session)
            cta_inventario = await cls._get_or_seed_account(tenant_id, "1.1.3", session=session)
            if cta_costo and cta_inventario:
                cuentas[str(cta_costo.id)] = cta_costo
                cuentas[str(cta_inventario.id)] = cta_inventario
                lineas.append(cls._linea(cta_costo, debe=total_costo, descripcion=f"Costo de ventas mercadería #{ref}"))
                lineas.append(cls._linea(cta_inventario, haber=total_costo, descripcion=f"Salida de inventario por venta #{ref}"))

        total_debe = sum((Decimal(str(linea.debe)) for linea in lineas), _ZERO)
        total_haber = sum((Decimal(str(linea.haber)) for linea in lineas), _ZERO)

        numero = await cls._get_next_asiento_numero(tenant_id, session=session)
        asiento = AsientoContable(
            tenant_id=tenant_id,
            numero=numero,
            fecha=sale.created_at,
            descripcion=f"Venta POS #{ref} y costo de mercadería",
            lineas=lineas,
            total_debe=DecimalMoney(str(total_debe)),
            total_haber=DecimalMoney(str(total_haber)),
            referencia_tipo="VENTA",
            referencia_id=str(sale.id),
            es_automatico=True,
            creado_por=usuario_nombre
        )
        return await cls._publicar(asiento, cuentas, session=session)

    @staticmethod
    def _linea(
        cuenta: CuentaContable,
        debe: Decimal = _ZERO,
        haber: Decimal = _ZERO,
        descripcion: str | None = None,
    ) -> LineaAsiento:
        return LineaAsiento(
            cuenta_id=str(cuenta.id),
            cuenta_codigo=cuenta.codigo,
            cuenta_nombre=cuenta.nombre,
            debe=DecimalMoney(str(debe)),
            haber=DecimalMoney(str(haber)),
            descripcion=descripcion,
        )

    @classmethod
    async def post_caja_movimiento(
        cls,
        mov: CajaMovimiento,
        session=None
    ) -> AsientoContable | None:
        """
        Genera el asiento contable por movimiento manual de caja:
        EGRESO (Gasto Operativo):
          DEBE:  5.2 Gastos Operativos
          HABER: 1.1.1 Caja y Bancos
        INGRESO (Otro Ingreso):
          DEBE:  1.1.1 Caja y Bancos
          HABER: 4.2 Otros Ingresos
        """
        monto = Decimal(str(mov.monto))
        if monto <= Decimal("0"):
            return None

        tenant_id = mov.tenant_id
        cta_caja = await cls._get_or_seed_account(tenant_id, "1.1.1", session=session)
        if not cta_caja:
            return None

        monto_dm = DecimalMoney(str(monto))
        lineas: list[LineaAsiento] = []

        if mov.tipo == "EGRESO":
            cta_gasto = await cls._get_or_seed_account(tenant_id, "5.2", session=session)
            if not cta_gasto:
                return None
            cta_contra = cta_gasto
            lineas = [
                LineaAsiento(
                    cuenta_id=str(cta_gasto.id),
                    cuenta_codigo=cta_gasto.codigo,
                    cuenta_nombre=cta_gasto.nombre,
                    debe=monto_dm,
                    haber=DecimalMoney("0.00"),
                    descripcion=mov.descripcion or "Gasto operativo de caja"
                ),
                LineaAsiento(
                    cuenta_id=str(cta_caja.id),
                    cuenta_codigo=cta_caja.codigo,
                    cuenta_nombre=cta_caja.nombre,
                    debe=DecimalMoney("0.00"),
                    haber=monto_dm,
                    descripcion="Salida de efectivo de caja"
                )
            ]
        else:
            cta_ingreso = await cls._get_or_seed_account(tenant_id, "4.2", session=session)
            if not cta_ingreso:
                return None
            cta_contra = cta_ingreso
            lineas = [
                LineaAsiento(
                    cuenta_id=str(cta_caja.id),
                    cuenta_codigo=cta_caja.codigo,
                    cuenta_nombre=cta_caja.nombre,
                    debe=monto_dm,
                    haber=DecimalMoney("0.00"),
                    descripcion="Ingreso de efectivo a caja"
                ),
                LineaAsiento(
                    cuenta_id=str(cta_ingreso.id),
                    cuenta_codigo=cta_ingreso.codigo,
                    cuenta_nombre=cta_ingreso.nombre,
                    debe=DecimalMoney("0.00"),
                    haber=monto_dm,
                    descripcion=mov.descripcion or "Otros ingresos de caja"
                )
            ]

        numero = await cls._get_next_asiento_numero(tenant_id, session=session)
        asiento = AsientoContable(
            tenant_id=tenant_id,
            numero=numero,
            fecha=mov.fecha or datetime.now(UTC),
            descripcion=f"Movimiento de Caja: {mov.tipo} - {mov.descripcion}",
            lineas=lineas,
            total_debe=monto_dm,
            total_haber=monto_dm,
            referencia_tipo="GASTO" if mov.tipo == "EGRESO" else "INGRESO_CAJA",
            referencia_id=str(mov.id),
            es_automatico=True,
            creado_por=mov.cajero_name or "Cajero"
        )
        cuentas = {str(cta_caja.id): cta_caja, str(cta_contra.id): cta_contra}
        return await cls._publicar(asiento, cuentas, session=session)
