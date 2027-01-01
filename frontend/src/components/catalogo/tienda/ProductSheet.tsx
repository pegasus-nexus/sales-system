import { useState } from 'react';
import { MessageCircle, ZoomIn } from 'lucide-react';
import type { CatalogoProducto } from '../../../api/catalogoApi';
import { photoUrl } from '../../../utils/catalogImages';
import type { CatalogTheme } from '../../../utils/catalogTheme';
import PhotoLightbox from './PhotoLightbox';
import QuantityStepper from './QuantityStepper';
import Sheet from './Sheet';

interface Props {
    product: CatalogoProducto;
    theme: CatalogTheme;
    onClose: () => void;
    onAdd: (quantity: number) => void;
    onAsk: () => void;
}

export default function ProductSheet({ product, theme, onClose, onAdd, onAsk }: Props) {
    const [quantity, setQuantity] = useState(1);
    const [imageIndex, setImageIndex] = useState(0);
    const [isZoomed, setIsZoomed] = useState(false);
    const images = product.images;

    return (
        <Sheet label={product.title} onClose={onClose} className="sm:max-w-3xl">
            <div className="flex min-h-0 flex-1 flex-col overflow-y-auto overscroll-contain sm:flex-row">
                <div className="shrink-0 bg-slate-50 sm:w-1/2">
                    {images.length > 0 ? (
                        <button
                            type="button"
                            onClick={() => setIsZoomed(true)}
                            aria-label="Ampliar foto"
                            className="relative block aspect-square max-h-[48dvh] w-full cursor-zoom-in sm:max-h-none"
                        >
                            <img src={photoUrl(images[imageIndex], 1000)} alt={product.title} className="size-full object-contain" />
                            <span className="absolute bottom-3 right-3 grid size-9 place-items-center rounded-full bg-white/95 text-slate-700 shadow-sm">
                                <ZoomIn size={18} />
                            </span>
                        </button>
                    ) : (
                        <div className="grid aspect-video place-items-center bg-slate-100 text-6xl font-bold text-slate-400 sm:aspect-square">
                            {product.title.charAt(0).toUpperCase()}
                        </div>
                    )}
                    {images.length > 1 && (
                        <div className="flex gap-2 overflow-x-auto p-3">
                            {images.map((image, index) => (
                                <button
                                    key={image}
                                    type="button"
                                    onClick={() => setImageIndex(index)}
                                    aria-label={`Ver foto ${index + 1}`}
                                    aria-pressed={index === imageIndex}
                                    className={`size-14 shrink-0 cursor-pointer overflow-hidden rounded-xl bg-white ring-2 ${
                                        index === imageIndex ? 'ring-slate-900' : 'ring-transparent'
                                    }`}
                                >
                                    <img src={photoUrl(image, 160)} alt="" className="size-full object-cover" />
                                </button>
                            ))}
                        </div>
                    )}
                </div>

                <div className="flex min-w-0 flex-1 flex-col p-5 sm:p-7 sm:pt-16">
                    <p className="text-sm text-slate-500">{product.category || 'General'}</p>
                    <h2 className="mt-1 text-xl font-bold break-words sm:text-2xl">{product.title}</h2>
                    <p className="mt-2 text-2xl font-bold tabular-nums">
                        {product.currency_symbol} {product.price.toFixed(2)}
                    </p>
                    {product.description && (
                        <p className="mt-4 text-sm leading-relaxed break-words whitespace-pre-line text-slate-600">{product.description}</p>
                    )}
                    <button
                        type="button"
                        onClick={onAsk}
                        className="mt-4 inline-flex min-h-11 w-fit cursor-pointer items-center gap-2 text-sm font-semibold text-emerald-700 hover:underline"
                    >
                        <MessageCircle size={18} />
                        Preguntar por WhatsApp
                    </button>
                </div>
            </div>

            <div className="flex items-center gap-3 border-t border-slate-200 p-4 pb-[calc(1rem+env(safe-area-inset-bottom))]">
                <QuantityStepper
                    quantity={quantity}
                    label={product.title}
                    onDecrease={() => setQuantity((current) => Math.max(1, current - 1))}
                    onIncrease={() => setQuantity((current) => current + 1)}
                />
                <button
                    type="button"
                    onClick={() => onAdd(quantity)}
                    className="flex h-12 min-w-0 flex-1 cursor-pointer items-center justify-center gap-2 rounded-full px-4 text-sm font-semibold text-white"
                    style={{ backgroundColor: theme.strong }}
                >
                    <span>Agregar</span>
                    <span className="tabular-nums">
                        {product.currency_symbol} {(product.price * quantity).toFixed(2)}
                    </span>
                </button>
            </div>

            {isZoomed && (
                <PhotoLightbox images={images} title={product.title} startIndex={imageIndex} onClose={() => setIsZoomed(false)} />
            )}
        </Sheet>
    );
}
