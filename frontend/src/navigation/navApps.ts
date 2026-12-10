import {
    LayoutDashboard, ShoppingCart, Receipt, Wallet, Banknote, MessageSquare, Sparkles,
    Package, Truck, BarChart3, Globe, Building, Users, BookOpen, Settings, Bell,
    Percent, Contact, QrCode, ChefHat,
} from 'lucide-react';
import type { NavApp } from './navTypes';

/** Orden = orden por defecto en el launcher. */
export const NAV_APPS: NavApp[] = [
    {
        id: 'dashboard', title: 'Dashboard', shortTitle: 'Dashboard',
        description: 'Panel ejecutivo, KPIs y volumen de ventas en tiempo real',
        icon: LayoutDashboard, gradient: 'from-blue-600 via-indigo-600 to-indigo-800',
        shadowColor: 'rgba(59, 130, 246, 0.35)', category: 'Dirección',
    },
    {
        id: 'pos', title: 'Punto de Venta', shortTitle: 'POS',
        description: 'Ventas en vivo, cobro con QR y efectivo, tickets y turnos',
        icon: ShoppingCart, gradient: 'from-emerald-500 via-teal-600 to-emerald-700',
        shadowColor: 'rgba(16, 185, 129, 0.35)', category: 'Ventas & Caja', badge: 'En vivo',
    },
    {
        id: 'ventas', title: 'Ventas', shortTitle: 'Ventas',
        description: 'Historial de ventas, comprobantes y cotizaciones B2B',
        icon: Receipt, gradient: 'from-cyan-500 via-blue-600 to-cyan-700',
        shadowColor: 'rgba(6, 182, 212, 0.35)', category: 'Ventas & Caja',
    },
    {
        id: 'caja', title: 'Caja', shortTitle: 'Caja',
        description: 'Turnos, arqueos, gastos de caja chica y retiros',
        icon: Wallet, gradient: 'from-amber-500 via-orange-600 to-amber-700',
        shadowColor: 'rgba(245, 158, 11, 0.35)', category: 'Ventas & Caja',
    },
    {
        id: 'creditos', title: 'Créditos', shortTitle: 'Créditos',
        description: 'Créditos comerciales, saldos, amortizaciones y cobranzas',
        icon: Banknote, gradient: 'from-lime-500 via-emerald-600 to-green-700',
        shadowColor: 'rgba(132, 204, 22, 0.35)', category: 'Ventas & Caja',
    },
    {
        id: 'qr_control', title: 'Pagos QR', shortTitle: 'Pagos QR',
        description: 'Control y confirmación de pagos QR y transferencias',
        icon: QrCode, gradient: 'from-violet-600 via-purple-700 to-indigo-800',
        shadowColor: 'rgba(124, 58, 237, 0.35)', category: 'Ventas & Caja',
    },
    {
        id: 'whatsapp', title: 'WhatsApp', shortTitle: 'WhatsApp',
        description: 'Comprobantes digitales y comunicación directa con clientes',
        icon: MessageSquare, gradient: 'from-green-500 via-emerald-600 to-green-700',
        shadowColor: 'rgba(34, 197, 94, 0.35)', category: 'Ventas & Caja',
    },
    {
        id: 'momentos_taboada', title: 'Momentos Taboada', shortTitle: 'Taboada',
        description: 'Fidelización: tickets acumulados, sellos y premios',
        icon: Sparkles, gradient: 'from-amber-400 via-amber-500 to-orange-600',
        shadowColor: 'rgba(245, 158, 11, 0.35)', category: 'Ventas & Caja', badge: 'Fidelización',
    },
    {
        id: 'inventario', title: 'Inventario', shortTitle: 'Inventario',
        description: 'Catálogo, stock por sucursal, conteos, traslados y pedidos internos',
        icon: Package, gradient: 'from-indigo-600 via-purple-600 to-indigo-800',
        shadowColor: 'rgba(79, 70, 229, 0.35)', category: 'Inventario & Compras',
    },
    {
        id: 'compras', title: 'Compras', shortTitle: 'Compras',
        description: 'Pedidos a proveedores, recepciones, historial y proveedores',
        icon: Truck, gradient: 'from-rose-500 via-pink-600 to-rose-700',
        shadowColor: 'rgba(244, 63, 94, 0.35)', category: 'Inventario & Compras',
    },
    {
        id: 'precios', title: 'Precios & Promociones', shortTitle: 'Precios',
        description: 'Descuentos, solicitudes de precio y simulador de márgenes',
        icon: Percent, gradient: 'from-fuchsia-500 via-pink-600 to-purple-700',
        shadowColor: 'rgba(217, 70, 239, 0.35)', category: 'Inventario & Compras',
    },
    {
        id: 'cocina', title: 'Cocina & Producción', shortTitle: 'Cocina',
        description: 'Recetas, planes de comida y calendario de producción',
        icon: ChefHat, gradient: 'from-orange-500 via-red-600 to-orange-700',
        shadowColor: 'rgba(249, 115, 22, 0.35)', category: 'Cocina & Producción',
    },
    {
        id: 'reportes', title: 'Reportes & BI', shortTitle: 'Reportes',
        description: 'BI, jornada, finanzas, ventas por hora, staff, tendencias y más',
        icon: BarChart3, gradient: 'from-purple-600 via-indigo-600 to-purple-800',
        shadowColor: 'rgba(147, 51, 234, 0.35)', category: 'Reportes & BI',
    },
    {
        id: 'sitio_web', title: 'Sitio Web', shortTitle: 'Sitio Web',
        description: 'Configuración de la página, catálogo online, premios y tienda digital',
        icon: Globe, gradient: 'from-cyan-500 via-teal-600 to-blue-700',
        shadowColor: 'rgba(6, 182, 212, 0.35)', category: 'Página Web',
    },
    {
        id: 'clientes', title: 'Clientes', shortTitle: 'Clientes',
        description: 'Directorio de clientes, NIT/CI, límites y contactos',
        icon: Contact, gradient: 'from-teal-500 via-emerald-600 to-teal-700',
        shadowColor: 'rgba(20, 184, 166, 0.35)', category: 'Administración',
    },
    {
        id: 'sucursales', title: 'Sucursales', shortTitle: 'Sucursales',
        description: 'Tiendas físicas, depósitos y puntos de venta',
        icon: Building, gradient: 'from-indigo-600 via-blue-600 to-cyan-700',
        shadowColor: 'rgba(79, 70, 229, 0.35)', category: 'Administración',
    },
    {
        id: 'personal', title: 'Personal', shortTitle: 'Personal',
        description: 'Colaboradores, cajeros, administradores y permisos',
        icon: Users, gradient: 'from-emerald-600 via-teal-700 to-cyan-800',
        shadowColor: 'rgba(5, 150, 105, 0.35)', category: 'Administración',
    },
    {
        id: 'contabilidad', title: 'Contabilidad', shortTitle: 'Contabilidad',
        description: 'Asientos, plan de cuentas y reportes financieros',
        icon: BookOpen, gradient: 'from-slate-600 via-indigo-700 to-blue-800',
        shadowColor: 'rgba(71, 85, 105, 0.35)', category: 'Administración',
    },
    {
        id: 'recordatorios', title: 'Recordatorios', shortTitle: 'Recordatorios',
        description: 'Actividades, incidencias del personal y alertas',
        icon: Bell, gradient: 'from-purple-500 via-violet-600 to-purple-700',
        shadowColor: 'rgba(168, 85, 247, 0.35)', category: 'Administración',
    },
    {
        id: 'comunidad', title: 'Comunidad', shortTitle: 'Comunidad',
        description: 'Red de negocios y novedades de la comunidad',
        icon: Users, gradient: 'from-sky-500 via-blue-600 to-indigo-700',
        shadowColor: 'rgba(14, 165, 233, 0.35)', category: 'Administración',
    },
    {
        id: 'configuracion', title: 'Configuración', shortTitle: 'Ajustes',
        description: 'Parámetros del negocio, facturación, logo y auditoría del sistema',
        icon: Settings, gradient: 'from-gray-600 via-slate-700 to-zinc-800',
        shadowColor: 'rgba(75, 85, 99, 0.35)', category: 'Administración',
    },
];
