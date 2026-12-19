import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { Plus, Trash2, X } from 'lucide-react';
import { createAsientoManual, getPlanCuentas, type LineaManualIn } from '../../api/contabilidad';

interface Props {
  onClose: () => void;
}

interface LineaForm {
  cuenta_codigo: string;
  debe: string;
  haber: string;
  descripcion: string;
}

const lineaVacia = (): LineaForm => ({ cuenta_codigo: '', debe: '', haber: '', descripcion: '' });

/** Convierte a centavos enteros para sumar sin errores de punto flotante. */
const centavos = (v: string) => {
  const n = Number.parseFloat(v.replace(',', '.'));
  return Number.isFinite(n) && n > 0 ? Math.round(n * 100) : 0;
};
const bs = (c: number) => (c / 100).toLocaleString('es-BO', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export default function AsientoManualModal({ onClose }: Props) {
  const queryClient = useQueryClient();
  const hoy = new Date().toLocaleDateString('en-CA', { timeZone: 'America/La_Paz' });
  const [fecha, setFecha] = useState(hoy);
  const [glosa, setGlosa] = useState('');
  const [lineas, setLineas] = useState<LineaForm[]>([lineaVacia(), lineaVacia()]);

  const { data: plan } = useQuery({ queryKey: ['plan-cuentas'], queryFn: getPlanCuentas });
  const cuentasDetalle = useMemo(() => (plan ?? []).filter(c => c.es_cuenta_de_detalle), [plan]);

  const totalDebe = lineas.reduce((s, l) => s + centavos(l.debe), 0);
  const totalHaber = lineas.reduce((s, l) => s + centavos(l.haber), 0);
  const lineasValidas = lineas.filter(l => l.cuenta_codigo && (centavos(l.debe) > 0) !== (centavos(l.haber) > 0));
  const cuadra = totalDebe > 0 && totalDebe === totalHaber;
  const listo = cuadra && glosa.trim().length >= 3 && lineasValidas.length >= 2 && lineasValidas.length === lineas.length;

  const guardar = useMutation({
    mutationFn: () => {
      const payload: LineaManualIn[] = lineas.map(l => ({
        cuenta_codigo: l.cuenta_codigo,
        debe: centavos(l.debe) / 100,
        haber: centavos(l.haber) / 100,
        descripcion: l.descripcion.trim() || undefined,
      }));
      // Mediodía en hora de Bolivia: la fecha contable no salta de día por zona horaria.
      return createAsientoManual({ fecha: `${fecha}T12:00:00-04:00`, descripcion: glosa.trim(), lineas: payload });
    },
    onSuccess: (a) => {
      toast.success(`Asiento ${a.codigo ?? a.numero} registrado`);
      queryClient.invalidateQueries({ queryKey: ['asientos-contables'] });
      queryClient.invalidateQueries({ queryKey: ['saldos-contables'] });
      onClose();
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const actualizar = (i: number, campo: keyof LineaForm, valor: string) => {
    setLineas(prev => prev.map((l, idx) => {
      if (idx !== i) return l;
      const nueva = { ...l, [campo]: valor };
      // Una línea va al debe o al haber, nunca a ambos.
      if (campo === 'debe' && valor) nueva.haber = '';
      if (campo === 'haber' && valor) nueva.debe = '';
      return nueva;
    }));
  };

  const inputCls = 'w-full px-2 py-1.5 text-sm bg-white text-gray-900 border border-gray-200 rounded-lg focus:ring-2 focus:ring-indigo-500 outline-none';

  return (
    <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-4xl max-h-[90vh] flex flex-col">
        <div className="p-4 border-b border-gray-200 flex items-center justify-between">
          <h2 className="text-lg font-bold text-gray-900">Nuevo asiento manual</h2>
          <button onClick={onClose} className="p-1 rounded-lg hover:bg-gray-100 text-gray-500" aria-label="Cerrar"><X size={18} /></button>
        </div>

        <div className="p-4 space-y-4 overflow-y-auto">
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
            <div>
              <label className="block text-xs font-bold text-gray-500 mb-1 uppercase">Fecha</label>
              <input type="date" value={fecha} onChange={e => setFecha(e.target.value)} className={inputCls} />
            </div>
            <div className="md:col-span-3">
              <label className="block text-xs font-bold text-gray-500 mb-1 uppercase">Glosa</label>
              <input value={glosa} onChange={e => setGlosa(e.target.value)} placeholder="Ej.: Aporte de capital inicial" maxLength={300} className={inputCls} />
            </div>
          </div>

          <table className="w-full text-sm">
            <thead>
              <tr className="text-[10px] uppercase text-gray-500 font-bold border-b border-gray-200">
                <th className="py-2 text-left w-[38%]">Cuenta</th>
                <th className="py-2 text-left">Detalle</th>
                <th className="py-2 text-right w-32">Debe</th>
                <th className="py-2 text-right w-32">Haber</th>
                <th className="w-8" />
              </tr>
            </thead>
            <tbody>
              {lineas.map((l, i) => (
                <tr key={i} className="border-b border-gray-100">
                  <td className="py-1.5 pr-2">
                    <select value={l.cuenta_codigo} onChange={e => actualizar(i, 'cuenta_codigo', e.target.value)} className={inputCls}>
                      <option value="">Elegir cuenta…</option>
                      {cuentasDetalle.map(c => <option key={c.id} value={c.codigo}>{c.codigo} · {c.nombre}</option>)}
                    </select>
                  </td>
                  <td className="py-1.5 pr-2"><input value={l.descripcion} onChange={e => actualizar(i, 'descripcion', e.target.value)} maxLength={200} className={inputCls} /></td>
                  <td className="py-1.5 pr-2"><input inputMode="decimal" value={l.debe} onChange={e => actualizar(i, 'debe', e.target.value)} className={`${inputCls} text-right font-mono`} /></td>
                  <td className="py-1.5 pr-2"><input inputMode="decimal" value={l.haber} onChange={e => actualizar(i, 'haber', e.target.value)} className={`${inputCls} text-right font-mono`} /></td>
                  <td>
                    {lineas.length > 2 && (
                      <button onClick={() => setLineas(prev => prev.filter((_, idx) => idx !== i))} className="p-1 text-gray-400 hover:text-red-600" aria-label="Quitar línea"><Trash2 size={14} /></button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr className="font-bold">
                <td className="pt-3">
                  <button onClick={() => setLineas(prev => [...prev, lineaVacia()])} className="inline-flex items-center gap-1 text-xs font-bold text-indigo-700 hover:bg-indigo-50 px-2 py-1 rounded-lg">
                    <Plus size={14} /> Agregar línea
                  </button>
                </td>
                <td className="pt-3 text-right text-xs uppercase text-gray-500">Totales</td>
                <td className="pt-3 text-right font-mono">{bs(totalDebe)}</td>
                <td className="pt-3 text-right font-mono">{bs(totalHaber)}</td>
                <td />
              </tr>
            </tfoot>
          </table>

          {!cuadra && totalDebe + totalHaber > 0 && (
            <p className="text-sm font-semibold text-red-700">Diferencia: Bs. {bs(Math.abs(totalDebe - totalHaber))}. El debe y el haber deben ser iguales.</p>
          )}
          <p className="text-xs text-gray-500">
            Un asiento publicado no se edita ni se borra. Si hay un error, se corrige con una reversa.
          </p>
        </div>

        <div className="p-4 border-t border-gray-200 flex justify-end gap-2">
          <button onClick={onClose} className="px-4 py-2 text-sm font-bold text-gray-700 bg-white border border-gray-200 rounded-xl hover:bg-gray-50">Cancelar</button>
          <button
            onClick={() => guardar.mutate()}
            disabled={!listo || guardar.isPending}
            className="px-4 py-2 text-sm font-bold text-white bg-indigo-600 rounded-xl hover:bg-indigo-700 disabled:opacity-50"
          >
            {guardar.isPending ? 'Publicando…' : 'Publicar asiento'}
          </button>
        </div>
      </div>
    </div>
  );
}
