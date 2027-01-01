import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useDebounceValue } from 'usehooks-ts';
import { Check, Link2, Loader2, Pencil, Sparkles } from 'lucide-react';
import { toast } from 'sonner';
import { changeMyCatalogSlug, checkMyCatalogSlug } from '../../api/catalogoApi';
import type { CatalogoConfig } from '../../api/catalogoApi';

interface Props {
    config: CatalogoConfig;
}

function formatDate(iso: string): string {
    return new Date(iso).toLocaleDateString('es-BO', { day: 'numeric', month: 'long', year: 'numeric' });
}

/** Enlace público del catálogo: sugiere uno según el nombre y permite elegir otro. */
export default function CatalogSlugEditor({ config }: Props) {
    const queryClient = useQueryClient();
    const [isEditing, setIsEditing] = useState(false);
    const [text, setText] = useState('');
    const [debouncedText] = useDebounceValue(text.trim(), 400);

    const lockedUntil = config.slug_change_available_at;

    // Sugerencia a partir del nombre ya guardado
    const { data: nameCheck } = useQuery({
        queryKey: ['catalog-slug-check', config.slug, config.business_name],
        queryFn: () => checkMyCatalogSlug(config.business_name),
        enabled: !lockedUntil && !isEditing,
    });
    const nameMatchesSlug = !nameCheck
        || config.slug === nameCheck.slug
        || config.slug.startsWith(`${nameCheck.slug}-`);
    const suggested = nameMatchesSlug
        ? null
        : nameCheck.available ? nameCheck.slug : nameCheck.suggestion;

    // Disponibilidad de lo que escribe el comercio
    const { data: typedCheck, isFetching } = useQuery({
        queryKey: ['catalog-slug-check', config.slug, debouncedText],
        queryFn: () => checkMyCatalogSlug(debouncedText),
        enabled: isEditing && debouncedText.length > 0,
    });
    const isChecking = isFetching || text.trim() !== debouncedText;
    const isSameSlug = typedCheck?.slug === config.slug;
    const canSave = Boolean(text.trim() && !isChecking && typedCheck?.available && !isSameSlug);

    const { mutate: changeSlug, isPending } = useMutation({
        mutationFn: changeMyCatalogSlug,
        onSuccess: (updated) => {
            queryClient.setQueryData(['my-catalog-config'], updated);
            setIsEditing(false);
            setText('');
            toast.success('Enlace actualizado. El anterior seguirá funcionando.');
        },
        // El cliente HTTP ya muestra el motivo; solo se vuelve a comprobar la disponibilidad
        onError: () => queryClient.invalidateQueries({ queryKey: ['catalog-slug-check'] }),
    });

    return (
        <div>
            <div className="flex items-center justify-between mb-1">
                <label htmlFor="catalog-slug" className="block text-sm font-medium text-slate-700">
                    Enlace de tu tienda
                </label>
                {!isEditing && !lockedUntil && (
                    <button
                        type="button"
                        onClick={() => {
                            setText(config.slug);
                            setIsEditing(true);
                        }}
                        className="inline-flex items-center min-h-11 -my-2.5 gap-1 px-1 text-sm font-semibold text-indigo-600 hover:text-indigo-800 cursor-pointer"
                    >
                        <Pencil size={12} />
                        Cambiar
                    </button>
                )}
            </div>

            <div className={`flex items-center rounded-xl border overflow-hidden ${isEditing ? 'border-indigo-400 bg-white' : 'border-slate-200 bg-slate-100'}`}>
                <span className="pl-3 pr-1 text-xs text-slate-500 font-mono">/c/</span>
                <input
                    id="catalog-slug"
                    type="text"
                    readOnly={!isEditing}
                    maxLength={60}
                    value={isEditing ? text : config.slug}
                    onChange={(e) => setText(e.target.value)}
                    onKeyDown={(e) => {
                        // Está dentro del formulario de personalización: Enter no debe enviarlo
                        if (e.key !== 'Enter') return;
                        e.preventDefault();
                        if (canSave && typedCheck && !isPending) changeSlug(typedCheck.slug);
                    }}
                    className={`w-full h-11 min-w-0 pr-3 text-base sm:text-sm font-mono font-medium outline-none ${isEditing ? 'text-gray-900 bg-white' : 'text-slate-600 bg-slate-100'}`}
                />
            </div>

            {isEditing ? (
                <div className="mt-2 space-y-2">
                    <p className="text-xs" aria-live="polite">
                        {!text.trim() ? (
                            <span className="text-slate-500">Escribe el enlace que quieres usar.</span>
                        ) : isChecking ? (
                            <span className="text-slate-500">Comprobando…</span>
                        ) : isSameSlug ? (
                            <span className="text-slate-500">Este es tu enlace actual.</span>
                        ) : typedCheck?.available ? (
                            <span className="text-emerald-700 font-semibold">
                                Disponible: /c/{typedCheck.slug}
                            </span>
                        ) : typedCheck ? (
                            <span className="text-rose-600 font-semibold">
                                Ese enlace ya está en uso.{' '}
                                {typedCheck.suggestion && (
                                    <button
                                        type="button"
                                        onClick={() => setText(typedCheck.suggestion ?? '')}
                                        className="underline text-indigo-600 cursor-pointer"
                                    >
                                        Usar {typedCheck.suggestion}
                                    </button>
                                )}
                            </span>
                        ) : null}
                    </p>
                    <p className="text-xs text-slate-600">
                        El enlace actual seguirá funcionando. En el plan gratuito puedes cambiarlo una vez cada 30 días.
                    </p>
                    <div className="flex gap-2">
                        <button
                            type="button"
                            disabled={!canSave || isPending}
                            onClick={() => typedCheck && changeSlug(typedCheck.slug)}
                            className="inline-flex items-center gap-1.5 min-h-11 px-4 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                        >
                            {isPending ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />}
                            Cambiar enlace
                        </button>
                        <button
                            type="button"
                            onClick={() => setIsEditing(false)}
                            className="min-h-11 px-4 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-bold cursor-pointer"
                        >
                            Cancelar
                        </button>
                    </div>
                </div>
            ) : lockedUntil ? (
                <p className="text-xs text-slate-600 mt-1">
                    Podrás volver a cambiarlo el {formatDate(lockedUntil)}. Tus enlaces anteriores siguen funcionando.
                </p>
            ) : suggested ? (
                <div className="mt-2 p-3 rounded-xl bg-indigo-50 border border-indigo-200 space-y-2">
                    <p className="text-xs text-slate-700 flex gap-1.5">
                        <Sparkles size={14} className="text-indigo-600 shrink-0 mt-0.5" />
                        <span>
                            Tu enlace no coincide con el nombre de tu negocio. ¿Quieres usar{' '}
                            <b className="font-mono break-all">/c/{suggested}</b>? El actual seguirá funcionando y podrás
                            cambiarlo de nuevo en 30 días.
                        </span>
                    </p>
                    <button
                        type="button"
                        disabled={isPending}
                        onClick={() => changeSlug(suggested)}
                        className="inline-flex items-center gap-1.5 min-h-11 px-4 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold cursor-pointer disabled:opacity-50"
                    >
                        {isPending ? <Loader2 size={14} className="animate-spin" /> : <Link2 size={14} />}
                        Usar este enlace
                    </button>
                </div>
            ) : (
                <p className="text-xs text-slate-600 mt-1">
                    Es la dirección que compartes con tus clientes.
                </p>
            )}
        </div>
    );
}
