"""Interfaces de repositorio del módulo contable.

Los servicios contables dependen de estas abstracciones; la implementación
MongoDB vive en app/infrastructure/repositories/mongo_contabilidad_repository.py.
Todas las operaciones reciben `tenant_id` explícito y `session` opcional para
participar en la transacción (Unit of Work) de la operación de negocio.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from app.domain.models.contabilidad import (
    AsientoContable,
    CobroQR,
    ConfigContable,
    CuentaContable,
    EstadoCobroQR,
    MayorMovimiento,
    TipoDiario,
)


@dataclass(frozen=True)
class FiltroAsientos:
    fecha_inicio: datetime | None = None
    fecha_fin: datetime | None = None
    referencia_tipo: str | None = None
    diario: TipoDiario | None = None
    sucursal_id: str | None = None


class CuentaContableRepository(ABC):
    @abstractmethod
    async def listar(
        self, tenant_id: str, session=None, incluir_inactivas: bool = False
    ) -> list[CuentaContable]:
        """Plan ordenado por código. Los reportes incluyen inactivas (pueden tener historia)."""

    @abstractmethod
    async def por_codigos(
        self, tenant_id: str, codigos: list[str], session=None
    ) -> dict[str, CuentaContable]: ...

    @abstractmethod
    async def por_id(self, tenant_id: str, cuenta_id: str, session=None) -> CuentaContable | None: ...

    @abstractmethod
    async def insertar_faltantes(
        self, tenant_id: str, cuentas: list[CuentaContable], session=None
    ) -> int:
        """Inserta solo las cuentas cuyo código no existe. Devuelve cuántas creó."""

    @abstractmethod
    async def guardar(self, cuenta: CuentaContable, session=None) -> CuentaContable: ...

    @abstractmethod
    async def tiene_movimientos(self, tenant_id: str, cuenta_id: str, session=None) -> bool: ...


class ConfigContableRepository(ABC):
    @abstractmethod
    async def obtener(self, tenant_id: str, session=None) -> ConfigContable | None: ...

    @abstractmethod
    async def guardar(self, config: ConfigContable, session=None) -> ConfigContable: ...


class SecuenciaContableRepository(ABC):
    @abstractmethod
    async def siguiente(
        self, tenant_id: str, diario: TipoDiario, gestion: int, session=None
    ) -> tuple[int, str | None]:
        """Incrementa atómicamente el correlativo. Devuelve (numero, hash_previo)."""

    @abstractmethod
    async def registrar_hash(
        self, tenant_id: str, diario: TipoDiario, gestion: int, numero: int, hash_: str, session=None
    ) -> None: ...

    @abstractmethod
    async def estado(self, tenant_id: str, diario: TipoDiario, gestion: int) -> tuple[int, str | None]:
        """(ultimo_numero, ultimo_hash) registrados; (0, None) si la secuencia no existe."""


class AsientoContableRepository(ABC):
    @abstractmethod
    async def por_id(self, tenant_id: str, asiento_id: str, session=None) -> AsientoContable | None: ...

    @abstractmethod
    async def por_clave(self, tenant_id: str, clave: str, session=None) -> AsientoContable | None: ...

    @abstractmethod
    async def insertar(
        self, asiento: AsientoContable, movimientos: list[MayorMovimiento], session=None
    ) -> AsientoContable:
        """Inserta el asiento y sus filas del mayor en la misma sesión."""

    @abstractmethod
    async def marcar_revertido(
        self, tenant_id: str, asiento_id: str, reversa_id: str, motivo: str, session=None
    ) -> bool:
        """Única mutación permitida sobre un asiento publicado. Atómica y condicional:
        devuelve False si el asiento ya estaba revertido."""

    @abstractmethod
    async def listar(
        self, tenant_id: str, filtro: FiltroAsientos, skip: int, limit: int, session=None
    ) -> tuple[list[AsientoContable], int]: ...

    @abstractmethod
    async def saldos_por_cuenta(
        self, tenant_id: str, hasta: datetime | None = None, sucursal_id: str | None = None,
        desde: datetime | None = None, cuenta_ids: list[str] | None = None,
    ) -> dict[str, tuple]:
        """{cuenta_id: (total_debe, total_haber)} desde el mayor, en [desde, hasta], opcionalmente solo esas cuentas."""

    @abstractmethod
    async def movimientos_mayor(
        self, tenant_id: str, cuenta_ids: list[str], desde: datetime | None, hasta: datetime | None,
        sucursal_id: str | None, skip: int, limit: int,
    ) -> tuple[list[MayorMovimiento], int]:
        """Movimientos de las cuentas en el rango, por fecha; y el total del rango."""

    @abstractmethod
    async def suma_primeros_movimientos(
        self, tenant_id: str, cuenta_ids: list[str], desde: datetime | None, hasta: datetime | None,
        sucursal_id: str | None, n: int,
    ) -> tuple:
        """(debe, haber) de los primeros `n` movimientos del rango (saldo arrastrado de páginas previas)."""

    @abstractmethod
    async def cadena(
        self, tenant_id: str, diario: TipoDiario, gestion: int, desde_numero: int, hasta_numero: int, limite: int
    ) -> list[AsientoContable]:
        """Lote de una secuencia, por número, en (desde_numero, hasta_numero] (verificación de hash)."""

    @abstractmethod
    async def vigentes_por_referencia(
        self, tenant_id: str, referencia_tipo: str, referencia_id: str | None = None, session=None
    ) -> list[AsientoContable]:
        """Asientos publicados y no revertidos de un documento (sin contraasientos)."""

    @abstractmethod
    async def contar_por_referencia(
        self, tenant_id: str, referencia_tipo: str, referencia_id: str | None = None, session=None
    ) -> int:
        """Asientos originales de un documento, vigentes o revertidos (para numerar reintentos)."""

    @abstractmethod
    async def actualizar_cobro_qr(
        self, tenant_id: str, asiento_id: str, cobro: CobroQR, estado_actual: EstadoCobroQR, session=None
    ) -> bool:
        """Cambia el seguimiento del cobro solo si sigue en `estado_actual` (evita doble confirmación)."""

    @abstractmethod
    async def listar_cobros_qr(
        self, tenant_id: str, estado: EstadoCobroQR, sucursal_id: str | None, skip: int, limit: int
    ) -> tuple[list[AsientoContable], int, Decimal]:
        """(página, cantidad total, monto total) de cobros QR/transferencia en ese estado."""

    @abstractmethod
    async def totales_mayor(self, tenant_id: str, asiento_ids: list[str]) -> dict[str, tuple]:
        """{asiento_id: (debe, haber, n_movimientos)} según mayor_movimientos."""
