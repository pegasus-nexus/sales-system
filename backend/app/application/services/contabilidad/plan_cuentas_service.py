"""Plan de cuentas y configuración contable por tenant."""
import re
from collections.abc import Callable
from datetime import UTC, datetime, time

from app.application.services.contabilidad.borrador import (
    ContabilidadError,
    PermisoContableError,
    RecursoNoEncontrado,
)
from app.application.services.contabilidad.plan_cuentas_bo import (
    ROLES_POR_DEFECTO,
    VERSION_PLAN,
    cuentas_plan_base,
)
from app.domain.models.contabilidad import (
    CambioConfigContable,
    ConfigContable,
    CuentaContable,
    NaturalezaCuenta,
    RolContable,
    TipoCuenta,
)
from app.domain.repositories.contabilidad_repository import (
    ConfigContableRepository,
    CuentaContableRepository,
)
from app.domain.uow.base_uow import BaseUnitOfWork
from app.utils.date_utils import BOLIVIA_TZ, now_bolivia, utc_to_bolivia
from app.utils.errors import reintentar_transitorio

_CODIGO_VALIDO = re.compile(r"[0-9]+(\.[0-9]+)*")

# Tipos de cuenta admitidos por rol: evita, p. ej., mapear VENTAS a una cuenta de activo.
_TIPOS_POR_ROL: dict[RolContable, set[TipoCuenta]] = {
    RolContable.CAJA_EFECTIVO: {TipoCuenta.ACTIVO},
    RolContable.BANCO_QR: {TipoCuenta.ACTIVO},
    RolContable.TARJETAS_POR_COBRAR: {TipoCuenta.ACTIVO},
    RolContable.CXC_CLIENTES: {TipoCuenta.ACTIVO},
    RolContable.INVENTARIO: {TipoCuenta.ACTIVO},
    RolContable.CXP_PROVEEDORES: {TipoCuenta.PASIVO},
    RolContable.INGRESOS_CAJA_POR_CLASIFICAR: {TipoCuenta.PASIVO},
    RolContable.VENTAS: {TipoCuenta.INGRESO},
    RolContable.OTROS_INGRESOS: {TipoCuenta.INGRESO},
    RolContable.COSTO_VENTAS: {TipoCuenta.COSTO},
    RolContable.GASTOS_CAJA: {TipoCuenta.GASTO, TipoCuenta.COSTO},
    RolContable.MERMAS_INVENTARIO: {TipoCuenta.GASTO, TipoCuenta.COSTO},
    RolContable.INVENTARIO_EN_TRANSITO: {TipoCuenta.ACTIVO},
    RolContable.INGRESOS_DIFERIDOS: {TipoCuenta.PASIVO},
    RolContable.QR_POR_CONFIRMAR: {TipoCuenta.ACTIVO},
    RolContable.DIFERENCIAS_CAJA: {TipoCuenta.GASTO, TipoCuenta.COSTO},
    RolContable.COMISIONES_FINANCIERAS: {TipoCuenta.GASTO, TipoCuenta.COSTO},
    RolContable.CAPITAL: {TipoCuenta.PATRIMONIO},
}


def codigo_valido(codigo: str) -> bool:
    """Solo dígitos ASCII separados por puntos (isdigit() aceptaría '²' o dígitos árabes)."""
    return bool(_CODIGO_VALIDO.fullmatch(codigo))


def fin_de_dia_bolivia(dt: datetime) -> datetime:
    """Último instante (23:59:59.999, La Paz) del día de `dt`, en UTC.

    Una fecha sin zona se interpreta como fecha local boliviana.
    """
    dia = dt.date() if dt.tzinfo is None else utc_to_bolivia(dt).date()
    return datetime.combine(dia, time(23, 59, 59, 999000), tzinfo=BOLIVIA_TZ).astimezone(UTC)


def _fmt(dt: datetime | None) -> str:
    return utc_to_bolivia(dt).strftime("%d/%m/%Y") if dt else "abierto"

_NATURALEZA_POR_TIPO = {
    TipoCuenta.ACTIVO: NaturalezaCuenta.DEUDORA,
    TipoCuenta.COSTO: NaturalezaCuenta.DEUDORA,
    TipoCuenta.GASTO: NaturalezaCuenta.DEUDORA,
    TipoCuenta.PASIVO: NaturalezaCuenta.ACREEDORA,
    TipoCuenta.PATRIMONIO: NaturalezaCuenta.ACREEDORA,
    TipoCuenta.INGRESO: NaturalezaCuenta.ACREEDORA,
}


class PlanCuentasService:
    def __init__(
        self,
        cuentas: CuentaContableRepository,
        config: ConfigContableRepository,
        uow_factory: Callable[[], BaseUnitOfWork] | None = None,
    ):
        self._cuentas = cuentas
        self._config = config
        self._uow_factory = uow_factory

    async def asegurar_plan(self, tenant_id: str, session=None) -> ConfigContable:
        """Idempotente: crea las cuentas base faltantes y la configuración por defecto.

        Se llama dentro de la transacción del posting ("seed automático"), así
        ningún cobro falla por un plan de cuentas no inicializado. Siempre corre
        en transacción: el índice único de config_contable serializa dos siembras
        concurrentes (una aborta entera), evitando cuentas duplicadas.
        """
        config = await self._config.obtener(tenant_id, session=session)
        if config and config.version_plan == VERSION_PLAN:
            return config
        if session is None and self._uow_factory is not None:
            async def _una_vez() -> ConfigContable:
                async with self._uow_factory() as uow:
                    return await self._sembrar(tenant_id, None, uow.session)

            return await reintentar_transitorio(_una_vez, "sembrar_plan")
        return await self._sembrar(tenant_id, config, session)

    async def _sembrar(self, tenant_id: str, config: ConfigContable | None, session) -> ConfigContable:
        config = await self._config.obtener(tenant_id, session=session) if session is not None else config

        base = [CuentaContable(tenant_id=tenant_id, **c) for c in cuentas_plan_base()]
        await self._cuentas.insertar_faltantes(tenant_id, base, session=session)

        if not config:
            config = ConfigContable(tenant_id=tenant_id)
        # Solo completa roles sin asignar: nunca pisa una elección del contador.
        roles = dict(ROLES_POR_DEFECTO)
        roles.update(config.cuentas_por_rol or {})
        config.cuentas_por_rol = roles
        config.version_plan = VERSION_PLAN
        config.updated_at = datetime.now(UTC)
        return await self._config.guardar(config, session=session)

    async def listar(self, tenant_id: str) -> list[CuentaContable]:
        return await self._cuentas.listar(tenant_id)

    async def crear_cuenta(
        self,
        tenant_id: str,
        codigo: str,
        nombre: str,
        tipo: TipoCuenta,
        es_cuenta_de_detalle: bool = True,
        descripcion: str | None = None,
        naturaleza: NaturalezaCuenta | None = None,
    ) -> CuentaContable:
        codigo = codigo.strip()
        if not codigo_valido(codigo):
            raise ContabilidadError("El código debe tener la forma 1.1.4 (números separados por puntos).")
        existentes = await self._cuentas.por_codigos(tenant_id, [codigo])
        if codigo in existentes:
            raise ContabilidadError(f"Ya existe la cuenta {codigo}.")

        padre_codigo = codigo.rsplit(".", 1)[0] if "." in codigo else None
        if padre_codigo:
            padre = (await self._cuentas.por_codigos(tenant_id, [padre_codigo])).get(padre_codigo)
            if not padre:
                raise ContabilidadError(f"No existe la cuenta padre {padre_codigo}.")
            if padre.es_cuenta_de_detalle:
                raise ContabilidadError(
                    f"La cuenta {padre_codigo} es de detalle (recibe movimientos); "
                    "no puede tener subcuentas."
                )
            if padre.tipo != tipo and not (padre.tipo == TipoCuenta.COSTO and tipo == TipoCuenta.GASTO):
                raise ContabilidadError(f"La subcuenta debe ser del mismo tipo que {padre_codigo} ({padre.tipo.value}).")

        cuenta = CuentaContable(
            tenant_id=tenant_id,
            codigo=codigo,
            nombre=nombre.strip(),
            tipo=tipo,
            naturaleza=naturaleza or _NATURALEZA_POR_TIPO[tipo],
            padre_id=padre_codigo,
            nivel=codigo.count(".") + 1,
            es_cuenta_de_detalle=es_cuenta_de_detalle,
            descripcion=descripcion,
        )
        return await self._cuentas.guardar(cuenta)

    async def editar_cuenta(
        self,
        tenant_id: str,
        cuenta_id: str,
        nombre: str | None = None,
        descripcion: str | None = None,
        es_cuenta_de_detalle: bool | None = None,
    ) -> CuentaContable:
        cuenta = await self._cuentas.por_id(tenant_id, cuenta_id)
        if not cuenta:
            raise RecursoNoEncontrado("Cuenta no encontrada.")
        if es_cuenta_de_detalle and not cuenta.es_cuenta_de_detalle:
            hijos = [c for c in await self._cuentas.listar(tenant_id) if c.codigo.startswith(cuenta.codigo + ".")]
            if hijos:
                raise ContabilidadError("La cuenta tiene subcuentas: no puede convertirse en cuenta de detalle.")
        if nombre is not None and nombre.strip():
            cuenta.nombre = nombre.strip()
        if descripcion is not None:
            cuenta.descripcion = descripcion
        if es_cuenta_de_detalle is not None and es_cuenta_de_detalle != cuenta.es_cuenta_de_detalle:
            if not es_cuenta_de_detalle and await self._cuentas.tiene_movimientos(tenant_id, cuenta_id):
                raise ContabilidadError("La cuenta tiene movimientos: no puede convertirse en cuenta de grupo.")
            cuenta.es_cuenta_de_detalle = es_cuenta_de_detalle
        return await self._cuentas.guardar(cuenta)

    async def obtener_config(self, tenant_id: str) -> ConfigContable:
        return await self.asegurar_plan(tenant_id)

    async def actualizar_config(
        self,
        tenant_id: str,
        usuario_id: str,
        usuario_nombre: str | None,
        puede_reabrir: bool,
        cuentas_por_rol: dict[str, str] | None = None,
        fecha_bloqueo: datetime | None = None,
        quitar_bloqueo: bool = False,
        motivo: str | None = None,
    ) -> ConfigContable:
        """Cambia cuentas por rol y/o el cierre de periodo, con bitácora.

        Cerrar (o adelantar el cierre) lo puede hacer el admin. Reabrir o
        retroceder el cierre exige `puede_reabrir` y un motivo: es lo que
        permitiría registrar asientos retroactivos.
        """
        await self.asegurar_plan(tenant_id)
        if cuentas_por_rol:
            await self._validar_roles(tenant_id, cuentas_por_rol)

        async def _una_vez() -> ConfigContable:
            async with self._uow_factory() as uow:  # type: ignore[misc]
                config = await self._config.obtener(tenant_id, session=uow.session)
                if config is None:
                    raise RecursoNoEncontrado("Configuración contable no encontrada.")
                cambios: list[CambioConfigContable] = []
                if cuentas_por_rol:
                    diff = {r: c for r, c in cuentas_por_rol.items() if config.cuentas_por_rol.get(r) != c}
                    if diff:
                        detalle = ", ".join(
                            f"{r}: {config.cuentas_por_rol.get(r, '-')} → {c}" for r, c in sorted(diff.items())
                        )
                        cambios.append(self._cambio(usuario_id, usuario_nombre, "ROLES", detalle, motivo))
                        config.cuentas_por_rol = {**config.cuentas_por_rol, **diff}
                if quitar_bloqueo or fecha_bloqueo is not None:
                    cambio = self._cambiar_bloqueo(
                        config, None if quitar_bloqueo else fecha_bloqueo, puede_reabrir, motivo,
                        usuario_id, usuario_nombre,
                    )
                    if cambio:
                        cambios.append(cambio)
                if cambios:
                    config.historial = [*config.historial, *cambios][-200:]
                    config.updated_at = datetime.now(UTC)
                    config.updated_by_id = usuario_id
                    await self._config.guardar(config, session=uow.session)
                return config

        return await reintentar_transitorio(_una_vez, "config_contable")

    async def _validar_roles(self, tenant_id: str, cuentas_por_rol: dict[str, str]) -> None:
        roles_validos = {r.value for r in RolContable}
        desconocidos = set(cuentas_por_rol) - roles_validos
        if desconocidos:
            raise ContabilidadError(f"Roles desconocidos: {', '.join(sorted(desconocidos))}.")
        cuentas = await self._cuentas.por_codigos(tenant_id, list(cuentas_por_rol.values()))
        for rol, codigo in cuentas_por_rol.items():
            cuenta = cuentas.get(codigo)
            if not cuenta:
                raise ContabilidadError(f"{rol}: la cuenta {codigo} no existe.")
            if not cuenta.es_cuenta_de_detalle:
                raise ContabilidadError(f"{rol}: la cuenta {codigo} es de grupo; elige una de detalle.")
            permitidos = _TIPOS_POR_ROL[RolContable(rol)]
            if cuenta.tipo not in permitidos:
                tipos = " o ".join(sorted(t.value for t in permitidos))
                raise ContabilidadError(f"{rol}: la cuenta {codigo} es de {cuenta.tipo.value}; debe ser de {tipos}.")

    def _cambiar_bloqueo(
        self,
        config: ConfigContable,
        fecha: datetime | None,
        puede_reabrir: bool,
        motivo: str | None,
        usuario_id: str,
        usuario_nombre: str | None,
    ) -> CambioConfigContable | None:
        nuevo = fin_de_dia_bolivia(fecha) if fecha is not None else None
        if nuevo is not None and utc_to_bolivia(nuevo).date() >= now_bolivia().date():
            raise ContabilidadError("Solo se pueden cerrar días ya terminados (como máximo, hasta ayer).")
        anterior = config.fecha_bloqueo
        if anterior is not None and anterior.tzinfo is None:
            anterior = anterior.replace(tzinfo=UTC)  # Mongo devuelve fechas naive en UTC
        if nuevo == anterior:
            return None
        reabre = anterior is not None and (nuevo is None or nuevo < anterior)
        if reabre:
            if not puede_reabrir:
                raise PermisoContableError("Reabrir un periodo cerrado solo lo autoriza el superadministrador.")
            if not motivo or len(motivo.strip()) < 5:
                raise ContabilidadError("Indica el motivo de la reapertura (mínimo 5 caracteres).")
        config.fecha_bloqueo = nuevo
        return self._cambio(
            usuario_id, usuario_nombre, "REAPERTURA" if reabre else "BLOQUEO",
            f"{_fmt(anterior)} → {_fmt(nuevo)}", motivo,
        )

    @staticmethod
    def _cambio(usuario_id, usuario_nombre, tipo: str, detalle: str, motivo: str | None) -> CambioConfigContable:
        return CambioConfigContable(
            usuario_id=usuario_id, usuario_nombre=usuario_nombre, tipo=tipo, detalle=detalle,
            motivo=motivo.strip() if motivo else None,
        )
