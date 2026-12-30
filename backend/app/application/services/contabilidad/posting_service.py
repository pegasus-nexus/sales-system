"""Publicación y reversa de asientos (núcleo del libro diario).

`publicar()` es el único camino para escribir en el mayor. Garantiza:
1. Forma: ≥2 líneas, debe xor haber, sin negativos, debe == haber.
2. Periodo: la fecha es posterior a la fecha de bloqueo del tenant.
3. Cuentas: existen, están activas y son de detalle (roles resueltos por config).
4. Idempotencia: misma `clave_idempotencia` → devuelve el asiento existente.
5. Correlatividad: número atómico por tenant + diario + gestión.
6. Inalterabilidad: hash SHA-256 encadenado con el asiento anterior del diario.
7. Atomicidad: corre en la `session` de la operación; si falla, todo falla.
"""
from datetime import UTC, datetime
from decimal import Decimal

from app.application.services.contabilidad.borrador import (
    AsientoBorrador,
    ContabilidadError,
    LineaBorrador,
)
from app.application.services.contabilidad.hash_asiento import calcular_hash
from app.application.services.contabilidad.plan_cuentas_service import (
    PlanCuentasService,
)
from app.domain.models.contabilidad import (
    PREFIJO_DIARIO,
    AsientoContable,
    CobroQR,
    ConfigContable,
    CuentaContable,
    EstadoAsiento,
    EstadoCobroQR,
    LineaAsiento,
    MayorMovimiento,
    RolContable,
    TipoDiario,
)
from app.domain.repositories.contabilidad_repository import (
    AsientoContableRepository,
    CuentaContableRepository,
    SecuenciaContableRepository,
)
from app.utils.date_utils import utc_to_bolivia


LOTE_CADENA = 500


def _utc_ms(dt: datetime) -> datetime:
    """UTC con precisión de milisegundos (lo que Mongo conserva)."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    dt = dt.astimezone(UTC)
    return dt.replace(microsecond=(dt.microsecond // 1000) * 1000)


def _exigir_sesion(session) -> None:
    """Numerar y escribir fuera de una transacción dejaría saltos en la correlatividad."""
    if session is None:
        raise RuntimeError("El posting contable debe ejecutarse dentro de una transacción.")


def gestion_de(fecha: datetime) -> int:
    """Gestión (año fiscal) en hora de Bolivia: una venta del 31/12 a las 22:00 es de ese año."""
    return utc_to_bolivia(fecha).year


class PostingService:
    def __init__(
        self,
        cuentas: CuentaContableRepository,
        asientos: AsientoContableRepository,
        secuencias: SecuenciaContableRepository,
        plan: PlanCuentasService,
    ):
        self._cuentas = cuentas
        self._asientos = asientos
        self._secuencias = secuencias
        self._plan = plan

    # ── Publicar ────────────────────────────────────────────────────────────
    async def publicar(
        self,
        tenant_id: str,
        borrador: AsientoBorrador,
        usuario_id: str | None,
        usuario_nombre: str | None,
        session,
    ) -> AsientoContable:
        _exigir_sesion(session)
        borrador.validar_forma()

        if borrador.clave_idempotencia:
            existente = await self._asientos.por_clave(tenant_id, borrador.clave_idempotencia, session=session)
            if existente:
                return existente

        config = await self._plan.asegurar_plan(tenant_id, session=session)
        fecha = _utc_ms(borrador.fecha)
        self._validar_periodo(config, fecha)

        cuentas = await self._resolver_cuentas(tenant_id, config, borrador.lineas, session)
        lineas = [
            LineaAsiento(
                cuenta_id=str(cuentas[i].id),
                cuenta_codigo=cuentas[i].codigo,
                cuenta_nombre=cuentas[i].nombre,
                debe=ln.debe,
                haber=ln.haber,
                descripcion=ln.descripcion,
                sucursal_id=ln.sucursal_id,
                tercero_id=ln.tercero_id,
                tercero_tipo=ln.tercero_tipo,
            )
            for i, ln in enumerate(borrador.lineas)
        ]
        return await self._registrar(
            tenant_id, borrador, fecha, lineas, usuario_id, usuario_nombre, session,
            cobro_qr=self._cobro_por_confirmar(borrador, lineas),
        )

    @staticmethod
    def _cobro_por_confirmar(borrador: AsientoBorrador, lineas: list[LineaAsiento]) -> CobroQR | None:
        """Si el asiento cobra por QR/transferencia, deja anotado cuánto falta ver en el banco."""
        cobradas = [
            lineas[i] for i, ln in enumerate(borrador.lineas)
            if ln.rol == RolContable.QR_POR_CONFIRMAR and ln.debe > 0
        ]
        if not cobradas:
            return None
        return CobroQR(monto=sum((ln.debe for ln in cobradas), Decimal("0.00")), cuenta_codigo=cobradas[0].cuenta_codigo)

    async def _registrar(
        self,
        tenant_id: str,
        borrador: AsientoBorrador,
        fecha: datetime,
        lineas: list[LineaAsiento],
        usuario_id: str | None,
        usuario_nombre: str | None,
        session,
        cobro_qr: CobroQR | None = None,
    ) -> AsientoContable:
        """Numera, encadena el hash y escribe asiento + mayor (ya validado)."""
        gestion = gestion_de(fecha)
        numero, hash_previo = await self._secuencias.siguiente(tenant_id, borrador.diario, gestion, session=session)
        asiento = AsientoContable(
            tenant_id=tenant_id,
            numero=numero,
            codigo=f"{PREFIJO_DIARIO[borrador.diario]}-{gestion}-{numero:06d}",
            diario=borrador.diario,
            gestion=gestion,
            estado=EstadoAsiento.PUBLICADO,
            fecha=fecha,
            descripcion=borrador.descripcion.strip(),
            lineas=lineas,
            total_debe=borrador.total_debe,
            total_haber=borrador.total_haber,
            sucursal_id=borrador.sucursal_id,
            referencia_tipo=borrador.referencia_tipo,
            referencia_id=borrador.referencia_id,
            clave_idempotencia=borrador.clave_idempotencia,
            es_automatico=borrador.es_automatico,
            reversa_de_id=borrador.reversa_de_id,
            cobro_qr=cobro_qr,
            creado_por_id=usuario_id,
            creado_por=usuario_nombre,
        )
        asiento.hash_previo = hash_previo
        asiento.hash = calcular_hash(hash_previo, asiento)

        movimientos = [
            MayorMovimiento(
                tenant_id=tenant_id,
                asiento_id="",  # lo completa el repositorio tras insertar
                asiento_codigo=asiento.codigo,
                diario=asiento.diario,
                fecha=fecha,
                cuenta_id=ln.cuenta_id,
                cuenta_codigo=ln.cuenta_codigo,
                debe=ln.debe,
                haber=ln.haber,
                sucursal_id=ln.sucursal_id,
                tercero_id=ln.tercero_id,
                tercero_tipo=ln.tercero_tipo,
                descripcion=ln.descripcion or asiento.descripcion,
                referencia_tipo=asiento.referencia_tipo,
                referencia_id=asiento.referencia_id,
            )
            for ln in lineas
        ]
        await self._asientos.insertar(asiento, movimientos, session=session)
        await self._secuencias.registrar_hash(
            tenant_id, asiento.diario, gestion, numero, asiento.hash, session=session
        )
        return asiento

    # ── Revertir ────────────────────────────────────────────────────────────
    async def revertir(
        self,
        tenant_id: str,
        asiento: AsientoContable,
        motivo: str,
        usuario_id: str | None,
        usuario_nombre: str | None,
        fecha: datetime | None = None,
        session=None,
    ) -> AsientoContable:
        """Contraasiento enlazado (debe ↔ haber). Idempotente por asiento original.

        Usa exactamente las cuentas del original (aunque hoy estén inactivas o el
        rol se haya reconfigurado): anular una venta nunca debe quedar bloqueado.
        """
        _exigir_sesion(session)
        if not motivo or not motivo.strip():
            raise ContabilidadError("La reversa necesita un motivo.")
        if asiento.gestion is None or not asiento.hash:
            raise ContabilidadError(
                "Este asiento es anterior al libro mayor (legado) y no se puede revertir desde aquí."
            )
        if asiento.reversa_de_id:
            raise ContabilidadError("Un contraasiento no se revierte; registra un asiento nuevo.")

        clave = f"REVERSA:{asiento.id}"
        if asiento.estado == EstadoAsiento.REVERTIDO or asiento.revertido_por_id:
            existente = await self._asientos.por_clave(tenant_id, clave, session=session)
            if existente:
                return existente
            raise ContabilidadError(f"El asiento {asiento.codigo or asiento.numero} ya fue revertido.")

        config = await self._plan.asegurar_plan(tenant_id, session=session)
        fecha_reversa = _utc_ms(fecha or datetime.now(UTC))
        if fecha_reversa < _utc_ms(asiento.fecha):
            raise ContabilidadError("La reversa no puede tener fecha anterior al asiento original.")
        # Si la fecha pedida cae en periodo cerrado, la reversa se registra hoy.
        if config.fecha_bloqueo and fecha_reversa <= _utc_ms(config.fecha_bloqueo):
            fecha_reversa = _utc_ms(datetime.now(UTC))
        self._validar_periodo(config, fecha_reversa)

        borrador = AsientoBorrador(
            diario=asiento.diario if isinstance(asiento.diario, TipoDiario) else TipoDiario(asiento.diario),
            fecha=fecha_reversa,
            descripcion=f"Reversa de {asiento.codigo or asiento.numero}: {motivo.strip()}",
            sucursal_id=asiento.sucursal_id,
            referencia_tipo=asiento.referencia_tipo,
            referencia_id=asiento.referencia_id,
            clave_idempotencia=clave,
            es_automatico=asiento.es_automatico,
            reversa_de_id=str(asiento.id),
        )
        borrador.lineas = [
            LineaBorrador(debe=ln.haber, haber=ln.debe, cuenta_codigo=ln.cuenta_codigo)
            for ln in asiento.lineas
        ]
        borrador.validar_forma()
        lineas = [
            LineaAsiento(
                cuenta_id=ln.cuenta_id,
                cuenta_codigo=ln.cuenta_codigo,
                cuenta_nombre=ln.cuenta_nombre,
                debe=ln.haber,
                haber=ln.debe,
                descripcion=f"Reversa: {ln.descripcion}" if ln.descripcion else "Reversa",
                sucursal_id=ln.sucursal_id,
                tercero_id=ln.tercero_id,
                tercero_tipo=ln.tercero_tipo,
            )
            for ln in asiento.lineas
        ]
        reversa = await self._registrar(
            tenant_id, borrador, fecha_reversa, lineas, usuario_id, usuario_nombre, session
        )

        ok = await self._asientos.marcar_revertido(
            tenant_id, str(asiento.id), str(reversa.id), motivo.strip(), session=session
        )
        if not ok:
            raise ContabilidadError(f"El asiento {asiento.codigo or asiento.numero} ya fue revertido.")
        await self._anular_cobro_qr(tenant_id, asiento, motivo, usuario_id, usuario_nombre, fecha, session)
        return reversa

    async def _anular_cobro_qr(self, tenant_id, asiento, motivo, usuario_id, usuario_nombre, fecha, session) -> None:
        """Al revertir un cobro ya confirmado también sale del banco; si no, "por confirmar" quedaría negativo."""
        cobro = asiento.cobro_qr
        if not cobro:
            return
        if cobro.estado == EstadoCobroQR.CONFIRMADO and cobro.asiento_confirmacion_id:
            confirmacion = await self._asientos.por_id(tenant_id, cobro.asiento_confirmacion_id, session=session)
            if confirmacion and confirmacion.estado == EstadoAsiento.PUBLICADO:
                # La confirmación puede ser posterior a la fecha pedida para la reversa del origen.
                posterior = fecha if fecha and _utc_ms(fecha) >= _utc_ms(confirmacion.fecha) else None
                await self.revertir(
                    tenant_id, confirmacion, motivo, usuario_id, usuario_nombre, fecha=posterior, session=session
                )
        await self._asientos.actualizar_cobro_qr(
            tenant_id, str(asiento.id), cobro.model_copy(update={"estado": EstadoCobroQR.ANULADO}),
            estado_actual=cobro.estado, session=session,
        )

    # ── Verificación de integridad ──────────────────────────────────────────
    async def verificar_cadena(self, tenant_id: str, diario: TipoDiario, gestion: int) -> dict:
        """Recorre la secuencia y detecta saltos, ediciones, borrados al final y mayor alterado.

        Lee por lotes: un año de ventas no cabe entero en la memoria del servidor.
        El estado de la secuencia se lee primero y acota el recorrido, para que las
        ventas que entran durante la revisión no parezcan un error.
        """
        ultimo_numero, ultimo_hash = await self._secuencias.estado(tenant_id, diario, gestion)
        previo: str | None = None
        revisados = 0

        def falla(error: str, numero: int | None) -> dict:
            return {"ok": False, "asientos": revisados, "error": error, "numero": numero}

        while True:
            lote = await self._asientos.cadena(tenant_id, diario, gestion, revisados, ultimo_numero, LOTE_CADENA)
            if not lote:
                break
            mayor = await self._asientos.totales_mayor(tenant_id, [str(a.id) for a in lote])
            for a in lote:
                if a.numero != revisados + 1:
                    return falla(f"Salto en la numeración: falta el N° {revisados + 1}.", a.numero)
                if a.hash_previo != previo or calcular_hash(previo, a) != a.hash:
                    return falla("Hash inválido: el asiento fue alterado fuera del sistema.", a.numero)
                if a.total_debe != a.total_haber:
                    return falla("Asiento descuadrado.", a.numero)
                debe, haber, n = mayor.get(str(a.id), (Decimal("0"), Decimal("0"), 0))
                if n != len(a.lineas) or debe != a.total_debe or haber != a.total_haber:
                    return falla("El libro mayor no coincide con el asiento (movimientos alterados).", a.numero)
                previo = a.hash
                revisados += 1
        if ultimo_numero != revisados or ultimo_hash != previo:
            return falla(
                f"La secuencia registra {ultimo_numero} asientos y hay {revisados}: faltan asientos.",
                None,
            )
        return {"ok": True, "asientos": revisados, "error": None, "numero": None}

    # ── Internos ────────────────────────────────────────────────────────────
    @staticmethod
    def _validar_periodo(config: ConfigContable, fecha: datetime) -> None:
        if config.fecha_bloqueo and fecha <= _utc_ms(config.fecha_bloqueo):
            bloqueo = utc_to_bolivia(config.fecha_bloqueo).strftime("%d/%m/%Y")
            raise ContabilidadError(
                f"El periodo está cerrado hasta el {bloqueo}. No se pueden registrar asientos con fecha anterior."
            )

    async def exigir_periodo_abierto(self, tenant_id: str, fecha: datetime, session=None) -> None:
        self._validar_periodo(await self._plan.asegurar_plan(tenant_id, session=session), _utc_ms(fecha))

    async def _resolver_cuentas(
        self, tenant_id: str, config: ConfigContable, lineas: list[LineaBorrador], session
    ) -> list[CuentaContable]:
        codigos: list[str] = []
        for ln in lineas:
            if ln.cuenta_codigo:
                codigos.append(ln.cuenta_codigo)
            else:
                codigo = (config.cuentas_por_rol or {}).get(ln.rol.value)  # type: ignore[union-attr]
                if not codigo:
                    raise ContabilidadError(f"No hay cuenta configurada para el rol {ln.rol.value}.")  # type: ignore[union-attr]
                codigos.append(codigo)
        encontradas = await self._cuentas.por_codigos(tenant_id, codigos, session=session)
        resultado: list[CuentaContable] = []
        for codigo in codigos:
            cuenta = encontradas.get(codigo)
            if not cuenta:
                raise ContabilidadError(f"La cuenta {codigo} no existe o está inactiva.")
            if not cuenta.es_cuenta_de_detalle:
                raise ContabilidadError(f"La cuenta {codigo} es de grupo; solo las cuentas de detalle reciben movimientos.")
            resultado.append(cuenta)
        return resultado
