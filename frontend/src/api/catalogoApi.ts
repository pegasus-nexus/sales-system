import { toast } from 'sonner';
import { client, BASE_URL, ConnectionError } from './client';
import { useAuthStore } from '../store/authStore';

/** Máximo de productos fijados al inicio del catálogo (igual que en el backend). */
export const MAX_FEATURED_PRODUCTS = 3;

export interface CatalogoRegisterRequest {
    first_name: string;
    last_name: string;
    company_name: string;
    email: string;
    password: string;
    whatsapp?: string;
    slug?: string;
}

export interface CatalogoGoogleAuthRequest {
    credential: string;
    company_name?: string;
    whatsapp?: string;
}

export interface CatalogoAuthResponse {
    access_token: string;
    token_type: string;
    user_id: string;
    full_name: string;
    email: string;
    tenant_id: string;
    slug: string;
    business_name: string;
}

export interface CatalogoConfig {
    id: string;
    tenant_id: string;
    business_name: string;
    slug: string;
    description?: string | null;
    primary_color: string;
    secondary_color: string;
    logo_url?: string | null;
    banner_url?: string | null;
    whatsapp_number: string;
    whatsapp_message_template?: string | null;
    currency_symbol: string;
    is_active: boolean;
    created_at: string;
    updated_at: string;
    /** Si tiene fecha, el enlace no se puede cambiar hasta entonces. */
    slug_change_available_at?: string | null;
}

export interface CatalogoSlugCheck {
    slug: string;
    available: boolean;
    suggestion?: string | null;
}

export interface CatalogoProducto {
    id: string;
    tenant_id: string;
    title: string;
    description?: string | null;
    price: number;
    currency_symbol: string;
    images: string[];
    category: string;
    is_available: boolean;
    is_featured: boolean;
    order: number;
    created_at: string;
    updated_at: string;
}

export interface PublicCatalogoResponse {
    config: CatalogoConfig;
    products: CatalogoProducto[];
    categories: string[];
}

export interface CatalogoProductoCreate {
    title: string;
    description?: string;
    price: number;
    currency_symbol?: string;
    images?: string[];
    category?: string;
    is_available?: boolean;
    is_featured?: boolean;
    order?: number;
}

export interface CatalogoProductoUpdate {
    title?: string;
    description?: string;
    price?: number;
    currency_symbol?: string;
    images?: string[];
    category?: string;
    is_available?: boolean;
    is_featured?: boolean;
    order?: number;
}

// ─── Authentication & Public ───────────────────────────────────────────

export async function registerCatalogo(data: CatalogoRegisterRequest): Promise<CatalogoAuthResponse> {
    return client<CatalogoAuthResponse>('/catalogo/register', {
        method: 'POST',
        body: data,
    });
}

export async function googleAuthCatalogo(data: CatalogoGoogleAuthRequest): Promise<CatalogoAuthResponse> {
    return client<CatalogoAuthResponse>('/catalogo/google-auth', {
        method: 'POST',
        body: data,
    });
}

export async function getPublicCatalog(slug: string): Promise<PublicCatalogoResponse> {
    return client<PublicCatalogoResponse>(`/catalogo/public/${encodeURIComponent(slug)}`, {
        method: 'GET',
    });
}

export async function checkEmailExists(email: string): Promise<boolean> {
    try {
        const res = await client<{ email: string; exists: boolean }>(`/catalogo/check-email/${encodeURIComponent(email)}`, {
            method: 'GET',
        });
        return Boolean(res.exists);
    } catch {
        return false;
    }
}

export async function checkSlugAvailability(slug: string): Promise<{ slug: string; available: boolean }> {
    return client<{ slug: string; available: boolean }>(`/catalogo/check-slug/${encodeURIComponent(slug)}`, {
        method: 'GET',
    });
}

// ─── Protected Management ─────────────────────────────────────────────

export async function getMyCatalogConfig(): Promise<CatalogoConfig> {
    return client<CatalogoConfig>('/catalogo/config', {
        method: 'GET',
    });
}

export async function updateMyCatalogConfig(data: Partial<CatalogoConfig>): Promise<CatalogoConfig> {
    return client<CatalogoConfig>('/catalogo/config', {
        method: 'PUT',
        body: data,
        handlesConnectionError: true,
    });
}

export async function checkMyCatalogSlug(text: string): Promise<CatalogoSlugCheck> {
    return client<CatalogoSlugCheck>(`/catalogo/slug/check?text=${encodeURIComponent(text)}`, {
        method: 'GET',
    });
}

export async function changeMyCatalogSlug(slug: string): Promise<CatalogoConfig> {
    return client<CatalogoConfig>('/catalogo/slug', {
        method: 'PUT',
        body: { slug },
    });
}

export async function getMyCatalogProducts(): Promise<CatalogoProducto[]> {
    return client<CatalogoProducto[]>('/catalogo/productos', {
        method: 'GET',
    });
}

export async function createCatalogProduct(data: CatalogoProductoCreate): Promise<CatalogoProducto> {
    return client<CatalogoProducto>('/catalogo/productos', {
        method: 'POST',
        body: data,
        handlesConnectionError: true,
    });
}

export async function updateCatalogProduct(productId: string, data: CatalogoProductoUpdate): Promise<CatalogoProducto> {
    return client<CatalogoProducto>(`/catalogo/productos/${productId}`, {
        method: 'PUT',
        body: data,
        handlesConnectionError: true,
    });
}

export async function deleteCatalogProduct(productId: string): Promise<{ success: boolean; message: string }> {
    return client<{ success: boolean; message: string }>(`/catalogo/productos/${productId}`, {
        method: 'DELETE',
    });
}

const UPLOAD_RETRY_DELAYS_MS = [1000, 3000];

/** Sube una imagen. Si se corta la conexión la reenvía sola: repetirla no duplica nada en la tienda. */
export async function uploadCatalogImage(file: File): Promise<string> {
    for (let attempt = 0; ; attempt++) {
        try {
            return await sendCatalogImage(file);
        } catch (err: unknown) {
            // fetch lanza TypeError solo cuando falla la red; el resto son respuestas del servidor
            if (!(err instanceof TypeError)) throw err;
            if (attempt >= UPLOAD_RETRY_DELAYS_MS.length) throw new ConnectionError();
            toast.info('Se cortó la conexión. Reenviando la imagen...', { id: 'catalog-upload-retry' });
            await new Promise((resolve) => setTimeout(resolve, UPLOAD_RETRY_DELAYS_MS[attempt]));
        }
    }
}

async function sendCatalogImage(file: File): Promise<string> {
    const formData = new FormData();
    formData.append('file', file);

    const token = useAuthStore.getState().token;
    const headers: HeadersInit = {};
    if (token) {
        headers['Authorization'] = `Bearer ${token}`;
    }

    const response = await fetch(`${BASE_URL}/upload`, {
        method: 'POST',
        headers,
        body: formData,
    });

    if (!response.ok) {
        const body: { detail?: unknown } | null = await response.json().catch(() => null);
        throw new Error(
            response.status < 500 && typeof body?.detail === 'string' ? body.detail : 'Error al subir la imagen a la nube.'
        );
    }

    const json = await response.json();
    return json.url;
}
