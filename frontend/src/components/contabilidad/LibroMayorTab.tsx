import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ChevronLeft, ChevronRight, FileDown, FileSpreadsheet } from 'lucide-react';
import { getPlanCuentas } from '../../api/contabilidad';
import { getLibroMayor, type LibroMayor } from '../../api/contabilidadReportes';
import AsientoDetalleModal from './AsientoDetalleModal';
import { exportarExcel, exportarPdf, fmtDia, fmtFechaHora, formatBs, type Celda } from './formatoContable';

interface Props {
  desde: string;
  hasta: string;
  sucursalId: string;
  cuentaId: string;
  onCuentaChange: (id: string) => void;
}

const LIMITE = 100;
const LIMITE_EXPORT = 500;

function filasExport(m: LibroMayor): Celda[][] {
  return [
    ['', '', 'Saldo inicial', '', 0, 0, m.saldo_inicial],
    ...m.movimientos.map(x => [
      fmtFechaHora(x.fecha), x.asiento_codigo ?? '', x.descripcion ?? '', x.referencia_tipo ?? '', x.debe, x.haber, x.saldo,
    ]),
  ];
}

export default function LibroMayorTab({ desde, hasta, sucursalId, cuentaId, onCuentaChange }: Props) {
  const [page, setPage] = useState(1);
  const [asientoAbierto, setAsientoAbierto] = useState<string | null>(null);
  const [exportando, setExportando] = useState(false);

  const { data: cuentas } = useQuery({ queryKey: ['plan-cuentas'], queryFn: getPlanCuentas });
  const { data: mayor, isLoading, error } = useQuery({
    queryKey: ['libro-mayor', cuentaId, desde, hasta, sucursalId, page],
    queryFn: () => getLibroMayor(cuentaId, { desde, hasta, sucursalId: sucursalId || undefined, page, limit: LIMITE }),
    enabled: !!cuentaId,
  });

  const cambiarCuenta = (id: string) => {
    setPage(1);
    onCuentaChange(id);
  };

  const exportar = async (formato: 'excel' | 'pdf') => {
    if (!mayor) return;
    setExportando(true);
    try {
      // Exporta el rango completo (hasta 500 movimientos), no solo la página visible.
      const completo = await getLibroMayor(cuentaId, { desde, hasta, sucursalId: sucursalId || undefined, page: 1, limit: LIMITE_EXPORT });
      const titulo = `Libro mayor ${completo.cuenta.codigo} ${completo.cuenta.nombre}`;
      const encabezado = ['Fecha', 'Asiento', 'Glosa', 'Origen', 'Debe', 'Haber', 'Saldo'];
      if (formato === 'excel') {
        await exportarExcel(titulo, [{ nombre: completo.cuenta.codigo, encabezado, filas: filasExport(completo) }]);
      } else {
        await exportarPdf(titulo, `Del ${fmtDia(desde)} al ${fmtDia(hasta)}`, encabezado, filasExport(completo));
      }
    } finally {
      setExportando(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-3 items-end bg-white p-4 rounded-2xl border border-gray-200 shadow-sm">
        <div className="flex-1 min-w-[260px]">
          <label className="block text-xs font-bold text-gray-500 mb-1 uppercase tracking-wider">Cuenta</label>
          <select
            value={cuentaId}
            onChange={e => cambiarCuenta(e.target.value)}
            className="w-full px-3 py-2 text-sm bg-white text-gray-900 border border-gray-200 rounded-xl focus:ring-2 focus:ring-indigo-500 outline-none"
          >
            <option value="">Elige una cuenta…</option>
            {cuentas?.map(c => (
              <option key={c.id} value={c.id}>
                {'\u00A0\u00A0'.repeat(Math.max(0, (c.nivel ?? 1) - 1))}{c.codigo} · {c.nombre}{c.es_cuenta_de_detalle ? '' : ' (grupo)'}
              </option>
            ))}
          </select>
        </div>
        <button onClick={() => exportar('excel')} disabled={!mayor || exportando} className="inline-flex items-center gap-1 px-3 py-2 text-sm font-bold text-emerald-700 bg-white border border-emerald-200 rounded-xl hover:bg-emerald-50 disabled:opacity-50">
          <FileSpreadsheet size={14} /> Excel
        </button>
        <button onClick={() => exportar('pdf')} disabled={!mayor || exportando} className="inline-flex items-center gap-1 px-3 py-2 text-sm font-bold text-gray-700 bg-white border border-gray-200 rounded-xl hover:bg-gray-50 disabled:opacity-50">
          <FileDown size={14} /> PDF
        </button>
      </div>

      {!cuentaId && <p className="text-sm text-gray-500 bg-white p-6 rounded-2xl border border-gray-200">Elige una cuenta para ver sus movimientos. Desde Sumas y saldos puedes entrar directo a cualquier cuenta.</p>}
      {isLoading && cuentaId && <p className="text-sm text-gray-500 p-4">Cargando libro mayor…</p>}
      {error && <p className="text-sm text-red-600 p-4">{(error as Error).message}</p>}

      {mayor && (
        <div className="bg-white rounded-2xl border border-gray-200 shadow-sm overflow-hidden">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-px bg-gray-100 text-sm">
            {[
              ['Saldo inicial', mayor.saldo_inicial],
              ['Total debe', mayor.total_debe],
              ['Total haber', mayor.total_haber],
              ['Saldo final', mayor.saldo_final],
            ].map(([label, valor]) => (
              <div key={label as string} className="bg-white p-3">
                <div className="text-xs text-gray-500 uppercase font-bold">{label}</div>
                <div className="text-gray-900 font-bold">{formatBs(valor as number)}</div>
              </div>
            ))}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-gray-50 text-xs text-gray-500 uppercase">
                <tr>
                  <th className="text-left px-4 py-2">Fecha</th>
                  <th className="text-left px-4 py-2">Asiento</th>
                  <th className="text-left px-4 py-2">Glosa</th>
                  <th className="text-right px-4 py-2">Debe</th>
                  <th className="text-right px-4 py-2">Haber</th>
                  <th className="text-right px-4 py-2">Saldo</th>
                </tr>
              </thead>
              <tbody>
                {mayor.movimientos.length === 0 && (
                  <tr><td colSpan={6} className="px-4 py-6 text-center text-gray-500">Sin movimientos en el rango.</td></tr>
                )}
                {mayor.movimientos.map((m, i) => (
                  <tr
                    key={`${m.asiento_id}-${i}`}
                    onClick={() => setAsientoAbierto(m.asiento_id)}
                    className="border-t border-gray-50 hover:bg-indigo-50/40 cursor-pointer"
                    title="Ver asiento y documento de origen"
                  >
                    <td className="px-4 py-2 text-gray-700 whitespace-nowrap">{fmtFechaHora(m.fecha)}</td>
                    <td className="px-4 py-2 font-mono text-xs text-indigo-700">{m.asiento_codigo}</td>
                    <td className="px-4 py-2 text-gray-900">
                      {m.descripcion}
                      {mayor.cuenta.es_detalle ? null : <span className="ml-2 font-mono text-xs text-gray-400">{m.cuenta_codigo}</span>}
                    </td>
                    <td className="px-4 py-2 text-right text-gray-900">{m.debe ? formatBs(m.debe) : ''}</td>
                    <td className="px-4 py-2 text-right text-gray-900">{m.haber ? formatBs(m.haber) : ''}</td>
                    <td className={`px-4 py-2 text-right font-bold ${m.saldo < 0 ? 'text-red-600' : 'text-gray-900'}`}>{formatBs(m.saldo)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {mayor.pages > 1 && (
            <div className="flex items-center justify-between px-4 py-3 border-t border-gray-100 text-sm text-gray-600">
              <span>{mayor.total} movimientos · página {mayor.page} de {mayor.pages}</span>
              <div className="flex gap-2">
                <button onClick={() => setPage(p => Math.max(1, p - 1))} disabled={page <= 1} className="p-1.5 rounded-lg border border-gray-200 disabled:opacity-40" aria-label="Anterior"><ChevronLeft size={16} /></button>
                <button onClick={() => setPage(p => Math.min(mayor.pages, p + 1))} disabled={page >= mayor.pages} className="p-1.5 rounded-lg border border-gray-200 disabled:opacity-40" aria-label="Siguiente"><ChevronRight size={16} /></button>
              </div>
            </div>
          )}
        </div>
      )}

      {asientoAbierto && <AsientoDetalleModal asientoId={asientoAbierto} onClose={() => setAsientoAbierto(null)} />}
    </div>
  );
}
