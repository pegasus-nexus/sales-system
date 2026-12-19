import { Calendar } from 'lucide-react';

interface Sucursal { _id: string; nombre: string }

interface Props {
  showRango: boolean;
  showCorte: boolean;
  fechaInicio: string;
  setFechaInicio: (v: string) => void;
  fechaFin: string;
  setFechaFin: (v: string) => void;
  fechaCorte: string;
  setFechaCorte: (v: string) => void;
  sucursalId: string;
  setSucursalId: (v: string) => void;
  sucursales?: Sucursal[];
}

// Filtros comunes de los reportes contables (rango o corte, y sucursal).
export default function FiltrosContables({
  showRango, showCorte, fechaInicio, setFechaInicio, fechaFin, setFechaFin,
  fechaCorte, setFechaCorte, sucursalId, setSucursalId, sucursales,
}: Props) {
  return (
      <div className="flex flex-wrap gap-4 items-end mb-6 p-4 bg-white rounded-2xl shadow-sm border border-gray-200">
        {showRango && (
          <>
            <div>
              <label className="block text-xs font-bold text-gray-500 mb-1 uppercase tracking-wider">Fecha Inicio</label>
              <div className="relative">
                <Calendar className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" size={16} />
                <input 
                  type="date" 
                  value={fechaInicio} 
                  onChange={(e) => setFechaInicio(e.target.value)} 
                  className="pl-10 pr-3 py-2 text-sm bg-white text-gray-900 border border-gray-200 rounded-xl focus:ring-2 focus:ring-indigo-500 outline-none" 
                />
              </div>
            </div>
            <div>
              <label className="block text-xs font-bold text-gray-500 mb-1 uppercase tracking-wider">Fecha Fin</label>
              <div className="relative">
                <Calendar className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" size={16} />
                <input 
                  type="date" 
                  value={fechaFin} 
                  onChange={(e) => setFechaFin(e.target.value)} 
                  className="pl-10 pr-3 py-2 text-sm bg-white text-gray-900 border border-gray-200 rounded-xl focus:ring-2 focus:ring-indigo-500 outline-none" 
                />
              </div>
            </div>
          </>
        )}
        {showCorte && (
          <div>
            <label className="block text-xs font-bold text-gray-500 mb-1 uppercase tracking-wider">Fecha de Corte</label>
            <div className="relative">
              <Calendar className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" size={16} />
              <input 
                type="date" 
                value={fechaCorte} 
                onChange={(e) => setFechaCorte(e.target.value)} 
                className="pl-10 pr-3 py-2 text-sm bg-white text-gray-900 border border-gray-200 rounded-xl focus:ring-2 focus:ring-indigo-500 outline-none" 
              />
            </div>
          </div>
        )}
        <div>
          <label className="block text-xs font-bold text-gray-500 mb-1 uppercase tracking-wider">Sucursal</label>
          <select 
            value={sucursalId} 
            onChange={(e) => setSucursalId(e.target.value)} 
            className="px-3 py-2 text-sm bg-white text-gray-900 border border-gray-200 rounded-xl focus:ring-2 focus:ring-indigo-500 outline-none min-w-[200px]"
          >
            <option value="">Todas las sucursales</option>
            {sucursales?.map(s => (
              <option key={s._id} value={s._id}>{s.nombre}</option>
            ))}
          </select>
        </div>
      </div>
  );
}
