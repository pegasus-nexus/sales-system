import { AlertTriangle, Monitor, Sparkles, Stamp } from 'lucide-react';
import type { Guion } from '../../api/marketingApi';
import CopyButton from './CopyButton';

const TIPO_STYLE = {
    IA: { label: 'IA (Flow)', icon: Sparkles, cls: 'bg-violet-50 text-violet-700 border-violet-200' },
    PANTALLA: { label: 'Grabar pantalla', icon: Monitor, cls: 'bg-sky-50 text-sky-700 border-sky-200' },
    LOGO: { label: 'Logo / CTA', icon: Stamp, cls: 'bg-amber-50 text-amber-700 border-amber-200' },
} as const;

export default function GuionView({ guion }: { guion: Guion }) {
    const hashtags = guion.publicacion?.hashtags?.join(' ') ?? '';
    const publicacion = `${guion.publicacion?.descripcion ?? ''}\n\n${hashtags}`.trim();

    return (
        <div className="space-y-6">
            <section>
                <h3 className="text-sm font-bold uppercase tracking-wide text-slate-500 mb-2">Ganchos</h3>
                <ol className="space-y-1.5">
                    {guion.ganchos.map((g, i) => (
                        <li
                            key={i}
                            className={`rounded-lg border px-3 py-2 text-sm ${
                                i === guion.gancho_elegido
                                    ? 'border-indigo-300 bg-indigo-50 font-semibold text-indigo-900'
                                    : 'border-slate-200 text-slate-600'
                            }`}
                        >
                            {i === guion.gancho_elegido && <span className="mr-2 text-xs">★ Elegido</span>}
                            {g}
                        </li>
                    ))}
                </ol>
            </section>

            <section>
                <h3 className="text-sm font-bold uppercase tracking-wide text-slate-500 mb-2">
                    Escenas · {guion.duracion_segundos} s
                </h3>
                <div className="space-y-2">
                    {guion.escenas.map((e) => {
                        const tipo = TIPO_STYLE[e.tipo] ?? TIPO_STYLE.IA;
                        const Icon = tipo.icon;
                        return (
                            <div key={e.n} className="rounded-xl border border-slate-200 bg-white p-3">
                                <div className="flex items-center justify-between gap-2 mb-1.5">
                                    <span className="text-xs font-bold text-slate-500">
                                        Escena {e.n} · {e.tiempo}
                                    </span>
                                    <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-semibold ${tipo.cls}`}>
                                        <Icon size={12} /> {tipo.label}
                                    </span>
                                </div>
                                <p className="text-sm text-slate-700">{e.visual}</p>
                                {e.locucion && <p className="mt-1.5 text-sm italic text-slate-900">🎙️ “{e.locucion}”</p>}
                                {e.texto_pantalla && (
                                    <p className="mt-1 text-xs text-slate-500">Texto en pantalla: {e.texto_pantalla}</p>
                                )}
                            </div>
                        );
                    })}
                </div>
            </section>

            {guion.locucion_completa && (
                <section>
                    <div className="flex items-center justify-between mb-2">
                        <h3 className="text-sm font-bold uppercase tracking-wide text-slate-500">Locución completa</h3>
                        <CopyButton text={guion.locucion_completa} />
                    </div>
                    <p className="rounded-xl bg-slate-50 p-3 text-sm text-slate-700 whitespace-pre-line">{guion.locucion_completa}</p>
                </section>
            )}

            {publicacion && (
                <section>
                    <div className="flex items-center justify-between mb-2">
                        <h3 className="text-sm font-bold uppercase tracking-wide text-slate-500">Texto para publicar</h3>
                        <CopyButton text={publicacion} />
                    </div>
                    <p className="rounded-xl bg-slate-50 p-3 text-sm text-slate-700 whitespace-pre-line">{publicacion}</p>
                </section>
            )}

            {guion.verificar?.length > 0 && (
                <section className="rounded-xl border border-amber-200 bg-amber-50 p-3">
                    <h3 className="flex items-center gap-1.5 text-sm font-bold text-amber-800 mb-1">
                        <AlertTriangle size={14} /> Verificar antes de publicar
                    </h3>
                    <ul className="list-disc pl-5 text-sm text-amber-900">
                        {guion.verificar.map((v, i) => <li key={i}>{v}</li>)}
                    </ul>
                </section>
            )}
        </div>
    );
}
