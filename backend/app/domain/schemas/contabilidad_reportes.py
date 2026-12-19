"""DTOs de los reportes contables desde el libro mayor (Fase 2).

Se construyen con model_validate(objeto) leyendo atributos (from_attributes):
el dominio no depende de las dataclasses de la capa de aplicación.
"""
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict

from app.domain.models.base import DecimalMoney
from app.domain.models.contabilidad import NaturalezaCuenta, TipoCuenta


class FilaCuentaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    cuenta_id: str
    codigo: str
    nombre: str
    tipo: TipoCuenta
    nivel: int
    es_detalle: bool
    debe: DecimalMoney
    haber: DecimalMoney
    saldo: DecimalMoney
    saldo_deudor: DecimalMoney
    saldo_acreedor: DecimalMoney



class SeccionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    titulo: str
    filas: list[FilaCuentaOut]
    total: DecimalMoney



class SumasYSaldosOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    desde: date | None = None
    hasta: date | None = None
    filas: list[FilaCuentaOut]
    total_debe: DecimalMoney
    total_haber: DecimalMoney
    total_saldo_deudor: DecimalMoney
    total_saldo_acreedor: DecimalMoney
    no_clasificado_debe: DecimalMoney
    no_clasificado_haber: DecimalMoney
    cuadra: bool



class EstadoResultadosMayorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    desde: date | None = None
    hasta: date | None = None
    ingresos: SeccionOut
    costos: SeccionOut
    gastos: SeccionOut
    utilidad_bruta: DecimalMoney
    resultado: DecimalMoney



class BalanceMayorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    corte: date | None = None
    activo: SeccionOut
    pasivo: SeccionOut
    patrimonio: SeccionOut
    resultado_gestion: DecimalMoney
    resultados_anteriores: DecimalMoney
    total_patrimonio: DecimalMoney
    total_pasivo_patrimonio: DecimalMoney
    diferencia: DecimalMoney
    cuadra: bool



class CuentaMayorOut(BaseModel):
    id: str
    codigo: str
    nombre: str
    tipo: TipoCuenta
    naturaleza: NaturalezaCuenta
    es_detalle: bool


class MovimientoMayorOut(BaseModel):
    fecha: datetime
    asiento_id: str
    asiento_codigo: str | None
    cuenta_codigo: str
    descripcion: str | None
    referencia_tipo: str | None
    referencia_id: str | None
    sucursal_id: str | None
    tercero_id: str | None
    debe: DecimalMoney
    haber: DecimalMoney
    saldo: DecimalMoney


class LibroMayorOut(BaseModel):
    cuenta: CuentaMayorOut
    saldo_inicial: DecimalMoney
    total_debe: DecimalMoney
    total_haber: DecimalMoney
    saldo_final: DecimalMoney
    movimientos: list[MovimientoMayorOut]
    total: int
    page: int
    pages: int
