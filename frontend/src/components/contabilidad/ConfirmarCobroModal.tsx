import { useState, type FormEvent } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { confirmarCobroQR, type CobroQR } from '../../api/contabilidadControl';
import { botonCls, botonSecundarioCls, inputCls, labelCls } from './estilos';
import { formatBs } from './formatoContable';

export default function ConfirmarCobroModal({ cobro, onClose }: { cobro: CobroQR; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [banco, setBanco] = useState('');
  const [referencia, setReferencia] = useState('');
  const [monto, setMonto] = useState(cobro.monto.toFixed(2));
  const diferencia = Number(monto || 0) - cobro.monto;

  const confirmar = useMutation({
    mutationFn: () => confirmarCobroQR(cobro.asiento_id, {
      banco: banco.trim(), referencia: referencia.trim(), monto_recibido: Number(monto),
    }),
    onSuccess: () => {
      toast.success('Cobro confirmado: ya está en Bancos');
      queryClient.invalidateQueries();
      onClose();
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const enviar = (e: FormEvent) => {
    e.preventDefault();
    confirmar.mutate();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-gray-900/60" role="dialog" aria-modal="true" aria-label="Confirmar cobro">
      <form onSubmit={enviar} className="bg-white rounded-2xl shadow-xl w-full max-w-md p-5 space-y-4">
        <div>
          <h3 className="text-lg font-bold text-gray-900">Confirmar cobro</h3>
          <p className="text-sm text-gray-500">{cobro.descripcion}</p>
        </div>
        <p className="text-xs text-gray-600 bg-gray-50 border border-gray-200 rounded-xl p-3">
          Confirma solo si viste el dinero en la cuenta del banco. El sistema todavía no consulta al banco.
        </p>
        <div>
          <label htmlFor="qr-banco" className={labelCls}>Banco</label>
          <input id="qr-banco" value={banco} onChange={e => setBanco(e.target.value)} className={inputCls} minLength={2} maxLength={80} required autoFocus />
        </div>
        <div>
          <label htmlFor="qr-ref" className={labelCls}>Referencia o número de operación</label>
          <input id="qr-ref" value={referencia} onChange={e => setReferencia(e.target.value)} className={inputCls} maxLength={80} required />
        </div>
        <div>
          <label htmlFor="qr-monto" className={labelCls}>Monto recibido (Bs.)</label>
          <input id="qr-monto" type="number" step="0.01" min="0" value={monto} onChange={e => setMonto(e.target.value)} className={inputCls} required />
          {Math.abs(diferencia) >= 0.005 && (
            <p className="text-xs text-amber-700 mt-1">
              Se cobraron {formatBs(cobro.monto)}. La diferencia de {formatBs(diferencia)} irá a “Diferencias de caja”.
            </p>
          )}
        </div>
        <div className="flex gap-3 justify-end">
          <button type="button" onClick={onClose} className={botonSecundarioCls}>Cancelar</button>
          <button type="submit" disabled={confirmar.isPending} className={botonCls}>
            {confirmar.isPending ? 'Confirmando…' : 'Confirmar cobro'}
          </button>
        </div>
      </form>
    </div>
  );
}
