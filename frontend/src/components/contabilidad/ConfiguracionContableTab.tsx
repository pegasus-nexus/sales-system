import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { CheckCircle2, Lock, LockOpen, ShieldCheck, ShieldAlert, Loader2 } from 'lucide-react';
import {
  getConfigContable,
  getPlanCuentas,
  rangoDiaBolivia,
  updateConfigContable,
  verificarIntegridad,
  type IntegridadDiario,
  type RolContable,
} from '../../api/contabilidad';

const ROLES: { rol: RolContable; label: string; ayuda: string }[] = [
  { rol: 'CAJA_EFECTIVO', label: 'Caja (efectivo)', ayuda: 'Cobros y pagos en efectivo' },
  { rol: 'BANCO_QR', label: 'Bancos', ayuda: 'QR ya confirmados, depósitos y pagos por banco' },
  { rol: 'QR_POR_CONFIRMAR', label: 'QR por confirmar', ayuda: 'Cobros por QR y transferencia sin verificar' },
  { rol: 'TARJETAS_POR_COBRAR', label: 'Tarjetas por acreditar', ayuda: 'Cobros con tarjeta' },
  { rol: 'CXC_CLIENTES', label: 'Cuentas por cobrar', ayuda: 'Ventas a crédito' },
  { rol: 'INVENTARIO', label: 'Inventario', ayuda: 'Compras y salida por venta' },
  { rol: 'CXP_PROVEEDORES', label: 'Cuentas por pagar', ayuda: 'Compras a crédito y consignación' },
  { rol: 'VENTAS', label: 'Ventas', ayuda: 'Ingreso por ventas POS' },
  { rol: 'COSTO_VENTAS', label: 'Costo de ventas', ayuda: 'Costo de la mercadería vendida' },
  { rol: 'GASTOS_CAJA', label: 'Gastos de caja', ayuda: 'Gastos que registra el cajero' },
  { rol: 'INGRESOS_CAJA_POR_CLASIFICAR', label: 'Ingresos de caja por clasificar', ayuda: 'Ingresos manuales; el contador los reclasifica' },
  { rol: 'DIFERENCIAS_CAJA', label: 'Diferencias de caja', ayuda: 'Faltantes y sobrantes del arqueo o de un QR' },
  { rol: 'COMISIONES_FINANCIERAS', label: 'Comisiones bancarias', ayuda: 'Comisión al acreditar tarjetas' },
  { rol: 'CAPITAL', label: 'Capital', ayuda: 'Patrimonio inicial en la apertura' },
];

const fmtFecha = (iso: string) =>
  new Date(iso.endsWith('Z') || iso.includes('+') ? iso : `${iso}Z`).toLocaleDateString('es-BO', { timeZone: 'America/La_Paz' });

export default function ConfiguracionContableTab() {
  const queryClient = useQueryClient();
  const { data: config, isLoading } = useQuery({ queryKey: ['config-contable'], queryFn: getConfigContable });
  const { data: plan } = useQuery({ queryKey: ['plan-cuentas'], queryFn: getPlanCuentas });
  const detalle = useMemo(() => (plan ?? []).filter(c => c.es_cuenta_de_detalle), [plan]);

  // Solo se guardan las ediciones; lo demás sale de la configuración del servidor.
  const [ediciones, setEdiciones] = useState<Partial<Record<RolContable, string>>>({});
  const [fechaBloqueo, setFechaBloqueo] = useState('');
  const [gestion, setGestion] = useState(new Date().getFullYear());
  const [integridad, setIntegridad] = useState<IntegridadDiario[] | null>(null);

  const roles: Partial<Record<RolContable, string>> = { ...(config?.cuentas_por_rol ?? {}), ...ediciones };

  const onOk = (msg: string) => () => {
    toast.success(msg);
    queryClient.invalidateQueries({ queryKey: ['config-contable'] });
  };
  const onErr = (err: Error) => toast.error(err.message);

  const guardarRoles = useMutation({ mutationFn: () => updateConfigContable({ cuentas_por_rol: roles }), onSuccess: onOk('Cuentas por rol guardadas'), onError: onErr });
  const cerrar = useMutation({
    mutationFn: () => updateConfigContable({ fecha_bloqueo: rangoDiaBolivia(fechaBloqueo, true) }),
    onSuccess: onOk('Periodo cerrado'),
    onError: onErr,
  });
  const reabrir = useMutation({
    mutationFn: (motivo: string) => updateConfigContable({ quitar_bloqueo: true, motivo }),
    onSuccess: onOk('Periodo reabierto'),
    onError: onErr,
  });
  const pedirReapertura = () => {
    const motivo = window.prompt('Motivo de la reapertura (queda en la bitácora):')?.trim();
    if (motivo) reabrir.mutate(motivo);
  };
  const verificar = useMutation({ mutationFn: () => verificarIntegridad(gestion), onSuccess: setIntegridad, onError: onErr });

  if (isLoading || !config) {
    return <div className="p-16 text-center"><Loader2 className="w-8 h-8 animate-spin mx-auto text-indigo-600" /></div>;
  }

  const selectCls = 'w-full px-3 py-2 text-sm bg-white text-gray-900 border border-gray-200 rounded-xl focus:ring-2 focus:ring-indigo-500 outline-none';

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      {/* Cuentas por rol */}
      <section className="bg-white rounded-2xl border border-gray-200 shadow-sm p-5 lg:row-span-2">
        <h2 className="text-lg font-bold text-gray-900">Cuentas de la contabilización automática</h2>
        <p className="text-xs text-gray-500 mb-4">Qué cuenta usa cada evento al generar su asiento. Solo cuentas de detalle.</p>
        <div className="space-y-3">
          {ROLES.map(({ rol, label, ayuda }) => (
            <div key={rol}>
              <label className="block text-xs font-bold text-gray-700">{label} <span className="font-normal text-gray-400">· {ayuda}</span></label>
              <select value={roles[rol] ?? ''} onChange={e => setEdiciones(prev => ({ ...prev, [rol]: e.target.value }))} className={selectCls}>
                {detalle.map(c => <option key={c.id} value={c.codigo}>{c.codigo} · {c.nombre}</option>)}
              </select>
            </div>
          ))}
        </div>
        <button
          onClick={() => guardarRoles.mutate()}
          disabled={guardarRoles.isPending}
          className="mt-4 px-4 py-2 text-sm font-bold text-white bg-indigo-600 rounded-xl hover:bg-indigo-700 disabled:opacity-50"
        >
          Guardar cuentas
        </button>
      </section>

      {/* Cierre de periodo */}
      <section className="bg-white rounded-2xl border border-gray-200 shadow-sm p-5">
        <h2 className="text-lg font-bold text-gray-900 flex items-center gap-2"><Lock size={18} /> Cierre de periodo</h2>
        <p className="text-xs text-gray-500 mb-4">
          Nada con fecha igual o anterior a la de bloqueo puede registrarse, tampoco ventas. Las correcciones se hacen con asientos en el periodo abierto.
        </p>
        <p className="text-sm mb-3">
          Estado:{' '}
          {config.fecha_bloqueo
            ? <span className="font-bold text-red-700">cerrado hasta el {fmtFecha(config.fecha_bloqueo)}</span>
            : <span className="font-bold text-emerald-700">sin bloqueo</span>}
        </p>
        <div className="flex flex-wrap gap-2 items-end">
          <input type="date" value={fechaBloqueo} onChange={e => setFechaBloqueo(e.target.value)} className="px-3 py-2 text-sm bg-white text-gray-900 border border-gray-200 rounded-xl" />
          <button
            onClick={() => window.confirm(`¿Cerrar la contabilidad hasta el ${fechaBloqueo}? No se podrá registrar nada con esa fecha o anterior.`) && cerrar.mutate()}
            disabled={!fechaBloqueo || cerrar.isPending}
            className="px-4 py-2 text-sm font-bold text-white bg-red-600 rounded-xl hover:bg-red-700 disabled:opacity-50"
          >
            Cerrar hasta esa fecha
          </button>
          {config.fecha_bloqueo && (
            <button
              onClick={pedirReapertura}
              title="Solo el superadministrador puede reabrir un periodo"
              disabled={reabrir.isPending}
              className="inline-flex items-center gap-1 px-3 py-2 text-sm font-bold text-gray-700 bg-white border border-gray-200 rounded-xl hover:bg-gray-50"
            >
              <LockOpen size={14} /> Reabrir
            </button>
          )}
        </div>
        <p className="text-xs text-gray-500 mt-2">
          Se cierran días ya terminados. Reabrir o retroceder el cierre solo lo autoriza el superadministrador, con motivo.
        </p>
        {config.historial.length > 0 && (
          <div className="mt-4">
            <h3 className="text-xs font-bold text-gray-500 uppercase mb-2">Bitácora de cambios</h3>
            <ul className="divide-y divide-gray-100 border border-gray-100 rounded-xl text-xs">
              {config.historial.map(h => (
                <li key={`${h.fecha}-${h.tipo}-${h.detalle}`} className="px-3 py-2 flex flex-wrap gap-x-3 text-gray-700">
                  <span className="text-gray-400">{fmtFecha(h.fecha)}</span>
                  <span className={`font-bold ${h.tipo === 'REAPERTURA' ? 'text-red-700' : 'text-gray-900'}`}>{h.tipo}</span>
                  <span>{h.detalle}</span>
                  {h.usuario_nombre && <span className="text-gray-500">por {h.usuario_nombre}</span>}
                  {h.motivo && <span className="italic text-gray-500">“{h.motivo}”</span>}
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>

      {/* Integridad */}
      <section className="bg-white rounded-2xl border border-gray-200 shadow-sm p-5">
        <h2 className="text-lg font-bold text-gray-900 flex items-center gap-2"><ShieldCheck size={18} /> Integridad del libro diario</h2>
        <p className="text-xs text-gray-500 mb-4">
          Cada asiento lleva un sello SHA-256 encadenado al anterior. Si alguien edita un asiento directamente en la base de datos, la cadena se rompe y aquí se ve.
        </p>
        <div className="flex gap-2 items-center">
          <input type="number" value={gestion} onChange={e => setGestion(Number(e.target.value))} min={2000} max={2100} className="w-28 px-3 py-2 text-sm bg-white text-gray-900 border border-gray-200 rounded-xl" />
          <button onClick={() => verificar.mutate()} disabled={verificar.isPending} className="px-4 py-2 text-sm font-bold text-white bg-gray-800 rounded-xl hover:bg-gray-900 disabled:opacity-50">
            {verificar.isPending ? 'Verificando…' : 'Verificar gestión'}
          </button>
        </div>
        {integridad && (
          <ul className="mt-4 space-y-2">
            {integridad.length === 0 && <li className="text-sm text-gray-500">No hay asientos en la gestión {gestion}.</li>}
            {integridad.map(r => (
              <li key={r.diario} className={`flex items-start gap-2 text-sm p-2 rounded-lg ${r.ok ? 'bg-emerald-50 text-emerald-800' : 'bg-red-50 text-red-800'}`}>
                {r.ok ? <CheckCircle2 size={16} className="mt-0.5" /> : <ShieldAlert size={16} className="mt-0.5" />}
                <span><b>{r.diario}</b>: {r.asientos} asientos · {r.ok ? 'íntegro' : `${r.error} (N° ${r.numero})`}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
