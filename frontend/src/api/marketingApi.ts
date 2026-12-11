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
