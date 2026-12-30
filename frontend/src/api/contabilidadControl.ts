import { client } from './client';
import type { AsientoContable } from './contabilidad';

// Control contable: cobros QR por confirmar, integridad, apertura, fondos y auxiliares.

export type EstadoCobroQR = 'PENDIENTE' | 'CONFIRMADO' | 'ANULADO';

export interface CobroQR {
  asiento_id: string;
  asiento_codigo: string | null;
  fecha: string;
  descripcion: string;
  origen: string | null;
  origen_id: string | null;
  sucursal_id: string | null;
  registrado_por: string | null;
  monto: number;
  estado: EstadoCobroQR;
  monto_recibido: number | null;
  banco: string | null;
  referencia: string | null;
  confirmado_at: string | null;
  confirmado_por: string | null;
}

export interface CobrosQRPagina {
  items: CobroQR[];
  total: number;
  monto_total: number;
  page: number;
  pages: number;
}

export interface Hallazgo {
  codigo: string;
  severidad: 'CRITICO' | 'ADVERTENCIA';
  titulo: string;
  detalle: string;
  cantidad: number;
  diferencia: number | null;
  ejemplos: string[];
}

export interface RevisionContable {
  id: string;
  dia: string;
  automatica: boolean;
  estado: 'EN_CURSO' | 'OK' | 'ADVERTENCIA' | 'CRITICO' | 'ERROR';
  hallazgos: Hallazgo[];
  controles: string[];
  solicitada_por: string | null;
  created_at: string;
  terminada_at: string | null;
}

export interface EstadoApertura {
  registrada: boolean;
  asiento_id: string | null;
  asiento_codigo: string | null;
  fecha: string | null;
  inventario: number;
  clientes: number;
  proveedores: number;
}

export interface AperturaIn {
  caja: { sucursal_id: string; monto: number }[];
  bancos: number;
  tarjetas: number;
  activos_fijos: number;
  prestamos: number;
}

export type TipoFondo = 'DEPOSITO' | 'RETIRO' | 'ACREDITACION_TARJETA';

export interface FondosIn {
  tipo: TipoFondo;
  monto: number;
  comision: number;
  fecha: string;
  referencia: string;
  sucursal_id?: string;
}

export interface FilaAuxiliar {
  tercero_id: string | null;
  nombre: string;
  /** Hasta 30 días, 31-60, 61-90 y más de 90. */
  tramos: number[];
  saldo: number;
  saldo_libro: number;
  diferencia: number;
}

export interface Auxiliar {
  cuenta_codigo: string;
  cuenta_id: string | null;
  filas: FilaAuxiliar[];
  total: number;
  total_libro: number;
}

export const getCobrosQR = (estado: EstadoCobroQR, sucursalId: string, page: number, limit = 25) => {
  const q = new URLSearchParams({ estado, page: String(page), limit: String(limit) });
  if (sucursalId) q.append('sucursal_id', sucursalId);
  return client<CobrosQRPagina>(`/contabilidad/cobros-qr?${q}`);
};
export const confirmarCobroQR = (id: string, data: { banco: string; referencia: string; monto_recibido: number }) =>
  client<AsientoContable>(`/contabilidad/cobros-qr/${id}/confirmar`, { method: 'POST', body: data });
export const anularConfirmacionQR = (id: string, motivo: string) =>
  client<AsientoContable>(`/contabilidad/cobros-qr/${id}/anular-confirmacion`, { method: 'POST', body: { motivo } });

export const getRevisiones = () => client<RevisionContable[]>('/contabilidad/revisiones');
export const revisarAhora = () => client<RevisionContable>('/contabilidad/revisiones', { method: 'POST' });

export const getApertura = () => client<EstadoApertura>('/contabilidad/apertura');
export const registrarApertura = (data: AperturaIn) =>
  client<AsientoContable>('/contabilidad/apertura', { method: 'POST', body: data });
export const moverFondos = (data: FondosIn) =>
  client<AsientoContable>('/contabilidad/fondos', { method: 'POST', body: data });

export const getAuxiliar = (tipo: 'clientes' | 'proveedores') =>
  client<Auxiliar>(`/contabilidad/auxiliares/${tipo}`);
