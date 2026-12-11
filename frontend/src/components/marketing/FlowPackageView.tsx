import { AlertTriangle, Clapperboard, ExternalLink, Monitor, Scissors } from 'lucide-react';
import type { PaqueteFlow } from '../../api/marketingApi';
import CopyButton from './CopyButton';

const FLOW_URL = 'https://labs.google/fx/tools/flow';

export default function FlowPackageView({ paquete }: { paquete: PaqueteFlow }) {
    const personajes = paquete.personajes.map((p) => `${p.id}: ${p.descripcion}`).join('\n');

    return (
        <div className="space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-gradient-to-r from-violet-600 to-indigo-600 p-4 text-white">
                <div>
                    <p className="font-bold">{paquete.clips.length} clips para Flow · {paquete.grabaciones.length} grabaciones de pantalla</p>
                    <p className="text-xs text-indigo-100">Pega primero el estilo y los personajes; luego cada clip en 9:16.</p>
                </div>
                <a
                    href={FLOW_URL}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 rounded-lg bg-white/15 px-3 py-1.5 text-sm font-semibold hover:bg-white/25"
                >
                    Abrir Google Flow <ExternalLink size={14} />
                </a>
            </div>

            <section>
                <div className="flex items-center justify-between mb-2">
                    <h3 className="text-sm font-bold uppercase tracking-wide text-slate-500">Estilo + personajes</h3>
                    <CopyButton text={`${paquete.bloque_estilo}\n\n${personajes}`.trim()} />
                </div>
                <pre className="rounded-xl bg-slate-900 p-3 text-xs text-slate-100 whitespace-pre-wrap">
                    {paquete.bloque_estilo}
                    {personajes && `\n\n${personajes}`}
                </pre>
            </section>

            <section>
                <h3 className="flex items-center gap-1.5 text-sm font-bold uppercase tracking-wide text-slate-500 mb-2">
                    <Clapperboard size={14} /> Clips
                </h3>
                <div className="space-y-3">
                    {paquete.clips.map((c) => (
                        <div key={c.n} className="rounded-xl border border-slate-200 bg-white p-3">
                            <div className="flex items-center justify-between mb-2">
                                <span className="text-xs font-bold text-slate-500">
                                    Clip {c.n} · escena {c.escena} {c.tiempo && `· ${c.tiempo}`}
                                </span>
                                <CopyButton text={c.prompt} label="Copiar prompt" />
                            </div>
                            <pre className="rounded-lg bg-slate-50 p-2.5 text-xs text-slate-800 whitespace-pre-wrap">{c.prompt}</pre>
                            {c.variante_b && (
                                <details className="mt-2">
                                    <summary className="cursor-pointer text-xs font-semibold text-slate-500">Variante B (si falla)</summary>
                                    <div className="mt-1.5 flex items-start gap-2">
                                        <pre className="flex-1 rounded-lg bg-slate-50 p-2.5 text-xs text-slate-700 whitespace-pre-wrap">{c.variante_b}</pre>
                                        <CopyButton text={c.variante_b} label="Copiar" />
                                    </div>
                                </details>
                            )}
                        </div>
                    ))}
                </div>
            </section>

            {paquete.grabaciones.length > 0 && (
                <section>
                    <h3 className="flex items-center gap-1.5 text-sm font-bold uppercase tracking-wide text-slate-500 mb-2">
                        <Monitor size={14} /> Grabaciones de pantalla
                    </h3>
                    <ul className="space-y-1.5">
                        {paquete.grabaciones.map((g, i) => (
                            <li key={i} className="rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-sm text-sky-900">
                                <b>Escena {g.escena}</b>{g.duracion && ` (${g.duracion})`}: {g.que_grabar}
                            </li>
                        ))}
                    </ul>
                </section>
            )}

            <section>
                <h3 className="flex items-center gap-1.5 text-sm font-bold uppercase tracking-wide text-slate-500 mb-2">
                    <Scissors size={14} /> Edición
                </h3>
                <div className="rounded-xl border border-slate-200 bg-white p-3 text-sm text-slate-700 space-y-2">
                    {paquete.edicion.orden.length > 0 && <p><b>Orden:</b> {paquete.edicion.orden.join(' → ')}</p>}
                    {paquete.edicion.subtitulos.length > 0 && (
                        <div>
                            <b>Subtítulos:</b>
                            <ol className="list-decimal pl-5">
                                {paquete.edicion.subtitulos.map((s, i) => <li key={i}>{s}</li>)}
                            </ol>
                        </div>
                    )}
                    {paquete.edicion.musica && <p><b>Música:</b> {paquete.edicion.musica}</p>}
                    {paquete.edicion.cierre && <p><b>Cierre:</b> {paquete.edicion.cierre}</p>}
                    <p className="text-xs text-slate-500">Exportar en 1080×1920.</p>
                </div>
            </section>

            {paquete.riesgos.length > 0 && (
                <section className="rounded-xl border border-amber-200 bg-amber-50 p-3">
                    <h3 className="flex items-center gap-1.5 text-sm font-bold text-amber-800 mb-1">
                        <AlertTriangle size={14} /> Riesgos
                    </h3>
                    <ul className="list-disc pl-5 text-sm text-amber-900">
                        {paquete.riesgos.map((r, i) => <li key={i}>{r}</li>)}
                    </ul>
                </section>
            )}
        </div>
    );
}
