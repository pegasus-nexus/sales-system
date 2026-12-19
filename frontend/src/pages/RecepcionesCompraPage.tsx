import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { getPurchaseReceptions, getProveedores } from '../api/api';
import { anularRecepcionCompra } from '../api/cuentasPorPagar';
import { useAuthStore } from '../store/authStore';
import { 
    PackageCheck, PackageOpen, Loader2, Printer, Ban
} from 'lucide-react';
import ComprobanteCompraModal from '../components/inventario/ComprobanteCompraModal';

const ROLES_ANULAR = ['SUPERADMIN', 'ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL'];

interface RecepcionAnulable {
    _id: string;
    numero_documento: string;
    proveedor_nombre: string;
}

function ModalAnular({ recepcion, onClose }: { recepcion: RecepcionAnulable; onClose: () => void }) {
    const qc = useQueryClient();
    const [motivo, setMotivo] = useState('');
    const anular = useMutation({
        mutationFn: () => anularRecepcionCompra(recepcion._id, motivo.trim()),
        onSuccess: () => {
            toast.success('Compra anulada: stock, deuda y asiento revertidos');
            qc.invalidateQueries({ queryKey: ['purchase_receptions'] });
            qc.invalidateQueries({ queryKey: ['cuentas_por_pagar'] });
            onClose();
        },
    });
    return (
        <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
            <div className="bg-white rounded-3xl w-full max-w-md p-6 shadow-xl">
                <h2 className="text-xl font-black text-gray-900">Anular compra</h2>
                <p className="text-sm text-gray-500 mb-4">{recepcion.proveedor_nombre} · Doc {recepcion.numero_documento}</p>
                <p className="text-sm text-gray-700 mb-3">
                    Se retirará del stock lo que ingresó, se cancelará la deuda y se registrará el contra-asiento.
                    No se puede si la mercadería ya se vendió o si la deuda tiene pagos.
                </p>
                <textarea
                    className="w-full p-3 border border-gray-200 rounded-xl outline-none focus:ring-2 focus:ring-black text-gray-900 bg-white"
                    rows={3} maxLength={300} placeholder="Motivo de la anulación" value={motivo}
                    onChange={(e) => setMotivo(e.target.value)}
                />
                <div className="flex gap-3 mt-4">
                    <button onClick={onClose} className="flex-1 py-3 rounded-xl border border-gray-200 font-bold text-gray-700">Volver</button>
                    <button
                        disabled={motivo.trim().length < 3 || anular.isPending}
                        onClick={() => anular.mutate()}
                        className="flex-1 py-3 rounded-xl bg-red-600 text-white font-bold disabled:opacity-40 flex items-center justify-center gap-2"
                    >
                        {anular.isPending && <Loader2 className="w-4 h-4 animate-spin" />} Anular
                    </button>
                </div>
            </div>
        </div>
    );
}

export default function RecepcionesCompraPage() {
    const { user } = useAuthStore();
    const sucursalId = user?.sucursal_id || 'CENTRAL';

    // Filters for table
    const [providerFilter, setProviderFilter] = useState('');
    const [methodFilter, setMethodFilter] = useState('');
    
    // Printable Voucher Modal
    const [selectedReception, setSelectedReception] = useState<any>(null);
    const [anulando, setAnulando] = useState<RecepcionAnulable | null>(null);
    const puedeAnular = ROLES_ANULAR.includes(user?.role || '');

    const { data: receptions = [], isLoading } = useQuery({
        queryKey: ['purchase_receptions', sucursalId],
        queryFn: () => getPurchaseReceptions(sucursalId),
        enabled: !!sucursalId
    });

    const { data: proveedores = [] } = useQuery({
        queryKey: ['proveedores'],
        queryFn: () => getProveedores()
    });

    const getStatusColor = (status: string) => {
        switch (status) {
            case 'PAGADO': return 'bg-emerald-100 text-emerald-700';
            case 'PENDIENTE': return 'bg-orange-100 text-orange-700';
            case 'VENCIDO': return 'bg-red-100 text-red-700';
            case 'PARCIAL': return 'bg-blue-100 text-blue-700';
            case 'ANULADO': return 'bg-gray-200 text-gray-500 line-through';
            default: return 'bg-gray-100 text-gray-700';
        }
    };

    return (
        <div className="p-8 max-w-7xl mx-auto">
            <div className="flex flex-col md:flex-row justify-between items-start md:items-center mb-8 gap-4">
                <div>
                    <h1 className="text-3xl font-black text-gray-900 tracking-tight flex items-center gap-3">
                        <PackageCheck className="w-8 h-8 text-black" />
                        Historial de Ingresos
                    </h1>
                    <p className="text-gray-500 mt-2 font-medium">Revisa las recepciones de mercadería pasadas</p>
                </div>
            </div>

            <div className="flex flex-col md:flex-row gap-4 mb-6">
                <select
                    className="p-3 bg-white border border-gray-200 rounded-xl outline-none focus:ring-2 focus:ring-black font-medium text-gray-900"
                    value={providerFilter}
                    onChange={(e) => setProviderFilter(e.target.value)}
                >
                    <option value="">Todos los Proveedores</option>
                    {proveedores.map((p: any) => (
                        <option key={p._id || p.id} value={p.nombre}>{p.nombre}</option>
                    ))}
                </select>

                <select
                    className="p-3 bg-white border border-gray-200 rounded-xl outline-none focus:ring-2 focus:ring-black font-medium text-gray-900"
                    value={methodFilter}
                    onChange={(e) => setMethodFilter(e.target.value)}
                >
                    <option value="">Todos los Métodos de Pago</option>
                    <option value="CONTADO_EFECTIVO">Al Contado (Efectivo/Caja)</option>
                    <option value="CONTADO_QR">Al Contado (QR)</option>
                    <option value="CONTADO_BANCO">Al Contado (Banco)</option>
                    <option value="CREDITO">A Crédito (Cuenta por Pagar)</option>
                    <option value="CONSIGNACION">En Consignación</option>
                </select>
            </div>

            {isLoading ? (
                <div className="flex justify-center items-center py-20">
                    <Loader2 className="w-8 h-8 animate-spin text-gray-400" />
                </div>
            ) : (
                <div className="bg-white rounded-[32px] border border-gray-100 shadow-sm overflow-hidden">
                    <div className="overflow-x-auto">
                        <table className="w-full text-left border-collapse">
                            <thead>
                                <tr className="bg-gray-50/50">
                                    <th className="p-5 text-sm font-bold text-gray-500 uppercase tracking-wider">Fecha / Nro Doc</th>
                                    <th className="p-5 text-sm font-bold text-gray-500 uppercase tracking-wider">Proveedor</th>
                                    <th className="p-5 text-sm font-bold text-gray-500 uppercase tracking-wider">Método de Pago</th>
                                    <th className="p-5 text-sm font-bold text-gray-500 uppercase tracking-wider">Total Real</th>
                                    <th className="p-5 text-sm font-bold text-gray-500 uppercase tracking-wider">Estado de Pago</th>
                                    <th className="p-5 text-sm font-bold text-gray-500 uppercase tracking-wider text-right">Acciones</th>
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-gray-100">
                                {receptions
                                    .filter((r: any) => (providerFilter ? r.proveedor_nombre === providerFilter : true))
                                    .filter((r: any) => (methodFilter ? r.metodo_pago === methodFilter : true))
                                    .sort((a: any, b: any) => new Date(b.created_at || b.fecha_emision || 0).getTime() - new Date(a.created_at || a.fecha_emision || 0).getTime())
                                    .map((r: any) => (
                                    <tr key={r._id} className="hover:bg-gray-50/50 transition-colors">
                                        <td className="p-5">
                                            <p className="font-bold text-gray-900">{r.numero_documento}</p>
                                            <p className="text-sm text-gray-500">
                                                {new Date(r.created_at || r.fecha_emision).toLocaleDateString()}
                                            </p>
                                        </td>
                                        <td className="p-5 font-medium text-gray-700">{r.proveedor_nombre}</td>
                                        <td className="p-5 font-medium text-gray-700">
                                            {r.metodo_pago?.replace('_', ' ')}
                                        </td>
                                        <td className="p-5 font-black text-gray-900">Bs. {r.total_real}</td>
                                        <td className="p-5">
                                            <span className={`px-3 py-1 rounded-full text-xs font-bold ${getStatusColor(r.estado_pago || 'PAGADO')}`}>
                                                {r.estado_pago || (['CREDITO', 'CONSIGNACION'].includes(r.metodo_pago) ? 'PENDIENTE' : 'PAGADO')}
                                            </span>
                                        </td>
                                        <td className="p-5 text-right">
                                            <button
                                                onClick={() => setSelectedReception(r)}
                                                className="p-2 text-gray-500 hover:text-black hover:bg-gray-100 rounded-xl transition-colors"
                                                title="Ver Comprobante"
                                            >
                                                <Printer size={20} />
                                            </button>
                                            {puedeAnular && r.estado !== 'ANULADA' && (
                                                <button
                                                    onClick={() => setAnulando({ _id: r._id, numero_documento: r.numero_documento, proveedor_nombre: r.proveedor_nombre })}
                                                    className="p-2 text-gray-400 hover:text-red-600 hover:bg-red-50 rounded-xl transition-colors"
                                                    title="Anular compra"
                                                >
                                                    <Ban size={20} />
                                                </button>
                                            )}
                                        </td>
                                    </tr>
                                ))}
                                {receptions.length === 0 && (
                                    <tr>
                                        <td colSpan={6} className="p-12 text-center text-gray-500">
                                            <PackageOpen className="w-12 h-12 mx-auto mb-3 text-gray-300" />
                                            <p className="font-medium text-gray-900">No se encontraron ingresos registrados.</p>
                                        </td>
                                    </tr>
                                )}
                            </tbody>
                        </table>
                    </div>
                </div>
            )}

            {anulando && <ModalAnular recepcion={anulando} onClose={() => setAnulando(null)} />}

            {/* Modal de Comprobante */}
            {selectedReception && (
                <ComprobanteCompraModal 
                    reception={selectedReception} 
                    onClose={() => setSelectedReception(null)} 
                />
            )}
        </div>
    );
}
