"""Modelos del módulo de contabilidad (libro diario / mayor).

Principios (ver docs/contabilidad/AUDITORIA_CONTABILIDAD.md, sección 3):
- Un asiento PUBLICADO no se edita ni se borra: se revierte con un contraasiento.
- Toda línea vive también en `mayor_movimientos` (una fila por línea) para
  que el libro mayor y las sumas y saldos se lean por índice, sin $unwind.
- Numeración correlativa por tenant + diario + gestión, con hash encadenado
  SHA-256 (estilo Odoo "inalterability") para detectar alteraciones directas.
"""
import enum
from datetime import UTC, datetime
from decimal import Decimal

from beanie import Document
from pydantic import BaseModel, Field
from pymongo import IndexModel

from app.domain.models.base import DecimalMoney, SoftDeleteMixin


def _ahora() -> datetime:
    return datetime.now(UTC)


class TipoCuenta(str, enum.Enum):
    ACTIVO = "ACTIVO"
    PASIVO = "PASIVO"
    PATRIMONIO = "PATRIMONIO"
    INGRESO = "INGRESO"
    COSTO = "COSTO"
    GASTO = "GASTO"


class NaturalezaCuenta(str, enum.Enum):
    DEUDORA = "DEUDORA"  # Activo, Costo, Gasto
    ACREEDORA = "ACREEDORA"  # Pasivo, Patrimonio, Ingreso


class TipoDiario(str, enum.Enum):
    VENTAS = "VENTAS"
    COMPRAS = "COMPRAS"
    CAJA = "CAJA"
    BANCO = "BANCO"
    INVENTARIO = "INVENTARIO"
    GENERAL = "GENERAL"


PREFIJO_DIARIO: dict[TipoDiario, str] = {
    TipoDiario.VENTAS: "VTA",
    TipoDiario.COMPRAS: "CMP",
    TipoDiario.CAJA: "CAJ",
    TipoDiario.BANCO: "BAN",
    TipoDiario.INVENTARIO: "INV",
    TipoDiario.GENERAL: "GRL",
}


class EstadoAsiento(str, enum.Enum):
    PUBLICADO = "PUBLICADO"
    REVERTIDO = "REVERTIDO"  # publicado y anulado por un contraasiento enlazado


class RolContable(str, enum.Enum):
    """Roles que el posting automático resuelve a una cuenta vía ConfigContable."""

    CAJA_EFECTIVO = "CAJA_EFECTIVO"
    BANCO_QR = "BANCO_QR"
    QR_POR_CONFIRMAR = "QR_POR_CONFIRMAR"
    TARJETAS_POR_COBRAR = "TARJETAS_POR_COBRAR"
    CXC_CLIENTES = "CXC_CLIENTES"
    INVENTARIO = "INVENTARIO"
    CXP_PROVEEDORES = "CXP_PROVEEDORES"
    VENTAS = "VENTAS"
    COSTO_VENTAS = "COSTO_VENTAS"
    GASTOS_CAJA = "GASTOS_CAJA"
    INGRESOS_CAJA_POR_CLASIFICAR = "INGRESOS_CAJA_POR_CLASIFICAR"
    OTROS_INGRESOS = "OTROS_INGRESOS"
    MERMAS_INVENTARIO = "MERMAS_INVENTARIO"
    INVENTARIO_EN_TRANSITO = "INVENTARIO_EN_TRANSITO"
    INGRESOS_DIFERIDOS = "INGRESOS_DIFERIDOS"
    DIFERENCIAS_CAJA = "DIFERENCIAS_CAJA"
    COMISIONES_FINANCIERAS = "COMISIONES_FINANCIERAS"
    CAPITAL = "CAPITAL"


class CuentaContable(Document, SoftDeleteMixin):
    """Plan de cuentas. Solo las cuentas de detalle reciben movimientos."""

    tenant_id: str
    codigo: str  # p.ej. "1.1.1.01"
    nombre: str
    tipo: TipoCuenta
    naturaleza: NaturalezaCuenta
    padre_id: str | None = None  # código de la cuenta padre
    nivel: int = 1
    es_cuenta_de_detalle: bool = True
    descripcion: str | None = None
    # Obsoleto: los saldos se derivan del mayor. Se conserva para no romper
    # documentos existentes; el posting ya no lo escribe.
    saldo_actual: DecimalMoney = Field(default=Decimal("0.00"))
    created_at: datetime = Field(default_factory=_ahora)

    class Settings:
        name = "cuentas_contables"
        # El índice único (tenant_id, codigo) lo crea el script de migración
        # contabilidad_fase1 tras verificar que no haya duplicados: declararlo
        # aquí haría fallar el arranque si la BD ya tuviera códigos repetidos.
        indexes = [
            # Un código activo por tenant (las inactivas quedan como historia).
            IndexModel(
                [("tenant_id", 1), ("codigo", 1)],
                unique=True,
                partialFilterExpression={"is_active": True},
                name="uq_tenant_codigo_activa",
            ),
            [("tenant_id", 1), ("tipo", 1), ("is_active", 1)],
        ]


class LineaAsiento(BaseModel):
    cuenta_id: str
    cuenta_codigo: str
    cuenta_nombre: str
    debe: DecimalMoney = Field(default=Decimal("0.00"))
    haber: DecimalMoney = Field(default=Decimal("0.00"))
    descripcion: str | None = None
    sucursal_id: str | None = None
    tercero_id: str | None = None  # cliente o proveedor
    tercero_tipo: str | None = None  # "CLIENTE" | "PROVEEDOR"


class EstadoCobroQR(str, enum.Enum):
    PENDIENTE = "PENDIENTE"  # el cliente dice que pagó; nadie lo vio aún en el banco
    CONFIRMADO = "CONFIRMADO"
    ANULADO = "ANULADO"  # la operación de origen se anuló


class CobroQR(BaseModel):
    """Seguimiento de un cobro por QR o transferencia hasta que se confirma en el banco.

    Es estado operativo del asiento de origen, no parte del hecho contable: queda
    fuera del hash. La confirmación en sí es otro asiento (diario BANCO), que sí
    entra en la cadena.
    """

    monto: DecimalMoney
    cuenta_codigo: str  # cuenta de tránsito usada en el asiento de origen
    estado: EstadoCobroQR = EstadoCobroQR.PENDIENTE
    monto_recibido: DecimalMoney | None = None
    banco: str | None = None
    referencia: str | None = None
    confirmado_at: datetime | None = None
    confirmado_por: str | None = None
    asiento_confirmacion_id: str | None = None


class AsientoContable(Document):
    """Asiento contable (comprobante). Inmutable una vez publicado."""

    tenant_id: str
    numero: int  # correlativo por tenant + diario + gestión
    codigo: str | None = None  # p.ej. "VTA-2026-000123"
    diario: TipoDiario = TipoDiario.GENERAL
    gestion: int | None = None
    estado: EstadoAsiento = EstadoAsiento.PUBLICADO
    fecha: datetime
    descripcion: str
    lineas: list[LineaAsiento] = []
    total_debe: DecimalMoney = Field(default=Decimal("0.00"))
    total_haber: DecimalMoney = Field(default=Decimal("0.00"))
    sucursal_id: str | None = None

    referencia_tipo: str | None = None  # "VENTA", "COMPRA", "CAJA", "ABONO", "MANUAL", "REVERSA"
    referencia_id: str | None = None
    clave_idempotencia: str | None = None  # p.ej. "VENTA:<id>" — única por tenant
    es_automatico: bool = False

    reversa_de_id: str | None = None  # este asiento revierte a…
    revertido_por_id: str | None = None  # …y este es su contraasiento
    motivo_reversa: str | None = None

    hash_previo: str | None = None
    hash: str | None = None

    creado_por_id: str | None = None
    creado_por: str | None = None  # nombre legible (snapshot)
    created_at: datetime = Field(default_factory=_ahora)

    cobro_qr: CobroQR | None = None

    # Compatibilidad con asientos anteriores a la Fase 1.
    anulado: bool = False

    class Settings:
        name = "asientos_contables"
        indexes = [
            [("tenant_id", 1), ("fecha", -1), ("numero", -1)],
            [("tenant_id", 1), ("referencia_tipo", 1), ("referencia_id", 1)],
            IndexModel(
                [("tenant_id", 1), ("cobro_qr.estado", 1), ("fecha", 1)],
                partialFilterExpression={"cobro_qr.estado": {"$exists": True}},
                name="cobros_qr_por_estado",
            ),
            IndexModel(
                [("tenant_id", 1), ("clave_idempotencia", 1)],
                unique=True,
                partialFilterExpression={"clave_idempotencia": {"$type": "string"}},
                name="uq_tenant_clave_idempotencia",
            ),
            IndexModel(
                [("tenant_id", 1), ("diario", 1), ("gestion", 1), ("numero", 1)],
                unique=True,
                partialFilterExpression={"gestion": {"$type": "int"}},
                name="uq_tenant_diario_gestion_numero",
            ),
        ]


class MayorMovimiento(Document):
    """Una fila por línea de asiento: base del libro mayor y sumas y saldos."""

    tenant_id: str
    asiento_id: str
    asiento_codigo: str | None = None
    diario: TipoDiario
    fecha: datetime
    cuenta_id: str
    cuenta_codigo: str
    debe: DecimalMoney = Field(default=Decimal("0.00"))
    haber: DecimalMoney = Field(default=Decimal("0.00"))
    sucursal_id: str | None = None
    tercero_id: str | None = None
    tercero_tipo: str | None = None
    descripcion: str | None = None
    referencia_tipo: str | None = None
    referencia_id: str | None = None

    class Settings:
        name = "mayor_movimientos"
        indexes = [
            [("tenant_id", 1), ("cuenta_id", 1), ("fecha", 1), ("_id", 1)],
            [("tenant_id", 1), ("fecha", 1)],
            [("tenant_id", 1), ("sucursal_id", 1), ("fecha", 1)],
            [("tenant_id", 1), ("tercero_id", 1), ("fecha", 1)],
            [("tenant_id", 1), ("asiento_id", 1)],
        ]


class SecuenciaContable(Document):
    """Contador atómico por tenant + diario + gestión, con el último hash."""

    tenant_id: str
    diario: TipoDiario
    gestion: int
    ultimo_numero: int = 0
    ultimo_hash: str | None = None

    class Settings:
        name = "secuencias_contables"
        indexes = [
            IndexModel(
                [("tenant_id", 1), ("diario", 1), ("gestion", 1)],
                unique=True,
                name="uq_tenant_diario_gestion",
            ),
        ]


class CambioConfigContable(BaseModel):
    """Bitácora inmutable de cambios sensibles (cierre/reapertura de periodo, cuentas por rol)."""

    fecha: datetime = Field(default_factory=_ahora)
    usuario_id: str | None = None
    usuario_nombre: str | None = None
    tipo: str  # BLOQUEO | REAPERTURA | ROLES
    detalle: str
    motivo: str | None = None


class ConfigContable(Document):
    """Configuración contable por tenant: mapa rol -> código de cuenta y bloqueo."""

    tenant_id: str
    cuentas_por_rol: dict[str, str] = {}
    # Nada con fecha <= fecha_bloqueo puede publicarse (periodo cerrado).
    fecha_bloqueo: datetime | None = None
    version_plan: str | None = None
    updated_at: datetime = Field(default_factory=_ahora)
    updated_by_id: str | None = None
    historial: list[CambioConfigContable] = []

    class Settings:
        name = "config_contable"
        indexes = [IndexModel([("tenant_id", 1)], unique=True, name="uq_tenant")]


class SeveridadHallazgo(str, enum.Enum):
    CRITICO = "CRITICO"  # los libros no reflejan la operación
    ADVERTENCIA = "ADVERTENCIA"  # algo que una persona debe revisar


class HallazgoContable(BaseModel):
    codigo: str
    severidad: SeveridadHallazgo
    titulo: str
    detalle: str
    cantidad: int = 1
    diferencia: DecimalMoney | None = None
    ejemplos: list[str] = []


class RevisionContable(Document):
    """Resultado de una revisión de integridad (diaria automática o pedida a mano)."""

    tenant_id: str
    dia: str  # YYYY-MM-DD en hora de Bolivia
    automatica: bool = False
    estado: str = "EN_CURSO"  # EN_CURSO | OK | ADVERTENCIA | CRITICO | ERROR
    hallazgos: list[HallazgoContable] = []
    controles: list[str] = []  # controles ejecutados
    solicitada_por: str | None = None
    created_at: datetime = Field(default_factory=_ahora)
    terminada_at: datetime | None = None

    class Settings:
        name = "revisiones_contables"
        indexes = [
            [("tenant_id", 1), ("created_at", -1)],
            # Una sola revisión automática por día aunque haya varias instancias del servidor.
            IndexModel(
                [("tenant_id", 1), ("dia", 1)],
                unique=True,
                partialFilterExpression={"automatica": True},
                name="uq_tenant_dia_automatica",
            ),
        ]
