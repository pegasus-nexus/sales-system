import { Plus } from 'lucide-react';
import type { CatalogoProducto } from '../../../api/catalogoApi';
import { photoUrl } from '../../../utils/catalogImages';
import type { CatalogTheme } from '../../../utils/catalogTheme';
import QuantityStepper from './QuantityStepper';

interface Props {
    product: CatalogoProducto;
    theme: CatalogTheme;
    quantity: number;
    onOpen: () => void;
    onAdd: () => void;
    onDecrease: () => void;
    /** Ficha ancha, para cuando hay un solo destacado. */
    wide?: boolean;
    badge?: string;
}

export default function ProductCard({ product, theme, quantity, onOpen, onAdd, onDecrease, wide = false, badge }: Props) {
    const image = product.images[0];

    return (
        <article className={wide ? 'flex items-center gap-4 rounded-3xl bg-white p-3 ring-1 ring-slate-900/5 sm:gap-8 sm:p-4' : 'min-w-0'}>
            <div className={`relative ${wide ? 'w-2/5 max-w-72 shrink-0' : ''}`}>
                <button
                    type="button"
                    onClick={onOpen}
                    aria-label={`Ver ${product.title}`}
                    className="group block aspect-square w-full cursor-pointer overflow-hidden rounded-2xl bg-white ring-1 ring-slate-900/5"
                >
                    {image ? (
                        <img
                            src={photoUrl(image, 640)}
                            alt=""
                            loading={product.is_featured ? 'eager' : 'lazy'}
                            className="size-full object-cover transition-transform duration-300 group-hover:scale-[1.03] motion-reduce:transition-none"
                        />
                    ) : (
                        <span className="grid size-full place-items-center bg-slate-100 text-4xl font-bold text-slate-400">
                            {product.title.charAt(0).toUpperCase()}
                        </span>
                    )}
                </button>
                {badge && (
                    <span
                        className="pointer-events-none absolute left-2 top-2 rounded-full px-2.5 py-1 text-xs font-semibold text-white"
                        style={{ backgroundColor: theme.strong }}
                    >
                        {badge}
                    </span>
                )}
                {!wide && (
                    <div className="absolute bottom-2 right-2">
                        {quantity > 0 ? (
                            <QuantityStepper
                                quantity={quantity}
                                label={product.title}
                                onDecrease={onDecrease}
                                onIncrease={onAdd}
                                className="shadow-md"
                            />
                        ) : (
                            <button
                                type="button"
                                onClick={onAdd}
                                aria-label={`Agregar ${product.title} al pedido`}
                                className="grid size-11 cursor-pointer touch-manipulation place-items-center rounded-full text-white shadow-md transition-transform hover:scale-105 active:scale-95 motion-reduce:transition-none"
                                style={{ backgroundColor: theme.strong }}
                            >
                                <Plus size={20} />
                            </button>
                        )}
                    </div>
                )}
            </div>

            <div className={wide ? 'min-w-0 flex-1 py-1' : 'px-1 pt-3'}>
                <h3 className={`font-medium break-words text-slate-900 ${wide ? 'text-base sm:text-2xl sm:font-semibold' : 'line-clamp-2 text-sm sm:text-base'}`}>
                    {product.title}
                </h3>
                {wide && product.description && (
                    <p className="mt-1 line-clamp-2 text-sm break-words text-slate-600 sm:line-clamp-3 sm:text-base">{product.description}</p>
                )}
                <p className={`mt-1 font-bold tabular-nums text-slate-900 ${wide ? 'text-lg sm:text-2xl' : 'text-base'}`}>
                    {product.currency_symbol} {product.price.toFixed(2)}
                </p>
                {wide &&
                    (quantity > 0 ? (
                        <QuantityStepper
                            quantity={quantity}
                            label={product.title}
                            onDecrease={onDecrease}
                            onIncrease={onAdd}
                            className="mt-3 w-fit"
                        />
                    ) : (
                        <button
                            type="button"
                            onClick={onAdd}
                            className="mt-3 inline-flex h-11 cursor-pointer touch-manipulation items-center gap-2 rounded-full px-5 text-sm font-semibold text-white"
                            style={{ backgroundColor: theme.strong }}
                        >
                            <Plus size={18} />
                            Agregar
                        </button>
                    ))}
            </div>
        </article>
    );
}
