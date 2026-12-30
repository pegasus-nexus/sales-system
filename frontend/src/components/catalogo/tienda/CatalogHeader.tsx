import { MessageCircle, Share2 } from 'lucide-react';
import { logoUrl, photoUrl } from '../../../utils/catalogImages';
import type { CatalogTheme } from '../../../utils/catalogTheme';

interface Props {
    name: string;
    description?: string | null;
    logo?: string | null;
    banner?: string | null;
    theme: CatalogTheme;
    /** Sin acciones, sirve como vista previa en el panel. */
    whatsAppHref?: string;
    onShare?: () => void;
}

/** Portada, logo y datos del negocio. Se adapta al ancho de su contenedor. */
export default function CatalogHeader({ name, description, logo, banner, theme, whatsAppHref, onShare }: Props) {
    // En la vista previa del panel no debe haber un segundo título de página
    const Title = onShare ? 'h1' : 'p';

    return (
        <header className="@container bg-white">
            {banner ? (
                <div className="mx-auto max-w-6xl overflow-hidden bg-slate-100 @6xl:mt-6 @6xl:rounded-3xl">
                    <img src={photoUrl(banner, 1800)} alt="" className="aspect-[3/1] w-full object-cover @2xl:aspect-[4/1]" />
                </div>
            ) : (
                <div
                    className="h-24 @2xl:h-36"
                    style={{ backgroundImage: `linear-gradient(120deg, ${theme.primary}, ${theme.secondary})` }}
                />
            )}
            <div className="mx-auto max-w-6xl px-4 pb-5 @2xl:px-6">
                <div className="flex flex-wrap items-end gap-x-5 gap-y-3 @2xl:flex-nowrap">
                    <div className="-mt-12 flex h-24 min-w-24 shrink-0 items-center justify-center rounded-3xl bg-white p-2 shadow-md ring-1 ring-slate-900/5 @2xl:-mt-14 @2xl:h-32 @2xl:min-w-32">
                        {logo ? (
                            <img
                                src={logoUrl(logo)}
                                alt={`Logo de ${name}`}
                                className="h-full w-auto max-w-40 object-contain @2xl:max-w-56"
                            />
                        ) : (
                            <span aria-hidden="true" className="text-4xl font-bold" style={{ color: theme.strong }}>
                                {name.trim().charAt(0).toUpperCase() || '?'}
                            </span>
                        )}
                    </div>

                    <div className="order-last w-full min-w-0 @2xl:order-none @2xl:w-auto @2xl:flex-1 @2xl:pt-4">
                        <Title className="text-2xl font-bold tracking-tight break-words text-slate-900 @2xl:text-3xl">{name}</Title>
                        {description && (
                            <p className="mt-1 max-w-2xl text-sm break-words text-slate-600 @2xl:text-base">{description}</p>
                        )}
                    </div>

                    {(whatsAppHref || onShare) && (
                        <div className="ml-auto flex shrink-0 gap-2 pt-3">
                            {onShare && (
                                <button
                                    type="button"
                                    onClick={onShare}
                                    aria-label="Compartir catálogo"
                                    className="grid size-11 cursor-pointer place-items-center rounded-full text-slate-700 ring-1 ring-slate-300 hover:bg-slate-50"
                                >
                                    <Share2 size={18} />
                                </button>
                            )}
                            {whatsAppHref && (
                                <a
                                    href={whatsAppHref}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="inline-flex h-11 items-center gap-2 rounded-full bg-emerald-700 px-4 text-sm font-semibold text-white hover:bg-emerald-800"
                                >
                                    <MessageCircle size={18} />
                                    WhatsApp
                                </a>
                            )}
                        </div>
                    )}
                </div>
            </div>
        </header>
    );
}
