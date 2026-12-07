import {
    LayoutDashboard, BarChart3, TrendingUp, Store, FileText, DollarSign, Scale, Wallet, Clock,
    Package, Users, Ban, ShoppingBag, RotateCcw, Banknote, MessageSquare, Sparkles, Calculator,
    Warehouse, ClipboardList, Tag, Truck, ShoppingCart, History, Percent, Globe, Briefcase,
    QrCode, BookOpen, Settings, Shield, Bell, Gift, ChefHat, CalendarDays, UtensilsCrossed, PackageX,
} from 'lucide-react';
import { MODULO_MOMENTOS_TABOADA } from '../utils/tenantModules';
import type { NavMenu, NavSection } from './navTypes';

/** Grupos del sidebar clásico, en orden. */
export const NAV_SECTIONS: NavSection[] = [
    { key: 'dashboard', title: 'Principal', icon: LayoutDashboard },
    { key: 'analitica_reportes', title: 'Analítica & Reportes', icon: BarChart3 },
    { key: 'ventas_caja', title: 'Ventas & Caja', icon: ShoppingBag },
    { key: 'inventario_productos', title: 'Inventario & Productos', icon: Package },
    { key: 'cocina_produccion', title: 'Cocina & Producción', icon: ChefHat },
    { key: 'pagina_web', title: 'Página Web', icon: Globe },
    { key: 'gestion_contactos', title: 'Gestión & Contactos', icon: Users },
    { key: 'contabilidad', title: 'Contabilidad', icon: BookOpen },
    { key: 'sistema', title: 'Sistema & Auditoría', icon: Settings },
];

const MATRIZ = ['ADMIN_MATRIZ', 'ADMIN'];
const MATRIZ_SA = [...MATRIZ, 'SUPERADMIN'];
const REPORTS = ['ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL', 'SUPERADMIN'];
const SALES_FLOOR = ['ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL', 'CAJERO', 'USER', 'SUPERVISOR', 'VENDEDOR'];
const ALL_STAFF = ['ADMIN_MATRIZ', 'ADMIN_SUCURSAL', 'CAJERO', 'ADMIN', 'USER', 'SUPERADMIN', 'SUPERADMIN_STAFF', 'SUPERVISOR', 'VENDEDOR'];
const HISTORICO_ROLES = ['SUPERADMIN', 'ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL', 'CAJERO', 'VENDEDOR', 'FACTURADOR', 'SUPERVISOR', 'USER'];

const report = (
    id: string, label: string, tab: string, icon: NavMenu['icon'], group: string,
    roles: string[] = REPORTS,
): NavMenu => ({
    id: `reportes_${id}`, appId: 'reportes', section: 'analitica_reportes',
    label, path: `/reportes?tab=${tab}`, icon, roles, group,
});

/**
 * Todos los menús, en el orden del sidebar clásico.
 * Roles y features espejan el ProtectedRoute de cada ruta en App.tsx.
 */
export const NAV_MENUS: NavMenu[] = [
    // ── Principal ──
    { id: 'dashboard', appId: 'dashboard', section: 'dashboard', label: 'Dashboard', path: '/dashboard', icon: LayoutDashboard, roles: MATRIZ },
    { id: 'dashboard_sucursal', appId: 'dashboard', section: 'dashboard', label: 'Dashboard', path: '/dashboard-sucursal', icon: LayoutDashboard, roles: ['ADMIN_SUCURSAL'] },

    // ── Analítica & Reportes ──
    report('bi', 'Panel General BI', 'bi', BarChart3, 'General', MATRIZ_SA),
    report('evolucion', 'Evolución Mensual (MoM)', 'evolucion_mensual', TrendingUp, 'General'),
    report('sucursales', 'Rendimiento Sucursales', 'sucursales', Store, 'General', MATRIZ_SA),
    report('daily', 'Reporte de Jornada', 'daily', FileText, 'General'),
    report('finanzas', 'Finanzas y Márgenes', 'finanzas', DollarSign, 'Finanzas', MATRIZ_SA),
    report('conciliacion', 'Auditoría / Conciliación', 'conciliacion', Scale, 'Finanzas', MATRIZ_SA),
    report('gastos', 'Reporte de Gastos', 'gastos', Wallet, 'Finanzas'),
    report('hourly', 'Ventas por Hora', 'hourly', Clock, 'Ventas'),
    report('caja_ventas', 'Ventas por Caja', 'caja_ventas', Wallet, 'Ventas'),
    report('inventario_valorado', 'Inventario Valorado', 'inventario_valorado', Package, 'Inventario & Equipo'),
    report('staff', 'Desempeño Staff', 'staff', Users, 'Inventario & Equipo'),
    report('matrix', 'Matriz de Ventas', 'matrix', BarChart3, 'Ventas'),
    report('tendencias', 'Tendencias', 'tendencias', TrendingUp, 'Ventas'),
    report('product_stats', 'Estadísticas de Producto', 'product_stats', BarChart3, 'Ventas'),
    report('matriz_bcg', 'Cartera de Productos', 'matriz_bcg', Store, 'Ventas', MATRIZ_SA),
    report('anulaciones', 'Anulaciones', 'anulaciones', Ban, 'Ventas'),
    report('compras_cliente', 'Compras por Cliente', 'compras_cliente', Users, 'Ventas'),

    // ── Ventas & Caja ──
    { id: 'pos', appId: 'pos', section: 'ventas_caja', label: 'POS (Punto de Venta)', path: '/pos', icon: ShoppingBag, roles: SALES_FLOOR, feature: 'VENTAS', keywords: ['vender', 'cajero', 'ticket'] },
    { id: 'ventas', appId: 'ventas', section: 'ventas_caja', label: 'Historial de Ventas', path: '/ventas', icon: RotateCcw, roles: [...SALES_FLOOR, 'FACTURADOR'], feature: 'VENTAS', keywords: ['facturas', 'tickets', 'anular'] },
    { id: 'caja', appId: 'caja', section: 'ventas_caja', label: 'Caja', path: '/caja', icon: Wallet, roles: SALES_FLOOR, feature: 'CAJA', keywords: ['arqueo', 'abrir caja', 'cerrar caja', 'gastos', 'efectivo'] },
    { id: 'creditos', appId: 'creditos', section: 'ventas_caja', label: 'Créditos', path: '/creditos', icon: Banknote, roles: ['ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL', 'USER', 'SUPERVISOR', 'VENDEDOR', 'CAJERO'], feature: 'CREDITOS', keywords: ['deuda', 'cobro', 'cuotas', 'cobranza'] },
    { id: 'cotizaciones', appId: 'ventas', section: 'ventas_caja', label: 'Cotizaciones (B2B)', path: '/cotizaciones', icon: FileText, roles: ['ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL', 'USER', 'SUPERVISOR', 'VENDEDOR', 'CAJERO'], feature: 'COTIZACIONES', keywords: ['presupuesto', 'proforma'] },
    { id: 'whatsapp', appId: 'whatsapp', section: 'ventas_caja', label: 'WhatsApp', path: '/whatsapp', icon: MessageSquare, roles: [...SALES_FLOOR, 'SUPERADMIN'], keywords: ['mensajes', 'plantillas', 'chat'] },
    { id: 'momentos_taboada', appId: 'momentos_taboada', section: 'ventas_caja', label: 'Momentos Taboada', path: '/momentos-taboada', icon: Sparkles, roles: ['ADMIN_MATRIZ', 'ADMIN', 'SUPERADMIN', 'ADMIN_SUCURSAL', 'CAJERO', 'VENDEDOR', 'SUPERVISOR'], customModule: MODULO_MOMENTOS_TABOADA, keywords: ['sellos', 'canjes', 'premios', 'fidelizacion'] },

    // ── Inventario & Productos ──
    { id: 'catalogo', appId: 'inventario', section: 'inventario_productos', label: 'Catálogo', path: '/catalogo', icon: Package, roles: ['ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL', 'USER', 'SUPERVISOR', 'VENDEDOR'], feature: 'INVENTARIO', keywords: ['productos', 'precios', 'codigos'] },
    { id: 'calculadora_margenes', appId: 'precios', section: 'inventario_productos', label: 'Simulador de Márgenes', path: '/calculadora-margenes', icon: Calculator, roles: MATRIZ_SA, feature: 'INVENTARIO', keywords: ['markup', 'rentabilidad'] },
    { id: 'inventario', appId: 'inventario', section: 'inventario_productos', label: 'Stock', path: '/inventario', icon: Warehouse, roles: SALES_FLOOR, feature: 'INVENTARIO', keywords: ['existencias', 'almacen', 'ajuste'] },
    { id: 'auditoria_inventario', appId: 'inventario', section: 'inventario_productos', label: 'Conteo Físico', path: '/auditoria-inventario', icon: ClipboardList, roles: ['ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL', 'SUPERVISOR', 'CAJERO'], feature: 'INVENTARIO', keywords: ['toma de inventario', 'faltantes'] },
    { id: 'categorias', appId: 'inventario', section: 'inventario_productos', label: 'Categorías', path: '/categories', icon: Tag, roles: ['ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL'], feature: 'INVENTARIO', keywords: ['familias'] },
    { id: 'traslados', appId: 'inventario', section: 'inventario_productos', label: 'Traslados', path: '/traslados', icon: Truck, roles: ['ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL', 'SUPERVISOR', 'VENDEDOR', 'CAJERO'], feature: 'INVENTARIO', keywords: ['envio entre sucursales'] },
    { id: 'pedidos_internos', appId: 'inventario', section: 'inventario_productos', label: 'Pedidos Internos', path: '/pedidos', icon: ClipboardList, roles: ['ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL', 'SUPERVISOR', 'VENDEDOR', 'CAJERO'], feature: 'PEDIDOS_INTERNOS', keywords: ['reposicion', 'b2b'] },
    { id: 'pedidos_compra', appId: 'compras', section: 'inventario_productos', label: 'Pedidos de Compra', path: '/compras/pedidos', icon: Package, roles: ['ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL', 'SUPERVISOR'], feature: 'INVENTARIO', keywords: ['orden de compra'] },
    { id: 'recepciones', appId: 'compras', section: 'inventario_productos', label: 'Ingresar Compra', path: '/compras/recepciones', icon: ShoppingCart, roles: ['ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL', 'SUPERVISOR', 'CAJERO'], feature: 'INVENTARIO', keywords: ['recepcion', 'mercaderia'] },
    { id: 'ingreso_historico', appId: 'compras', section: 'inventario_productos', label: 'Ingreso Histórico', path: '/compras/historico', icon: History, roles: HISTORICO_ROLES, feature: 'INVENTARIO', visibleIf: ctx => ctx.hasHistoricoAccess },
    { id: 'historial_compras', appId: 'compras', section: 'inventario_productos', label: 'Historial Ingresos', path: '/compras/historial', icon: ClipboardList, roles: ['ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL', 'SUPERVISOR', 'CAJERO'], feature: 'INVENTARIO' },
    { id: 'descuentos', appId: 'precios', section: 'inventario_productos', label: 'Descuentos', path: '/descuentos', icon: Percent, roles: ['ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL'], keywords: ['promociones', 'ofertas'] },
    { id: 'solicitudes_precio', appId: 'precios', section: 'inventario_productos', label: 'Solicitudes de Precio', path: '/solicitudes-precio', icon: Tag, roles: MATRIZ, feature: 'LISTAS_PRECIOS' },
    { id: 'reclamos_fabrica', appId: 'inventario', section: 'inventario_productos', label: 'Mermas y Reclamos a Fábrica', path: '/b2b/mermas', icon: PackageX, roles: MATRIZ, keywords: ['merma', 'devolucion', 'danado', 'vencido'] },

    // ── Cocina & Producción (solo negocios con esos módulos en modulos_activos, p. ej. rubro DARK_KITCHEN o RESTAURANTE) ──
    { id: 'produccion', appId: 'cocina', section: 'cocina_produccion', label: 'Calendario de Producción', path: '/produccion', icon: CalendarDays, roles: ['ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL', 'USER', 'SUPERVISOR', 'VENDEDOR'], feature: 'INVENTARIO', customModule: 'PRODUCCION', keywords: ['cocina', 'preparar', 'entregas'] },
    { id: 'planes_comida', appId: 'cocina', section: 'cocina_produccion', label: 'Planes de Comida', path: '/planes-comida', icon: UtensilsCrossed, roles: MATRIZ, feature: 'INVENTARIO', customModule: 'MEAL_PLANS', keywords: ['suscripcion', 'dieta', 'menu'] },
    { id: 'recetas', appId: 'cocina', section: 'cocina_produccion', label: 'Recetas', path: '/recetas', icon: ChefHat, roles: MATRIZ, feature: 'INVENTARIO', customModule: 'RECETAS', keywords: ['ingredientes', 'porciones', 'costo'] },

    // ── Página Web ──
    { id: 'web_config', appId: 'sitio_web', section: 'pagina_web', label: 'Configuración Web', path: '/web-config', icon: Globe, roles: MATRIZ, feature: 'INVENTARIO' },
    { id: 'catalogo_web', appId: 'sitio_web', section: 'pagina_web', label: 'Catálogo Web', path: '/catalogo-web', icon: Globe, roles: MATRIZ, feature: 'INVENTARIO' },
    { id: 'premios_web', appId: 'sitio_web', section: 'pagina_web', label: 'Premios Web', path: '/premios-web', icon: Gift, roles: MATRIZ, feature: 'INVENTARIO' },
    { id: 'catalogo_admin', appId: 'sitio_web', section: 'pagina_web', label: 'Tienda Digital (admin)', path: '/catalogo/admin', icon: Globe, roles: MATRIZ_SA, keywords: ['pedidos online', 'banners'] },

    // ── Gestión & Contactos ──
    { id: 'sucursales', appId: 'sucursales', section: 'gestion_contactos', label: 'Sucursales', path: '/sucursales', icon: Store, roles: MATRIZ, feature: 'MULTI_SUCURSAL', keywords: ['tiendas', 'locales'] },
    { id: 'usuarios', appId: 'personal', section: 'gestion_contactos', label: 'Personal', path: '/usuarios', icon: Users, roles: ['ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL', 'SUPERVISOR'], keywords: ['usuarios', 'empleados', 'cajeros', 'roles'] },
    { id: 'clientes', appId: 'clientes', section: 'gestion_contactos', label: 'Clientes', path: '/clientes', icon: Users, roles: ['ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL', 'USER', 'SUPERVISOR', 'VENDEDOR'], keywords: ['nit', 'razon social'] },
    { id: 'proveedores', appId: 'compras', section: 'gestion_contactos', label: 'Proveedores', path: '/proveedores', icon: Briefcase, roles: ['ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL', 'SUPERVISOR'], keywords: ['marcas', 'distribuidores'] },
    { id: 'qr_control', appId: 'qr_control', section: 'gestion_contactos', label: 'Control QR', path: '/qr-control', icon: QrCode, roles: ['ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL', 'CAJERO', 'USER', 'SUPERVISOR'], feature: 'CONTROL_QR', keywords: ['pagos qr', 'banco', 'transferencias'] },

    // ── Contabilidad ──
    { id: 'contabilidad', appId: 'contabilidad', section: 'contabilidad', label: 'Contabilidad', path: '/contabilidad', icon: BookOpen, roles: MATRIZ_SA, keywords: ['asientos', 'plan de cuentas'] },

    // ── Sistema & Auditoría ──
    { id: 'recordatorios', appId: 'recordatorios', section: 'sistema', label: 'Recordatorios', path: '/recordatorios', icon: Bell, roles: ALL_STAFF, keywords: ['incidencias', 'tareas', 'pendientes'] },
    { id: 'comunidad', appId: 'comunidad', section: 'sistema', label: 'Comunidad', path: '/comunidad', icon: Users, roles: ['ADMIN_MATRIZ', 'ADMIN', 'SUPERADMIN', 'CAJERO', 'VENDEDOR', 'SUPERVISOR'] },
    { id: 'configuracion', appId: 'configuracion', section: 'sistema', label: 'Configuración', path: '/configuracion', icon: Settings, roles: MATRIZ, keywords: ['empresa', 'logo', 'ticket'] },
    { id: 'auditoria', appId: 'configuracion', section: 'sistema', label: 'Auditoría', path: '/auditoria', icon: Shield, roles: MATRIZ_SA, keywords: ['logs', 'seguridad', 'cambios'] },
];
