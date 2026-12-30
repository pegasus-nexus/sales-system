import { client } from './client';

// Types
export type TipoCuenta = 'ACTIVO' | 'PASIVO' | 'PATRIMONIO' | 'INGRESO' | 'COSTO' | 'GASTO';

export interface CuentaContable {
  id: string;
  codigo: string;
  nombre: string;
  tipo: TipoCuenta;
  naturaleza: 'DEUDORA' | 'ACREEDORA';
  padre_id: string | null;
  nivel: number;
  es_cuenta_de_detalle: boolean;
  descripcion: string | null;
}

export interface SaldoCuenta {
  cuenta_id: string;
  codigo: string;
  debe: number;
  haber: number;
  saldo: number;
}

export interface EstadoResultados {
  periodo: { inicio: string; fin: string };
  ventas_brutas: number;
  descuentos: number;
  anulaciones: number;
  ventas_netas: number;
  costo_ventas: number;
  utilidad_bruta: number;
  gastos_operativos: number;
  utilidad_operativa: number;
  utilidad_neta: number;
  margen_bruto_pct: number;
  margen_neto_pct: number;
}

export interface BalanceGeneral {
  fecha_corte: string;
  activos: {
    efectivo: number;
    cuentas_cobrar: number;
    inventario: number;
    total: number;
  };
  pasivos: {
    cuentas_pagar: number;
    total: number;
  };
  patrimonio: {
    capital: number;
    resultados_acumulados: number;
    total: number;
  };
  advertencia?: string;
}

export interface FlujoEfectivo {
  periodo: { inicio: string; fin: string };
  operativas: {
    cobros_ventas: number;
    cobros_creditos: number;
    pagos_proveedores: number;
    gastos_operativos: number;
    flujo_neto: number;
  };
  inversion: { total: number };
  financiamiento: { total: number };
  variacion_neta: number;
}

// API functions
export const getPlanCuentas = () => client<CuentaContable[]>('/contabilidad/plan-cuentas');
export const seedPlanCuentas = () => client<CuentaContable[]>('/contabilidad/plan-cuentas/seed', { method: 'POST' });
export const createCuenta = (data: Partial<CuentaContable>) => client<CuentaContable>('/contabilidad/cuentas', { method: 'POST', body: data });
export const updateCuenta = (id: string, data: Partial<CuentaContable>) => client<CuentaContable>(`/contabilidad/cuentas/${id}`, { method: 'PUT', body: data });

export const getEstadoResultados = (fechaInicio: string, fechaFin: string, sucursalId?: string) => {
  const params = new URLSearchParams({ fecha_inicio: fechaInicio, fecha_fin: fechaFin });
  if (sucursalId) params.append('sucursal_id', sucursalId);
  return client<EstadoResultados>(`/contabilidad/estado-resultados?${params}`);
};

export const getBalanceGeneral = (fechaCorte: string, sucursalId?: string) => {
  const params = new URLSearchParams({ fecha_corte: fechaCorte });
  if (sucursalId) params.append('sucursal_id', sucursalId);
  return client<BalanceGeneral>(`/contabilidad/balance-general?${params}`);
};

export const getFlujoEfectivo = (fechaInicio: string, fechaFin: string, sucursalId?: string) => {
  const params = new URLSearchParams({ fecha_inicio: fechaInicio, fecha_fin: fechaFin });
  if (sucursalId) params.append('sucursal_id', sucursalId);
  return client<FlujoEfectivo>(`/contabilidad/flujo-efectivo?${params}`);
};

export interface LineaAsiento {
  cuenta_id: string;
  cuenta_codigo: string;
  cuenta_nombre: string;
  debe: number;
  haber: number;
  descripcion?: string | null;
  sucursal_id?: string | null;
  tercero_id?: string | null;
  tercero_tipo?: string | null;
}

export type TipoDiario = 'VENTAS' | 'COMPRAS' | 'CAJA' | 'BANCO' | 'INVENTARIO' | 'GENERAL';
export type EstadoAsiento = 'PUBLICADO' | 'REVERTIDO';

export interface AsientoContable {
  id: string;
  numero: number;
  codigo: string | null;
  diario: TipoDiario;
  gestion: number | null;
  estado: EstadoAsiento;
  reversa_de_id: string | null;
  revertido_por_id: string | null;
  motivo_reversa: string | null;
  sucursal_id: string | null;
  hash: string | null;
  fecha: string;
  descripcion: string;
  lineas: LineaAsiento[];
  total_debe: number;
  total_haber: number;
  referencia_tipo?: string | null;
  referencia_id?: string | null;
  es_automatico: boolean;
  anulado: boolean;
  creado_por?: string | null;
  created_at: string;
}

export interface AsientosPaginated {
  items: AsientoContable[];
  total: number;
  page: number;
  pages: number;
}

export const getAsientos = (params: {
  fecha_inicio?: string;
  fecha_fin?: string;
  referencia_tipo?: string;
  diario?: TipoDiario;
  page?: number;
  limit?: number;
} = {}) => {
  const q = new URLSearchParams();
  if (params.fecha_inicio) q.append('fecha_inicio', params.fecha_inicio);
  if (params.fecha_fin) q.append('fecha_fin', params.fecha_fin);
  if (params.referencia_tipo && params.referencia_tipo !== 'TODOS') q.append('referencia_tipo', params.referencia_tipo);
  if (params.diario) q.append('diario', params.diario);
  if (params.page) q.append('page', String(params.page));
  if (params.limit) q.append('limit', String(params.limit));
  const queryStr = q.toString() ? `?${q.toString()}` : '';
  return client<AsientosPaginated>(`/contabilidad/asientos${queryStr}`);
};


// ── Fase 1: asientos manuales, reversa, configuración e integridad ──────────

export interface LineaManualIn {
  cuenta_codigo: string;
  debe: number;
  haber: number;
  descripcion?: string;
}

export interface AsientoManualIn {
  fecha: string;
  descripcion: string;
  diario?: TipoDiario;
  sucursal_id?: string;
  lineas: LineaManualIn[];
}

export type RolContable =
  | 'CAJA_EFECTIVO' | 'BANCO_QR' | 'TARJETAS_POR_COBRAR' | 'CXC_CLIENTES' | 'INVENTARIO'
  | 'CXP_PROVEEDORES' | 'VENTAS' | 'COSTO_VENTAS' | 'GASTOS_CAJA'
  | 'INGRESOS_CAJA_POR_CLASIFICAR' | 'OTROS_INGRESOS' | 'QR_POR_CONFIRMAR' | 'DIFERENCIAS_CAJA'
  | 'COMISIONES_FINANCIERAS' | 'CAPITAL';

export interface CambioConfigContable {
  fecha: string;
  usuario_nombre: string | null;
  tipo: 'BLOQUEO' | 'REAPERTURA' | 'ROLES';
  detalle: string;
  motivo: string | null;
}

export interface ConfigContable {
  cuentas_por_rol: Partial<Record<RolContable, string>>;
  fecha_bloqueo: string | null;
  version_plan: string | null;
  updated_at: string;
  historial: CambioConfigContable[];
}

export interface ConfigContableIn {
  cuentas_por_rol?: Partial<Record<RolContable, string>>;
  fecha_bloqueo?: string;
  quitar_bloqueo?: boolean;
  motivo?: string;
}

export interface IntegridadDiario {
  diario: TipoDiario;
  ok: boolean;
  asientos: number;
  error: string | null;
  numero: number | null;
}

export const getSaldos = (fechaCorte?: string, sucursalId?: string) => {
  const q = new URLSearchParams();
  if (fechaCorte) q.append('fecha_corte', fechaCorte);
  if (sucursalId) q.append('sucursal_id', sucursalId);
  const qs = q.toString() ? `?${q.toString()}` : '';
  return client<SaldoCuenta[]>(`/contabilidad/saldos${qs}`);
};
export const createAsientoManual = (data: AsientoManualIn) =>
  client<AsientoContable>('/contabilidad/asientos', { method: 'POST', body: data });
export const revertirAsiento = (id: string, motivo: string) =>
  client<AsientoContable>(`/contabilidad/asientos/${id}/revertir`, { method: 'POST', body: { motivo } });
export const getConfigContable = () => client<ConfigContable>('/contabilidad/configuracion');
export const updateConfigContable = (data: ConfigContableIn) =>
  client<ConfigContable>('/contabilidad/configuracion', { method: 'PUT', body: data });
export const verificarIntegridad = (gestion: number) =>
  client<IntegridadDiario[]>(`/contabilidad/integridad?gestion=${gestion}`);

/** Límites de un día calendario en hora de Bolivia (UTC−4), como ISO UTC. */
export const rangoDiaBolivia = (fecha: string, fin = false) =>
  `${fecha}T${fin ? '23:59:59.999' : '00:00:00'}-04:00`;
