import { useQuery } from '@tanstack/react-query';
import { CheckCircle2, AlertTriangle, FileDown, FileSpreadsheet } from 'lucide-react';
import {
  getBalanceMayor,
  getEstadoResultadosMayor,
  type BalanceMayor,
  type EstadoResultadosMayor,
  type SeccionMayor,
} from '../../api/contabilidadReportes';
import { exportarExcel, exportarPdf, fmtDia, formatBs, type Celda } from './formatoContable';

// Estado de resultados y balance general calculados desde el libro mayor.
// Los subtotales de grupo vienen del backend; nada se "cuadra" en el cliente.

interface Linea { etiqueta: string; valor: number; nivel?: number; fuerte?: boolean }

function lineasSeccion(s: SeccionMayor): Linea[] {
  return [
    ...s.filas.map(f => ({ etiqueta: `${f.codigo}  ${f.nombre}`, valor: f.saldo, nivel: f.nivel, fuerte: !f.es_detalle })),
    { etiqueta: `Total ${s.titulo.toLowerCase()}`, valor: s.total, fuerte: true },
  ];
}

function Tabla({ lineas }: { lineas: Linea[] }) {
  return (
    <table className="w-full text-sm">
      <tbody>
        {lineas.map((l, i) => (
          <tr key={`${l.etiqueta}-${i}`} className={l.fuerte ? 'font-bold text-gray-900' : 'text-gray-700'}>
            <td className="py-1.5" style={{ paddingLeft: `${Math.max(0, (l.nivel ?? 1) - 1) * 16}px` }}>{l.etiqueta}</td>
            <td className={`py-1.5 text-right ${l.valor < 0 ? 'text-red-600' : ''}`}>{formatBs(l.valor)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Acciones({ titulo, subtitulo, lineas }: { titulo: string; subtitulo: string; lineas: Linea[] }) {
  const filas: Celda[][] = lineas.map(l => [`${'  '.repeat(Math.max(0, (l.nivel ?? 1) - 1))}${l.etiqueta}`, l.valor]);
  return (
    <div className="flex gap-2">
      <button onClick={() => exportarExcel(titulo, [{ nombre: titulo, encabezado: ['Concepto', 'Bs.'], filas }])} className="inline-flex items-center gap-1 px-3 py-1.5 text-sm font-bold text-emerald-700 border border-emerald-200 rounded-xl hover:bg-emerald-50">
        <FileSpreadsheet size={14} /> Excel
      </button>
      <button onClick={() => exportarPdf(titulo, subtitulo, ['Concepto', 'Bs.'], filas)} className="inline-flex items-center gap-1 px-3 py-1.5 text-sm font-bold text-gray-700 border border-gray-200 rounded-xl hover:bg-gray-50">
        <FileDown size={14} /> PDF
      </button>
    </div>
  );
}

function lineasResultados(r: EstadoResultadosMayor): Linea[] {
  return [
    ...lineasSeccion(r.ingresos),
    ...lineasSeccion(r.costos),
    { etiqueta: 'Utilidad bruta', valor: r.utilidad_bruta, fuerte: true },
    ...lineasSeccion(r.gastos),
    { etiqueta: r.resultado >= 0 ? 'UTILIDAD DEL PERIODO' : 'PÉRDIDA DEL PERIODO', valor: r.resultado, fuerte: true },
  ];
}

export function EstadoResultadosMayorView({ desde, hasta, sucursalId }: { desde: string; hasta: string; sucursalId: string }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ['eerr-mayor', desde, hasta, sucursalId],
    queryFn: () => getEstadoResultadosMayor(desde, hasta, sucursalId || undefined),
  });
  if (isLoading) return <p className="text-sm text-gray-500 p-4">Calculando estado de resultados…</p>;
  if (error) return <p className="text-sm text-red-600 p-4">{(error as Error).message}</p>;
  if (!data) return null;
  const titulo = 'Estado de resultados';
  const subtitulo = `Del ${fmtDia(desde)} al ${fmtDia(hasta)} · fuente: libro mayor`;
  const lineas = lineasResultados(data);
  return (
    <div className="bg-white rounded-2xl border border-gray-200 shadow-sm p-6">
      <div className="flex flex-wrap items-start justify-between gap-3 mb-4">
        <div>
          <h2 className="text-lg font-bold text-gray-900">{titulo}</h2>
          <p className="text-xs text-gray-500">{subtitulo}</p>
        </div>
        <Acciones titulo={titulo} subtitulo={subtitulo} lineas={lineas} />
      </div>
      <Tabla lineas={lineas} />
    </div>
  );
}

function lineasBalance(b: BalanceMayor): { activo: Linea[]; pasivoPatrimonio: Linea[] } {
  return {
    activo: lineasSeccion(b.activo),
    pasivoPatrimonio: [
      ...lineasSeccion(b.pasivo),
      ...b.patrimonio.filas.map(f => ({ etiqueta: `${f.codigo}  ${f.nombre}`, valor: f.saldo, nivel: f.nivel, fuerte: !f.es_detalle })),
      ...(b.resultados_anteriores !== 0 ? [{ etiqueta: 'Resultados de gestiones anteriores (sin cerrar)', valor: b.resultados_anteriores, nivel: 2 }] : []),
      { etiqueta: 'Resultado de la gestión', valor: b.resultado_gestion, nivel: 2 },
      { etiqueta: 'Total patrimonio', valor: b.total_patrimonio, fuerte: true },
      { etiqueta: 'TOTAL PASIVO + PATRIMONIO', valor: b.total_pasivo_patrimonio, fuerte: true },
    ],
  };
}

export function BalanceMayorView({ corte, sucursalId }: { corte: string; sucursalId: string }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ['balance-mayor', corte, sucursalId],
    queryFn: () => getBalanceMayor(corte, sucursalId || undefined),
  });
  if (isLoading) return <p className="text-sm text-gray-500 p-4">Calculando balance general…</p>;
  if (error) return <p className="text-sm text-red-600 p-4">{(error as Error).message}</p>;
  if (!data) return null;
  const titulo = 'Balance general';
  const subtitulo = `Al ${fmtDia(corte)} · fuente: libro mayor`;
  const { activo, pasivoPatrimonio } = lineasBalance(data);
  return (
    <div className="bg-white rounded-2xl border border-gray-200 shadow-sm p-6">
      <div className="flex flex-wrap items-start justify-between gap-3 mb-4">
        <div>
          <h2 className="text-lg font-bold text-gray-900">{titulo}</h2>
          <p className="text-xs text-gray-500">{subtitulo}</p>
        </div>
        <div className="flex items-center gap-2">
          {data.cuadra ? (
            <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-emerald-50 text-emerald-700 text-xs font-bold"><CheckCircle2 size={14} /> Activo = Pasivo + Patrimonio</span>
          ) : (
            <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-red-50 text-red-700 text-xs font-bold"><AlertTriangle size={14} /> Diferencia {formatBs(data.diferencia)}: revisa la integridad</span>
          )}
          <Acciones titulo={titulo} subtitulo={subtitulo} lineas={[...activo, ...pasivoPatrimonio]} />
        </div>
      </div>
      <div className="grid md:grid-cols-2 gap-8">
        <Tabla lineas={activo} />
        <Tabla lineas={pasivoPatrimonio} />
      </div>
      {sucursalId && (
        <p className="mt-4 text-xs text-amber-700 bg-amber-50 rounded-xl p-3">
          Balance filtrado por sucursal: los aportes de capital y otros asientos sin sucursal no se incluyen, así que puede no cuadrar. El balance oficial es el consolidado.
        </p>
      )}
    </div>
  );
}
