import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { getApertura, registrarApertura } from '../../api/contabilidadControl';
import type { Sucursal } from '../../api/types';
import { botonCls, inputCls, labelCls, tarjetaCls } from './estilos';
import { fmtFecha, formatBs } from './formatoContable';

const OTROS = [
  { campo: 'bancos', label: 'Saldo en bancos' },
  { campo: 'tarjetas', label: 'Tarjetas por acreditar' },
  { campo: 'activos_fijos', label: 'Muebles, equipos y vehículos' },
  { campo: 'prestamos', label: 'Préstamos que debes' },
] as const;
type Campo = (typeof OTROS)[number]['campo'];

/** Saldos iniciales: el sistema pone lo que ya conoce y la persona, lo que hay que contar. */
export default function AperturaCard({ sucursales }: { sucursales?: Sucursal[] }) {
  const queryClient = useQueryClient();
  const { data, error } = useQuery({ queryKey: ['apertura-contable'], queryFn: getApertura });
  const [caja, setCaja] = useState<Record<string, string>>({});
  const [otros, setOtros] = useState<Record<Campo, string>>({ bancos: '', tarjetas: '', activos_fijos: '', prestamos: '' });

  const num = (v: string | undefined) => Number(v || 0);
  const efectivo = Object.values(caja).reduce((t, v) => t + num(v), 0);
  const patrimonio = data
    ? efectivo + num(otros.bancos) + num(otros.tarjetas) + num(otros.activos_fijos) + data.inventario + data.clientes
      - data.proveedores - num(otros.prestamos)
    : 0;

  const registrar = useMutation({
    mutationFn: () => registrarApertura({
      // En blanco = no contada: no se toca. Un 0 escrito sí cuenta.
      caja: Object.entries(caja).filter(([, v]) => v !== '').map(([sucursal_id, v]) => ({ sucursal_id, monto: num(v) })),
      bancos: num(otros.bancos), tarjetas: num(otros.tarjetas), activos_fijos: num(otros.activos_fijos), prestamos: num(otros.prestamos),
    }),
    onSuccess: (a) => {
      toast.success(`Apertura registrada en el asiento ${a.codigo}`);
      queryClient.invalidateQueries();
    },
    onError: (err: Error) => toast.error(err.message),
  });

  if (error) return <p className="text-sm text-red-700">{error.message}</p>;
  if (!data) return null;
  if (data.registrada) {
    return (
      <section className={`${tarjetaCls} p-5`}>
        <h2 className="text-lg font-bold text-gray-900">Saldos iniciales</h2>
        <p className="text-sm text-gray-700">
          Registrados el {data.fecha && fmtFecha(data.fecha)} en el asiento <b>{data.asiento_codigo}</b>. Para corregirlos, revierte ese asiento en el Libro Diario y regístralos de nuevo.
        </p>
      </section>
    );
  }

  const enviar = (e: FormEvent) => {
    e.preventDefault();
    if (window.confirm('¿Registrar los saldos iniciales? Lo ideal es hacerlo con las cajas recién contadas.')) registrar.mutate();
  };

  return (
    <form onSubmit={enviar} className={`${tarjetaCls} p-5`}>
      <h2 className="text-lg font-bold text-gray-900">Registrar saldos iniciales</h2>
      <p className="text-xs text-gray-500 mb-4">Con cuánto empieza la empresa. Se hace una sola vez y sirve de base para el balance.</p>

      <h3 className="text-sm font-bold text-gray-900 mb-2">Lo que el sistema ya sabe</h3>
      <dl className="grid grid-cols-1 sm:grid-cols-3 gap-3 mb-5 text-sm">
        {([['Inventario al costo', data.inventario], ['Te deben los clientes', data.clientes], ['Debes a proveedores', data.proveedores]] as const).map(([t, v]) => (
          <div key={t} className="bg-gray-50 rounded-xl p-3">
            <dt className="text-xs text-gray-500">{t}</dt>
            <dd className="font-mono font-bold text-gray-900">{formatBs(v)}</dd>
          </div>
        ))}
      </dl>

      <h3 className="text-sm font-bold text-gray-900 mb-2">Lo que tienes que contar (Bs.)</h3>
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {sucursales?.map(s => (
          <div key={s._id}>
            <label htmlFor={`caja-${s._id}`} className={labelCls}>Efectivo en {s.nombre}</label>
            <input id={`caja-${s._id}`} type="number" step="0.01" min="0" value={caja[s._id] ?? ''} onChange={e => setCaja(p => ({ ...p, [s._id]: e.target.value }))} className={inputCls} />
          </div>
        ))}
        {OTROS.map(({ campo, label }) => (
          <div key={campo}>
            <label htmlFor={`ap-${campo}`} className={labelCls}>{label}</label>
            <input id={`ap-${campo}`} type="number" step="0.01" min="0" value={otros[campo]} onChange={e => setOtros(p => ({ ...p, [campo]: e.target.value }))} className={inputCls} />
          </div>
        ))}
      </div>

      <div className="mt-5 flex flex-wrap items-center justify-between gap-4">
        <p className="text-sm text-gray-700">Patrimonio aproximado: <b className="font-mono text-gray-900">{formatBs(patrimonio)}</b></p>
        <button type="submit" disabled={registrar.isPending} className={botonCls}>
          {registrar.isPending ? 'Registrando…' : 'Registrar saldos iniciales'}
        </button>
      </div>
    </form>
  );
}
