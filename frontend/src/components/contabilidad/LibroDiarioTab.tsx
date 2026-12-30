import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import {
  getAsientos,
  rangoDiaBolivia,
  revertirAsiento,
  type AsientoContable,
  type TipoDiario,
} from '../../api/contabilidad';
import { FileSpreadsheet, Loader2, Calendar, CheckCircle2, AlertCircle, Plus, Undo2, Lock } from 'lucide-react';
import Pagination from '../Pagination';
import AsientoManualModal from './AsientoManualModal';
import { exportarDiario } from './exportarDiario';
import { fmtDia } from './formatoContable';

const DIARIOS: { id: TipoDiario | 'TODOS'; label: string }[] = [
  { id: 'TODOS', label: 'Todos los diarios' },
  { id: 'VENTAS', label: 'Ventas' },
  { id: 'COMPRAS', label: 'Compras' },
  { id: 'CAJA', label: 'Caja (gastos, ingresos, abonos)' },
  { id: 'BANCO', label: 'Banco (QR confirmados, depósitos)' },
  { id: 'INVENTARIO', label: 'Inventario (ajustes, mermas)' },
  { id: 'GENERAL', label: 'General (manuales, apertura)' },
];

const formatBs = (num: number) => `Bs. ${num.toLocaleString('es-BO', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

const formatFecha = (isoStr: string) => {
  const d = new Date(isoStr.endsWith('Z') || isoStr.includes('+') ? isoStr : `${isoStr}Z`);
  return d.toLocaleString('es-BO', {
    timeZone: 'America/La_Paz', year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
  });
};

function EstadoBadge({ asiento }: { asiento: AsientoContable }) {
  if (asiento.reversa_de_id) {
    return <span className="px-2 py-0.5 bg-amber-100 text-amber-800 text-[10px] font-bold rounded-full uppercase">Contraasiento</span>;
  }
  if (asiento.estado === 'REVERTIDO' || asiento.anulado) {
    return (
      <span title={asiento.motivo_reversa ?? undefined} className="px-2 py-0.5 bg-red-100 text-red-700 text-[10px] font-bold rounded-full uppercase">
        Revertido
      </span>
    );
  }
  return null;
}

export default function LibroDiarioTab() {
  const queryClient = useQueryClient();
  const hoy = new Date().toLocaleDateString('en-CA', { timeZone: 'America/La_Paz' });
  const [fechaInicio, setFechaInicio] = useState(`${hoy.slice(0, 8)}01`);
  const [fechaFin, setFechaFin] = useState(hoy);
  const [diario, setDiario] = useState<TipoDiario | 'TODOS'>('TODOS');
  const [page, setPage] = useState(1);
  const [modalAbierto, setModalAbierto] = useState(false);
  const LIMIT = 20;

  const filtro = {
    fecha_inicio: fechaInicio ? rangoDiaBolivia(fechaInicio) : undefined,
    fecha_fin: fechaFin ? rangoDiaBolivia(fechaFin, true) : undefined,
    diario: diario === 'TODOS' ? undefined : diario,
  };
  const { data, isLoading } = useQuery({
    queryKey: ['asientos-contables', fechaInicio, fechaFin, diario, page],
    queryFn: () => getAsientos({ ...filtro, page, limit: LIMIT }),
  });
  const exportar = useMutation({
    mutationFn: (formato: 'excel' | 'pdf') => exportarDiario(formato, filtro, `Del ${fmtDia(fechaInicio)} al ${fmtDia(fechaFin)}`),
    onError: (err: Error) => toast.error(err.message),
  });

  const reversa = useMutation({
    mutationFn: ({ id, motivo }: { id: string; motivo: string }) => revertirAsiento(id, motivo),
    onSuccess: (r) => {
      toast.success(`Contraasiento ${r.codigo ?? r.numero} registrado`);
      queryClient.invalidateQueries({ queryKey: ['asientos-contables'] });
      queryClient.invalidateQueries({ queryKey: ['saldos-contables'] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const pedirReversa = (asiento: AsientoContable) => {
    const motivo = window.prompt(`Motivo de la reversa del asiento ${asiento.codigo ?? asiento.numero}:`);
    if (motivo && motivo.trim().length >= 3) reversa.mutate({ id: asiento.id, motivo: motivo.trim() });
  };

  const asientos = data?.items ?? [];
  const totalPages = data?.pages ?? 1;
  const totalItems = data?.total ?? 0;
  const inputCls = 'pl-10 pr-3 py-2 text-sm bg-white text-gray-900 border border-gray-200 rounded-xl focus:ring-2 focus:ring-indigo-500 outline-none';

  return (
    <div className="space-y-6">
      {/* Filtros */}
      <div className="flex flex-wrap gap-4 items-end p-4 bg-white rounded-2xl shadow-sm border border-gray-200">
        <div>
          <label className="block text-xs font-bold text-gray-500 mb-1 uppercase tracking-wider">Fecha Inicio</label>
          <div className="relative">
            <Calendar className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" size={16} />
            <input type="date" value={fechaInicio} onChange={(e) => { setFechaInicio(e.target.value); setPage(1); }} className={inputCls} />
          </div>
        </div>
        <div>
          <label className="block text-xs font-bold text-gray-500 mb-1 uppercase tracking-wider">Fecha Fin</label>
          <div className="relative">
            <Calendar className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" size={16} />
            <input type="date" value={fechaFin} onChange={(e) => { setFechaFin(e.target.value); setPage(1); }} className={inputCls} />
          </div>
        </div>
        <div>
          <label className="block text-xs font-bold text-gray-500 mb-1 uppercase tracking-wider">Diario</label>
          <select
            value={diario}
            onChange={(e) => { setDiario(e.target.value as TipoDiario | 'TODOS'); setPage(1); }}
            className="px-3 py-2 text-sm bg-white text-gray-900 border border-gray-200 rounded-xl focus:ring-2 focus:ring-indigo-500 outline-none"
          >
            {DIARIOS.map(d => <option key={d.id} value={d.id}>{d.label}</option>)}
          </select>
        </div>
        <div className="ml-auto flex gap-2">
          {(['excel', 'pdf'] as const).map(f => (
            <button
              key={f}
              onClick={() => exportar.mutate(f)}
              disabled={exportar.isPending}
              className="px-3 py-2 text-sm font-bold text-gray-700 bg-white border border-gray-200 rounded-xl hover:bg-gray-50 disabled:opacity-50"
            >
              {exportar.isPending && exportar.variables === f ? 'Exportando…' : f === 'excel' ? 'Excel' : 'PDF'}
            </button>
          ))}
        </div>
        <button
          onClick={() => setModalAbierto(true)}
          className="flex items-center gap-2 bg-indigo-600 hover:bg-indigo-700 text-white px-4 py-2 rounded-xl text-sm font-bold shadow-md"
        >
          <Plus size={16} /> Nuevo asiento
        </button>
      </div>

      {/* Lista de Asientos */}
      <div className="space-y-4">
        {isLoading ? (
          <div className="p-16 text-center bg-white rounded-2xl border border-gray-200">
            <Loader2 className="w-8 h-8 animate-spin mx-auto text-indigo-600 mb-2" />
            <p className="text-sm text-gray-500">Cargando libro diario...</p>
          </div>
        ) : asientos.length === 0 ? (
          <div className="p-16 text-center bg-white rounded-2xl border border-gray-200">
            <FileSpreadsheet className="w-12 h-12 mx-auto text-gray-300 mb-2" />
            <p className="text-base font-bold text-gray-700">No hay asientos en este período</p>
            <p className="text-xs text-gray-400 mt-1">Las ventas, compras, gastos de caja y abonos generan su asiento automáticamente.</p>
          </div>
        ) : (
          asientos.map((asiento) => {
            const cuadrado = Math.abs(asiento.total_debe - asiento.total_haber) < 0.005;
            const puedeRevertir = !asiento.es_automatico && !asiento.reversa_de_id
              && asiento.estado === 'PUBLICADO' && asiento.gestion != null; // los legados no se revierten
            return (
              <div key={asiento.id} className={`bg-white rounded-2xl border shadow-sm overflow-hidden ${asiento.estado === 'REVERTIDO' ? 'border-red-200 opacity-80' : 'border-gray-200'}`}>
                <div className="p-4 bg-gray-50/80 border-b border-gray-200 flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-3 flex-wrap">
                    <span className="px-2.5 py-1 bg-indigo-100 text-indigo-800 font-mono font-bold text-xs rounded-lg">
                      {asiento.codigo ?? `Asiento #${asiento.numero}`}
                    </span>
                    <span className="text-xs font-semibold text-gray-500">{formatFecha(asiento.fecha)}</span>
                    {asiento.referencia_tipo && (
                      <span className="px-2 py-0.5 bg-gray-200 text-gray-700 text-[10px] font-bold rounded-full uppercase">{asiento.referencia_tipo}</span>
                    )}
                    <EstadoBadge asiento={asiento} />
                    {!asiento.codigo && (
                      <span className="px-2 py-0.5 bg-gray-100 text-gray-500 text-[10px] font-bold rounded-full uppercase" title="Asiento anterior al nuevo núcleo contable">Legado</span>
                    )}
                  </div>
                  <div className="flex items-center gap-3">
                    {cuadrado ? (
                      <span className="inline-flex items-center gap-1 text-xs font-bold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full border border-emerald-200">
                        <CheckCircle2 size={12} /> Cuadrado
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-xs font-bold text-red-700 bg-red-50 px-2 py-0.5 rounded-full border border-red-200">
                        <AlertCircle size={12} /> Descuadre
                      </span>
                    )}
                    {asiento.hash && <span title={`SHA-256 ${asiento.hash}`}><Lock size={12} className="text-gray-400" /></span>}
                    <span className="text-xs text-gray-400 font-medium">Por: {asiento.creado_por || 'Sistema'}</span>
                    {puedeRevertir && (
                      <button
                        onClick={() => pedirReversa(asiento)}
                        disabled={reversa.isPending}
                        className="inline-flex items-center gap-1 text-xs font-bold text-red-700 hover:bg-red-50 px-2 py-1 rounded-lg border border-red-200 disabled:opacity-50"
                      >
                        <Undo2 size={12} /> Revertir
                      </button>
                    )}
                  </div>
                </div>

                <div className="p-4">
                  <p className="text-sm font-semibold text-gray-900 mb-3">{asiento.descripcion}</p>
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs border-collapse">
                      <thead>
                        <tr className="border-b border-gray-200 text-gray-500 uppercase text-[10px] tracking-wider font-bold">
                          <th className="py-2 px-3">Código</th>
                          <th className="py-2 px-3">Cuenta</th>
                          <th className="py-2 px-3">Glosa</th>
                          <th className="py-2 px-3 text-right">Debe</th>
                          <th className="py-2 px-3 text-right">Haber</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-gray-100 font-medium">
                        {asiento.lineas.map((linea, lIdx) => (
                          <tr key={lIdx} className="hover:bg-gray-50/50">
                            <td className="py-2 px-3 font-mono text-gray-600 font-semibold">{linea.cuenta_codigo}</td>
                            <td className={`py-2 px-3 text-gray-900 ${linea.haber > 0 ? 'pl-8' : ''}`}>{linea.cuenta_nombre}</td>
                            <td className="py-2 px-3 text-gray-500">{linea.descripcion || '-'}</td>
                            <td className="py-2 px-3 text-right font-mono font-bold text-gray-900">{linea.debe > 0 ? formatBs(linea.debe) : '-'}</td>
                            <td className="py-2 px-3 text-right font-mono font-bold text-gray-900">{linea.haber > 0 ? formatBs(linea.haber) : '-'}</td>
                          </tr>
                        ))}
                      </tbody>
                      <tfoot>
                        <tr className="border-t-2 border-gray-300 font-black text-xs bg-gray-50/50">
                          <td colSpan={3} className="py-2 px-3 text-right text-gray-700 uppercase">Totales</td>
                          <td className="py-2 px-3 text-right font-mono text-indigo-900">{formatBs(asiento.total_debe)}</td>
                          <td className="py-2 px-3 text-right font-mono text-indigo-900">{formatBs(asiento.total_haber)}</td>
                        </tr>
                      </tfoot>
                    </table>
                  </div>
                  {asiento.motivo_reversa && (
                    <p className="mt-2 text-xs text-red-700">Motivo de reversa: {asiento.motivo_reversa}</p>
                  )}
                </div>
              </div>
            );
          })
        )}

        {totalPages > 1 && (
          <div className="p-4 bg-white rounded-2xl border border-gray-200 flex justify-between items-center">
            <span className="text-xs text-gray-500 font-medium">Total: {totalItems} asientos</span>
            <Pagination currentPage={page} totalPages={totalPages} onPageChange={setPage} totalItems={totalItems} itemsPerPage={LIMIT} />
          </div>
        )}
      </div>

      {modalAbierto && <AsientoManualModal onClose={() => setModalAbierto(false)} />}
    </div>
  );
}
