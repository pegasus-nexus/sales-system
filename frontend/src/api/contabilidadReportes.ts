import { client } from './client';
import type { AsientoContable, TipoCuenta } from './contabilidad';

// Reportes desde el libro mayor (Fase 2). Fechas como días de Bolivia: YYYY-MM-DD.

export interface FilaCuentaMayor {
  cuenta_id: string;
  codigo: string;
  nombre: string;
  tipo: TipoCuenta;
  nivel: number;
  es_detalle: boolean;
  debe: number;
  haber: number;
  saldo: number;
  saldo_deudor: number;
  saldo_acreedor: number;
}

export interface SeccionMayor {
  titulo: string;
  filas: FilaCuentaMayor[];
  total: number;
}

export interface SumasYSaldos {
  desde: string | null;
  hasta: string | null;
  filas: FilaCuentaMayor[];
  total_debe: number;
  total_haber: number;
  total_saldo_deudor: number;
  total_saldo_acreedor: number;
  /** Movimientos en cuentas de grupo o fuera del plan: si no son cero, no cuadra. */
  no_clasificado_debe: number;
  no_clasificado_haber: number;
  cuadra: boolean;
}

export interface EstadoResultadosMayor {
  desde: string;
  hasta: string;
  ingresos: SeccionMayor;
  costos: SeccionMayor;
  gastos: SeccionMayor;
  utilidad_bruta: number;
  resultado: number;
}

export interface BalanceMayor {
  corte: string;
  activo: SeccionMayor;
  pasivo: SeccionMayor;
  patrimonio: SeccionMayor;
  resultado_gestion: number;
  resultados_anteriores: number;
  total_patrimonio: number;
  total_pasivo_patrimonio: number;
  diferencia: number;
  cuadra: boolean;
}

export interface MovimientoMayor {
  fecha: string;
  asiento_id: string;
  asiento_codigo: string | null;
  cuenta_codigo: string;
  descripcion: string | null;
  referencia_tipo: string | null;
  referencia_id: string | null;
  sucursal_id: string | null;
  tercero_id: string | null;
  debe: number;
  haber: number;
  saldo: number;
}

export interface LibroMayor {
  cuenta: { id: string; codigo: string; nombre: string; tipo: TipoCuenta; naturaleza: 'DEUDORA' | 'ACREEDORA'; es_detalle: boolean };
  saldo_inicial: number;
  total_debe: number;
  total_haber: number;
  saldo_final: number;
  movimientos: MovimientoMayor[];
  total: number;
  page: number;
  pages: number;
}

const qs = (params: Record<string, string | number | undefined>) => {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== '') q.append(k, String(v));
  });
  const s = q.toString();
  return s ? `?${s}` : '';
};

export const getSumasYSaldos = (desde?: string, hasta?: string, sucursalId?: string) =>
  client<SumasYSaldos>(`/contabilidad/mayor/sumas-y-saldos${qs({ desde, hasta, sucursal_id: sucursalId })}`);

export const getEstadoResultadosMayor = (desde: string, hasta: string, sucursalId?: string) =>
  client<EstadoResultadosMayor>(`/contabilidad/mayor/estado-resultados${qs({ desde, hasta, sucursal_id: sucursalId })}`);

export const getBalanceMayor = (corte: string, sucursalId?: string) =>
  client<BalanceMayor>(`/contabilidad/mayor/balance-general${qs({ corte, sucursal_id: sucursalId })}`);

export const getLibroMayor = (
  cuentaId: string,
  params: { desde?: string; hasta?: string; sucursalId?: string; page?: number; limit?: number } = {},
) =>
  client<LibroMayor>(
    `/contabilidad/mayor/cuentas/${encodeURIComponent(cuentaId)}${qs({
      desde: params.desde, hasta: params.hasta, sucursal_id: params.sucursalId, page: params.page, limit: params.limit,
    })}`,
  );

export const getAsiento = (id: string) =>
  client<AsientoContable>(`/contabilidad/asientos/${encodeURIComponent(id)}`);
