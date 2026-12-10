import { hasCustomModule } from '../utils/tenantModules';
import { NAV_APPS } from './navApps';
import { NAV_MENUS, NAV_SECTIONS } from './navMenus';
import type { NavApp, NavContext, NavMenu, NavSection, ResolvedApp } from './navTypes';

/**
 * Módulos operativos que todo negocio tiene, aunque el plan o `modulos_activos`
 * no los listen. ProtectedRoute (App.tsx) aplica la misma lista: si el menú se
 * ocultara por feature, la ruta abriría igual y la app quedaría inaccesible
 * desde el launcher (pasaba con Caja).
 */
export const CORE_FEATURES = ['VENTAS', 'CAJA', 'INVENTARIO', 'CREDITOS', 'CONTROL_QR', 'PEDIDOS_INTERNOS', 'PEDIDOS'];

export function hasNavFeature(flag: string, hasFeature: (flag: string) => boolean): boolean {
    return CORE_FEATURES.includes(flag) || hasFeature(flag);
}

export function isMenuVisible(menu: NavMenu, ctx: NavContext): boolean {
    if (!ctx.role || !menu.roles.includes(ctx.role)) return false;
    if (menu.customModule && !hasCustomModule(menu.customModule, ctx.role, ctx.modulosActivos)) return false;
    if (menu.feature && !hasNavFeature(menu.feature, ctx.hasFeature)) return false;
    if (menu.visibleIf && !menu.visibleIf(ctx)) return false;
    return true;
}

export function getVisibleMenus(ctx: NavContext): NavMenu[] {
    return NAV_MENUS.filter(menu => isMenuVisible(menu, ctx));
}

/** Apps con al menos un menú visible, cada una con sus menús visibles. */
export function getVisibleApps(ctx: NavContext): ResolvedApp[] {
    const visible = getVisibleMenus(ctx);
    return NAV_APPS.flatMap(app => {
        const menus = visible.filter(m => m.appId === app.id);
        return menus.length > 0 ? [{ ...app, menus, path: menus[0].path }] : [];
    });
}

export function getSidebarSections(ctx: NavContext): (NavSection & { items: NavMenu[] })[] {
    const visible = getVisibleMenus(ctx);
    return NAV_SECTIONS
        .map(section => ({ ...section, items: visible.filter(m => m.section === section.key) }))
        .filter(section => section.items.length > 0);
}

export function getAppById(appId: string): NavApp | undefined {
    return NAV_APPS.find(app => app.id === appId);
}

/**
 * Menú que corresponde a la URL actual.
 * 1) coincidencia exacta (incluye ?tab=...), 2) misma ruta base sin query,
 * 3) misma ruta base aunque la query difiera (ej. /reportes sin tab).
 */
export function findMenuForLocation(pathname: string, search = ''): NavMenu | undefined {
    const params = new URLSearchParams(search);
    const tab = params.get('tab');
    const full = tab ? `${pathname}?tab=${tab}` : pathname;
    return (
        NAV_MENUS.find(m => m.path === full) ||
        NAV_MENUS.find(m => m.path === pathname) ||
        NAV_MENUS.find(m => m.path.split('?')[0] === pathname)
    );
}

/** ¿El menú está activo para la URL actual? */
export function isMenuActive(menu: NavMenu, pathname: string, search = ''): boolean {
    const [base, query] = menu.path.split('?');
    if (base !== pathname) return false;
    if (!query) return true;
    const want = new URLSearchParams(query).get('tab');
    return new URLSearchParams(search).get('tab') === want;
}
