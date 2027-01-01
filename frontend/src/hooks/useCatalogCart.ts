import { useMemo, useState } from 'react';
import type { CatalogoProducto } from '../api/catalogoApi';
import type { CartItem } from '../utils/catalogWhatsApp';

export function useCatalogCart() {
    const [items, setItems] = useState<CartItem[]>([]);

    const add = (product: CatalogoProducto, quantity = 1) =>
        setItems((prev) =>
            prev.some((item) => item.product.id === product.id)
                ? prev.map((item) =>
                      item.product.id === product.id ? { ...item, quantity: item.quantity + quantity } : item
                  )
                : [...prev, { product, quantity }]
        );

    /** Al llegar a cero, el producto sale del pedido. */
    const change = (productId: string, delta: number) =>
        setItems((prev) =>
            prev
                .map((item) => (item.product.id === productId ? { ...item, quantity: item.quantity + delta } : item))
                .filter((item) => item.quantity > 0)
        );

    const remove = (productId: string) => setItems((prev) => prev.filter((item) => item.product.id !== productId));

    const quantityOf = (productId: string) => items.find((item) => item.product.id === productId)?.quantity ?? 0;

    const totals = useMemo(
        () => ({
            count: items.reduce((sum, item) => sum + item.quantity, 0),
            price: items.reduce((sum, item) => sum + item.quantity * item.product.price, 0),
        }),
        [items]
    );

    return { items, add, change, remove, quantityOf, ...totals };
}
