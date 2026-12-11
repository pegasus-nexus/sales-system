import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Loader2, Save } from 'lucide-react';
import { toast } from 'sonner';
import { getMarketingBrand, updateMarketingBrand, type MarketingBrand } from '../../api/marketingApi';

type TextField = Exclude<keyof MarketingBrand, 'pilares' | 'updated_at' | 'updated_by'>;

const FIELDS: { key: TextField; label: string; rows?: number; hint?: string }[] = [
    { key: 'nombre', label: 'Nombre' },
    { key: 'descripcion', label: 'Quiénes somos', rows: 3 },
    { key: 'mercado', label: 'País / mercado' },
    { key: 'sitio_web', label: 'Sitio web' },
    { key: 'redes', label: 'Redes sociales', rows: 2 },
    { key: 'cta', label: 'Llamado a la acción (CTA)', hint: 'Ej: "Escríbenos al WhatsApp +591 … y pide tu demo"' },
    { key: 'publico', label: 'Público y sus dolores', rows: 3 },
    { key: 'funciones', label: 'Funciones reales del producto', rows: 4, hint: 'La IA solo menciona lo que está aquí.' },
    { key: 'no_prometer', label: 'No prometer nunca', rows: 2 },
    { key: 'casos_reales', label: 'Casos reales', rows: 2, hint: 'Nombra clientes solo si tienes su permiso.' },
    { key: 'tono', label: 'Tono', rows: 3 },
    { key: 'estilo_visual', label: 'Estilo visual', rows: 3 },
];

export default function BrandEditor() {
    const { data, isLoading } = useQuery({ queryKey: ['marketing-brand'], queryFn: getMarketingBrand });
    if (isLoading || !data) {
        return <div className="flex justify-center py-16"><Loader2 className="animate-spin text-slate-400" /></div>;
    }
    return <BrandForm key={data.updated_at ?? 'default'} data={data} />;
}

function BrandForm({ data }: { data: MarketingBrand }) {
    const queryClient = useQueryClient();
    const [form, setForm] = useState<MarketingBrand>(data);
    const [pilaresText, setPilaresText] = useState(data.pilares.join('\n'));

    const saveMut = useMutation({
        mutationFn: (brand: MarketingBrand) => updateMarketingBrand(brand),
        onSuccess: () => {
            toast.success('Marca guardada');
            queryClient.invalidateQueries({ queryKey: ['marketing-brand'] });
        },
    });

    const handleSave = () => {
        const pilares = pilaresText.split('\n').map((p) => p.trim()).filter(Boolean);
        saveMut.mutate({ ...form, pilares });
    };

    return (
        <div className="max-w-3xl space-y-4">
            <p className="text-sm text-slate-500">
                Este brief es la fuente de verdad de los guiones. Todo lo que la IA diga sobre Pegasus Nexus sale de aquí.
            </p>
            {FIELDS.map((f) => (
                <label key={f.key} className="block">
                    <span className="text-sm font-semibold text-slate-700">{f.label}</span>
                    {f.hint && <span className="block text-xs text-slate-400">{f.hint}</span>}
                    {f.rows ? (
                        <textarea
                            rows={f.rows}
                            value={form[f.key] ?? ''}
                            onChange={(e) => setForm({ ...form, [f.key]: e.target.value })}
                            className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100 outline-none"
                        />
                    ) : (
                        <input
                            value={form[f.key] ?? ''}
                            onChange={(e) => setForm({ ...form, [f.key]: e.target.value })}
                            className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100 outline-none"
                        />
                    )}
                </label>
            ))}
            <label className="block">
                <span className="text-sm font-semibold text-slate-700">Pilares de contenido (uno por línea, rotan cada día)</span>
                <textarea
                    rows={5}
                    value={pilaresText}
                    onChange={(e) => setPilaresText(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100 outline-none"
                />
            </label>
            <div className="flex items-center gap-3">
                <button
                    type="button"
                    onClick={handleSave}
                    disabled={saveMut.isPending}
                    className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
                >
                    {saveMut.isPending ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
                    Guardar marca
                </button>
                {data.updated_by && (
                    <span className="text-xs text-slate-400">Última edición: {data.updated_by}</span>
                )}
            </div>
        </div>
    );
}
