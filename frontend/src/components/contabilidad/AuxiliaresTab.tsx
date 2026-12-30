import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { FileSpreadsheet, FileText, Loader2 } from 'lucide-react';
import { getAuxiliar } from '../../api/contabilidadControl';
import { botonCls, botonSecundarioCls, tarjetaCls } from './estilos';
import { exportarExcel, exportarPdf, fmtDia, formatBs, formatMonto, hoyBolivia, type Celda } from './formatoContable';

const TRAMOS = ['Hasta 30 días', '31 a 60', '61 a 90', 'Más de 90'];
type Tipo = 'clientes' | 'proveedores';

/** Quién debe y a quién se debe, por antigüedad, comparado con el libro. */
export default function AuxiliaresTab() {
  const [tipo, setTipo] = useState<Tipo>('clientes');
  const { data, isLoading, error } = useQuery({ queryKey: ['auxiliar', tipo], queryFn: () => getAuxiliar(tipo) });

  const titulo = tipo === 'clientes' ? 'Cuentas por cobrar por cliente' : 'Cuentas por pagar por proveedor';
  const encabezado = ['Nombre', ...TRAMOS, 'Saldo', 'Según el libro', 'Diferencia'];
  const filas: Celda[][] = (data?.filas ?? []).map(f => [f.nombre, ...f.tramos, f.saldo, f.saldo_libro, f.diferencia]);
  const total: Celda[] = data
    ? ['TOTAL', ...TRAMOS.map((_, i) => data.filas.reduce((t, f) => t + f.tramos[i], 0)), data.total, data.total_libro, data.total - data.total_libro]
    : [];

  return (
    <section className={tarjetaCls}>
      <div className="p-5 border-b border-gray-100 flex flex-wrap gap-3 items-center justify-between">
        <div className="flex gap-2">
          {(['clientes', 'proveedores'] as const).map(t => (
            <button key={t} onClick={() => setTipo(t)} aria-pressed={tipo === t} className={tipo === t ? botonCls : botonSecundarioCls}>
              {t === 'clientes' ? 'Clientes que deben' : 'Deudas con proveedores'}
            </button>
          ))}
        </div>
        <div className="flex gap-2">
          <button disabled={!filas.length} onClick={() => exportarExcel(titulo, [{ nombre: 'Auxiliar', encabezado, filas: [...filas, total] }])} className={botonSecundarioCls}>
            <FileSpreadsheet size={14} /> Excel
          </button>
          <button disabled={!filas.length} onClick={() => exportarPdf(titulo, `Al ${fmtDia(hoyBolivia())}`, encabezado, [...filas, total])} className={botonSecundarioCls}>
            <FileText size={14} /> PDF
          </button>
        </div>
      </div>
      <div className="p-5 overflow-x-auto">
        {isLoading ? (
          <Loader2 className="w-8 h-8 animate-spin mx-auto text-indigo-600" />
        ) : error ? (
          <p className="text-sm text-red-700">{error.message}</p>
        ) : !data?.filas.length ? (
          <p className="text-sm text-gray-500 text-center py-8">No hay saldos pendientes.</p>
        ) : (
          <table className="w-full text-sm text-gray-900">
            <thead>
              <tr className="text-xs text-gray-500 uppercase border-b border-gray-200 text-right">
                {encabezado.map((h, i) => <th key={h} className={`py-2 pr-3 ${i === 0 ? 'text-left' : ''}`}>{h}</th>)}
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {data.filas.map(f => (
                <tr key={f.tercero_id ?? 'sin-tercero'} className="text-right font-mono">
                  <td className="py-2 pr-3 text-left font-sans">{f.nombre}</td>
                  {f.tramos.map((m, i) => <td key={TRAMOS[i]} className={`py-2 pr-3 ${i === 3 && m > 0 ? 'text-red-700 font-bold' : ''}`}>{formatMonto(m)}</td>)}
                  <td className="py-2 pr-3 font-bold">{formatMonto(f.saldo)}</td>
                  <td className="py-2 pr-3">{formatMonto(f.saldo_libro)}</td>
                  <td className={`py-2 pr-3 ${Math.abs(f.diferencia) >= 0.05 ? 'text-red-700 font-bold' : ''}`}>{formatMonto(f.diferencia)}</td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr className="border-t-2 border-gray-300 text-right font-mono font-black">
                {total.map((c, i) => <td key={encabezado[i]} className={`py-2 pr-3 ${i === 0 ? 'text-left font-sans' : ''}`}>{typeof c === 'number' ? formatBs(c) : c}</td>)}
              </tr>
            </tfoot>
          </table>
        )}
      </div>
    </section>
  );
}
