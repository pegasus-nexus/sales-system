import { useQuery } from '@tanstack/react-query';
import { CheckCircle2, AlertTriangle, FileDown, FileSpreadsheet } from 'lucide-react';
import { getSumasYSaldos, type SumasYSaldos } from '../../api/contabilidadReportes';
import { exportarExcel, exportarPdf, fmtDia, formatBs, type Celda } from './formatoContable';

interface Props {
  desde: string;
  hasta: string;
  sucursalId: string;
  onVerCuenta: (cuentaId: string) => void;
}

const ENCABEZADO = ['Código', 'Cuenta', 'Debe', 'Haber', 'Saldo deudor', 'Saldo acreedor'];

function filas(r: SumasYSaldos): Celda[][] {
  return [
    ...r.filas.map(f => [f.codigo, f.nombre, f.debe, f.haber, f.saldo_deudor, f.saldo_acreedor]),
    ['', 'TOTALES', r.total_debe, r.total_haber, r.total_saldo_deudor, r.total_saldo_acreedor],
  ];
}

export default function SumasSaldosTab({ desde, hasta, sucursalId, onVerCuenta }: Props) {
  const { data, isLoading, error } = useQuery({
    queryKey: ['sumas-y-saldos', desde, hasta, sucursalId],
    queryFn: () => getSumasYSaldos(desde, hasta, sucursalId || undefined),
  });

  if (isLoading) return <p className="text-sm text-gray-500 p-4">Calculando balance de comprobación…</p>;
  if (error) return <p className="text-sm text-red-600 p-4">{(error as Error).message}</p>;
  if (!data) return null;

  const titulo = 'Balance de comprobación de sumas y saldos';
  const periodo = `Del ${fmtDia(desde)} al ${fmtDia(hasta)}`;

  return (
    <div className="bg-white rounded-2xl border border-gray-200 shadow-sm overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 p-5 border-b border-gray-100">
        <div>
          <h2 className="text-lg font-bold text-gray-900">{titulo}</h2>
          <p className="text-xs text-gray-500">{periodo} · fuente: libro mayor · clic en una cuenta para ver su mayor</p>
        </div>
        <div className="flex items-center gap-2">
          {data.cuadra ? (
            <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-emerald-50 text-emerald-700 text-xs font-bold"><CheckCircle2 size={14} /> Cuadra</span>
          ) : (
            <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-red-50 text-red-700 text-xs font-bold"><AlertTriangle size={14} /> No cuadra: revisa la integridad</span>
          )}
          <button onClick={() => exportarExcel('Sumas_y_saldos', [{ nombre: 'Sumas y saldos', encabezado: ENCABEZADO, filas: filas(data) }])} className="inline-flex items-center gap-1 px-3 py-1.5 text-sm font-bold text-emerald-700 border border-emerald-200 rounded-xl hover:bg-emerald-50">
            <FileSpreadsheet size={14} /> Excel
          </button>
          <button onClick={() => exportarPdf(titulo, periodo, ENCABEZADO, filas(data))} className="inline-flex items-center gap-1 px-3 py-1.5 text-sm font-bold text-gray-700 border border-gray-200 rounded-xl hover:bg-gray-50">
            <FileDown size={14} /> PDF
          </button>
        </div>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-gray-50 text-xs text-gray-500 uppercase">
            <tr>
              <th className="text-left px-4 py-2">Cuenta</th>
              <th className="text-right px-4 py-2">Debe</th>
              <th className="text-right px-4 py-2">Haber</th>
              <th className="text-right px-4 py-2">Saldo deudor</th>
              <th className="text-right px-4 py-2">Saldo acreedor</th>
            </tr>
          </thead>
          <tbody>
            {data.filas.length === 0 && (
              <tr><td colSpan={5} className="px-4 py-6 text-center text-gray-500">Sin movimientos en el periodo.</td></tr>
            )}
            {data.filas.map(f => (
              <tr key={f.cuenta_id} onClick={() => onVerCuenta(f.cuenta_id)} className="border-t border-gray-50 hover:bg-indigo-50/40 cursor-pointer">
                <td className="px-4 py-2 text-gray-900"><span className="font-mono text-xs text-gray-500 mr-2">{f.codigo}</span>{f.nombre}</td>
                <td className="px-4 py-2 text-right text-gray-900">{formatBs(f.debe)}</td>
                <td className="px-4 py-2 text-right text-gray-900">{formatBs(f.haber)}</td>
                <td className="px-4 py-2 text-right text-gray-900">{f.saldo_deudor ? formatBs(f.saldo_deudor) : ''}</td>
                <td className="px-4 py-2 text-right text-gray-900">{f.saldo_acreedor ? formatBs(f.saldo_acreedor) : ''}</td>
              </tr>
            ))}
          </tbody>
          <tfoot className="bg-gray-50 font-bold text-gray-900">
            <tr>
              <td className="px-4 py-3">Totales</td>
              <td className="px-4 py-3 text-right">{formatBs(data.total_debe)}</td>
              <td className="px-4 py-3 text-right">{formatBs(data.total_haber)}</td>
              <td className="px-4 py-3 text-right">{formatBs(data.total_saldo_deudor)}</td>
              <td className="px-4 py-3 text-right">{formatBs(data.total_saldo_acreedor)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
    </div>
  );
}
