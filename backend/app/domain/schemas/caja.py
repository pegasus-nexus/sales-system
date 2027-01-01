"""
Pydantic schemas for the Caja (cash register) domain.
Extracted from caja.py endpoint.

Note: IngresoIn was defined twice in caja.py (duplicate class). Fixed here.
"""

from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator


class AbrirCajaIn(BaseModel):
    """Request body to open a cash register session."""
    monto_inicial: float
    sucursal_id: Optional[str] = None


class CerrarCajaIn(BaseModel):
    """Request body to close a cash register session."""
    monto_fisico_contado: float
    notas: Optional[str] = None


_MONTO_MAX_CAJA = 10_000_000  # tope de cordura para un movimiento manual (Bs)


class GastoIn(BaseModel):
    """Request body to register a manual expense."""
    monto: float = Field(gt=0, le=_MONTO_MAX_CAJA)
    descripcion: Optional[str] = Field(default="Sin descripción", max_length=300)
    categoria_id: Optional[str] = None
    subcategoria_id: Optional[str] = None


class IngresoIn(BaseModel):
    """Request body to register a manual income (non-sale)."""
    monto: float = Field(gt=0, le=_MONTO_MAX_CAJA)
    descripcion: str = Field(min_length=1, max_length=300)
    metodo: Literal["EFECTIVO", "QR", "TARJETA"]

    @field_validator("metodo", mode="before")
    @classmethod
    def _metodo_mayusculas(cls, v):
        # Un método desconocido iría a EFECTIVO en caja pero a otra cuenta en el libro.
        return v.upper().strip() if isinstance(v, str) else v


class CategoriaGastoIn(BaseModel):
    """Request body to create an expense category."""
    nombre: str
    descripcion: Optional[str] = None
    icono: Optional[str] = "receipt"
    partida: Optional[str] = None
    padre_id: Optional[str] = None


class ResumenCaja(BaseModel):
    """Response model for the cash session summary (arqueo)."""
    sesion_id: str
    cajero_name: str
    abierta_at: datetime
    monto_inicial: float
    # Cash drawer totals
    total_efectivo_ventas: float
    total_cambio: float
    total_gastos: float
    total_ajustes: float = 0.0
    saldo_calculado: float
    # Digital channels
    total_qr: float
    total_tarjeta: float
    total_ventas_general: float
    # Manual income
    total_ingresos_efectivo: float = 0.0
    total_ingresos_qr: float = 0.0
    total_ingresos_tarjeta: float = 0.0
    # Discounts
    total_descuentos: float = 0.0
    # Metadata
    num_transacciones: int
    movimientos: List[dict]
