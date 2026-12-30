import { useState, type FormEvent } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { rangoDiaBolivia } from '../../api/contabilidad';
import { moverFondos, type TipoFondo } from '../../api/contabilidadControl';
import type { Sucursal } from '../../api/types';
import { botonCls, inputCls, labelCls, tarjetaCls } from './estilos';
import { hoyBolivia } from './formatoContable';

const TIPOS: { id: TipoFondo; label: string; ayuda: string }[] = [
  { id: 'DEPOSITO', label: 'Depósito al banco', ayuda: 'Sale efectivo de caja y entra al banco.' },
  { id: 'RETIRO', label: 'Retiro del banco', ayuda: 'Sale del banco y entra como efectivo.' },
  { id: 'ACREDITACION_TARJETA', label: 'Tarjetas acreditadas', ayuda: 'El banco abonó las ventas con tarjeta, menos su comisión.' },
];

export default function FondosForm({ sucursales }: { sucursales?: Sucursal[] }) {
  const queryClient = useQueryClient();
  const [tipo, setTipo] = useState<TipoFondo>('DEPOSITO');
  const [monto, setMonto] = useState('');
  const [comision, setComision] = useState('');
  const [fecha, setFecha] = useState(hoyBolivia());
  const [referencia, setReferencia] = useState('');
  const [sucursalId, setSucursalId] = useState('');

  const guardar = useMutation({
    mutationFn: () => moverFondos({
      tipo, monto: Number(monto), comision: tipo === 'ACREDITACION_TARJETA' ? Number(comision || 0) : 0,
      fecha: rangoDiaBolivia(fecha), referencia: referencia.trim(), sucursal_id: sucursalId || undefined,
    }),
    onSuccess: (a) => {
      toast.success(`Registrado en el asiento ${a.codigo}`);
      setMonto(''); setComision(''); setReferencia('');
      queryClient.invalidateQueries();
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const enviar = (e: FormEvent) => {
    e.preventDefault();
    guardar.mutate();
  };

  return (
    <form onSubmit={enviar} className={`${tarjetaCls} p-5`}>
      <h2 className="text-lg font-bold text-gray-900">Mover dinero entre caja y banco</h2>
      <p className="text-xs text-gray-500 mb-4">
        {TIPOS.find(t => t.id === tipo)?.ayuda} Solo se anota en los libros: no mueve dinero real ni cambia el turno de caja.
      </p>
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        <div>
          <label htmlFor="fondo-tipo" className={labelCls}>Movimiento</label>
          <select id="fondo-tipo" value={tipo} onChange={e => setTipo(e.target.value as TipoFondo)} className={inputCls}>
            {TIPOS.map(t => <option key={t.id} value={t.id}>{t.label}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="fondo-monto" className={labelCls}>Monto (Bs.)</label>
          <input id="fondo-monto" type="number" step="0.01" min="0.01" value={monto} onChange={e => setMonto(e.target.value)} className={inputCls} required />
        </div>
        {tipo === 'ACREDITACION_TARJETA' && (
          <div>
            <label htmlFor="fondo-comision" className={labelCls}>Comisión del banco (Bs.)</label>
            <input id="fondo-comision" type="number" step="0.01" min="0" value={comision} onChange={e => setComision(e.target.value)} className={inputCls} />
          </div>
        )}
        <div>
          <label htmlFor="fondo-fecha" className={labelCls}>Fecha</label>
          <input id="fondo-fecha" type="date" max={hoyBolivia()} value={fecha} onChange={e => setFecha(e.target.value)} className={inputCls} required />
        </div>
        <div>
          <label htmlFor="fondo-ref" className={labelCls}>Boleta o referencia</label>
          <input id="fondo-ref" value={referencia} onChange={e => setReferencia(e.target.value)} maxLength={120} className={inputCls} required />
        </div>
        <div>
          <label htmlFor="fondo-sucursal" className={labelCls}>Sucursal</label>
          <select id="fondo-sucursal" value={sucursalId} onChange={e => setSucursalId(e.target.value)} className={inputCls} required={tipo !== 'ACREDITACION_TARJETA'}>
            <option value="">{tipo === 'ACREDITACION_TARJETA' ? 'Toda la empresa' : 'Elige una sucursal'}</option>
            {sucursales?.map(s => <option key={s._id} value={s._id}>{s.nombre}</option>)}
          </select>
        </div>
      </div>
      <button type="submit" disabled={guardar.isPending} className={`${botonCls} mt-4`}>
        {guardar.isPending ? 'Registrando…' : 'Registrar movimiento'}
      </button>
    </form>
  );
}
