import type { CatalogoConfig, CatalogoProducto } from '../api/catalogoApi';

export interface CartItem {
    product: CatalogoProducto;
    quantity: number;
}

/** Deja solo dígitos y agrega el código de Bolivia a los celulares de 8 dígitos. */
function cleanPhone(raw: string): string {
    const digits = raw.replace(/\D/g, '');
    return /^[67]\d{7}$/.test(digits) ? `591${digits}` : digits;
}

/** Motivo por el que los pedidos no llegarían a este número, o null si parece correcto. */
export function phoneProblem(phone?: string | null): string | null {
    const digits = (phone ?? '').replace(/\D/g, '');
    if (!digits) return 'Falta tu número de WhatsApp: tus clientes no pueden enviarte pedidos.';
    const local = phone?.trim().startsWith('+591') ? digits.slice(3) : null;
    if (local !== null && !/^[67]\d{7}$/.test(local)) {
        return `Tu WhatsApp parece mal escrito: los celulares de Bolivia tienen 8 dígitos, empiezan con 6 o 7 y el tuyo es ${local}.`;
    }
    return null;
}

export function whatsAppUrl(phone: string, text: string): string {
    return `https://wa.me/${cleanPhone(phone)}?text=${encodeURIComponent(text)}`;
}

export function greetingText(config: CatalogoConfig): string {
    return `¡Hola ${config.business_name}! Vi su catálogo digital y tengo una consulta:`;
}

export function inquiryText(config: CatalogoConfig, product: CatalogoProducto, link: string): string {
    return `¡Hola ${config.business_name}! Vi el producto *${product.title}* (${product.currency_symbol} ${product.price.toFixed(2)}) en su catálogo digital y me gustaría consultar disponibilidad:\n\n${link}`;
}

export function orderText(
    config: CatalogoConfig,
    cart: CartItem[],
    total: number,
    customer: { name: string; notes: string },
    link: string
): string {
    const lines = cart.map(
        ({ product, quantity }) =>
            `• ${quantity}x *${product.title}* - ${product.currency_symbol} ${(quantity * product.price).toFixed(2)}\n`
    );
    let message = `¡Hola *${config.business_name}*! Quisiera realizar el siguiente pedido desde su catálogo digital:\n\n`;
    message += lines.join('');
    message += `\n💰 *Total:* ${config.currency_symbol || 'Bs.'} ${total.toFixed(2)}\n`;
    if (customer.name.trim()) message += `👤 *Cliente:* ${customer.name.trim()}\n`;
    if (customer.notes.trim()) message += `📍 *Entrega / Notas:* ${customer.notes.trim()}\n`;
    return `${message}\nCatálogo: ${link}`;
}
