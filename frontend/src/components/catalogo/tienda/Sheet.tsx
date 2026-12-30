import { useEffect, useRef, type ReactNode } from 'react';
import { X } from 'lucide-react';

interface Props {
    label: string;
    onClose: () => void;
    children: ReactNode;
    className?: string;
    /** En formularios, false: un toque afuera o Escape no debe borrar lo escrito. */
    dismissible?: boolean;
}

/** Hoja inferior en celular y ventana centrada en pantallas grandes. */
export default function Sheet({ label, onClose, children, className = 'sm:max-w-lg', dismissible = true }: Props) {
    const closeRef = useRef<HTMLButtonElement>(null);
    const onDismissRef = useRef<(() => void) | null>(null);

    useEffect(() => {
        onDismissRef.current = dismissible ? onClose : null;
    }, [onClose, dismissible]);

    useEffect(() => {
        const previousFocus = document.activeElement as HTMLElement | null;
        const previousOverflow = document.body.style.overflow;
        document.body.style.overflow = 'hidden';
        closeRef.current?.focus({ preventScroll: true });
        const onKeyDown = (event: KeyboardEvent) => {
            // La foto ampliada se cierra primero
            if (event.key === 'Escape' && !document.querySelector('[data-lightbox]')) onDismissRef.current?.();
        };
        window.addEventListener('keydown', onKeyDown);
        return () => {
            window.removeEventListener('keydown', onKeyDown);
            document.body.style.overflow = previousOverflow;
            previousFocus?.focus({ preventScroll: true });
        };
    }, []);

    return (
        <div
            className="fixed inset-0 z-50 flex items-end justify-center bg-black/50 sm:items-center sm:p-6"
            onClick={(event) => event.target === event.currentTarget && dismissible && onClose()}
        >
            <div
                role="dialog"
                aria-modal="true"
                aria-label={label}
                className={`relative flex max-h-[92dvh] w-full flex-col overflow-hidden rounded-t-3xl bg-white text-slate-900 shadow-2xl animate-in slide-in-from-bottom-8 duration-200 motion-reduce:animate-none sm:rounded-3xl ${className}`}
            >
                <button
                    ref={closeRef}
                    type="button"
                    onClick={onClose}
                    aria-label="Cerrar"
                    className="absolute right-3 top-3 z-10 grid size-11 cursor-pointer place-items-center rounded-full bg-white/95 text-slate-700 shadow-sm ring-1 ring-slate-900/10 hover:bg-slate-100"
                >
                    <X size={20} />
                </button>
                {children}
            </div>
        </div>
    );
}
