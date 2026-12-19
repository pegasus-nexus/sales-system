import { client } from './client';

// Cuentas por pagar a proveedores y anulación de compras (contabilidad, Fase 3b).

export type EstadoCxP = 'PENDIENTE' | 'PARCIAL' | 'PAGADO' | 'CANCELADO';
export type FiltroEstadoCxP = 'ABIERTAS' | EstadoCxP | '';
export type MetodoPagoProveedor = 'EFECTIVO' | 'QR' | 'TRANSFERENCIA';

export interface PagoProveedor {
  id_transaccion: string;
  fecha_pago: string;
  monto: number;
  metodo_pago: string;
  referencia?: string | null;
}

export interface CuentaPorPagar {
  _id: string;
  sucursal_id: string;
  proveedor_id: string;
  proveedor_nombre: string;
  purchase_reception_id: string;
  numero_documento: string;
  monto_total: number;
  monto_pagado: number;
  saldo_pendiente: number;
  estado: EstadoCxP;
  fecha_emision: string;
  fecha_vencimiento?: string | null;
  pagos: PagoProveedor[];
}

export function listarCuentasPorPagar(estado: FiltroEstadoCxP) {
  const qs = estado ? `?estado=${encodeURIComponent(estado)}` : '';
  return client<CuentaPorPagar[]>(`/cuentas-por-pagar${qs}`);
}

export function pagarCuentaPorPagar(id: string, body: { monto: number; metodo: MetodoPagoProveedor; referencia?: string }) {
  return client<CuentaPorPagar>(`/cuentas-por-pagar/${encodeURIComponent(id)}/pagos`, { method: 'POST', body });
}

export function anularRecepcionCompra(id: string, motivo: string) {
  return client<{ _id: string; estado: string }>(`/compras/receptions/${encodeURIComponent(id)}/anular`, {
    method: 'POST',
    body: { motivo },
  });
}
