import { useEffect, useState } from 'react';
import { Loader2 } from 'lucide-react';
import { BANNER_RATIO } from '../../../utils/catalogImages';
import Sheet from '../tienda/Sheet';
import { PRIMARY_BUTTON, SECONDARY_BUTTON } from './styles';

export interface BannerDraft {
    file: File;
    width: number;
    height: number;
}

interface Props {
    draft: BannerDraft;
    isUploading: boolean;
    onCancel: () => void;
    onConfirm: (position: number) => void;
}

const MIN_BANNER_WIDTH = 1200;

/** Acomoda la imagen dentro del banner antes de subirla. */
export default function BannerCropSheet({ draft, isUploading, onCancel, onConfirm }: Props) {
    const [preview, setPreview] = useState('');
    const [position, setPosition] = useState(50);
    const ratio = draft.width / draft.height;
    const isWider = ratio > BANNER_RATIO;
    const canMove = Math.abs(ratio - BANNER_RATIO) > 0.05;

    useEffect(() => {
        const reader = new FileReader();
        reader.onload = () => setPreview(String(reader.result));
        reader.readAsDataURL(draft.file);
        return () => reader.abort();
    }, [draft.file]);

    return (
        <Sheet label="Acomodar banner" onClose={onCancel} dismissible={false} className="sm:max-w-2xl">
            <h2 className="px-5 pb-1 pt-5 text-lg font-bold">Acomoda tu banner</h2>
            <p className="px-5 pr-16 text-sm text-slate-600">Deja lo importante al centro: el logo tapa la esquina inferior izquierda.</p>

            <div className="space-y-5 overflow-y-auto p-5">
                <div className="aspect-[3/1] overflow-hidden rounded-2xl bg-slate-100">
                    {preview && (
                        <img
                            src={preview}
                            alt="Vista previa del banner"
                            className="size-full object-cover"
                            style={{ objectPosition: isWider ? `${position}% 50%` : `50% ${position}%` }}
                        />
                    )}
                </div>
                {canMove && (
                    <label className="block text-sm font-medium text-slate-700">
                        {isWider ? 'Mover a los lados' : 'Subir o bajar la imagen'}
                        <input
                            type="range"
                            min={0}
                            max={100}
                            value={position}
                            disabled={isUploading}
                            onChange={(event) => setPosition(Number(event.target.value))}
                            className="mt-1 h-11 w-full cursor-pointer accent-indigo-600"
                        />
                    </label>
                )}
                {draft.width < MIN_BANNER_WIDTH && (
                    <p role="status" className="text-sm font-medium text-amber-700">
                        La imagen mide {draft.width} px de ancho y puede verse borrosa en computadora. Lo ideal son 1800 px.
                    </p>
                )}
            </div>

            <div className="flex gap-3 border-t border-slate-200 p-4 pb-[calc(1rem+env(safe-area-inset-bottom))] sm:justify-end">
                <button type="button" onClick={onCancel} disabled={isUploading} className={SECONDARY_BUTTON}>
                    Cancelar
                </button>
                <button
                    type="button"
                    onClick={() => onConfirm(position)}
                    disabled={isUploading}
                    className={`flex-1 sm:flex-none ${PRIMARY_BUTTON}`}
                >
                    {isUploading && <Loader2 size={16} className="animate-spin" />}
                    {isUploading ? 'Subiendo...' : 'Usar este banner'}
                </button>
            </div>
        </Sheet>
    );
}
