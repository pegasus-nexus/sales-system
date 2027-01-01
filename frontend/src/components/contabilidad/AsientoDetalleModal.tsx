import { useQuery } from '@tanstack/react-query';
import { X, Lock } from 'lucide-react';
import { getAsiento } from '../../api/contabilidadReportes';
import { formatBs, fmtFechaHora } from './formatoContable';

// Drill-down: del movimiento del mayor al asiento y su documento de origen.
const ORIGEN: Record<string, string> = {
  VENTA: 'Venta',
  ABONO: 'Abono de crédito',
  CAJA: 'Movimiento de caja',
  COMPRA: 'Recepción de compra',
  MANUAL: 'Asiento manual',
};

export default function AsientoDetalleModal({ asientoId, onClose }: { asientoId: string; onClose: () => void }) {
  const { data: asiento, isLoading, error } = useQuery({
    queryKey: ['asiento', asientoId],
    queryFn: () => getAsiento(asientoId),
  });

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={onClose}>
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-2xl max-h-[90vh] overflow-y-auto" onClick={e => e.stopPropagation()}>
        <div className="flex items-start justify-between p-5 border-b border-gray-100">
          <div>
            <h2 className="text-lg font-bold text-gray-900 flex items-center gap-2">
              {asiento?.codigo ?? `Asiento ${asiento?.numero ?? ''}`}
              {asiento?.hash && <Lock size={14} className="text-emerald-600" aria-label="Sellado con hash" />}
            </h2>
            {asiento && <p className="text-xs text-gray-500">{fmtFechaHora(asiento.fecha)} · {asiento.descripcion}</p>}
          </div>
          <button onClick={onClose} className="p-1 text-gray-400 hover:text-gray-700" aria-label="Cerrar"><X size={18} /></button>
        </div>

        {isLoading && <p className="p-6 text-sm text-gray-500">Cargando asiento…</p>}
        {error && <p className="p-6 text-sm text-red-600">{(error as Error).message}</p>}
        {asiento && (
          <div className="p-5 space-y-4">
            <div className="flex flex-wrap gap-2 text-xs">
              <span className="px-2 py-1 rounded-lg bg-gray-100 text-gray-700">Diario: {asiento.diario}</span>
              {asiento.referencia_tipo && (
                <span className="px-2 py-1 rounded-lg bg-indigo-50 text-indigo-700">
                  Origen: {ORIGEN[asiento.referencia_tipo] ?? asiento.referencia_tipo}
                  {asiento.referencia_id && <span className="font-mono"> · {asiento.referencia_id}</span>}
                </span>
              )}
              {asiento.estado === 'REVERTIDO' && <span className="px-2 py-1 rounded-lg bg-red-50 text-red-700">Revertido: {asiento.motivo_reversa}</span>}
              {asiento.reversa_de_id && <span className="px-2 py-1 rounded-lg bg-amber-50 text-amber-700">Contraasiento</span>}
              {asiento.creado_por && <span className="px-2 py-1 rounded-lg bg-gray-100 text-gray-700">Por: {asiento.creado_por}</span>}
            </div>
            <table className="w-full text-sm">
              <thead>
                <tr className="text-xs text-gray-500 uppercase border-b border-gray-100">
                  <th className="text-left py-2">Cuenta</th>
                  <th className="text-right py-2">Debe</th>
                  <th className="text-right py-2">Haber</th>
                </tr>
              </thead>
              <tbody>
                {asiento.lineas.map((ln, i) => (
                  <tr key={`${ln.cuenta_id}-${i}`} className="border-b border-gray-50">
                    <td className="py-2 text-gray-900">
                      <span className="font-mono text-xs text-gray-500 mr-2">{ln.cuenta_codigo}</span>{ln.cuenta_nombre}
                      {ln.descripcion && <div className="text-xs text-gray-400">{ln.descripcion}</div>}
                    </td>
                    <td className="py-2 text-right text-gray-900">{ln.debe ? formatBs(ln.debe) : ''}</td>
                    <td className="py-2 text-right text-gray-900">{ln.haber ? formatBs(ln.haber) : ''}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr className="font-bold text-gray-900">
                  <td className="py-2">Totales</td>
                  <td className="py-2 text-right">{formatBs(asiento.total_debe)}</td>
                  <td className="py-2 text-right">{formatBs(asiento.total_haber)}</td>
                </tr>
              </tfoot>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
