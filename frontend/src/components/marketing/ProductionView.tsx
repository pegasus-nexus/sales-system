import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, Clapperboard, Download, EyeOff, Film, Loader2, Monitor, RefreshCw, Sparkles, Upload } from 'lucide-react';
import { toast } from 'sonner';
import {
    assembleFinal,
    getMarketingUso,
    listClips,
    regenerateClip,
    setClipOmitido,
    startProduction,
    uploadClip,
    type EstadoClip,
    type MarketingClip,
    type MarketingVideo,
} from '../../api/marketingApi';
import CopyButton from './CopyButton';

const ESTADO_CLIP: Record<EstadoClip, { label: string; cls: string }> = {
    PENDIENTE: { label: 'Pendiente', cls: 'bg-slate-100 text-slate-600' },
    GENERANDO: { label: 'Generando…', cls: 'bg-amber-100 text-amber-700' },
    LISTO: { label: 'Listo', cls: 'bg-emerald-100 text-emerald-700' },
    ERROR: { label: 'Error', cls: 'bg-rose-100 text-rose-700' },
    OMITIDO: { label: 'Omitido', cls: 'bg-slate-100 text-slate-400' },
};

interface Props {
    video: MarketingVideo;
    onVideoUpdated: (video: MarketingVideo) => void;
}

export default function ProductionView({ video, onVideoUpdated }: Props) {
    const queryClient = useQueryClient();
    const clipsKey = ['marketing-clips', video.id];

    const { data: clips = [], isLoading } = useQuery({
        queryKey: clipsKey,
        queryFn: () => listClips(video.id),
        refetchInterval: (q) => (q.state.data?.some((c) => c.estado === 'GENERANDO') ? 5000 : false),
    });
    const { data: uso } = useQuery({ queryKey: ['marketing-uso'], queryFn: getMarketingUso, refetchInterval: 30000 });

    const refresh = () => {
        queryClient.invalidateQueries({ queryKey: clipsKey });
        queryClient.invalidateQueries({ queryKey: ['marketing-uso'] });
    };

    const startMut = useMutation({
        mutationFn: () => startProduction(video.id),
        onSuccess: (data) => { queryClient.setQueryData(clipsKey, data); refresh(); toast.success('Generando clips: tarda unos minutos'); },
    });
    const finalMut = useMutation({
        mutationFn: () => assembleFinal(video.id),
        onSuccess: (v) => { onVideoUpdated(v); toast.success('Video final listo'); },
    });

    if (!video.paquete_flow) {
        return <p className="text-center text-sm text-slate-400 py-12">Primero genera los prompts (pestaña Prompts) y luego produce el video aquí.</p>;
    }

    const iaPendientes = clips.length
        ? clips.filter((c) => c.tipo === 'IA' && (c.estado === 'PENDIENTE' || c.estado === 'ERROR')).length
        : video.paquete_flow.clips.length;
    const activos = clips.filter((c) => c.estado !== 'OMITIDO');
    const listoParaUnir = activos.length > 0 && activos.every((c) => c.estado === 'LISTO');
    const sinAlmacen = !!uso?.faltan_almacenamiento?.length;
    const sinProducir = sinAlmacen || !!uso?.faltan_ia?.length;
    const generando = clips.some((c) => c.estado === 'GENERANDO');
    const costo = uso ? (iaPendientes * uso.costo_por_clip_usd).toFixed(2) : null;
    const publicacion = video.guion.publicacion;

    const producir = () => {
        if (iaPendientes === 0) return;
        if (confirm(`Se generarán ${iaPendientes} clips con IA (≈ US$ ${costo}). ¿Continuar?`)) startMut.mutate();
    };

    return (
        <div className="space-y-5">
            {uso && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-500">
                    <span>Hoy: <b className="text-slate-800">{uso.clips_generados}/{uso.limite_diario}</b> clips · ≈ US$ {uso.costo_estimado_usd.toFixed(2)}</span>
                    <span className="truncate">Modelo: {uso.modelo}</span>
                </div>
            )}

            <div className="flex flex-col gap-3 rounded-xl bg-gradient-to-r from-fuchsia-600 to-indigo-600 p-4 text-white sm:flex-row sm:items-center sm:justify-between">
                <div>
                    <p className="font-bold">Producción del video</p>
                    <p className="text-xs text-indigo-100">
                        Clips de IA en 9:16 con audio · sube las grabaciones de pantalla · une todo en un solo MP4.
                    </p>
                </div>
                <div className="flex flex-wrap gap-2">
                    <button
                        onClick={producir}
                        disabled={sinProducir || startMut.isPending || iaPendientes === 0}
                        className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-white/15 px-3 py-2 text-sm font-semibold hover:bg-white/25 disabled:opacity-50"
                    >
                        {startMut.isPending ? <Loader2 size={15} className="animate-spin" /> : <Sparkles size={15} />}
                        {clips.length ? `Generar pendientes (${iaPendientes})` : `Producir video (${iaPendientes} clips)`}
                    </button>
                    <button
                        onClick={() => finalMut.mutate()}
                        disabled={sinAlmacen || !listoParaUnir || finalMut.isPending}
                        className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-white px-3 py-2 text-sm font-semibold text-indigo-700 hover:bg-indigo-50 disabled:opacity-50"
                        title={listoParaUnir ? '' : 'Todos los segmentos deben estar listos u omitidos'}
                    >
                        {finalMut.isPending ? <Loader2 size={15} className="animate-spin" /> : <Film size={15} />}
                        Unir video final
                    </button>
                </div>
            </div>

            {video.final_url && (
                <section className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-4">
                    <div className="flex flex-col gap-4 sm:flex-row">
                        <video src={video.final_url} controls playsInline className="mx-auto w-48 max-w-full rounded-lg bg-black aspect-[9/16]" />
                        <div className="flex-1 space-y-3 min-w-0">
                            <p className="font-bold text-emerald-800">Video final</p>
                            <p className="text-xs text-emerald-700">La primera vez Cloudinary tarda unos segundos en unir los clips.</p>
                            <a
                                href={video.final_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-sm font-semibold text-white hover:bg-emerald-700"
                            >
                                <Download size={14} /> Abrir / descargar MP4
                            </a>
                            {publicacion?.descripcion && (
                                <div className="space-y-1.5">
                                    <div className="flex items-center justify-between">
                                        <span className="text-xs font-bold uppercase text-slate-500">Texto para publicar</span>
                                        <CopyButton text={`${publicacion.descripcion}\n\n${publicacion.hashtags.join(' ')}`} />
                                    </div>
                                    <p className="whitespace-pre-wrap rounded-lg bg-white p-2.5 text-sm text-slate-700">
                                        {publicacion.descripcion}{'\n\n'}{publicacion.hashtags.join(' ')}
                                    </p>
                                </div>
                            )}
                        </div>
                    </div>
                </section>
            )}

            {isLoading && <Loader2 className="mx-auto animate-spin text-slate-400" />}
            {!isLoading && clips.length === 0 && (
                <p className="text-center text-sm text-slate-400 py-8">Pulsa «Producir video» para crear los segmentos y generar los clips.</p>
            )}
            {generando && (
                <p className="flex items-center gap-2 text-xs text-amber-700"><Loader2 size={14} className="animate-spin" /> Generando clips… puedes cerrar esta pantalla, el avance se guarda.</p>
            )}

            <div className="space-y-3">
                {clips.map((clip) => (
                    <ClipCard key={clip.id} clip={clip} videoId={video.id} onChanged={refresh} sinProducir={sinProducir} sinAlmacen={sinAlmacen} />
                ))}
            </div>
        </div>
    );
}

interface ClipCardProps {
    clip: MarketingClip;
    videoId: string;
    onChanged: () => void;
    sinProducir: boolean;
    sinAlmacen: boolean;
}

function ClipCard({ clip, videoId, onChanged, sinProducir, sinAlmacen }: ClipCardProps) {
    const [prompt, setPrompt] = useState(clip.prompt);
    const info = ESTADO_CLIP[clip.estado];
    const ocupado = clip.estado === 'GENERANDO';

    const regenMut = useMutation({
        mutationFn: () => regenerateClip(videoId, clip.id, prompt !== clip.prompt ? prompt : undefined),
        onSuccess: () => { onChanged(); toast.success(`Regenerando segmento ${clip.orden}`); },
    });
    const uploadMut = useMutation({
        mutationFn: (file: File) => uploadClip(videoId, clip.id, file),
        onSuccess: () => { onChanged(); toast.success('Video subido'); },
    });
    const omitMut = useMutation({
        mutationFn: () => setClipOmitido(videoId, clip.id, clip.estado !== 'OMITIDO'),
        onSuccess: onChanged,
    });

    return (
        <div className={`rounded-xl border bg-white p-3 ${clip.estado === 'OMITIDO' ? 'opacity-60' : ''} border-slate-200`}>
            <div className="flex flex-col gap-3 sm:flex-row">
                <div className="mx-auto w-24 shrink-0 sm:mx-0">
                    {clip.url && clip.estado !== 'GENERANDO' ? (
                        <video src={clip.url} controls playsInline preload="metadata" className="w-24 rounded-lg bg-black aspect-[9/16]" />
                    ) : (
                        <div className="flex w-24 items-center justify-center rounded-lg bg-slate-100 text-slate-400 aspect-[9/16]">
                            {ocupado ? <Loader2 className="animate-spin" /> : clip.tipo === 'IA' ? <Clapperboard /> : <Monitor />}
                        </div>
                    )}
                </div>

                <div className="flex-1 min-w-0 space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                        <span className="text-xs font-bold text-slate-500">Segmento {clip.orden} · escena {clip.escena}</span>
                        <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${clip.tipo === 'IA' ? 'bg-violet-100 text-violet-700' : 'bg-sky-100 text-sky-700'}`}>
                            {clip.tipo === 'IA' ? 'IA' : 'Pantalla'}
                        </span>
                        <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${info.cls}`}>{info.label}</span>
                    </div>

                    {clip.error && (
                        <p className="flex items-start gap-1.5 text-xs text-rose-600"><AlertTriangle size={13} className="mt-0.5 shrink-0" /> {clip.error}</p>
                    )}

                    {clip.tipo === 'PANTALLA' && (
                        <p className="text-sm text-slate-700"><b>Graba:</b> {clip.que_grabar}</p>
                    )}

                    {clip.tipo === 'IA' && (
                        <details>
                            <summary className="cursor-pointer text-xs font-semibold text-slate-500">Ver / editar prompt</summary>
                            <textarea
                                value={prompt}
                                onChange={(e) => setPrompt(e.target.value)}
                                maxLength={6000}
                                rows={6}
                                className="mt-1.5 w-full rounded-lg border border-slate-200 p-2 text-xs text-slate-800 outline-none focus:border-indigo-400"
                            />
                        </details>
                    )}

                    <div className="flex flex-wrap gap-2">
                        {clip.tipo === 'IA' && (
                            <button
                                onClick={() => regenMut.mutate()}
                                disabled={sinProducir || ocupado || regenMut.isPending || clip.estado === 'OMITIDO'}
                                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50"
                            >
                                <RefreshCw size={13} /> {clip.estado === 'PENDIENTE' ? 'Generar' : 'Regenerar'}
                            </button>
                        )}
                        <label className={`inline-flex cursor-pointer items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-600 hover:bg-slate-50 ${sinAlmacen || ocupado || uploadMut.isPending ? 'pointer-events-none opacity-50' : ''}`}>
                            {uploadMut.isPending ? <Loader2 size={13} className="animate-spin" /> : <Upload size={13} />}
                            {clip.tipo === 'PANTALLA' ? 'Subir grabación' : 'Reemplazar con video propio'}
                            <input
                                type="file"
                                disabled={sinAlmacen || ocupado || uploadMut.isPending}
                                accept="video/mp4,video/quicktime,video/webm"
                                className="hidden"
                                onChange={(e) => {
                                    const file = e.target.files?.[0];
                                    e.target.value = '';
                                    if (!file) return;
                                    if (file.size > 80 * 1024 * 1024) { toast.error('El video supera los 80 MB'); return; }
                                    uploadMut.mutate(file);
                                }}
                            />
                        </label>
                        <button
                            onClick={() => omitMut.mutate()}
                            disabled={ocupado || omitMut.isPending}
                            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-500 hover:bg-slate-50 disabled:opacity-50"
                        >
                            <EyeOff size={13} /> {clip.estado === 'OMITIDO' ? 'Incluir' : 'Omitir'}
                        </button>
                    </div>
                </div>
            </div>
        </div>
    );
}
