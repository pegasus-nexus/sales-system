import type { ReactNode } from 'react';
import { Eye, EyeOff, Pencil, Pin, PinOff, Trash2 } from 'lucide-react';
import type { CatalogoProducto } from '../../../api/catalogoApi';
import { photoUrl } from '../../../utils/catalogImages';

interface Props {
    product: CatalogoProducto;
    onZoom: () => void;
    onEdit: () => void;
    onToggleFeatured: () => void;
    onToggleAvailable: () => void;
    onDelete: () => void;
}

function Action({ label, onClick, children, className = 'text-slate-700 hover:bg-slate-100' }: {
    label: string;
    onClick: () => void;
    children: ReactNode;
    className?: string;
}) {
    return (
        <button
            type="button"
            onClick={onClick}
            className={`flex h-11 min-w-11 flex-1 cursor-pointer touch-manipulation items-center justify-center gap-1.5 rounded-xl text-xs font-medium ${className}`}
        >
            {children}
            {label}
        </button>
    );
}

export default function ProductRow({ product, onZoom, onEdit, onToggleFeatured, onToggleAvailable, onDelete }: Props) {
    const image = product.images[0];

    return (
        <li className="flex min-w-0 flex-col rounded-2xl bg-white ring-1 ring-slate-200">
            <div className="flex flex-1 gap-3 p-3">
                {image ? (
                    <button
                        type="button"
                        onClick={onZoom}
                        aria-label={`Ampliar foto de ${product.title}`}
                        className="relative size-20 shrink-0 cursor-zoom-in overflow-hidden rounded-xl bg-white ring-1 ring-slate-900/5"
                    >
                        <img
                            src={photoUrl(image, 200)}
                            alt=""
                            loading="lazy"
                            className={`size-full object-cover ${product.is_available ? '' : 'opacity-50'}`}
                        />
                        {product.images.length > 1 && (
                            <span className="absolute bottom-1 right-1 rounded-full bg-slate-900/80 px-1.5 text-xs font-semibold text-white">
                                {product.images.length}
                            </span>
                        )}
                    </button>
                ) : (
                    <button
                        type="button"
                        onClick={onEdit}
                        className="size-20 shrink-0 cursor-pointer rounded-xl border-2 border-dashed border-slate-300 text-xs font-medium text-slate-600 hover:border-indigo-400"
                    >
                        Agregar foto
                    </button>
                )}

                <button type="button" onClick={onEdit} className="min-w-0 flex-1 cursor-pointer text-left">
                    <span className="line-clamp-2 text-sm font-semibold break-words text-slate-900">{product.title}</span>
                    <span className="mt-0.5 block truncate text-xs text-slate-600">{product.category || 'General'}</span>
                    <span className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1">
                        <span className="text-sm font-bold tabular-nums text-slate-900">
                            {product.currency_symbol} {product.price.toFixed(2)}
                        </span>
                        {product.is_featured && (
                            <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900">Destacado</span>
                        )}
                        {!product.is_available && (
                            <span className="rounded-full bg-slate-200 px-2 py-0.5 text-xs font-medium text-slate-700">Oculto</span>
                        )}
                    </span>
                </button>

                <button
                    type="button"
                    onClick={onDelete}
                    aria-label={`Eliminar ${product.title}`}
                    className="-mr-1 -mt-1 grid size-11 shrink-0 cursor-pointer place-items-center rounded-xl text-slate-500 hover:bg-rose-50 hover:text-rose-700"
                >
                    <Trash2 size={18} />
                </button>
            </div>

            <div className="flex gap-1 border-t border-slate-100 p-1">
                <Action
                    label={product.is_featured ? 'Quitar' : 'Destacar'}
                    onClick={onToggleFeatured}
                    className={product.is_featured ? 'text-amber-800 hover:bg-amber-50' : undefined}
                >
                    {product.is_featured ? <PinOff size={16} /> : <Pin size={16} />}
                </Action>
                <Action label={product.is_available ? 'Ocultar' : 'Mostrar'} onClick={onToggleAvailable}>
                    {product.is_available ? <EyeOff size={16} /> : <Eye size={16} />}
                </Action>
                <Action label="Editar" onClick={onEdit}>
                    <Pencil size={16} />
                </Action>
            </div>
        </li>
    );
}
