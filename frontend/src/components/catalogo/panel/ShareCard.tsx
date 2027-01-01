import { useState } from 'react';
import { Check, Copy, ExternalLink, Share2 } from 'lucide-react';
import { toast } from 'sonner';
import { PRIMARY_BUTTON, SECONDARY_BUTTON } from './styles';

interface Props {
    url: string;
    businessName: string;
}

export default function ShareCard({ url, businessName }: Props) {
    const [isCopied, setIsCopied] = useState(false);
    const canShare = typeof navigator.share === 'function';

    const copy = async () => {
        await navigator.clipboard.writeText(url);
        setIsCopied(true);
        toast.success('Enlace copiado');
        setTimeout(() => setIsCopied(false), 2000);
    };

    // Si la persona cancela, no hay nada que avisar
    const share = () => navigator.share({ title: businessName, url }).catch(() => undefined);

    return (
        <section aria-label="Enlace de tu tienda" className="rounded-2xl bg-white p-4 ring-1 ring-slate-200 md:flex md:items-center md:gap-6 md:px-6">
            <div className="min-w-0 flex-1">
                <p className="text-sm text-slate-600">Tu tienda está en línea</p>
                <a
                    href={url}
                    target="_blank"
                    rel="noreferrer"
                    className="mt-0.5 inline-flex max-w-full items-center gap-1.5 text-base font-semibold text-slate-900 hover:underline"
                >
                    <span className="truncate">{url.replace(/^https?:\/\//, '')}</span>
                    <ExternalLink size={16} className="shrink-0 text-slate-500" />
                </a>
            </div>
            <div className="mt-3 flex gap-2 md:mt-0">
                <button type="button" onClick={copy} className={`flex-1 md:flex-none ${canShare ? SECONDARY_BUTTON : PRIMARY_BUTTON}`}>
                    {isCopied ? <Check size={16} /> : <Copy size={16} />}
                    {isCopied ? 'Copiado' : 'Copiar'}
                </button>
                {canShare && (
                    <button type="button" onClick={share} className={`flex-1 md:flex-none ${PRIMARY_BUTTON}`}>
                        <Share2 size={16} />
                        Compartir
                    </button>
                )}
            </div>
        </section>
    );
}
