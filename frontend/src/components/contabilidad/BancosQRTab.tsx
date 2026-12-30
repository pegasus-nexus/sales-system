import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { CheckCircle2, Loader2, Undo2 } from 'lucide-react';
import { anularConfirmacionQR, getCobrosQR, type CobroQR, type EstadoCobroQR } from '../../api/contabilidadControl';
import type { Sucursal } from '../../api/types';
import Pagination from '../Pagination';
import ConfirmarCobroModal from './ConfirmarCobroModal';
import FondosForm from './FondosForm';
import { botonCls, botonSecundarioCls, inputCls, tarjetaCls } from './estilos';
import { fmtFechaHora, formatBs } from './formatoContable';

const ESTADOS: { id: EstadoCobroQR; label: string }[] = [
  { id: 'PENDIENTE', label: 'Por confirmar' },
  { id: 'CONFIRMADO', label: 'Confirmados' },
  { id: 'ANULADO', label: 'Anulados' },
];

export default function BancosQRTab({ sucursales }: { sucursales?: Sucursal[] }) {
  const queryClient = useQueryClient();
  const [estado, setEstado] = useState<EstadoCobroQR>('PENDIENTE');
  const [sucursalId, setSucursalId] = useState('');
  const [page, setPage] = useState(1);
  const [elegido, setElegido] = useState<CobroQR | null>(null);
  const nombreSucursal = new Map((sucursales ?? []).map(s => [s._id, s.nombre]));

  const { data, isLoading, error } = useQuery({
    queryKey: ['cobros-qr', estado, sucursalId, page],
    queryFn: () => getCobrosQR(estado, sucursalId, page),
  });

  const anular = useMutation({
    mutationFn: ({ id, motivo }: { id: string; motivo: string }) => anularConfirmacionQR(id, motivo),
    onSuccess: () => {
      toast.success('Confirmación anulada: el cobro vuelve a estar pendiente');
      queryClient.invalidateQueries();
    },
    onError: (err: Error) => toast.error(err.message),
  });
  const pedirAnulacion = (c: CobroQR) => {
    const motivo = window.prompt('¿Por qué se anula la confirmación? (mínimo 5 letras)')?.trim();
    if (motivo && motivo.length >= 5) anular.mutate({ id: c.asiento_id, motivo });
  };

  return (
    <div className="space-y-6">
      <section className={tarjetaCls}>
        <div className="p-5 border-b border-gray-100 flex flex-wrap gap-4 items-end justify-between">
          <div>
            <h2 className="text-lg font-bold text-gray-900">Cobros por QR y transferencia</h2>
            <p className="text-xs text-gray-500">Entran como “por confirmar” y pasan a Bancos cuando alguien los verifica.</p>
          </div>
          <div className="flex flex-wrap gap-2">
            {ESTADOS.map(e => (
              <button
                key={e.id}
                onClick={() => { setEstado(e.id); setPage(1); }}
                aria-pressed={estado === e.id}
                className={estado === e.id ? botonCls : botonSecundarioCls}
              >
                {e.label}
              </button>
            ))}
            <select aria-label="Sucursal" value={sucursalId} onChange={e => { setSucursalId(e.target.value); setPage(1); }} className={`${inputCls} !w-auto`}>
              <option value="">Todas las sucursales</option>
              {sucursales?.map(s => <option key={s._id} value={s._id}>{s.nombre}</option>)}
            </select>
          </div>
        </div>

        {data && (
          <p className="px-5 pt-4 text-sm text-gray-700">
            <b className="text-gray-900">{data.total}</b> cobros · <b className="text-gray-900">{formatBs(data.monto_total)}</b>
          </p>
        )}
        <div className="p-5 overflow-x-auto">
          {isLoading ? (
            <Loader2 className="w-8 h-8 animate-spin mx-auto text-indigo-600" />
          ) : error ? (
            <p className="text-sm text-red-700">{error.message}</p>
          ) : !data?.items.length ? (
            <p className="text-sm text-gray-500 text-center py-8">
              {estado === 'PENDIENTE' ? 'No hay cobros por confirmar.' : 'No hay cobros en este estado.'}
            </p>
          ) : (
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="text-xs text-gray-500 uppercase border-b border-gray-200">
                  <th className="py-2 pr-3">Fecha</th>
                  <th className="py-2 pr-3">Detalle</th>
                  <th className="py-2 pr-3">Sucursal</th>
                  <th className="py-2 pr-3 text-right">Monto</th>
                  <th className="py-2 pr-3">Verificación</th>
                  <th className="py-2" />
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100 text-gray-900">
                {data.items.map(c => (
                  <tr key={c.asiento_id}>
                    <td className="py-3 pr-3 whitespace-nowrap">{fmtFechaHora(c.fecha)}</td>
                    <td className="py-3 pr-3">
                      {c.descripcion}
                      <span className="block text-xs text-gray-500">{c.asiento_codigo} · {c.registrado_por ?? 'Sistema'}</span>
                    </td>
                    <td className="py-3 pr-3">{nombreSucursal.get(c.sucursal_id ?? '') ?? '—'}</td>
                    <td className="py-3 pr-3 text-right font-mono font-bold whitespace-nowrap">{formatBs(c.monto)}</td>
                    <td className="py-3 pr-3 text-xs text-gray-600">
                      {c.confirmado_at ? (
                        <>
                          {c.banco} · {c.referencia}
                          <span className="block">{c.confirmado_por}, {fmtFechaHora(c.confirmado_at)}</span>
                          {c.monto_recibido !== null && c.monto_recibido !== c.monto && (
                            <span className="block text-amber-700">Recibido: {formatBs(c.monto_recibido)}</span>
                          )}
                        </>
                      ) : '—'}
                    </td>
                    <td className="py-3 text-right">
                      {c.estado === 'PENDIENTE' && (
                        <button onClick={() => setElegido(c)} className={botonCls}><CheckCircle2 size={14} /> Confirmar</button>
                      )}
                      {c.estado === 'CONFIRMADO' && (
                        <button onClick={() => pedirAnulacion(c)} disabled={anular.isPending} className={botonSecundarioCls}>
                          <Undo2 size={14} /> Anular confirmación
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {data && data.pages > 1 && (
            <div className="mt-4">
              <Pagination currentPage={page} totalPages={data.pages} onPageChange={setPage} totalItems={data.total} itemsPerPage={25} />
            </div>
          )}
        </div>
      </section>

      <FondosForm sucursales={sucursales} />
      {elegido && <ConfirmarCobroModal cobro={elegido} onClose={() => setElegido(null)} />}
    </div>
  );
}
