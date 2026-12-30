import type { ReactNode } from 'react';
import { Check, Loader2 } from 'lucide-react';
import type { CatalogoConfig } from '../../../api/catalogoApi';
import type { useCatalogBranding } from '../../../hooks/useCatalogBranding';
import CatalogSlugEditor from '../CatalogSlugEditor';
import PhoneCountryInput from '../PhoneCountryInput';
import CoverEditor from './CoverEditor';
import { INPUT, LABEL, PRIMARY_BUTTON, SECONDARY_BUTTON } from './styles';

interface Props {
    config: CatalogoConfig;
    branding: ReturnType<typeof useCatalogBranding>;
}

const COLOR_PRESETS = [
    { name: 'Índigo', primary: '#4f46e5', secondary: '#06b6d4' },
    { name: 'Esmeralda', primary: '#059669', secondary: '#10b981' },
    { name: 'Rosa', primary: '#e11d48', secondary: '#f59e0b' },
    { name: 'Noche', primary: '#0f172a', secondary: '#d97706' },
    { name: 'Morado', primary: '#7c3aed', secondary: '#ec4899' },
];

function Section({ title, description, children }: { title: string; description?: string; children: ReactNode }) {
    return (
        <section className="rounded-2xl bg-white p-4 ring-1 ring-slate-200 sm:p-6">
            <h2 className="text-lg font-bold">{title}</h2>
            {description && <p className="mt-0.5 text-sm text-slate-600">{description}</p>}
            <div className="mt-4 space-y-4">{children}</div>
        </section>
    );
}

export default function StoreTab({ config, branding }: Props) {
    const { form, change, isDirty, isSaving, save, discard } = branding;

    return (
        <form
            onSubmit={(event) => {
                event.preventDefault();
                void save();
            }}
            className={`mx-auto max-w-3xl ${isDirty ? 'pb-24' : ''}`}
        >
            <fieldset disabled={isSaving} className="min-w-0 space-y-4 sm:space-y-6">
                <Section title="Portada">
                    <CoverEditor form={form} onChange={change} />
                </Section>

                <Section title="Datos de tu negocio">
                    <div>
                        <label htmlFor="business-name" className={LABEL}>
                            Nombre
                        </label>
                        <input
                            id="business-name"
                            type="text"
                            required
                            minLength={2}
                            maxLength={100}
                            autoComplete="organization"
                            value={form.business_name}
                            onChange={(event) => change({ business_name: event.target.value })}
                            placeholder="Ej. Pastelería Dulce"
                            className={INPUT}
                        />
                    </div>
                    <div>
                        <label htmlFor="business-description" className={LABEL}>
                            Descripción corta
                        </label>
                        <textarea
                            id="business-description"
                            rows={2}
                            maxLength={500}
                            value={form.description}
                            onChange={(event) => change({ description: event.target.value })}
                            placeholder="Qué vendes y qué te hace diferente"
                            className={`${INPUT} resize-none`}
                        />
                    </div>
                    <CatalogSlugEditor config={config} />
                </Section>

                <Section title="WhatsApp" description="Aquí llegan los pedidos de tus clientes.">
                    <PhoneCountryInput
                        value={form.whatsapp_number}
                        onChange={(whatsapp_number) => change({ whatsapp_number })}
                        required
                    />
                </Section>

                <Section title="Colores" description="El principal se usa en los botones. Los dos juntos, en la portada cuando no hay banner.">
                    <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
                        {COLOR_PRESETS.map((preset) => {
                            const isActive =
                                form.primary_color === preset.primary && form.secondary_color === preset.secondary;
                            return (
                                <button
                                    key={preset.name}
                                    type="button"
                                    aria-pressed={isActive}
                                    onClick={() => change({ primary_color: preset.primary, secondary_color: preset.secondary })}
                                    className={`cursor-pointer rounded-xl bg-white p-2 text-left ring-1 ${
                                        isActive ? 'ring-2 ring-indigo-600' : 'ring-slate-200 hover:ring-slate-400'
                                    }`}
                                >
                                    <span
                                        className="block h-7 rounded-lg"
                                        style={{ backgroundImage: `linear-gradient(120deg, ${preset.primary}, ${preset.secondary})` }}
                                    />
                                    <span className="mt-1.5 flex items-center gap-1 text-sm font-medium text-slate-700">
                                        {preset.name}
                                        {isActive && <Check size={14} className="text-indigo-600" />}
                                    </span>
                                </button>
                            );
                        })}
                    </div>
                    <div className="grid grid-cols-2 gap-3">
                        {(
                            [
                                ['primary_color', 'Principal'],
                                ['secondary_color', 'Secundario'],
                            ] as const
                        ).map(([key, label]) => (
                            <label key={key} className="flex min-h-14 cursor-pointer items-center gap-3 rounded-xl px-3 ring-1 ring-slate-200">
                                <input
                                    type="color"
                                    value={form[key]}
                                    onChange={(event) => change({ [key]: event.target.value })}
                                    className="size-9 shrink-0 cursor-pointer rounded-lg bg-white"
                                />
                                <span className="min-w-0 text-sm font-medium text-slate-700">
                                    {label}
                                    <span className="block font-mono text-xs text-slate-500">{form[key]}</span>
                                </span>
                            </label>
                        ))}
                    </div>
                </Section>
            </fieldset>

            {isDirty && (
                <div className="fixed inset-x-0 bottom-[calc(4rem+env(safe-area-inset-bottom))] z-30 border-t border-slate-200 bg-white px-4 py-3 shadow-[0_-4px_16px_rgb(15_23_42/0.06)] md:bottom-0">
                    <div className="mx-auto flex max-w-3xl items-center gap-3">
                        <p className="mr-auto hidden text-sm font-medium text-slate-700 sm:block">Tienes cambios sin publicar</p>
                        <button type="button" onClick={discard} disabled={isSaving} className={SECONDARY_BUTTON}>
                            Descartar
                        </button>
                        <button type="submit" disabled={isSaving} className={`flex-1 sm:flex-none ${PRIMARY_BUTTON}`}>
                            {isSaving && <Loader2 size={16} className="animate-spin" />}
                            {isSaving ? 'Publicando...' : 'Publicar cambios'}
                        </button>
                    </div>
                </div>
            )}
        </form>
    );
}
