import { Minus, Plus } from 'lucide-react';

interface Props {
    quantity: number;
    label: string;
    onDecrease: () => void;
    onIncrease: () => void;
    className?: string;
}

const BUTTON = 'grid size-11 cursor-pointer touch-manipulation place-items-center rounded-full text-slate-800 hover:bg-slate-100';

export default function QuantityStepper({ quantity, label, onDecrease, onIncrease, className = '' }: Props) {
    return (
        <div className={`flex items-center rounded-full bg-white ring-1 ring-slate-300 ${className}`}>
            <button type="button" onClick={onDecrease} aria-label={`Quitar uno de ${label}`} className={BUTTON}>
                <Minus size={16} />
            </button>
            <span className="min-w-6 text-center text-sm font-bold tabular-nums text-slate-900">{quantity}</span>
            <button type="button" onClick={onIncrease} aria-label={`Agregar uno de ${label}`} className={BUTTON}>
                <Plus size={16} />
            </button>
        </div>
    );
}
