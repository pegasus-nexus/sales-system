/** Colores del comercio, ajustados para que el texto siempre se pueda leer. */

export interface CatalogTheme {
    primary: string;
    secondary: string;
    /** Color de marca, oscurecido solo si hace falta para llevar texto blanco encima. */
    strong: string;
}

const FALLBACK = '#4f46e5';
const MIN_CONTRAST = 4.5;

function toRgb(hex: string): [number, number, number] | null {
    const match = /^#([0-9a-f]{6})$/i.exec(hex.trim());
    if (!match) return null;
    const value = parseInt(match[1], 16);
    return [value >> 16, (value >> 8) & 255, value & 255];
}

function contrastWithWhite(rgb: number[]): number {
    const [r, g, b] = rgb.map((channel) => {
        const c = channel / 255;
        return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 1.05 / (0.2126 * r + 0.7152 * g + 0.0722 * b + 0.05);
}

export function catalogTheme(primary?: string | null, secondary?: string | null): CatalogTheme {
    const base = primary && toRgb(primary) ? primary : FALLBACK;
    let rgb: number[] = toRgb(base) ?? [79, 70, 229];
    while (contrastWithWhite(rgb) < MIN_CONTRAST) rgb = rgb.map((channel) => channel * 0.92);
    return {
        primary: base,
        secondary: secondary && toRgb(secondary) ? secondary : base,
        strong: `rgb(${rgb.map(Math.round).join(' ')})`,
    };
}
