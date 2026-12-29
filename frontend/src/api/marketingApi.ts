import { client } from './client';

export type EstadoVideo = 'GUION_LISTO' | 'FLOW_LISTO' | 'PRODUCIDO' | 'PUBLICADO' | 'DESCARTADO';

export interface EscenaGuion {
    n: number;
    tiempo: string;
    visual: string;
    locucion: string;
    texto_pantalla: string;
    tipo: 'IA' | 'PANTALLA' | 'LOGO';
}

export interface Guion {
    titulo: string;
    pilar: string;
    tema: string;
    duracion_segundos: number;
    ganchos: string[];
    gancho_elegido: number;
    escenas: EscenaGuion[];
    locucion_completa: string;
    publicacion: { descripcion: string; hashtags: string[] };
    verificar: string[];
}

export interface PaqueteFlow {
    bloque_estilo: string;
    personajes: { id: string; descripcion: string }[];
    clips: { n: number; escena: number; tiempo: string; prompt: string; variante_b: string }[];
    grabaciones: { escena: number; que_grabar: string; duracion: string }[];
    edicion: { orden: string[]; subtitulos: string[]; musica: string; cierre: string };
    riesgos: string[];
}

export interface MarketingVideo {
    id: string;
    fecha: string;
    pilar: string;
    tema: string;
    titulo: string;
    estado: EstadoVideo;
    guion: Guion;
    paquete_flow: PaqueteFlow | null;
    final_url: string | null;
    final_generado_at: string | null;
    created_by: string | null;
    created_at: string;
    updated_at: string;
}

export interface MarketingBrand {
    nombre: string;
    descripcion: string;
    mercado: string;
    sitio_web: string;
    redes: string;
    cta: string;
    publico: string;
    funciones: string;
    no_prometer: string;
    casos_reales: string;
    tono: string;
    estilo_visual: string;
    pilares: string[];
    updated_at?: string;
    updated_by?: string | null;
}

export const getMarketingBrand = () => client<MarketingBrand>('/marketing/marca');

export const updateMarketingBrand = (brand: MarketingBrand) =>
    client<MarketingBrand>('/marketing/marca', { method: 'PUT', body: brand });

export const listMarketingVideos = () => client<MarketingVideo[]>('/marketing/videos');

export const generateScript = (payload: { tema?: string; pilar?: string }) =>
    client<MarketingVideo>('/marketing/videos/guion', { method: 'POST', body: payload });

export const generateFlowPackage = (id: string) =>
    client<MarketingVideo>(`/marketing/videos/${id}/flow`, { method: 'POST' });

export const setVideoEstado = (id: string, estado: EstadoVideo) =>
    client<MarketingVideo>(`/marketing/videos/${id}/estado`, { method: 'PATCH', body: { estado } });

export const deleteMarketingVideo = (id: string) =>
    client<void>(`/marketing/videos/${id}`, { method: 'DELETE' });

// ---- Producción de video ----
export type EstadoClip = 'PENDIENTE' | 'GENERANDO' | 'LISTO' | 'ERROR' | 'OMITIDO';

export interface MarketingClip {
    id: string;
    video_id: string;
    orden: number;
    escena: number;
    tipo: 'IA' | 'PANTALLA';
    prompt: string;
    que_grabar: string;
    estado: EstadoClip;
    url: string | null;
    error: string | null;
    intentos: number;
    started_at: string | null;
    updated_at: string;
}

export interface MarketingUso {
    fecha: string;
    clips_generados: number;
    limite_diario: number;
    disponibles: number;
    costo_estimado_usd: number;
    costo_por_clip_usd: number;
    modelo: string;
    /** Variables que faltan en el servidor (vacío = activado). */
    faltan_ia: string[];
    faltan_almacenamiento: string[];
}

export const getMarketingUso = () => client<MarketingUso>('/marketing/uso');

export const listClips = (videoId: string) => client<MarketingClip[]>(`/marketing/videos/${videoId}/clips`);

export const startProduction = (videoId: string) =>
    client<MarketingClip[]>(`/marketing/videos/${videoId}/produccion`, { method: 'POST' });

export const regenerateClip = (videoId: string, clipId: string, prompt?: string) =>
    client<MarketingClip>(`/marketing/videos/${videoId}/clips/${clipId}/generar`, { method: 'POST', body: { prompt } });

export const uploadClip = (videoId: string, clipId: string, file: File) => {
    const form = new FormData();
    form.append('archivo', file);
    return client<MarketingClip>(`/marketing/videos/${videoId}/clips/${clipId}/archivo`, { method: 'POST', body: form });
};

export const setClipOmitido = (videoId: string, clipId: string, omitido: boolean) =>
    client<MarketingClip>(`/marketing/videos/${videoId}/clips/${clipId}`, { method: 'PATCH', body: { omitido } });

export const assembleFinal = (videoId: string) =>
    client<MarketingVideo>(`/marketing/videos/${videoId}/final`, { method: 'POST' });
