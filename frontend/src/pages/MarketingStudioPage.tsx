import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Clapperboard, FileText, Film, Loader2, Megaphone, Palette, Sparkles, Trash2, Wand2 } from 'lucide-react';
import { toast } from 'sonner';
import {
    deleteMarketingVideo,
    generateFlowPackage,
    generateScript,
    getMarketingBrand,
    getMarketingUso,
    listMarketingVideos,
    setVideoEstado,
    type EstadoVideo,
    type MarketingVideo,
} from '../api/marketingApi';
import GuionView from '../components/marketing/GuionView';
import FlowPackageView from '../components/marketing/FlowPackageView';
import BrandEditor from '../components/marketing/BrandEditor';
import ProductionView from '../components/marketing/ProductionView';

const ESTADOS: { value: EstadoVideo; label: string; cls: string }[] = [
    { value: 'GUION_LISTO', label: 'Guion listo', cls: 'bg-slate-100 text-slate-700' },
    { value: 'FLOW_LISTO', label: 'Prompts listos', cls: 'bg-violet-100 text-violet-700' },
    { value: 'PRODUCIDO', label: 'Producido', cls: 'bg-sky-100 text-sky-700' },
    { value: 'PUBLICADO', label: 'Publicado', cls: 'bg-emerald-100 text-emerald-700' },
    { value: 'DESCARTADO', label: 'Descartado', cls: 'bg-rose-100 text-rose-700' },
];
const estadoInfo = (e: EstadoVideo) => ESTADOS.find((x) => x.value === e) ?? ESTADOS[0];

type MainTab = 'videos' | 'marca';
type DetailTab = 'guion' | 'flow' | 'produccion';

export default function MarketingStudioPage() {
    const queryClient = useQueryClient();
    const [mainTab, setMainTab] = useState<MainTab>('videos');
    const [detailTab, setDetailTab] = useState<DetailTab>('guion');
    const [selectedId, setSelectedId] = useState<string | null>(null);
    const [tema, setTema] = useState('');
    const [pilar, setPilar] = useState('');

    const { data: videos = [], isLoading } = useQuery({ queryKey: ['marketing-videos'], queryFn: listMarketingVideos });
    const { data: brand } = useQuery({ queryKey: ['marketing-brand'], queryFn: getMarketingBrand });

    const { data: uso } = useQuery({ queryKey: ['marketing-uso'], queryFn: getMarketingUso });
    const sinIA = !!uso?.faltan_ia?.length;
    const faltan = [...(uso?.faltan_ia ?? []), ...(uso?.faltan_almacenamiento ?? [])];

    const selected = videos.find((v) => v.id === selectedId) ?? videos[0] ?? null;

    const upsert = (video: MarketingVideo) => {
        queryClient.setQueryData<MarketingVideo[]>(['marketing-videos'], (old = []) => {
            const rest = old.filter((v) => v.id !== video.id);
            return [video, ...rest].sort((a, b) => b.created_at.localeCompare(a.created_at));
        });
    };

    const scriptMut = useMutation({
        mutationFn: () => generateScript({ tema: tema.trim() || undefined, pilar: pilar || undefined }),
        onSuccess: (video) => {
            upsert(video);
            setSelectedId(video.id);
            setDetailTab('guion');
            setTema('');
            toast.success('Guion generado');
        },
    });

    const flowMut = useMutation({
        mutationFn: (id: string) => generateFlowPackage(id),
        onSuccess: (video) => {
            upsert(video);
            queryClient.invalidateQueries({ queryKey: ['marketing-clips', video.id] });
            setDetailTab('flow');
            toast.success('Prompts para Flow listos');
        },
    });

    const estadoMut = useMutation({
        mutationFn: ({ id, estado }: { id: string; estado: EstadoVideo }) => setVideoEstado(id, estado),
        onSuccess: upsert,
    });

    const deleteMut = useMutation({
        mutationFn: (id: string) => deleteMarketingVideo(id),
        onSuccess: (_, id) => {
            queryClient.setQueryData<MarketingVideo[]>(['marketing-videos'], (old = []) => old.filter((v) => v.id !== id));
            setSelectedId(null);
            toast.success('Video eliminado');
        },
    });

    return (
        <div className="p-6 space-y-6">
            <header className="flex flex-wrap items-center justify-between gap-4">
                <div className="flex items-center gap-3">
                    <div className="rounded-2xl bg-gradient-to-br from-fuchsia-500 to-indigo-600 p-3 text-white shadow-lg">
                        <Megaphone size={22} />
                    </div>
                    <div>
                        <h1 className="text-2xl font-bold text-slate-900">Estudio de Marketing</h1>
                        <p className="text-sm text-slate-500">Videos diarios de Pegasus Nexus: guion → prompts → video final con IA</p>
                    </div>
                </div>
                <div className="flex rounded-xl bg-slate-100 p-1">
                    {([['videos', 'Videos', Clapperboard], ['marca', 'Marca', Palette]] as const).map(([key, label, Icon]) => (
                        <button
                            key={key}
                            onClick={() => setMainTab(key)}
                            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-semibold ${
                                mainTab === key ? 'bg-white text-indigo-700 shadow-sm' : 'text-slate-500'
                            }`}
                        >
                            <Icon size={15} /> {label}
                        </button>
                    ))}
                </div>
            </header>

            {faltan.length > 0 && (
                <div role="status" className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800">
                    <p className="font-bold">Falta activar {sinIA ? 'la generación con IA' : 'el guardado de videos'}</p>
                    <p className="mt-1 break-words">Agrega en Render: <b>{faltan.join(', ')}</b>. Mientras tanto puedes ver los videos y editar la marca.</p>
                </div>
            )}

            {mainTab === 'marca' ? (
                <BrandEditor />
            ) : (
                <div className="grid gap-6 lg:grid-cols-[340px_1fr]">
                    <aside className="space-y-4">
                        <div className="rounded-2xl border border-slate-200 bg-white p-4 space-y-3">
                            <h2 className="flex items-center gap-1.5 font-bold text-slate-800"><Wand2 size={16} /> Nuevo video</h2>
                            <input
                                value={tema}
                                onChange={(e) => setTema(e.target.value)}
                                maxLength={300}
                                placeholder="Tema (opcional: la IA elige)"
                                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm outline-none focus:border-indigo-400"
                            />
                            <select
                                value={pilar}
                                onChange={(e) => setPilar(e.target.value)}
                                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm outline-none focus:border-indigo-400"
                            >
                                <option value="">Pilar: rotación automática</option>
                                {brand?.pilares.map((p) => <option key={p} value={p}>{p}</option>)}
                            </select>
                            <button
                                onClick={() => scriptMut.mutate()}
                                disabled={sinIA || scriptMut.isPending}
                                className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-fuchsia-600 to-indigo-600 px-4 py-2.5 text-sm font-semibold text-white hover:opacity-95 disabled:opacity-60"
                            >
                                {scriptMut.isPending ? <Loader2 size={16} className="animate-spin" /> : <Sparkles size={16} />}
                                {scriptMut.isPending ? 'Escribiendo guion…' : 'Generar guion de hoy'}
                            </button>
                        </div>

                        <div className="space-y-2">
                            {isLoading && <Loader2 className="mx-auto animate-spin text-slate-400" />}
                            {!isLoading && videos.length === 0 && (
                                <p className="text-center text-sm text-slate-400 py-6">Aún no hay videos. Genera el primero.</p>
                            )}
                            {videos.map((v) => {
                                const info = estadoInfo(v.estado);
                                return (
                                    <button
                                        key={v.id}
                                        onClick={() => { setSelectedId(v.id); setDetailTab(v.final_url ? 'produccion' : v.paquete_flow ? 'flow' : 'guion'); }}
                                        className={`w-full rounded-xl border p-3 text-left transition-colors ${
                                            v.id === selected?.id ? 'border-indigo-300 bg-indigo-50' : 'border-slate-200 bg-white hover:bg-slate-50'
                                        }`}
                                    >
                                        <div className="flex items-center justify-between gap-2">
                                            <span className="text-xs text-slate-400">{v.fecha} · {v.pilar}</span>
                                            <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${info.cls}`}>{info.label}</span>
                                        </div>
                                        <p className="mt-1 text-sm font-semibold text-slate-800 line-clamp-2">{v.titulo}</p>
                                    </button>
                                );
                            })}
                        </div>
                    </aside>

                    <main className="rounded-2xl border border-slate-200 bg-slate-50/50 p-5 min-h-[400px]">
                        {!selected ? (
                            <p className="text-center text-slate-400 py-20">Selecciona o genera un video.</p>
                        ) : (
                            <div className="space-y-5">
                                <div className="flex flex-wrap items-start justify-between gap-3">
                                    <div>
                                        <p className="text-xs text-slate-400">{selected.fecha} · {selected.pilar}</p>
                                        <h2 className="text-xl font-bold text-slate-900">{selected.titulo}</h2>
                                        <p className="text-sm text-slate-500">{selected.tema}</p>
                                    </div>
                                    <div className="flex items-center gap-2">
                                        <select
                                            value={selected.estado}
                                            onChange={(e) => estadoMut.mutate({ id: selected.id, estado: e.target.value as EstadoVideo })}
                                            className="rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-sm"
                                        >
                                            {ESTADOS.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
                                        </select>
                                        <button
                                            onClick={() => { if (confirm('¿Eliminar este video?')) deleteMut.mutate(selected.id); }}
                                            className="rounded-lg border border-slate-200 bg-white p-2 text-slate-400 hover:text-rose-600"
                                            title="Eliminar"
                                        >
                                            <Trash2 size={16} />
                                        </button>
                                    </div>
                                </div>

                                <div className="flex items-center justify-between gap-3 border-b border-slate-200">
                                    <div className="flex gap-1 overflow-x-auto">
                                        {([['guion', 'Guion', FileText], ['flow', 'Prompts', Clapperboard], ['produccion', 'Producción', Film]] as const).map(([key, label, Icon]) => (
                                            <button
                                                key={key}
                                                onClick={() => setDetailTab(key)}
                                                className={`inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-sm font-semibold ${
                                                    detailTab === key ? 'border-indigo-600 text-indigo-700' : 'border-transparent text-slate-500'
                                                }`}
                                            >
                                                <Icon size={15} /> {label}
                                            </button>
                                        ))}
                                    </div>
                                    <button
                                        onClick={() => flowMut.mutate(selected.id)}
                                        disabled={sinIA || flowMut.isPending}
                                        className="mb-1.5 inline-flex items-center gap-1.5 rounded-lg bg-violet-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-violet-700 disabled:opacity-60"
                                    >
                                        {flowMut.isPending ? <Loader2 size={14} className="animate-spin" /> : <Clapperboard size={14} />}
                                        {selected.paquete_flow ? 'Regenerar prompts' : 'Generar prompts Flow'}
                                    </button>
                                </div>

                                {detailTab === 'guion' && <GuionView guion={selected.guion} />}
                                {detailTab === 'flow' && (
                                    selected.paquete_flow
                                        ? <FlowPackageView paquete={selected.paquete_flow} />
                                        : <p className="text-center text-sm text-slate-400 py-12">Genera los prompts para Flow con el botón de arriba.</p>
                                )}
                                {detailTab === 'produccion' && <ProductionView video={selected} onVideoUpdated={upsert} />}
                            </div>
                        )}
                    </main>
                </div>
            )}
        </div>
    );
}
