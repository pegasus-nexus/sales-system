import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { HandCoins, Loader2, PackageOpen, X } from 'lucide-react';
import {
  listarCuentasPorPagar,
  pagarCuentaPorPagar,
  type CuentaPorPagar,
  type EstadoCxP,
  type FiltroEstadoCxP,
  type MetodoPagoProveedor,
} from '../api/cuentasPorPagar';

const bs = (n: number) => `Bs. ${Number(n || 0).toLocaleString('es-BO', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const fecha = (s?: string | null) => (s ? new Date(s).toLocaleDateString('es-BO') : '—');

const COLOR_ESTADO: Record<EstadoCxP, string> = {
  PENDIENTE: 'bg-orange-100 text-orange-700',
  PARCIAL: 'bg-blue-100 text-blue-700',
  PAGADO: 'bg-emerald-100 text-emerald-700',
  CANCELADO: 'bg-gray-100 text-gray-500',
};

const inputCls = 'w-full p-3 border border-gray-200 rounded-xl outline-none focus:ring-2 focus:ring-black font-medium text-gray-900 bg-white';

function vencida(c: CuentaPorPagar): boolean {
  return !!c.fecha_vencimiento && ['PENDIENTE', 'PARCIAL'].includes(c.estado) && new Date(c.fecha_vencimiento) < new Date();
}

function ModalPago({ cuenta, onClose }: { cuenta: CuentaPorPagar; onClose: () => void }) {
  const qc = useQueryClient();
  const [monto, setMonto] = useState(String(cuenta.saldo_pendiente));
  const [metodo, setMetodo] = useState<MetodoPagoProveedor>('TRANSFERENCIA');
  const [referencia, setReferencia] = useState('');
  const valor = Number(monto);
  const valido = Number.isFinite(valor) && valor > 0 && valor <= Number(cuenta.saldo_pendiente) + 1e-9;

  const pagar = useMutation({
    mutationFn: () => pagarCuentaPorPagar(cuenta._id, { monto: valor, metodo, referencia: referencia.trim() || undefined }),
    onSuccess: () => {
      toast.success('Pago registrado y contabilizado');
      qc.invalidateQueries({ queryKey: ['cuentas_por_pagar'] });
      qc.invalidateQueries({ queryKey: ['purchase_receptions'] });
      onClose();
    },
  });

  return (
    <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
      <div className="bg-white rounded-3xl w-full max-w-md p-6 shadow-xl">
        <div className="flex justify-between items-start mb-4">
          <div>
            <h2 className="text-xl font-black text-gray-900">Registrar pago</h2>
            <p className="text-sm text-gray-500">{cuenta.proveedor_nombre} · Doc {cuenta.numero_documento}</p>
          </div>
          <button onClick={onClose} className="p-2 rounded-xl hover:bg-gray-100 text-gray-500" aria-label="Cerrar"><X size={18} /></button>
        </div>
        <p className="text-sm text-gray-600 mb-4">Saldo pendiente: <span className="font-bold text-gray-900">{bs(cuenta.saldo_pendiente)}</span></p>
        <div className="space-y-3">
          <label className="block text-sm font-bold text-gray-700">Monto
            <input type="number" min="0.01" step="0.01" className={inputCls} value={monto} onChange={(e) => setMonto(e.target.value)} />
          </label>
          <label className="block text-sm font-bold text-gray-700">Método
            <select className={inputCls} value={metodo} onChange={(e) => setMetodo(e.target.value as MetodoPagoProveedor)}>
              <option value="TRANSFERENCIA">Transferencia bancaria</option>
              <option value="QR">QR</option>
              <option value="EFECTIVO">Efectivo (requiere caja abierta en la sucursal)</option>
            </select>
          </label>
          <label className="block text-sm font-bold text-gray-700">Referencia (opcional)
            <input className={inputCls} maxLength={120} value={referencia} onChange={(e) => setReferencia(e.target.value)} placeholder="Nro. de operación, recibo…" />
          </label>
        </div>
        <button
          disabled={!valido || pagar.isPending}
          onClick={() => pagar.mutate()}
          className="mt-6 w-full py-3 rounded-xl bg-black text-white font-bold disabled:opacity-40 flex items-center justify-center gap-2"
        >
          {pagar.isPending && <Loader2 className="w-4 h-4 animate-spin" />} Pagar {valido ? bs(valor) : ''}
        </button>
      </div>
    </div>
  );
}

export default function CuentasPorPagarPage() {
  const [estado, setEstado] = useState<FiltroEstadoCxP>('ABIERTAS');
  const [busqueda, setBusqueda] = useState('');
  const [pagando, setPagando] = useState<CuentaPorPagar | null>(null);

  const { data: cuentas = [], isLoading } = useQuery({
    queryKey: ['cuentas_por_pagar', estado],
    queryFn: () => listarCuentasPorPagar(estado),
  });

  const filtradas = useMemo(() => {
    const q = busqueda.trim().toLowerCase();
    return q ? cuentas.filter((c) => `${c.proveedor_nombre} ${c.numero_documento}`.toLowerCase().includes(q)) : cuentas;
  }, [cuentas, busqueda]);
  const totalSaldo = filtradas.reduce((s, c) => s + Number(c.saldo_pendiente || 0), 0);

  return (
    <div className="p-4 md:p-8 max-w-7xl mx-auto">
      <div className="flex flex-col md:flex-row justify-between md:items-center gap-4 mb-6">
        <div>
          <h1 className="text-3xl font-black text-gray-900 tracking-tight flex items-center gap-3">
            <HandCoins className="w-8 h-8 text-black" /> Cuentas por pagar
          </h1>
          <p className="text-gray-500 mt-1 font-medium">Deudas con proveedores por compras a crédito o en consignación</p>
        </div>
        <div className="bg-white border border-gray-100 rounded-2xl px-5 py-3 shadow-sm">
          <p className="text-xs font-bold text-gray-500 uppercase">Saldo en la lista</p>
          <p className="text-2xl font-black text-gray-900">{bs(totalSaldo)}</p>
        </div>
      </div>

      <div className="flex flex-col md:flex-row gap-3 mb-6">
        <select className={`${inputCls} md:w-56`} value={estado} onChange={(e) => setEstado(e.target.value as FiltroEstadoCxP)}>
          <option value="ABIERTAS">Pendientes y parciales</option>
          <option value="PAGADO">Pagadas</option>
          <option value="CANCELADO">Canceladas</option>
          <option value="">Todas</option>
        </select>
        <input className={inputCls} placeholder="Buscar proveedor o documento" value={busqueda} onChange={(e) => setBusqueda(e.target.value)} />
      </div>

      {isLoading ? (
        <div className="flex justify-center py-20"><Loader2 className="w-8 h-8 animate-spin text-gray-400" /></div>
      ) : (
        <div className="bg-white rounded-3xl border border-gray-100 shadow-sm overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-gray-50/50 text-xs font-bold text-gray-500 uppercase">
              <tr>
                <th className="p-4">Proveedor / Doc</th>
                <th className="p-4">Emisión</th>
                <th className="p-4">Vence</th>
                <th className="p-4 text-right">Total</th>
                <th className="p-4 text-right">Pagado</th>
                <th className="p-4 text-right">Saldo</th>
                <th className="p-4">Estado</th>
                <th className="p-4 text-right">Acción</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {filtradas.map((c) => (
                <tr key={c._id} className="hover:bg-gray-50/50">
                  <td className="p-4"><p className="font-bold text-gray-900">{c.proveedor_nombre}</p><p className="text-gray-500">Doc {c.numero_documento}</p></td>
                  <td className="p-4 text-gray-700">{fecha(c.fecha_emision)}</td>
                  <td className={`p-4 ${vencida(c) ? 'text-red-600 font-bold' : 'text-gray-700'}`}>{fecha(c.fecha_vencimiento)}{vencida(c) && ' · vencida'}</td>
                  <td className="p-4 text-right text-gray-700">{bs(c.monto_total)}</td>
                  <td className="p-4 text-right text-gray-700">{bs(c.monto_pagado)}</td>
                  <td className="p-4 text-right font-black text-gray-900">{bs(c.saldo_pendiente)}</td>
                  <td className="p-4"><span className={`px-3 py-1 rounded-full text-xs font-bold ${COLOR_ESTADO[c.estado]}`}>{c.estado}</span></td>
                  <td className="p-4 text-right">
                    {['PENDIENTE', 'PARCIAL'].includes(c.estado) && (
                      <button onClick={() => setPagando(c)} className="px-4 py-2 rounded-xl bg-black text-white font-bold text-xs">Pagar</button>
                    )}
                  </td>
                </tr>
              ))}
              {filtradas.length === 0 && (
                <tr><td colSpan={8} className="p-12 text-center text-gray-500">
                  <PackageOpen className="w-12 h-12 mx-auto mb-3 text-gray-300" />No hay cuentas por pagar en esta vista.
                </td></tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {pagando && <ModalPago cuenta={pagando} onClose={() => setPagando(null)} />}
    </div>
  );
}
