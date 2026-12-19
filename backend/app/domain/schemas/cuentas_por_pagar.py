from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field


class PagoProveedorRequest(BaseModel):
    monto: Decimal = Field(..., gt=0)
    metodo: str = Field(..., min_length=1, max_length=30)
    referencia: Optional[str] = Field(None, max_length=120)


class AnularCompraRequest(BaseModel):
    motivo: str = Field(..., min_length=3, max_length=300)
