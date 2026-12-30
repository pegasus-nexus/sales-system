import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { ChevronLeft, ChevronRight, X } from 'lucide-react';
import { photoUrl } from '../../../utils/catalogImages';

interface Props {
    images: string[];
    title: string;
    startIndex?: number;
    onClose: () => void;
}

const BUTTON = 'grid size-11 cursor-pointer place-items-center rounded-full bg-white text-slate-900 shadow-lg hover:bg-slate-100';

/** Foto a pantalla completa. */
export default function PhotoLightbox({ images, title, startIndex = 0, onClose }: Props) {
    const [index, setIndex] = useState(startIndex);
    const move = (delta: number) => setIndex((current) => (current + delta + images.length) % images.length);

    useEffect(() => {
        const onKeyDown = (event: KeyboardEvent) => {
            if (event.key === 'Escape') onClose();
            if (event.key === 'ArrowRight') setIndex((current) => (current + 1) % images.length);
            if (event.key === 'ArrowLeft') setIndex((current) => (current - 1 + images.length) % images.length);
        };
        window.addEventListener('keydown', onKeyDown);
        return () => window.removeEventListener('keydown', onKeyDown);
    }, [images.length, onClose]);

    return createPortal(
        <div
            data-lightbox
            role="dialog"
            aria-modal="true"
            aria-label={`Foto de ${title}`}
            onClick={onClose}
            className="fixed inset-0 z-[70] flex items-center justify-center bg-slate-950/90 p-4"
        >
            <img
                src={photoUrl(images[index], 1400)}
                alt={title}
                onClick={(event) => event.stopPropagation()}
                className="max-h-[86dvh] max-w-full rounded-2xl bg-white object-contain"
            />
            <button type="button" autoFocus onClick={onClose} aria-label="Cerrar foto" className={`absolute right-4 top-4 ${BUTTON}`}>
                <X size={20} />
            </button>
            {images.length > 1 && (
                <div
                    className="absolute inset-x-0 bottom-6 flex items-center justify-center gap-4 text-sm font-semibold text-white"
                    onClick={(event) => event.stopPropagation()}
                >
                    <button type="button" onClick={() => move(-1)} aria-label="Foto anterior" className={BUTTON}>
                        <ChevronLeft size={20} />
                    </button>
                    <span className="tabular-nums">
                        {index + 1} de {images.length}
                    </span>
                    <button type="button" onClick={() => move(1)} aria-label="Foto siguiente" className={BUTTON}>
                        <ChevronRight size={20} />
                    </button>
                </div>
            )}
        </div>,
        document.body
    );
}
