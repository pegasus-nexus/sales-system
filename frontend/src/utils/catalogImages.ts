/** Imágenes del catálogo: versiones ligeras desde Cloudinary y preparación de fotos antes de subirlas. */

export type PhotoFit = 'cover' | 'contain';

const PHOTO_SIZE = 1080;

function transformed(url: string, transformation: string): string {
    return url.includes('res.cloudinary.com') ? url.replace('/upload/', `/upload/${transformation}/`) : url;
}

export function photoUrl(url: string, width: number): string {
    return transformed(url, `c_limit,w_${width}/f_auto,q_auto`);
}

/** Quita el margen blanco o transparente para que el logo ocupe todo su espacio. */
export function logoUrl(url: string): string {
    return transformed(url, 'b_white/e_trim:10:white/c_limit,w_640,h_480/f_auto,q_auto');
}

export async function readImageSize(file: File): Promise<{ width: number; height: number }> {
    const bitmap = await createImageBitmap(file);
    const size = { width: bitmap.width, height: bitmap.height };
    bitmap.close();
    return size;
}

/** Deja la foto cuadrada: recortada al centro ("cover") o completa sobre fondo blanco ("contain"). */
export async function squarePhoto(file: File, fit: PhotoFit): Promise<File> {
    const bitmap = await createImageBitmap(file);
    const longest = Math.max(bitmap.width, bitmap.height);
    const shortest = Math.min(bitmap.width, bitmap.height);
    const size = Math.min(PHOTO_SIZE, fit === 'cover' ? shortest : longest);
    const scale = size / (fit === 'cover' ? shortest : longest);
    const width = bitmap.width * scale;
    const height = bitmap.height * scale;

    const canvas = document.createElement('canvas');
    canvas.width = size;
    canvas.height = size;
    const context = canvas.getContext('2d');
    if (!context) throw new Error('Tu navegador no pudo preparar la foto.');
    context.fillStyle = '#ffffff';
    context.fillRect(0, 0, size, size);
    context.imageSmoothingQuality = 'high';
    context.drawImage(bitmap, (size - width) / 2, (size - height) / 2, width, height);
    bitmap.close();

    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.9));
    if (!blob) throw new Error('Tu navegador no pudo preparar la foto.');
    return new File([blob], `${file.name.replace(/\.[^.]+$/, '') || 'foto'}.jpg`, { type: 'image/jpeg' });
}
