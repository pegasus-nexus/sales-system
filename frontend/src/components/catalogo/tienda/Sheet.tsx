import { useEffect, useRef, type ReactNode } from 'react';
import { X } from 'lucide-react';

interface Props {
    label: string;
    onClose: () => void;
    children: ReactNode;
    className?: string;
}

/** Hoja inferior en celular y ventana centrada en pantallas grandes. */
export default function Sheet({ label, onClose, children, className = 'sm:max-w-lg' }: Props) {
    const closeRef = useRef<HTMLButtonElement>(null);
    const onCloseRef = useRef(onClose);

    useEffect(() => {
        onCloseRef.current = onClose;
    }, [onClose]);

    useEffect(() => {
        const previousFocus = document.activeElement as HTMLElement | null;
        const previousOverflow = document.body.style.overflow;
        document.body.style.overflow = 'hidden';
        closeRef.current?.focus({ preventScroll: true });
        const onKeyDown = (event: KeyboardEvent) => {
            // La foto ampliada se cierra primero
            if (event.key === 'Escape' && !document.querySelector('[data-lightbox]')) onCloseRef.current();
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
            onClick={(event) => event.target === event.currentTarget && onClose()}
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
