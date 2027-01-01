import { toast } from 'sonner';
import { useAuthStore } from '../store/authStore';

interface ClientConfig extends Omit<RequestInit, 'body'> {
    body?: unknown;
    /** La pantalla avisa por su cuenta si se corta la conexión: no se abre el modal de error del servidor. */
    handlesConnectionError?: boolean;
    /** La pantalla muestra por su cuenta los avisos corregibles (4xx): no se abre un toast. */
    handlesUserError?: boolean;
}

/** La petición no obtuvo respuesta. No se sabe si el servidor llegó a procesarla. */
export class ConnectionError extends Error {
    constructor() {
        super('Se cortó la conexión. Revisa tu internet e inténtalo otra vez.');
        this.name = 'ConnectionError';
    }
}

const isProductionUrl = window.location.hostname.includes('vercel.app') 
    || window.location.hostname.includes('pegasus-nexus.com');
const FALLBACK_URL = isProductionUrl
    ? '/api/v1'
    : 'http://127.0.0.1:8001/api/v1';

export const BASE_URL = import.meta.env.VITE_API_URL ?? FALLBACK_URL;

// ─── Error Classification ─────────────────────────────────────────────────────

/**
 * Parsea el cuerpo de una respuesta de error y devuelve un mensaje legible.
 * Soporta: { detail: string }, { detail: [{msg:...}] } (Pydantic), texto plano.
 */
export async function parseApiError(response: Response): Promise<{ message: string; statusCode: number }> {
    const statusCode = response.status;
    let message = 'Ocurrió un error inesperado.';

    try {
        const text = await response.text();
        try {
            const data = JSON.parse(text);
            if (Array.isArray(data.detail)) {
                // Pydantic ValidationError: [{loc, msg, type}, ...]
                const first = data.detail[0];
                const field = first.loc?.filter((x: string) => x !== 'body').join(' → ') ?? '';
                message = field
                    ? `Campo inválido "${field}": ${first.msg}`
                    : first.msg ?? message;
            } else if (typeof data.detail === 'string') {
                message = data.detail;
            }
            
            if (data.error_id) {
                message += ` (Error ID: ${data.error_id})`;
            }
        } catch {
            message = text || message;
        }
    } catch {
        // No se pudo leer el cuerpo — mantener mensaje genérico
    }

    return { message, statusCode };
}

/**
 * Decide cómo mostrar el error según el código HTTP.
 *
 * 400/404/409 → toast warning  (error del usuario, corregible)
 * 403         → toast con ícono de candado
 * 500/503     → dispara evento para el ErrorModal (error del sistema)
 * network     → toast de conexión
 */
function displayError(message: string, statusCode: number, retryFn?: () => void): void {
    if (statusCode === 403) {
        toast.warning(`🔒 Sin permiso: ${message}`);
        return;
    }

    if (statusCode === 404) {
        toast.error(`🔍 No encontrado: ${message}`);
        return;
    }

    if (statusCode >= 500) {
        // Emitir evento global → ErrorModalProvider lo captura
        window.dispatchEvent(new CustomEvent('api:critical-error', {
            detail: { message, statusCode, retryFn },
        }));
        return;
    }

    // 400, 409, 422 y otros → toast de advertencia amigable
    toast.warning(message);
}

// ─── Client ───────────────────────────────────────────────────────────────────

export async function client<T>(
    endpoint: string,
    { body, handlesConnectionError = false, handlesUserError = false, ...customConfig }: ClientConfig = {}
): Promise<T> {
    const isFormData = typeof FormData !== 'undefined' && body instanceof FormData;
    // Con FormData el navegador pone el Content-Type (multipart con boundary).
    const headers: Record<string, string> = isFormData ? {} : { 'Content-Type': 'application/json' };

    const token = useAuthStore.getState().token;
    if (token) {
        headers['Authorization'] = `Bearer ${token}`;
    }

    const config: RequestInit = {
        method: body ? 'POST' : 'GET',
        ...customConfig,
        headers: { ...headers, ...customConfig.headers },
    };

    if (body) {
        config.body = isFormData ? (body as FormData) : JSON.stringify(body);
    }

    let response: Response;
    try {
        response = await fetch(`${BASE_URL}${endpoint}`, config);
    } catch (err: unknown) {
        if (err instanceof Error && err.name === 'AbortError') {
            throw err;
        }
        if (handlesConnectionError) throw new ConnectionError();
        // Error de red (sin conexión, servidor caído)
        window.dispatchEvent(new CustomEvent('api:critical-error', {
            detail: {
                message: 'No se pudo conectar con el servidor. Verificá tu conexión a internet.',
                statusCode: 0,
            },
        }));
        throw new Error('Error de conexión');
    }

    if (response.status === 401) {
        useAuthStore.getState().logout();
        // El catálogo público se ve sin cuenta: una sesión vencida no debe sacar a nadie de ahí
        if (window.location.pathname.startsWith('/c/')) throw new Error('Sesión expirada');
        toast.error('Tu sesión expiró. Volvé a iniciar sesión.');
        const isCatalogRoute = window.location.pathname.startsWith('/catalogo');
        if (isCatalogRoute) {
            window.location.href = '/catalogo/auth?mode=login';
        } else {
            window.location.href = '/login';
        }
        throw new Error('Sesión expirada');
    }

    if (!response.ok) {
        const { message, statusCode } = await parseApiError(response);
        if (!handlesUserError || statusCode >= 500) displayError(message, statusCode);
        throw new Error(message);
    }

    try {
        const text = await response.text();
        return text ? JSON.parse(text) : ({} as T);
    } catch (err) {
        console.error('Error al parsear respuesta JSON:', err);
        return {} as T;
    }
}
