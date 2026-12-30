import { useState } from 'react';
import { MessageCircle, Trash2 } from 'lucide-react';
import { photoUrl } from '../../../utils/catalogImages';
import type { CartItem } from '../../../utils/catalogWhatsApp';
import QuantityStepper from './QuantityStepper';
import Sheet from './Sheet';

interface Props {
    items: CartItem[];
    total: number;
    currency: string;
    onChange: (productId: string, delta: number) => void;
    onRemove: (productId: string) => void;
    onClose: () => void;
    onSend: (customer: { name: string; notes: string }) => void;
}

const INPUT =
    'h-11 w-full rounded-xl border border-slate-300 bg-white px-3 text-base text-gray-900 placeholder-slate-500 outline-none focus:border-slate-900 focus:ring-1 focus:ring-slate-900 sm:text-sm';

export default function CartSheet({ items, total, currency, onChange, onRemove, onClose, onSend }: Props) {
    const [name, setName] = useState('');
    const [notes, setNotes] = useState('');

    return (
        <Sheet label="Tu pedido" onClose={onClose}>
            <h2 className="px-5 pb-3 pt-5 text-xl font-bold">Tu pedido</h2>

            <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-5">
                <ul className="divide-y divide-slate-200">
                    {items.map(({ product, quantity }) => (
                        <li key={product.id} className="flex gap-3 py-4">
                            {product.images[0] ? (
                                <img
                                    src={photoUrl(product.images[0], 200)}
                                    alt=""
                                    className="size-18 shrink-0 rounded-xl object-cover ring-1 ring-slate-900/5"
                                />
                            ) : (
                                <span className="grid size-18 shrink-0 place-items-center rounded-xl bg-slate-100 text-xl font-bold text-slate-400">
                                    {product.title.charAt(0).toUpperCase()}
                                </span>
                            )}
                            <div className="min-w-0 flex-1">
                                <p className="line-clamp-2 text-sm font-medium break-words">{product.title}</p>
                                <p className="mt-0.5 text-sm font-bold tabular-nums">
                                    {product.currency_symbol} {(quantity * product.price).toFixed(2)}
                                </p>
                                <div className="mt-2 flex items-center gap-2">
                                    <QuantityStepper
                                        quantity={quantity}
                                        label={product.title}
                                        onDecrease={() => onChange(product.id, -1)}
                                        onIncrease={() => onChange(product.id, 1)}
                                    />
                                    <button
                                        type="button"
                                        onClick={() => onRemove(product.id)}
                                        aria-label={`Eliminar ${product.title}`}
                                        className="grid size-11 cursor-pointer place-items-center rounded-full text-slate-500 hover:bg-rose-50 hover:text-rose-600"
                                    >
                                        <Trash2 size={18} />
                                    </button>
                                </div>
                            </div>
                        </li>
                    ))}
                </ul>

                <div className="space-y-3 border-t border-slate-200 py-4">
                    <label className="block text-sm font-medium text-slate-700">
                        Tu nombre (opcional)
                        <input
                            type="text"
                            autoComplete="name"
                            value={name}
                            onChange={(event) => setName(event.target.value)}
                            placeholder="Ej. María López"
                            className={`mt-1 ${INPUT}`}
                        />
                    </label>
                    <label className="block text-sm font-medium text-slate-700">
                        Dirección o notas (opcional)
                        <input
                            type="text"
                            value={notes}
                            onChange={(event) => setNotes(event.target.value)}
                            placeholder="Ej. Calle 5 #234, para las 15:00"
                            className={`mt-1 ${INPUT}`}
                        />
                    </label>
                </div>
            </div>

            <div className="border-t border-slate-200 p-5 pb-[calc(1.25rem+env(safe-area-inset-bottom))]">
                <div className="mb-3 flex items-baseline justify-between">
                    <span className="text-sm text-slate-600">Total</span>
                    <span className="text-xl font-bold tabular-nums">
                        {currency} {total.toFixed(2)}
                    </span>
                </div>
                <button
                    type="button"
                    onClick={() => onSend({ name, notes })}
                    className="flex h-12 w-full cursor-pointer items-center justify-center gap-2 rounded-full bg-emerald-700 text-sm font-semibold text-white hover:bg-emerald-800"
                >
                    <MessageCircle size={18} />
                    Enviar pedido por WhatsApp
                </button>
            </div>
        </Sheet>
    );
}
