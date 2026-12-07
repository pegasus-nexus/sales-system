import type { ElementType } from 'react';

/**
 * Árbol de navegación único (idea tomada del menú de Odoo):
 *   App (ícono en el launcher)  →  Menús (vistas dentro de la app)
 *
 * El launcher muestra apps, la barra de la app muestra sus menús,
 * el sidebar clásico agrupa los mismos menús por sección y el buscador
 * (Ctrl+K) recorre todos los menús. Una vista nueva se registra UNA vez.
 */

export type AppCategory =
    | 'Dirección'
    | 'Ventas & Caja'
    | 'Inventario & Compras'
    | 'Cocina & Producción'
    | 'Reportes & BI'
    | 'Página Web'
    | 'Administración';

/** Grupos del sidebar clásico (Layout). */
export type NavSectionKey =
    | 'dashboard'
    | 'analitica_reportes'
    | 'ventas_caja'
    | 'inventario_productos'
    | 'cocina_produccion'
    | 'pagina_web'
    | 'gestion_contactos'
    | 'contabilidad'
    | 'sistema';

export interface NavSection {
    key: NavSectionKey;
    title: string;
    icon: ElementType;
}

export interface NavApp {
    id: string;
    title: string;
    shortTitle: string;
    description: string;
    icon: ElementType;
    /** Clases Tailwind del gradiente del ícono. */
    gradient: string;
    shadowColor: string;
    category: AppCategory;
    badge?: string;
}

/** Datos que deciden qué ve el usuario actual. */
export interface NavContext {
    role: string | null;
    hasFeature: (flag: string) => boolean;
    modulosActivos: string[];
    /** Acceso al Ingreso Histórico (permiso especial o rubro supermercado). */
    hasHistoricoAccess: boolean;
}

export interface NavMenu {
    id: string;
    appId: string;
    section: NavSectionKey;
    label: string;
    path: string;
    icon: ElementType;
    /** Roles que ven el menú. Debe coincidir con el ProtectedRoute de la ruta. */
    roles: string[];
    /** Feature del plan requerida (la misma que exige la ruta). */
    feature?: string;
    /** Módulo a medida requerido (Tenant.modulos_activos). */
    customModule?: string;
    /** Condición extra que no se expresa solo con roles. */
    visibleIf?: (ctx: NavContext) => boolean;
    /** Agrupa menús en un desplegable dentro de la barra de la app. */
    group?: string;
    /** Palabras extra para el buscador. */
    keywords?: string[];
}

export interface ResolvedApp extends NavApp {
    menus: NavMenu[];
    /** Ruta por defecto al abrir la app (su primer menú visible). */
    path: string;
}
