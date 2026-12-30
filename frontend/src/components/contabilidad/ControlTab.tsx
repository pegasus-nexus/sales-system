import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { AlertTriangle, CheckCircle2, Loader2, ShieldAlert, ShieldCheck } from 'lucide-react';
import { getRevisiones, revisarAhora, type Hallazgo, type RevisionContable } from '../../api/contabilidadControl';
import type { Sucursal } from '../../api/types';
import AperturaCard from './AperturaCard';
import { botonCls, tarjetaCls } from './estilos';
import { fmtFechaHora, formatBs } from './formatoContable';

const ESTADO: Record<RevisionContable['estado'], { texto: string; clase: string }> = {
  OK: { texto: 'Todo coincide', clase: 'text-emerald-700' },
  ADVERTENCIA: { texto: 'Hay pendientes por revisar', clase: 'text-amber-700' },
  CRITICO: { texto: 'Hay problemas críticos', clase: 'text-red-700' },
  ERROR: { texto: 'La revisión no pudo terminar', clase: 'text-red-700' },
  EN_CURSO: { texto: 'Revisión en curso', clase: 'text-gray-700' },
};

function HallazgoItem({ h }: { h: Hallazgo }) {
  const critico = h.severidad === 'CRITICO';
  const Icono = critico ? ShieldAlert : AlertTriangle;
  return (
    <li className={`p-4 rounded-xl border ${critico ? 'bg-red-50 border-red-200' : 'bg-amber-50 border-amber-200'}`}>
      <p className={`font-bold flex items-center gap-2 ${critico ? 'text-red-800' : 'text-amber-800'}`}>
        <Icono size={16} className="shrink-0" /> {h.titulo}{h.cantidad > 1 && ` (${h.cantidad})`}
      </p>
      <p className="text-sm text-gray-700 mt-1">{h.detalle}</p>
      {h.diferencia !== null && <p className="text-sm font-bold text-gray-900 mt-1">Diferencia: {formatBs(h.diferencia)}</p>}
      {h.ejemplos.length > 0 && (
        <details className="mt-2 text-xs text-gray-700">
          <summary className="cursor-pointer font-bold">Ver casos</summary>
          <ul className="mt-1 list-disc pl-5 space-y-0.5">{h.ejemplos.map(e => <li key={e}>{e}</li>)}</ul>
          {h.cantidad > h.ejemplos.length && <p className="mt-1">Se muestran {h.ejemplos.length} de {h.cantidad}.</p>}
        </details>
      )}
    </li>
  );
}

export default function ControlTab({ sucursales }: { sucursales?: Sucursal[] }) {
  const queryClient = useQueryClient();
  const { data: revisiones, isLoading, error } = useQuery({ queryKey: ['revisiones-contables'], queryFn: getRevisiones });
  const revisar = useMutation({
    mutationFn: revisarAhora,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['revisiones-contables'] }),
    onError: (err: Error) => toast.error(err.message),
  });
  const ultima = revisiones?.[0];

  return (
    <div className="space-y-6">
      <section className={`${tarjetaCls} p-5`}>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h2 className="text-lg font-bold text-gray-900 flex items-center gap-2"><ShieldCheck size={18} /> Control de los libros</h2>
            <p className="text-xs text-gray-500 max-w-2xl">
              Compara ventas, compras, caja, clientes, proveedores e inventario con los libros. Se ejecuta sola cada madrugada y no modifica nada.
            </p>
          </div>
          <button onClick={() => revisar.mutate()} disabled={revisar.isPending} className={botonCls}>
            {revisar.isPending && <Loader2 size={14} className="animate-spin" />}
            {revisar.isPending ? 'Revisando…' : 'Revisar ahora'}
          </button>
        </div>

        {isLoading ? (
          <Loader2 className="w-8 h-8 animate-spin mx-auto text-indigo-600 my-8" />
        ) : error ? (
          <p className="text-sm text-red-700 mt-4">{error.message}</p>
        ) : !ultima ? (
          <p className="text-sm text-gray-500 mt-6">Todavía no se hizo ninguna revisión.</p>
        ) : (
          <div className="mt-5">
            <p className={`text-xl font-black ${ESTADO[ultima.estado].clase}`}>{ESTADO[ultima.estado].texto}</p>
            <p className="text-xs text-gray-500">
              {fmtFechaHora(ultima.created_at)} · {ultima.automatica ? 'automática' : `pedida por ${ultima.solicitada_por ?? 'un usuario'}`}
            </p>
            {ultima.hallazgos.length > 0 && (
              <ul className="mt-4 space-y-3">{ultima.hallazgos.map(h => <HallazgoItem key={`${h.codigo}-${h.titulo}`} h={h} />)}</ul>
            )}
            <ul className="mt-4 grid grid-cols-1 md:grid-cols-2 gap-1 text-xs text-gray-600">
              {ultima.controles.map(c => (
                <li key={c} className="flex items-center gap-2"><CheckCircle2 size={12} className="text-gray-400" /> Revisado: {c}</li>
              ))}
            </ul>
          </div>
        )}
      </section>

      <AperturaCard sucursales={sucursales} />

      {revisiones && revisiones.length > 1 && (
        <section className={`${tarjetaCls} p-5`}>
          <h2 className="text-lg font-bold text-gray-900 mb-3">Revisiones anteriores</h2>
          <ul className="divide-y divide-gray-100 text-sm text-gray-700">
            {revisiones.slice(1).map(r => (
              <li key={r.id} className="py-2 flex flex-wrap gap-x-4">
                <span className="text-gray-500">{fmtFechaHora(r.created_at)}</span>
                <span className={`font-bold ${ESTADO[r.estado].clase}`}>{ESTADO[r.estado].texto}</span>
                {r.hallazgos.length > 0 && <span>{r.hallazgos.map(h => h.titulo).join(' · ')}</span>}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
