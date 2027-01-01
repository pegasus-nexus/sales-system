"""DTOs del módulo contable. Los importes usan DecimalMoney (Decimal internamente)."""
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

from app.domain.models.base import DecimalMoney
from app.domain.models.contabilidad import (
    AsientoContable,
    ConfigContable,
    CuentaContable,
    NaturalezaCuenta,
    TipoCuenta,
    TipoDiario,
)


class CuentaIn(BaseModel):
    codigo: str = Field(min_length=1, max_length=20, pattern=r"^\s*[0-9]+(\.[0-9]+)*\s*$")
    nombre: str = Field(min_length=2, max_length=120)
    tipo: TipoCuenta
    naturaleza: NaturalezaCuenta | None = None
    es_cuenta_de_detalle: bool = True
    descripcion: str | None = Field(default=None, max_length=500)


class CuentaUpdateIn(BaseModel):
    nombre: str | None = Field(default=None, min_length=2, max_length=120)
    descripcion: str | None = Field(default=None, max_length=500)
    es_cuenta_de_detalle: bool | None = None


class CuentaOut(BaseModel):
    id: str
    codigo: str
    nombre: str
    tipo: TipoCuenta
    naturaleza: NaturalezaCuenta
    padre_id: str | None
    nivel: int
    es_cuenta_de_detalle: bool
    descripcion: str | None

    @classmethod
    def de(cls, c: CuentaContable) -> "CuentaOut":
        return cls(
            id=str(c.id), codigo=c.codigo, nombre=c.nombre, tipo=c.tipo, naturaleza=c.naturaleza,
            padre_id=c.padre_id, nivel=c.nivel, es_cuenta_de_detalle=c.es_cuenta_de_detalle,
            descripcion=c.descripcion,
        )


class LineaManualIn(BaseModel):
    cuenta_codigo: str = Field(min_length=1, max_length=20, pattern=r"^\s*[0-9]+(\.[0-9]+)*\s*$")
    debe: DecimalMoney = Decimal("0.00")
    haber: DecimalMoney = Decimal("0.00")
    descripcion: str | None = Field(default=None, max_length=200)
    sucursal_id: str | None = None
    tercero_id: str | None = None
    tercero_tipo: str | None = Field(default=None, pattern="^(CLIENTE|PROVEEDOR)$")


class AsientoManualIn(BaseModel):
    fecha: datetime
    descripcion: str = Field(min_length=3, max_length=300)
    diario: TipoDiario = TipoDiario.GENERAL
    sucursal_id: str | None = None
    lineas: list[LineaManualIn] = Field(min_length=2, max_length=200)


class ReversaIn(BaseModel):
    motivo: str = Field(min_length=3, max_length=300)
    fecha: datetime | None = None


class LineaOut(BaseModel):
    cuenta_id: str
    cuenta_codigo: str
    cuenta_nombre: str
    debe: DecimalMoney
    haber: DecimalMoney
    descripcion: str | None = None
    sucursal_id: str | None = None
    tercero_id: str | None = None
    tercero_tipo: str | None = None


class AsientoOut(BaseModel):
    id: str
    numero: int
    codigo: str | None
    diario: str
    gestion: int | None
    estado: str
    fecha: datetime
    descripcion: str
    lineas: list[LineaOut]
    total_debe: DecimalMoney
    total_haber: DecimalMoney
    sucursal_id: str | None
    referencia_tipo: str | None
    referencia_id: str | None
    es_automatico: bool
    reversa_de_id: str | None
    revertido_por_id: str | None
    motivo_reversa: str | None
    anulado: bool
    hash: str | None
    creado_por: str | None
    created_at: datetime

    @classmethod
    def de(cls, a: AsientoContable) -> "AsientoOut":
        diario = a.diario.value if hasattr(a.diario, "value") else str(a.diario)
        estado = a.estado.value if hasattr(a.estado, "value") else str(a.estado)
        return cls(
            id=str(a.id), numero=a.numero, codigo=a.codigo, diario=diario, gestion=a.gestion,
            estado=estado, fecha=a.fecha, descripcion=a.descripcion,
            lineas=[LineaOut(**ln.model_dump()) for ln in a.lineas],
            total_debe=a.total_debe, total_haber=a.total_haber, sucursal_id=a.sucursal_id,
            referencia_tipo=a.referencia_tipo, referencia_id=a.referencia_id,
            es_automatico=a.es_automatico, reversa_de_id=a.reversa_de_id,
            revertido_por_id=a.revertido_por_id, motivo_reversa=a.motivo_reversa,
            anulado=a.anulado or estado == "REVERTIDO", hash=a.hash, creado_por=a.creado_por,
            created_at=a.created_at,
        )


class AsientosPaginaOut(BaseModel):
    items: list[AsientoOut]
    total: int
    page: int
    pages: int


class ConfigIn(BaseModel):
    cuentas_por_rol: dict[str, str] | None = None
    fecha_bloqueo: datetime | None = None
    quitar_bloqueo: bool = False
    motivo: str | None = Field(default=None, max_length=300)

    @field_validator("cuentas_por_rol")
    @classmethod
    def _limpiar(cls, v: dict[str, str] | None) -> dict[str, str] | None:
        return {k.strip(): c.strip() for k, c in v.items()} if v else v


class CambioConfigOut(BaseModel):
    fecha: datetime
    usuario_nombre: str | None
    tipo: str
    detalle: str
    motivo: str | None


class ConfigOut(BaseModel):
    cuentas_por_rol: dict[str, str]
    fecha_bloqueo: datetime | None
    version_plan: str | None
    updated_at: datetime
    historial: list[CambioConfigOut] = []

    @classmethod
    def de(cls, c: ConfigContable) -> "ConfigOut":
        return cls(
            cuentas_por_rol=c.cuentas_por_rol, fecha_bloqueo=c.fecha_bloqueo,
            version_plan=c.version_plan, updated_at=c.updated_at,
            historial=[
                CambioConfigOut(
                    fecha=h.fecha, usuario_nombre=h.usuario_nombre, tipo=h.tipo,
                    detalle=h.detalle, motivo=h.motivo,
                )
                for h in reversed(c.historial[-20:])
            ],
        )


class SaldoCuentaOut(BaseModel):
    cuenta_id: str
    codigo: str
    debe: DecimalMoney
    haber: DecimalMoney
    saldo: DecimalMoney
