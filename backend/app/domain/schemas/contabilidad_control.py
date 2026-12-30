"""Contratos de control: cobros QR, revisión de integridad, apertura, fondos y auxiliares."""
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from app.domain.models.contabilidad import (
    AsientoContable,
    HallazgoContable,
    RevisionContable,
)

Monto = Field(ge=0, le=Decimal("999999999.99"), max_digits=11, decimal_places=2)


class CobroQROut(BaseModel):
    asiento_id: str
    asiento_codigo: str | None
    fecha: datetime
    descripcion: str
    origen: str | None
    origen_id: str | None
    sucursal_id: str | None
    registrado_por: str | None
    monto: float
    estado: str
    monto_recibido: float | None
    banco: str | None
    referencia: str | None
    confirmado_at: datetime | None
    confirmado_por: str | None

    @classmethod
    def de(cls, a: AsientoContable) -> "CobroQROut":
        c = a.cobro_qr
        return cls(
            asiento_id=str(a.id), asiento_codigo=a.codigo, fecha=a.fecha, descripcion=a.descripcion,
            origen=a.referencia_tipo, origen_id=a.referencia_id, sucursal_id=a.sucursal_id, registrado_por=a.creado_por,
            monto=float(c.monto), estado=c.estado.value,
            monto_recibido=float(c.monto_recibido) if c.monto_recibido is not None else None,
            banco=c.banco, referencia=c.referencia, confirmado_at=c.confirmado_at, confirmado_por=c.confirmado_por,
        )


class CobrosQRPaginaOut(BaseModel):
    items: list[CobroQROut]
    total: int
    monto_total: float
    page: int
    pages: int


class ConfirmarCobroIn(BaseModel):
    banco: str = Field(min_length=2, max_length=80)
    referencia: str = Field(min_length=1, max_length=80)
    monto_recibido: Decimal = Monto


class MotivoIn(BaseModel):
    motivo: str = Field(min_length=5, max_length=300)


class HallazgoOut(BaseModel):
    codigo: str
    severidad: str
    titulo: str
    detalle: str
    cantidad: int
    diferencia: float | None
    ejemplos: list[str]

    @classmethod
    def de(cls, h: HallazgoContable) -> "HallazgoOut":
        return cls(
            codigo=h.codigo, severidad=h.severidad.value, titulo=h.titulo, detalle=h.detalle, cantidad=h.cantidad,
            diferencia=float(h.diferencia) if h.diferencia is not None else None, ejemplos=h.ejemplos,
        )


class RevisionOut(BaseModel):
    id: str
    dia: str
    automatica: bool
    estado: str
    hallazgos: list[HallazgoOut]
    controles: list[str]
    solicitada_por: str | None
    created_at: datetime
    terminada_at: datetime | None

    @classmethod
    def de(cls, r: RevisionContable) -> "RevisionOut":
        return cls(
            id=str(r.id), dia=r.dia, automatica=r.automatica, estado=r.estado,
            hallazgos=[HallazgoOut.de(h) for h in r.hallazgos], controles=r.controles, solicitada_por=r.solicitada_por,
            created_at=r.created_at, terminada_at=r.terminada_at,
        )


class CajaInicialIn(BaseModel):
    sucursal_id: str = Field(min_length=1, max_length=60)
    monto: Decimal = Monto


class AperturaIn(BaseModel):
    caja: list[CajaInicialIn] = Field(default=[], max_length=200)
    bancos: Decimal = Field(default=Decimal("0"), ge=0, max_digits=11, decimal_places=2)
    tarjetas: Decimal = Field(default=Decimal("0"), ge=0, max_digits=11, decimal_places=2)
    activos_fijos: Decimal = Field(default=Decimal("0"), ge=0, max_digits=11, decimal_places=2)
    prestamos: Decimal = Field(default=Decimal("0"), ge=0, max_digits=11, decimal_places=2)


class AperturaEstadoOut(BaseModel):
    registrada: bool
    asiento_id: str | None
    asiento_codigo: str | None
    fecha: datetime | None
    inventario: float
    clientes: float
    proveedores: float


class FondosIn(BaseModel):
    tipo: Literal["DEPOSITO", "RETIRO", "ACREDITACION_TARJETA"]
    monto: Decimal = Field(gt=0, max_digits=11, decimal_places=2)
    comision: Decimal = Field(default=Decimal("0"), ge=0, max_digits=11, decimal_places=2)
    fecha: datetime
    referencia: str = Field(min_length=1, max_length=120)
    sucursal_id: str | None = None


class AuxiliarFilaOut(BaseModel):
    tercero_id: str | None
    nombre: str
    tramos: list[float]
    saldo: float
    saldo_libro: float
    diferencia: float


class AuxiliarOut(BaseModel):
    cuenta_codigo: str
    cuenta_id: str | None
    filas: list[AuxiliarFilaOut]
    total: float
    total_libro: float
