import { useState, type ChangeEvent } from 'react';
import { ImagePlus, Star, Trash2, ZoomIn } from 'lucide-react';
import { toast } from 'sonner';
import { readImageSize, type PhotoFit } from '../../utils/catalogImages';
import PhotoLightbox from './tienda/PhotoLightbox';

export const MAX_PHOTOS = 4;
const MIN_PHOTO_SIZE = 600;

export interface CatalogPhoto {
    id: string;
    /** Dirección para mostrarla: local si todavía no se subió. */
    preview: string;
    /** Solo en fotos nuevas, que se suben al guardar. */
    file?: File;
    fit: PhotoFit;
    isSmall?: boolean;
}

interface Props {
    photos: CatalogPhoto[];
    onChange: (photos: CatalogPhoto[]) => void;
    title: string;
    priceLabel: string;
    disabled?: boolean;
}

const FITS: { value: PhotoFit; label: string }[] = [
    { value: 'cover', label: 'Llenar' },
    { value: 'contain', label: 'Foto completa' },
];

export default function CatalogPhotosField({ photos, onChange, title, priceLabel, disabled = false }: Props) {
    const [selectedId, setSelectedId] = useState<string | null>(null);
    const [isZoomed, setIsZoomed] = useState(false);
    const selected = photos.find((photo) => photo.id === selectedId) ?? photos[0];

    const handleFiles = async (event: ChangeEvent<HTMLInputElement>) => {
        const files = Array.from(event.target.files ?? []);
        event.target.value = '';
        const room = MAX_PHOTOS - photos.length;
        if (files.length > room) toast.info(`Puedes tener hasta ${MAX_PHOTOS} fotos por producto.`);

        const added: CatalogPhoto[] = [];
        for (const file of files.slice(0, room)) {
            const size = await readImageSize(file).catch(() => null);
            if (!size) {
                toast.error(`No pudimos abrir "${file.name}". Usa JPG, PNG o WebP.`);
                continue;
            }
            const preview = URL.createObjectURL(file);
            added.push({
                id: preview,
                preview,
                file,
                fit: 'cover',
                isSmall: Math.min(size.width, size.height) < MIN_PHOTO_SIZE,
            });
        }
        if (added.length === 0) return;
        onChange([...photos, ...added]);
        setSelectedId(added[0].id);
    };

    const removeSelected = () => {
        if (selected.file) URL.revokeObjectURL(selected.preview);
        onChange(photos.filter((photo) => photo.id !== selected.id));
        setSelectedId(null);
    };

    const picker = (
        <input
            type="file"
            multiple
            accept="image/png,image/jpeg,image/webp"
            onChange={handleFiles}
            disabled={disabled}
            className="sr-only"
        />
    );

    if (!selected) {
        return (
            <label className="flex cursor-pointer flex-col items-center gap-2 rounded-2xl border-2 border-dashed border-slate-300 bg-slate-50 px-4 py-8 text-center focus-within:ring-2 focus-within:ring-indigo-500 hover:border-indigo-400">
                <ImagePlus size={28} className="text-slate-500" />
                <span className="text-sm font-semibold text-slate-800">Elegir fotos</span>
                <span className="text-xs text-slate-600">
                    Hasta {MAX_PHOTOS}. Lo ideal es que sean cuadradas, de 1080 × 1080 px. Las verás antes de guardar.
                </span>
                {picker}
            </label>
        );
    }

    const isMain = photos[0].id === selected.id;

    return (
        <div className="flex flex-col gap-4 sm:flex-row">
            <div className="mx-auto w-full max-w-56 shrink-0 sm:mx-0">
                <p className="mb-2 text-xs font-semibold text-slate-600">Así la verán tus clientes</p>
                <button
                    type="button"
                    onClick={() => setIsZoomed(true)}
                    aria-label="Ampliar foto"
                    className="relative block aspect-square w-full cursor-zoom-in overflow-hidden rounded-2xl bg-white ring-1 ring-slate-900/10"
                >
                    <img
                        src={selected.preview}
                        alt="Vista previa del producto"
                        className={`size-full ${selected.fit === 'cover' ? 'object-cover' : 'object-contain'}`}
                    />
                    <span className="absolute bottom-2 right-2 grid size-8 place-items-center rounded-full bg-white/95 text-slate-700 shadow-sm">
                        <ZoomIn size={16} />
                    </span>
                </button>
                <p className="mt-2 truncate text-sm font-medium text-slate-900">{title || 'Nombre del producto'}</p>
                <p className="text-sm font-bold text-slate-900">{priceLabel}</p>
            </div>

            <div className="min-w-0 flex-1 space-y-3">
                <div className="flex flex-wrap gap-2">
                    {photos.map((photo, index) => (
                        <button
                            key={photo.id}
                            type="button"
                            onClick={() => setSelectedId(photo.id)}
                            aria-label={index === 0 ? 'Foto principal' : `Foto ${index + 1}`}
                            aria-pressed={photo.id === selected.id}
                            className={`relative size-14 cursor-pointer overflow-hidden rounded-xl bg-white ring-2 ${
                                photo.id === selected.id ? 'ring-indigo-600' : 'ring-slate-200'
                            }`}
                        >
                            <img
                                src={photo.preview}
                                alt=""
                                className={`size-full ${photo.fit === 'cover' ? 'object-cover' : 'object-contain'}`}
                            />
                            {index === 0 && (
                                <Star size={14} className="absolute left-1 top-1 fill-amber-400 text-amber-600" />
                            )}
                        </button>
                    ))}
                    {photos.length < MAX_PHOTOS && (
                        <label
                            title="Agregar fotos"
                            className="grid size-14 cursor-pointer place-items-center rounded-xl border-2 border-dashed border-slate-300 text-slate-500 focus-within:ring-2 focus-within:ring-indigo-500 hover:border-indigo-400"
                        >
                            <ImagePlus size={20} />
                            <span className="sr-only">Agregar fotos</span>
                            {picker}
                        </label>
                    )}
                </div>

                {selected.file && (
                    <div role="group" aria-label="Ajuste de la foto" className="flex w-fit rounded-xl bg-slate-100 p-1">
                        {FITS.map(({ value, label }) => (
                            <button
                                key={value}
                                type="button"
                                aria-pressed={selected.fit === value}
                                disabled={disabled}
                                onClick={() =>
                                    onChange(photos.map((photo) => (photo.id === selected.id ? { ...photo, fit: value } : photo)))
                                }
                                className={`h-9 cursor-pointer rounded-lg px-3 text-xs font-semibold ${
                                    selected.fit === value ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-600'
                                }`}
                            >
                                {label}
                            </button>
                        ))}
                    </div>
                )}

                {selected.isSmall && (
                    <p role="status" className="text-xs font-medium text-amber-700">
                        Esta foto es pequeña y puede verse borrosa.
                    </p>
                )}

                <div className="flex flex-wrap gap-x-4">
                    {!isMain && (
                        <button
                            type="button"
                            disabled={disabled}
                            onClick={() => onChange([selected, ...photos.filter((photo) => photo.id !== selected.id)])}
                            className="inline-flex min-h-11 cursor-pointer items-center gap-1.5 text-xs font-semibold text-slate-700 hover:underline"
                        >
                            <Star size={14} />
                            Usar como principal
                        </button>
                    )}
                    <button
                        type="button"
                        disabled={disabled}
                        onClick={removeSelected}
                        className="inline-flex min-h-11 cursor-pointer items-center gap-1.5 text-xs font-semibold text-rose-700 hover:underline"
                    >
                        <Trash2 size={14} />
                        Quitar foto
                    </button>
                </div>
            </div>

            {isZoomed && (
                <PhotoLightbox
                    images={photos.map((photo) => photo.preview)}
                    title={title || 'producto'}
                    startIndex={photos.indexOf(selected)}
                    onClose={() => setIsZoomed(false)}
                />
            )}
        </div>
    );
}
