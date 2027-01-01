/**

 * Centralized API service layer.

 * All backend route strings are defined here - never scattered in components.

 */

export { client } from './client';

import { client, BASE_URL } from './client';
import { useAuthStore } from '../store/authStore';



import type {

    Tenant, TenantCreate, TenantUpdate, TenantSettings, LoginBrandingResponse,

    Product, ProductCreate,

    Category, CategoryCreate,

    Descuento, DescuentoCreate, DescuentoUpdate,

    User, EmployeeCreate,

    SaleCreate, Sale, SalesPaginated,

    Sucursal, SucursalCreate,

    Almacen, AlmacenCreate, AlmacenUpdate,

    InventarioItem, AjusteInventario, ProductoDetalleResponse, InventoryLogsPaginated, AjusteInventarioMasivoRequest,

    PedidoInterno, PedidoCreate,

    PriceChangeRequest, PriceRequestCreate, ReportStats,

    OrchestrationResponse, DemandPredictionResponse,

    Etiqueta, EtiquetaCreate, EtiquetaUpdate,

    PredictiveCenterResponse, ScenarioSimulationRequest, ScenarioSimulationResponse,
    Recordatorio, RecordatorioKPIs, RecordatorioCreatePayload, RecordatorioUpdatePayload,
    RecordatorioEstadoPayload, CategoriaRecordatorioCreatePayload, CategoriaRecordatorio

} from './types';

import type {

    CajaSesion, CajaMovimiento, CajaGastoCategoria,

    ResumenCaja, CajaSesionResumen, AbrirCajaIn, CerrarCajaIn, GastoIn, CategoriaGastoIn,

} from '../hooks/useCaja';



// ─── Auth ─────────────────────────────────────────────────────────────────

export const getMe = () => client<User>('/users/me');

/** Perfil de una sesión recién creada, antes de guardarla en el store. */
export const getMeWithToken = (token: string) =>
    client<User>('/users/me', { headers: { Authorization: `Bearer ${token}` } });

export const impersonateTenant = (tenant_id: string) => client<{access_token: string, token_type: string, role: string, redirect_to?: string}>(`/impersonate/${tenant_id}`, { method: 'POST' });

export const impersonateUser = (user_id: string) => client<{access_token: string, token_type: string, role: string}>(`/impersonate/user/${user_id}`, { method: 'POST' });



// ─── Tenants ──────────────────────────────────────────────────────────────

export const getTenants = () => client<Tenant[]>('/tenants');

export const createTenant = (data: TenantCreate) => client<Tenant>('/tenants', { body: data });

export const updateTenant = (id: string, data: TenantUpdate) => client<Tenant>(`/tenants/${id}`, { method: 'PUT', body: data });

export const deleteTenant = (id: string) => client<{message: string}>(`/tenants/${id}`, { method: 'DELETE' });
export const restoreTenant = (id: string) => client<{message: string}>(`/tenants/${id}/restore`, { method: 'POST' });

export const getMyFeatures = () => client<{ features: string[]; plan: string; plan_name?: string; rubro: string; modulos_activos: string[] }>('/tenants/my-features');

export const getMyTenant = () => client<Tenant>('/tenants/me');

export const updateMyTenantSettings = (data: Partial<TenantSettings>) => client<Tenant>('/tenants/me/settings', { method: 'PUT', body: data });

export const updateMyTenantConfiguracion = (data: Record<string, unknown>) => client<Record<string, unknown>>('/tenants/me/configuracion', { method: 'PUT', body: data });



export const getAuditLogs = (limit: number = 100, skip: number = 0, action?: string, entity?: string, username?: string) => {

    const params = new URLSearchParams({ limit: String(limit), skip: String(skip) });

    if (action) params.append('action', action);

    if (entity) params.append('entity', entity);

    if (username) params.append('username', username);

    return client<unknown[]>(`/audit-logs?${params.toString()}`);

};



export const uploadImage = async (file: File): Promise<{url: string}> => {

    const formData = new FormData();

    formData.append('file', file);



    const token = localStorage.getItem('choco-token') || JSON.parse(localStorage.getItem('auth-storage') || '{}')?.state?.token;

    const CACHE_URL = import.meta.env.VITE_API_URL ?? (window.location.hostname.includes('vercel.app') 

        ? 'https://sales-system-kappa.vercel.app/api/v1' 

        : 'http://127.0.0.1:8001/api/v1');



    const res = await fetch(`${CACHE_URL}/upload`, {

        method: 'POST',

        headers: token ? { 'Authorization': `Bearer ${token}` } : {},

        body: formData

    });



    if (!res.ok) {

        const error = await res.json().catch(() => ({}));

        throw new Error(error.detail || 'Error al subir la imagen');

    }



    return res.json();

};



export const getTenantStats = () =>

    client<{ total_sales: number; active_products: number; active_employees: number }>('/tenants/stats');



// ─── Analytics / Reports ──────────────────────────────────────────────────

export const getGeneralReports = (days: number = 30) => 

    client<ReportStats>(`/reports/general?days=${days}`);



export const getDailyReport = (date: string, sucursal_id?: string) => {

    const params = new URLSearchParams({ date });

    if (sucursal_id) params.append('sucursal_id', sucursal_id);

    return client<unknown>(`/reports/daily-report?${params.toString()}`);

};



export const getValuedInventory = async (date?: string, sucursal_id?: string) => {

    const params = new URLSearchParams();

    if (date) params.append('date', date);

    if (sucursal_id && sucursal_id !== 'all') params.append('sucursal_id', sucursal_id);

    return client<{total_general_fabrica: number; total_general_publico: number; ganancia_potencial: number; por_sucursal: unknown[], historical?: boolean, date?: string}>(`/reports/valued-inventory${params.toString() ? '?' + params.toString() : ''}`);

};



export const exportValuedInventory = async (date?: string, sucursal_id?: string) => {

    const token = localStorage.getItem('choco-token') || JSON.parse(localStorage.getItem('auth-storage') || '{}')?.state?.token;

    const CACHE_URL = import.meta.env.VITE_API_URL ?? (window.location.hostname.includes('vercel.app') 

        ? 'https://sales-system-kappa.vercel.app/api/v1' 

        : 'http://127.0.0.1:8001/api/v1');

        

    const params = new URLSearchParams();

    if (date) params.append('date', date);

    if (sucursal_id && sucursal_id !== 'all') params.append('sucursal_id', sucursal_id);

    const qs = params.toString();

    

    const response = await fetch(`${CACHE_URL}/reports/valued-inventory/export${qs ? '?' + qs : ''}`, {

        method: 'GET',

        headers: token ? { 'Authorization': `Bearer ${token}` } : {}

    });

    

    if (!response.ok) throw new Error('Error al descargar el reporte valorado');

    const blob = await response.blob();

    const url = window.URL.createObjectURL(blob);

    const a = document.createElement('a');

    a.style.display = 'none';

    a.href = url;

    a.download = `inventario_valorado_${sucursal_id && sucursal_id !== 'all' ? sucursal_id + '_' : ''}${date || new Date().toISOString().split('T')[0]}.xlsx`;

    document.body.appendChild(a);

    a.click();

    window.URL.revokeObjectURL(url);

};



export const getFinancialReport = (startDate: string, endDate: string, sucursal_id: string = 'all', category?: string, proveedor?: string) => {

    const params = new URLSearchParams({ 

        start_date: startDate, 

        end_date: endDate,

        sucursal_id: sucursal_id

    });

    if (category) params.append('category', category);

    if (proveedor) params.append('proveedor', proveedor);

    return client<unknown[]>(`/reports/financial-report?${params.toString()}`);

};



export const getAnalyticsDashboard = (start_date: string, end_date: string, sucursal_id?: string, time_range: string = 'custom', clima_evento?: string) => {

    const params = new URLSearchParams({ start_date, end_date, time_range: time_range || 'custom' });

    if (sucursal_id) params.append('sucursal_id', sucursal_id);

    if (clima_evento) params.append('clima_evento', clima_evento);

    params.append('clear_cache', 'true');

    params.append('_t', new Date().getTime().toString()); // Evitar caché del navegador

    return client<unknown>(`/analytics/dashboard?${params.toString()}`);

};



export const getAnalyticsDashboardV3 = (start_date: string, end_date: string, sucursal_id?: string) => {

    const params = new URLSearchParams({ start_date, end_date });

    if (sucursal_id) params.append('sucursal_id', sucursal_id);

    return client<any>(`/analytics/dashboard-v3?${params.toString()}`);

};



export const getAnalyticsBcg = (start_date: string, end_date: string, sucursal_id?: string) => {

    const params = new URLSearchParams({ start_date, end_date });

    if (sucursal_id) params.append('sucursal_id', sucursal_id);

    return client<unknown>(`/analytics/bcg?${params.toString()}`);

};



export const getRentabilidadReal = (start_date: string, end_date: string, sucursal_id?: string, limit: number = 50) => {

    const params = new URLSearchParams({ start_date, end_date, limit: String(limit) });

    if (sucursal_id) params.append('sucursal_id', sucursal_id);

    return client<unknown[]>(`/analytics/rentabilidad-real?${params.toString()}`);

};



export const getOrchestration = (days: number = 30) => {

    return client<OrchestrationResponse>(`/analytics/orchestration?days=${days}`);

};



export const getHourlyMultiyear = (fecha_referencia: string, sucursal?: string, fecha_anio1?: string, fecha_anio2?: string) => {

    const params = new URLSearchParams({ fecha_referencia });

    if (sucursal) params.append('sucursal', sucursal);

    if (fecha_anio1) params.append('fecha_anio1', fecha_anio1);

    if (fecha_anio2) params.append('fecha_anio2', fecha_anio2);

    params.append('clear_cache', 'true');

    params.append('_t', new Date().getTime().toString());

    return client<unknown>(`/analytics/hourly-multiyear?${params.toString()}`);

};



export const getSalesPercentiles = (sucursal?: string, days_history: number = 90, group_by: string = 'day') => {

    const params = new URLSearchParams({ days_history: String(days_history), group_by });

    if (sucursal) params.append('sucursal', sucursal);

    return client<unknown>(`/analytics/percentiles?${params.toString()}`);

};



export const getTopProducts = (start_date?: string, end_date?: string, time_range?: string) => {

    const params = new URLSearchParams();

    if (start_date) params.append('start_date', start_date);

    if (end_date) params.append('end_date', end_date);

    if (time_range) params.append('time_range', time_range);

    return client<unknown>(`/analytics/top-products?${params.toString()}`);

};



export const getSalesByBranch = (start_date?: string, end_date?: string, time_range?: string) => {

    const params = new URLSearchParams();

    if (start_date) params.append('start_date', start_date);

    if (end_date) params.append('end_date', end_date);

    if (time_range) params.append('time_range', time_range);

    return client<unknown>(`/analytics/sales-by-branch?${params.toString()}`);

};







export const preguntarIA = (pregunta: string) => {

    return client<{ estado: string, respuesta: string }>('/chat/reporte-ia', { 

        method: 'POST', 

        body: { pregunta } 

    });

};



export const getDemandPrediction = (predict_days: number = 7, sucursal_id?: string) => {

    const params = new URLSearchParams({ predict_days: String(predict_days) });

    if (sucursal_id) params.append('sucursal_id', sucursal_id);

    return client<DemandPredictionResponse>(`/analytics/ml/predict-demand?${params.toString()}`);

};



export const getPredictiveCenterData = (predictDays: number = 14) => {

    const params = new URLSearchParams({ predict_days: String(predictDays) });

    return client<PredictiveCenterResponse>(`/analytics/predictive-center?${params.toString()}`);

};



export const simulateScenario = (body: ScenarioSimulationRequest) => {

    return client<ScenarioSimulationResponse>('/analytics/predictive-center/simulate', {

        method: 'POST',

        body

    });

};



export const uploadHistoricalData = (data: { sucursal_id: string, rows: unknown[] }) => {

    return client<unknown>('/analytics/import-historical', { method: 'POST', body: data });

};



export const getSalesByHour = (date: string, sucursal_id?: string) => {

    const params = new URLSearchParams({ date });

    if (sucursal_id) params.append('sucursal_id', sucursal_id);

    return client<unknown[]>(`/reports/sales-by-hour?${params.toString()}`);

};



export const getStaffPerformanceReport = (date?: string, sucursal_id?: string, startDate?: string, endDate?: string) => {

    const params = new URLSearchParams();

    if (date) params.append('date', date);

    if (startDate) params.append('start_date', startDate);

    if (endDate) params.append('end_date', endDate);

    if (sucursal_id) params.append('sucursal_id', sucursal_id);

    return client<{

        cajeros: { 

            nombre: string; 

            total_ventas: number; 

            cantidad_ventas: number;

            categorias?: { nombre: string; total: number; productos: { nombre: string; cantidad: number; total: number }[] }[];

        }[];

        vendedores: { 

            nombre: string; 

            total_ventas: number; 

            cantidad_ventas: number;

            categorias?: { nombre: string; total: number; productos: { nombre: string; cantidad: number; total: number }[] }[];

        }[];

    }>(`/reports/staff-performance?${params.toString()}`);

};



export const getAnulacionesReport = (startDate: string, endDate: string, sucursalId?: string) => {

    const params = new URLSearchParams({ start_date: startDate, end_date: endDate });

    if (sucursalId && sucursalId !== 'all') params.append('sucursal_id', sucursalId);

    return client<unknown[]>(`/reports/anulaciones?${params.toString()}`);

};



export const getVentasMatrix = (startDate: string, endDate: string, sucursalId?: string) => {

    const params = new URLSearchParams({ start_date: startDate, end_date: endDate });

    if (sucursalId && sucursalId !== 'all') params.set('sucursal_id', sucursalId);

    return client<unknown>(`/reports/sales-matrix?${params.toString()}`);

};



export interface MonthlyEvolutionResponse {

    resumen_mom: {

        periodo_actual: string;

        periodo_anterior: string | null;

        ingresos_actual: number;

        ingresos_anterior: number;

        diferencia_abs: number;

        diferencia_pct: number;

        transacciones_actual: number;

        transacciones_anterior: number;

        diferencia_tx_pct: number;
        unidades_actual: number;
        unidades_anterior: number;
        diferencia_unidades_pct: number;
        ticket_promedio_productos_actual: number;
        ticket_promedio_productos_anterior: number;
        diferencia_tkt_prod_pct: number;

        ticket_promedio_actual: number;

        ticket_promedio_anterior: number;

        diferencia_tkt_pct: number;

    };

    evolucion_mensual: {

        periodo: string;

        total_ventas: number;

        transacciones: number;

        unidades: number;

        ticket_promedio: number;

        por_sucursal: Record<string, number>;

    }[];

    participacion_sucursales: {

        sucursal_nombre: string;

        total_ventas: number;

        participacion_porcentaje: number;

        variacion_mom_porcentaje: number;

        variacion_mom_abs: number;

        transacciones: number;

        ticket_promedio: number;

    }[];

    participacion_categorias?: {

        categoria_nombre: string;

        total_ventas: number;

        participacion_porcentaje: number;

        variacion_mom_porcentaje: number;

        variacion_mom_abs: number;

        unidades: number;

    }[];

    participacion_productos?: {

        producto_nombre: string;

        total_ventas: number;

        participacion_porcentaje: number;

        variacion_mom_porcentaje: number;

        variacion_mom_abs: number;

        unidades: number;

    }[];

}



export const getMonthlyEvolution = (months: number = 12, sucursalId?: string, categoriaId?: string, productoId?: string) => {

    const params = new URLSearchParams({ months: String(months) });

    if (sucursalId && sucursalId !== 'all') params.append('sucursal_id', sucursalId);

    if (categoriaId && categoriaId !== 'all') params.append('categoria_id', categoriaId);

    if (productoId && productoId !== 'all') params.append('producto_id', productoId);

    return client<MonthlyEvolutionResponse>(`/reports/monthly-evolution?${params.toString()}`);

};



export const getExpensesReport = (startDate: string, endDate: string, sucursalId?: string, categoriaId?: string, subcategoriaId?: string) => {

    const params = new URLSearchParams({ start_date: startDate, end_date: endDate });

    if (sucursalId && sucursalId !== 'all') params.set('sucursal_id', sucursalId);

    if (categoriaId && categoriaId !== 'all') params.set('categoria_id', categoriaId);
    if (subcategoriaId && subcategoriaId !== 'all') params.set('subcategoria_id', subcategoriaId);
    return client<unknown>(`/reports/expenses-report?${params.toString()}`);

};



export const getSalesMatrix = (start_date: string, end_date: string, sucursal_id?: string, categoria_id?: string, proveedor_id?: string) => {

    const params = new URLSearchParams({ start_date, end_date });

    if (sucursal_id && sucursal_id !== 'all') params.append('sucursal_id', sucursal_id);

    if (categoria_id && categoria_id !== 'all') params.append('categoria_id', categoria_id);

    if (proveedor_id && proveedor_id !== 'all') params.append('proveedor_id', proveedor_id);

    return client<{

        products: {

            producto_id: string;

            descripcion: string;

            days: Record<string, number>;

        }[];

    }>(`/reports/sales-matrix?${params.toString()}`);

};





// ─── Sucursales ───────────────────────────────────────────────────────────

export const getSucursales = (allBranches?: boolean | unknown) => {

    const isAll = typeof allBranches === 'boolean' ? allBranches : true;

    return client<Sucursal[]>(`/sucursales?all_branches=${isAll}`);

};

export const createSucursal = (data: SucursalCreate) => client<Sucursal>('/sucursales', { body: data });

export const updateSucursal = (id: string, data: Partial<SucursalCreate>) => client<Sucursal>(`/sucursales/${id}`, { method: 'PATCH', body: data });



// ─── Almacenes ────────────────────────────────────────────────────────────

export const getAlmacenes = (sucursal_id: string) => client<Almacen[]>(`/almacenes/${sucursal_id}`);

export const createAlmacen = (sucursal_id: string, data: AlmacenCreate) => client<Almacen>(`/almacenes/${sucursal_id}`, { method: 'POST', body: data });

export const updateAlmacen = (almacen_id: string, data: AlmacenUpdate) => client<Almacen>(`/almacenes/${almacen_id}`, { method: 'PATCH', body: data });

export const deleteAlmacen = (almacen_id: string) => client<{message: string}>(`/almacenes/${almacen_id}`, { method: 'DELETE' });

export const deleteSucursal = (id: string) =>

    client<{message: string}>(`/sucursales/${id}`, { method: 'DELETE' });



// ─── Products (Catalog) ───────────────────────────────────────────────────

export const getProducts = (page: number = 1, limit: number = 50, search?: string, categoria_id?: string) => {

    const params = new URLSearchParams({ page: String(page), limit: String(limit) });

    if (search) params.append('search', search);

    if (categoria_id) params.append('categoria_id', categoria_id);

    return client<{ items: Product[], total: number, page: number, pages: number }>(`/products?${params.toString()}`);

};

export const createProduct = (data: ProductCreate) => client<Product>('/products', { body: data });

export const updateProduct = (id: string, data: ProductCreate) =>

    client<Product>(`/products/${id}`, { method: 'PUT', body: data });



export const deactivateProduct = (id: string) =>

    client<{ message: string }>(`/products/${id}`, { method: 'DELETE' });

export const getProductDetail = (id: string): Promise<ProductoDetalleResponse> =>

    client<ProductoDetalleResponse>(`/products/${id}`);



export const getAdminDashboardMetrics = async () => {

    const response = await client<any>('/tenants/admin/dashboard');

    return response;

};



// ==========================================

// Audit Logs

// ==========================================

export const getGlobalAuditLogs = async () => {

    const response = await client<any[]>('/audit-logs/global');

    return response;

};



export const exportProductTemplate = async () => {

    const token = localStorage.getItem('choco-token') || JSON.parse(localStorage.getItem('auth-storage') || '{}')?.state?.token;

    const CACHE_URL = import.meta.env.VITE_API_URL ?? (window.location.hostname.includes('vercel.app') 

        ? 'https://sales-system-kappa.vercel.app/api/v1' 

        : 'http://127.0.0.1:8000/api/v1');

    const response = await fetch(`${CACHE_URL}/productos/exportar-plantilla`, {

        method: 'GET',

        headers: token ? { 'Authorization': `Bearer ${token}` } : {}

    });

    if (!response.ok) throw new Error('Error al descargar la plantilla');

    const blob = await response.blob();

    const url = window.URL.createObjectURL(blob);

    const a = document.createElement('a');

    a.style.display = 'none';

    a.href = url;

    a.download = 'plantilla_productos.xlsx';

    document.body.appendChild(a);

    a.click();

    window.URL.revokeObjectURL(url);

};



export const importProductsExcel = async (file: File) => {

    const token = localStorage.getItem('choco-token') || JSON.parse(localStorage.getItem('auth-storage') || '{}')?.state?.token;

    const CACHE_URL = import.meta.env.VITE_API_URL ?? (window.location.hostname.includes('vercel.app') 

        ? 'https://sales-system-kappa.vercel.app/api/v1' 

        : 'http://127.0.0.1:8000/api/v1');

    

    const formData = new FormData();

    formData.append('file', file);

    

    const response = await fetch(`${CACHE_URL}/productos/importacion-global`, {

        method: 'POST',

        headers: token ? { 'Authorization': `Bearer ${token}` } : {},

        body: formData

    });

    

    if (!response.ok) {

        let errMsg = 'Error en la importación';

        try {

            const errData = await response.json();

            errMsg = errData.detail || errMsg;

        } catch { /* ignorar */ }

        throw new Error(errMsg);

    }

    

    return response.json();

};



export const importGlobalExcel = async (file: File) => {

    const formData = new FormData();

    formData.append('file', file);

    

    const token = localStorage.getItem('choco-token') || JSON.parse(localStorage.getItem('auth-storage') || '{}')?.state?.token;

    const CACHE_URL = import.meta.env.VITE_API_URL ?? (window.location.hostname.includes('vercel.app') 

        ? 'https://sales-system-kappa.vercel.app/api/v1' 

        : 'http://127.0.0.1:8000/api/v1');

        

    const response = await fetch(`${CACHE_URL}/productos/importacion-global`, {

        method: 'POST',

        headers: token ? { 'Authorization': `Bearer ${token}` } : {},

        body: formData

    });

    

    if (!response.ok) {

        let errMsg = 'Error en la importación global';

        try {

            const errData = await response.json();

            errMsg = errData.detail || errMsg;

        } catch { /* ignorar */ }

        throw new Error(errMsg);

    }

    

    return response.json();

};



export const exportProductPriceTemplate = async (sucursal_id: string) => {

    const token = localStorage.getItem('choco-token') || JSON.parse(localStorage.getItem('auth-storage') || '{}')?.state?.token;

    const CACHE_URL = import.meta.env.VITE_API_URL ?? (window.location.hostname.includes('vercel.app') 

        ? 'https://sales-system-kappa.vercel.app/api/v1' 

        : 'http://127.0.0.1:8000/api/v1');

    const response = await fetch(`${CACHE_URL}/productos/exportar-plantilla-precios?sucursal_id=${sucursal_id}`, {

        method: 'GET',

        headers: token ? { 'Authorization': `Bearer ${token}` } : {}

    });

    if (!response.ok) throw new Error('Error al descargar la plantilla de precios');

    const blob = await response.blob();

    const url = window.URL.createObjectURL(blob);

    const a = document.createElement('a');

    a.style.display = 'none';

    a.href = url;

    a.download = `plantilla_precios.xlsx`;

    document.body.appendChild(a);

    a.click();

    window.URL.revokeObjectURL(url);

};



export const importProductPrices = async (sucursal_id: string, file: File) => {

    const formData = new FormData();

    formData.append('sucursal_id', sucursal_id);

    formData.append('file', file);

    

    const token = localStorage.getItem('choco-token') || JSON.parse(localStorage.getItem('auth-storage') || '{}')?.state?.token;

    const CACHE_URL = import.meta.env.VITE_API_URL ?? (window.location.hostname.includes('vercel.app') 

        ? 'https://sales-system-kappa.vercel.app/api/v1' 

        : 'http://127.0.0.1:8000/api/v1');

        

    const response = await fetch(`${CACHE_URL}/productos/importar-precios`, {

        method: 'POST',

        headers: token ? { 'Authorization': `Bearer ${token}` } : {},

        body: formData

    });

    

    if (!response.ok) {

        let errMsg = 'Error en la importación de precios';

        try {

            const errData = await response.json();

            errMsg = errData.detail || errMsg;

        } catch { /* ignorar */ }

        throw new Error(errMsg);

    }

    

    return response.json();

};





// ─── Inventario ───────────────────────────────────────────────────────────

export const getInventario = (sucursal_id = 'CENTRAL', almacen_id = 'default', page: number = 1, limit: number = 50, search?: string, categoria_id?: string, stock_bajo: boolean = false) => {

    const params = new URLSearchParams({ sucursal_id, almacen_id, page: String(page), limit: String(limit) });

    if (search) params.append('search', search);

    if (categoria_id) params.append('categoria_id', categoria_id);

    if (stock_bajo) params.append('stock_bajo', 'true');

    return client<{ items: InventarioItem[], total: number, page: number, pages: number }>(`/inventario?${params.toString()}`);

};

export const ajustarInventario = (sucursal_id: string, almacen_id: string, data: AjusteInventario) =>

    client<{ cantidad: number, movimiento: number }>(`/inventario/ajuste?sucursal_id=${sucursal_id}&almacen_id=${almacen_id}`, {

        method: 'POST',

        body: data

    });



export const ajustarInventarioMasivo = (data: AjusteInventarioMasivoRequest) =>

    client<{ message: string, procesados: number }>('/inventario/ajuste-masivo', {

        method: 'POST',

        body: data,

    });

export const getMovimientosInventario = (

    sucursal_id = 'CENTRAL', 

    almacen_id = 'default', 

    producto_id?: string, 

    startDate?: string, 

    endDate?: string, 

    search?: string, 

    tipo_movimiento?: string,

    page = 1,

    limit = 50

) => {

    const params = new URLSearchParams({ 

        sucursal_id, 

        almacen_id,

        page: page.toString(),

        limit: limit.toString()

    });

    if (producto_id) params.set('producto_id', producto_id);

    if (startDate) params.set('start_date', startDate);

    if (endDate) params.set('end_date', endDate);

    if (search) params.set('search', search);

    if (tipo_movimiento) params.set('tipo_movimiento', tipo_movimiento);

    return client<InventoryLogsPaginated>(`/inventario/movimientos?${params.toString()}`);

};



export const recalcularKardex = (
    productoIdOrIds: string | string[],
    sucursalId: string,
    almacenId: string = 'default'
) => {
    if (Array.isArray(productoIdOrIds)) {
        return client<{
            message: string;
            data: {
                corregidos: number;
                logs_modificados: number;
                inventarios_modificados: number;
                detalles: Array<{ producto_id: string; descripcion: string; stock_anterior: number; stock_nuevo: number }>;
            };
        }>(`/inventario/corregir-kardex?sucursal_id=${sucursalId}&almacen_id=${almacenId}`, {
            method: 'POST',
            body: JSON.stringify({
                producto_ids: productoIdOrIds,
                sucursal_id: sucursalId,
                almacen_id: almacenId,
            }),
        });
    }

    return client<{
        message: string;
        data: {
            corregidos: number;
            logs_modificados: number;
            inventarios_modificados: number;
            detalles: Array<{ producto_id: string; descripcion: string; stock_anterior: number; stock_nuevo: number }>;
        };
    }>(`/inventario/corregir-kardex/${productoIdOrIds}?sucursal_id=${sucursalId}&almacen_id=${almacenId}`, {
        method: 'POST',
    });
};

export const exportMovimientosInventario = async (sucursal_id = 'CENTRAL', almacen_id = 'default', producto_id?: string, startDate?: string, endDate?: string, search?: string, tipo_movimiento?: string) => {

    const token = localStorage.getItem('choco-token') || JSON.parse(localStorage.getItem('auth-storage') || '{}')?.state?.token;

    const CACHE_URL = import.meta.env.VITE_API_URL ?? (window.location.hostname.includes('vercel.app') 

        ? 'https://sales-system-kappa.vercel.app/api/v1' 

        : 'http://127.0.0.1:8001/api/v1');

        

    const params = new URLSearchParams({ sucursal_id, almacen_id });

    if (producto_id) params.set('producto_id', producto_id);

    if (startDate) params.set('start_date', startDate);

    if (endDate) params.set('end_date', endDate);

    if (search) params.set('search', search);

    if (tipo_movimiento) params.set('tipo_movimiento', tipo_movimiento);

    

    const response = await fetch(`${CACHE_URL}/inventario/movimientos/exportar?${params.toString()}`, {

        headers: { 'Authorization': `Bearer ${token}` }

    });

    if (!response.ok) throw new Error('Error al exportar Kardex');

    const blob = await response.blob();

    const url = window.URL.createObjectURL(blob);

    const a = document.createElement('a');

    a.href = url;

    a.download = `Kardex_${sucursal_id}_${new Date().toISOString().split('T')[0]}.xlsx`;

    document.body.appendChild(a);

    a.click();

    a.remove();

};



export const exportInventoryTemplate = async (sucursal_id: string) => {

    const token = localStorage.getItem('choco-token') || JSON.parse(localStorage.getItem('auth-storage') || '{}')?.state?.token;

    const CACHE_URL = import.meta.env.VITE_API_URL ?? (window.location.hostname.includes('vercel.app') 

        ? 'https://sales-system-kappa.vercel.app/api/v1' 

        : 'http://127.0.0.1:8000/api/v1');

    const response = await fetch(`${CACHE_URL}/inventario/exportar-plantilla?sucursal_id=${sucursal_id}`, {

        method: 'GET',

        headers: token ? { 'Authorization': `Bearer ${token}` } : {}

    });

    if (!response.ok) throw new Error('Error al descargar la plantilla');

    const blob = await response.blob();

    const url = window.URL.createObjectURL(blob);

    const a = document.createElement('a');

    a.style.display = 'none';

    a.href = url;

    a.download = `plantilla_inventario_${sucursal_id}.xlsx`;

    document.body.appendChild(a);

    a.click();

    window.URL.revokeObjectURL(url);

};



export const importInventoryExcel = async (sucursal_id: string, file: File) => {

    const token = localStorage.getItem('choco-token') || JSON.parse(localStorage.getItem('auth-storage') || '{}')?.state?.token;

    const CACHE_URL = import.meta.env.VITE_API_URL ?? (window.location.hostname.includes('vercel.app') 

        ? 'https://sales-system-kappa.vercel.app/api/v1' 

        : 'http://127.0.0.1:8000/api/v1');

    

    const formData = new FormData();

    formData.append('file', file);

    

    const response = await fetch(`${CACHE_URL}/inventario/importar?sucursal_id=${sucursal_id}`, {

        method: 'POST',

        headers: token ? { 'Authorization': `Bearer ${token}` } : {},

        body: formData

    });

    

    if (!response.ok) {

        let errMsg = 'Error en la importación';

        try {

            const errData = await response.json();

            errMsg = errData.detail || errMsg;

        } catch { /* ignorar */ }

        throw new Error(errMsg);

    }

    

    return response.json();

};



export const importInventoryBranchExcel = async (sucursal_id: string, file: File) => {

    const token = localStorage.getItem('choco-token') || JSON.parse(localStorage.getItem('auth-storage') || '{}')?.state?.token;

    const CACHE_URL = import.meta.env.VITE_API_URL ?? (window.location.hostname.includes('vercel.app') 

        ? 'https://sales-system-kappa.vercel.app/api/v1' 

        : 'http://127.0.0.1:8000/api/v1');

    

    const formData = new FormData();

    formData.append('file', file);

    

    const response = await fetch(`${CACHE_URL}/inventario/sincronizar-sucursal?sucursal_id=${sucursal_id}`, {

        method: 'POST',

        headers: token ? { 'Authorization': `Bearer ${token}` } : {},

        body: formData

    });

    

    if (!response.ok) {

        let errMsg = 'Error en la sincronización';

        try {

            const errData = await response.json();

            errMsg = errData.detail || errMsg;

        } catch { /* ignorar */ }

        throw new Error(errMsg);

    }

    

    return response.json();

};



// ─── Pedidos Internos ─────────────────────────────────────────────────────

export const getEtiquetas = () => client<Etiqueta[]>('/etiquetas');

export const createEtiqueta = (data: EtiquetaCreate) => client<Etiqueta>('/etiquetas', { method: 'POST', body: data });

export const updateEtiqueta = (id: string, data: EtiquetaUpdate) => client<Etiqueta>(`/etiquetas/${id}`, { method: 'PUT', body: data });

export const actualizarEtiquetasPedido = (pedido_id: string, etiquetas_ids: string[]) => client<PedidoInterno>(`/pedidos/${pedido_id}/etiquetas`, { method: 'PATCH', body: { etiquetas_ids } });



export const getPedidos = (sucursal_id?: string, estado?: string) => {

    const params = new URLSearchParams();

    if (sucursal_id) params.set('sucursal_id', sucursal_id);

    if (estado) params.set('estado', estado);

    const qs = params.toString();

    return client<PedidoInterno[]>(`/pedidos${qs ? '?' + qs : ''}`);

};

export const createPedido = (data: PedidoCreate) => client<PedidoInterno>('/pedidos', { method: 'POST', body: data });

export const cancelarPedido = (id: string) => client<PedidoInterno>(`/pedidos/${id}/cancelar`, { method: 'PATCH' });

export const aceptarPedido = (id: string) => client<PedidoInterno>(`/pedidos/${id}/aceptar`, { method: 'PATCH' });

export const despacharPedido = (id: string) =>

    client<PedidoInterno>(`/pedidos/${id}/despachar`, { method: 'PATCH' });

export const recibirPedido = (id: string, items?: { producto_id: string, cantidad_recibida: number }[]) =>

    client<PedidoInterno>(`/pedidos/${id}/recibir`, { method: 'PATCH', body: items ? { items } : undefined });



export const downloadPedidoPDF = async (pedido_id: string) => {

    const token = localStorage.getItem('choco-token') || JSON.parse(localStorage.getItem('auth-storage') || '{}')?.state?.token;

    const CACHE_URL = import.meta.env.VITE_API_URL ?? (window.location.hostname.includes('vercel.app') 

        ? 'https://sales-system-kappa.vercel.app/api/v1' 

        : 'http://127.0.0.1:8000/api/v1');

        

    const response = await fetch(`${CACHE_URL}/pedidos/${pedido_id}/pdf`, {

        method: 'GET',

        headers: token ? { 'Authorization': `Bearer ${token}` } : {}

    });

    

    if (!response.ok) {

        throw new Error("No se pudo descargar el comprobante PDF");

    }

    

    const blob = await response.blob();

    const url = window.URL.createObjectURL(blob);

    const a = document.createElement('a');

    a.href = url;

    a.download = `pedido_${pedido_id}.pdf`;

    document.body.appendChild(a);

    a.click();

    window.URL.revokeObjectURL(url);

};



// ─── Categories ───────────────────────────────────────────────────────────

export const getCategories = () => client<Category[]>('/categories');

export const createCategory = (data: CategoryCreate) =>

    client<Category>('/categories', { body: data });



// ─── Users / Employees ────────────────────────────────────────────────────

export const getUsers = () => client<User[]>('/users');

export const pingUser = () => client<{status: string, is_online: boolean}>('/users/ping', { method: 'POST' });

export const createEmployee = (data: EmployeeCreate) =>

    client<User>('/users/employee', { body: data });

export const updateEmployee = (id: string, data: unknown) =>

    client<User>(`/users/${id}`, { method: 'PUT', body: data });

export const toggleEmployeeStatus = (id: string, is_active: boolean) =>

    client<{message: string, is_active: boolean}>(`/users/${id}/status?is_active=${is_active}`, { method: 'PATCH' });



// ─── Sales ────────────────────────────────────────────────────────────────

export const createSale = (data: SaleCreate) => client('/sales', { method: 'POST', body: data });

export const getSales = (sucursal_id?: string, page: number = 1, limit: number = 50, metodo_pago?: string, solo_facturas?: boolean, qr_confirmed?: boolean, estado_pago?: string, startDate?: string, endDate?: string, search?: string, solo_anomalias?: boolean) => {

    const params = new URLSearchParams();

    if (sucursal_id) params.set('sucursal_id', sucursal_id);

    if (metodo_pago) params.set('metodo_pago', metodo_pago);

    if (solo_facturas) params.set('solo_facturas', 'true');

    if (solo_anomalias) params.set('solo_anomalias', 'true');

    if (qr_confirmed !== undefined) params.set('qr_confirmed', String(qr_confirmed));

    if (estado_pago) params.set('estado_pago', estado_pago);

    if (startDate) params.set('start_date', startDate);

    if (endDate) params.set('end_date', endDate);

    if (search) params.set('search', search);

    params.set('page', String(page));

    params.set('limit', String(limit));

    const qs = params.toString();

    return client<SalesPaginated>(`/sales${qs ? '?' + qs : ''}`);

};

export const getSaleStatsToday = (sucursal_id?: string) => {

    const params = new URLSearchParams();

    if (sucursal_id) params.set('sucursal_id', sucursal_id);

    const qs = params.toString();

    return client<{ today_sales: number; transaction_count: number; items_count: number }>(`/sales/stats/today${qs ? '?' + qs : ''}`);

};

export type MotivoAnulacion = 'ERROR_COBRO' | 'DEVOLUCION_CLIENTE' | 'PRODUCTO_DEFECTUOSO' | 'VENTA_DUPLICADA' | 'OTRO';

export const anularSale = ({ id, motivo, notas, metodo_pago_correcto, afectar_caja = true, caja_sesion_id }: { id: string; motivo: MotivoAnulacion; notas?: string; metodo_pago_correcto?: string; afectar_caja?: boolean; caja_sesion_id?: string }) =>

    client<Sale>(`/sales/${id}/anular`, { method: 'PATCH', body: { motivo, notas, metodo_pago_correcto, afectar_caja, caja_sesion_id } });

export const checkPosibleDuplicado = (id: string) =>

    client<{

        tiene_duplicado: boolean;

        candidato_id?: string;

        candidato_id_corto?: string;

        candidato_monto?: number;

        candidato_fecha?: string;

        candidato_cajero?: string;

    }>(`/sales/${id}/posible-duplicado`);

export const toggleFacturaEmitida = (id: string, emitida: boolean) => 

    client<Sale>(`/sales/${id}/factura?emitida=${emitida}`, { method: 'PATCH' });

export const updateQRInfo = (id: string, qrData: { banco: string; referencia: string; monto_transferido: number }) => 

    client<Sale>(`/sales/${id}/qr`, { method: 'PATCH', body: qrData });

export const registrarAbono = (sale_id: string, abono: { metodo: 'EFECTIVO' | 'TARJETA' | 'QR' | 'TRANSFERENCIA'; monto: number }) =>

    client<Sale>(`/sales/${sale_id}/abono`, { method: 'POST', body: abono });





// ─── Caja ─────────────────────────────────────────────────────────────────



export const getCajaSesionActiva = () =>

    client<CajaSesion | null>('/caja/sesion/activa');

export interface PaginatedSesiones {

    items: CajaSesionResumen[];

    total: number;

    page: number;

    page_size: number;

}



export const getHistorialCaja = (startDate?: string, endDate?: string, page: number = 1, pageSize: number = 10, sucursalId?: string) => {

    let url = `/caja/sesiones?page=${page}&page_size=${pageSize}`;

    if (startDate && endDate) {

        url += `&start_date=${startDate}&end_date=${endDate}`;

    }

    if (sucursalId && sucursalId !== 'all') {

        url += `&sucursal_id=${sucursalId}`;

    }

    return client<PaginatedSesiones>(url);

};

export const abrirCaja = (data: AbrirCajaIn) =>

    client<CajaSesion>('/caja/sesion/abrir', { method: 'POST', body: data });

export const cerrarCaja = (sesionId: string, data: CerrarCajaIn) =>

    client<CajaSesion>(`/caja/sesion/${sesionId}/cerrar`, { method: 'POST', body: data });

export const getResumenCaja = (sesionId: string) =>

    client<ResumenCaja>(`/caja/sesion/${sesionId}/resumen`);

export const getMovimientos = () =>

    client<CajaMovimiento[]>('/caja/movimientos');

export const registrarGasto = (data: GastoIn) =>

    client<CajaMovimiento>('/caja/gastos', { method: 'POST', body: data });

export const registrarIngreso = (data: { monto: number; descripcion: string; metodo: string }) =>

    client('/caja/ingresos', { method: 'POST', body: data });

export const getCategoriasGasto = () =>

    client<CajaGastoCategoria[]>('/caja/categorias-gasto');

export const createCategoriaGasto = (data: CategoriaGastoIn) =>

    client<CajaGastoCategoria>('/caja/categorias-gasto', { method: 'POST', body: data });

export const updateCategoriaGasto = (id: string, data: CategoriaGastoIn) =>

    client<CajaGastoCategoria>(`/caja/categorias-gasto/${id}`, { method: 'PUT', body: data });

export const deleteCategoriaGasto = (id: string) =>

    client(`/caja/categorias-gasto/${id}`, { method: 'DELETE' });



// ── Descuentos ─────────────────────────────────────────────────────────────

export const getDescuentos = () =>

    client<Descuento[]>('/descuentos/');

export const createDescuento = (data: DescuentoCreate) =>

    client<Descuento>('/descuentos/', { body: data });

export const updateDescuento = (id: string, data: DescuentoUpdate) =>

    client<Descuento>(`/descuentos/${id}`, { method: 'PATCH', body: data });

export const deleteDescuento = (id: string) =>

    client(`/descuentos/${id}`, { method: 'DELETE' });



// ── Precios / Solicitudes ──────────────────────────────────────────────────

export const crearSolicitudPrecio = (data: PriceRequestCreate) =>

    client<PriceChangeRequest>('/price-requests', { method: 'POST', body: data });



export const getSolicitudesPrecio = (estado?: string, sucursal_id?: string) => {

    const params = new URLSearchParams();

    if (estado) params.set('estado', estado);

    if (sucursal_id) params.set('sucursal_id', sucursal_id);

    const qs = params.toString();

    return client<PriceChangeRequest[]>(`/price-requests${qs ? '?' + qs : ''}`);

};



export const responderSolicitudPrecio = (id: string, data: { estado: 'APROBADO' | 'RECHAZADO'; motivo_rechazo?: string }) =>

    client<PriceChangeRequest>(`/price-requests/${id}/respond`, { method: 'POST', body: data });



export const overrideBranchPrice = (sucursal_id: string, producto_id: string, nuevo_precio: number | null) =>

    client('/inventario/override-price', { method: 'POST', body: { sucursal_id, producto_id, nuevo_precio } });



// ── Clientes ──────────────────────────────────────────────────────────────

export const getClientes = (searchTerm?: string) => {

    const params = new URLSearchParams();

    if (searchTerm) params.set('q', searchTerm);

    const qs = params.toString();

    return client<unknown[]>(`/clientes${qs ? '?' + qs : ''}`);

};



export const createCliente = (data: unknown) =>

    client<unknown>('/clientes', { method: 'POST', body: data });



export const updateCliente = (id: string, data: unknown) =>

    client<unknown>(`/clientes/${id}`, { method: 'PUT', body: data });



export const deleteCliente = (id: string) =>

    client(`/clientes/${id}`, { method: 'DELETE' });



export const getClienteByNit = async (nit: string): Promise<any | null> => {

    const cleanNit = nit.trim();

    if (!cleanNit) return null;

    try {

        return await client<any | null>(`/clientes/by-nit/${encodeURIComponent(cleanNit)}`);

    } catch {

        return null;

    }

};

export interface CheckHomonimoResponse {
    es_homonimo: boolean;
    homonimo_count: number;
    homonimo_nombres: string[];
    duplicado_nit?: string | null;
    duplicado_telefono?: string | null;
    duplicado_email?: string | null;
}

export const checkHomonimoCliente = async (params: {
    nombre?: string;
    nit_ci?: string;
    telefono?: string;
    email?: string;
    exclude_id?: string;
}): Promise<CheckHomonimoResponse> => {
    const q = new URLSearchParams();
    if (params.nombre) q.set('nombre', params.nombre);
    if (params.nit_ci) q.set('nit_ci', params.nit_ci);
    if (params.telefono) q.set('telefono', params.telefono);
    if (params.email) q.set('email', params.email);
    if (params.exclude_id) q.set('exclude_id', params.exclude_id);
    return await client<CheckHomonimoResponse>(`/clientes/check-homonimo?${q.toString()}`);
};



// ── Listas de Precios ─────────────────────────────────────────────────────

export const getSesionesCaja = () => client<unknown[]>(`/caja/sesiones`);

export const getSesionesAbiertas = () => client<unknown[]>(`/caja/sesiones/abiertas`);

export const getSesionActiva = () => client<unknown>(`/caja/sesion/activa`);

export const getListasPrecios = () => client<unknown[]>('/listas-precios');

export const createListaPrecio = (data: unknown) => client<unknown>('/listas-precios', { method: 'POST', body: data });

export const updateListaPrecio = (id: string, data: unknown) => client<unknown>(`/listas-precios/${id}`, { method: 'PUT', body: data });

export const deleteListaPrecio = (id: string) => client(`/listas-precios/${id}`, { method: 'DELETE' });



export const getListaPreciosItems = (lista_id: string) => client<unknown[]>(`/listas-precios/${lista_id}/items`);

export const addListaPrecioItem = (lista_id: string, data: unknown) => client<unknown>(`/listas-precios/${lista_id}/items`, { method: 'POST', body: data });

export const updateListaPrecioItem = (lista_id: string, item_id: string, data: unknown) => client<unknown>(`/listas-precios/${lista_id}/items/${item_id}`, { method: 'PUT', body: data });

export const deleteListaPrecioItem = (lista_id: string, item_id: string) => client(`/listas-precios/${lista_id}/items/${item_id}`, { method: 'DELETE' });



// ── Gestión de Créditos ───────────────────────────────────────────────────

export const getCreditosResumen = () => {
    return client<{
        total_cartera_por_cobrar: number;
        total_cuentas: number;
        total_cuentas_morosas: number;
        total_cuentas_al_dia: number;
        total_abonado_hoy: number;
    }>('/creditos/resumen');
};

export const verificarClienteSimilar = (data: { nombre: string; nit_ci?: string; telefono?: string }) => {
    return client<Array<{
        cliente_id: string;
        nombre: string;
        nit_ci?: string;
        telefono?: string;
        score_similitud: number;
        tiene_cuenta_credito: boolean;
        saldo_pendiente: number;
    }>>('/creditos/verificar-similar', { method: 'POST', body: data });
};

export const crearCuentaCredito = (data: {
    cliente_id?: string;
    nombre?: string;
    nit_ci?: string;
    telefono?: string;
    limite_credito?: number;
    confirmar_similar?: boolean;
}) => {
    return client<{
        message: string;
        cuenta_id: string;
        cliente_id?: string;
        saldo_total: number;
    }>('/creditos/cuentas', { method: 'POST', body: data });
};

export const getCuentasCredito = (q?: string, estado?: string, page: number = 1, limit: number = 50) => {

    const params = new URLSearchParams({ page: String(page), limit: String(limit) });

    if (q) params.set('q', q);

    if (estado) params.set('estado', estado);

    const qs = params.toString();

    return client<unknown>(`/creditos${qs ? '?' + qs : ''}`);

};



export const getDeudasPorCuenta = (cuenta_id: string, estado?: string) => {

    const params = new URLSearchParams();

    if (estado) params.set('estado', estado);

    const qs = params.toString();

    return client<unknown[]>(`/creditos/${cuenta_id}/deudas${qs ? '?' + qs : ''}`);

};



export const getTransaccionesCuenta = (cuenta_id: string) => {

    return client<unknown[]>(`/creditos/${cuenta_id}/transacciones`);

};



export const registrarAbonosMultiple = (cuenta_id: string, data: { pagos: unknown[], deuda_id?: string, notas?: string }) => {

    return client<unknown>(`/creditos/${cuenta_id}/abonos`, { method: 'POST', body: data });

};



export const anularAbono = (cuenta_id: string, transaccion_id: string, motivo: string) => {

    const params = new URLSearchParams({ motivo });

    return client<unknown>(`/creditos/${cuenta_id}/transacciones/${transaccion_id}/anular?${params.toString()}`, { method: 'POST' });

};



// ── Logística B2B y Mermas ────────────────────────────────────────────────

export const crearMermaReclamo = (sucursal_id: string, supermercado_id: string, data: { items: unknown[], notas?: string }) => {

    const params = new URLSearchParams({ sucursal_id, supermercado_id });

    return client<unknown>(`/b2b/mermas?${params.toString()}`, { method: 'POST', body: data });

};



export const getMermasReclamos = (page: number = 1, limit: number = 50, estado?: string, sucursal_id?: string) => {

    const params = new URLSearchParams({ page: String(page), limit: String(limit) });

    if (estado) params.set('estado', estado);

    if (sucursal_id) params.set('sucursal_id', sucursal_id);

    return client<unknown>(`/b2b/mermas?${params.toString()}`);

};



export const compensarMermaReclamo = (merma_id: string) => {

    return client<unknown>(`/b2b/mermas/${merma_id}/compensar`, { method: 'POST' });

};



// ── Estadísticas de Productos ────────────────────────────────────────────

export interface ProductStatsRequest {

    producto_ids: string[];

    start_date: string;

    end_date: string;

    intervalo: 'dia' | 'semana' | 'mes';

    sucursal_id?: string;

}



export const getProductStatsReport = (data: ProductStatsRequest) => {

    return client<unknown[]>(`/reports/product-stats`, { method: 'POST', body: data });

};



export const getPurchasesByClient = (startDate: string, endDate: string, sucursalId?: string) => {

    const params = new URLSearchParams({ start_date: startDate, end_date: endDate });

    if (sucursalId && sucursalId !== 'all') params.append('sucursal_id', sucursalId);

    return client<{

        resumen: {

            total_comprado: number;

            clientes_unicos: number;

            total_transacciones: number;

            ticket_promedio_general: number;

            por_metodo: { EFECTIVO: number; QR: number; TARJETA: number; TRANSFERENCIA: number; CREDITO: number };

        };

        por_cliente: {

            nit: string | null;

            razon_social: string;

            telefono: string | null;

            cantidad_compras: number;

            total_comprado: number;

            ticket_promedio: number;

            efectivo: number;

            qr: number;

            tarjeta: number;

            transferencia: number;

            credito: number;

            metodo_preferido: string;

        }[];

        filtros: { start_date: string; end_date: string; sucursal_id: string };

    }>(`/reports/purchases-by-client?${params.toString()}`);

};



// ─── Dark Kitchen & Meal Plans ─────────────────────────────────────────────



import type {

    Recipe, RecipeCreate, MealPlanTemplate, MealPlanTemplateCreate,

    ClientMealPlan, MealSchedule, MealScheduleStatus

} from './types';



// Recipes CRUD

export const getRecipes = () => client<Recipe[]>('/recipes');

export const getRecipeById = (id: string) => client<Recipe>(`/recipes/${id}`);

export const createRecipe = (data: RecipeCreate) => client<Recipe>('/recipes', { method: 'POST', body: data });

export const updateRecipe = (id: string, data: Partial<RecipeCreate>) => client<Recipe>(`/recipes/${id}`, { method: 'PUT', body: data });

export const deleteRecipe = (id: string) => client<{message: string}>(`/recipes/${id}`, { method: 'DELETE' });



// Meal Plan Templates CRUD

export const getMealPlanTemplates = () => client<MealPlanTemplate[]>('/meal-plans/templates');

export const createMealPlanTemplate = (data: MealPlanTemplateCreate) => client<MealPlanTemplate>('/meal-plans/templates', { method: 'POST', body: data });

export const updateMealPlanTemplate = (id: string, data: Partial<MealPlanTemplateCreate>) => client<MealPlanTemplate>(`/meal-plans/templates/${id}`, { method: 'PUT', body: data });

export const deleteMealPlanTemplate = (id: string) => client<{message: string}>(`/meal-plans/templates/${id}`, { method: 'DELETE' });



// Client Plan Assignments

export const getClientMealPlans = (clienteId: string) => client<ClientMealPlan[]>(`/clientes/${clienteId}/meal-plans`);

export const assignPlanToClient = (clienteId: string, templateId: string, fechaInicio?: string) => 

    client<ClientMealPlan>(`/clientes/${clienteId}/meal-plans`, { 

        method: 'POST', 

        body: { template_id: templateId, fecha_inicio: fechaInicio } 

    });



// Production Schedules

export const getDailyProductionReport = (fecha: string) => 

    client<{schedules_count: number; ingredients: unknown[]}>(`/production/daily-report?fecha=${fecha}`);



export const getMealSchedules = (params: { cliente_id?: string; fecha_programada?: string; estado?: string; parent_id?: string }) => {

    const qParams = new URLSearchParams();

    if (params.cliente_id) qParams.set('cliente_id', params.cliente_id);

    if (params.fecha_programada) qParams.set('fecha_programada', params.fecha_programada);

    if (params.parent_id) qParams.set('parent_id', params.parent_id); // Compatibility / just in case

    if (params.estado) qParams.set('estado', params.estado);

    const qs = qParams.toString();

    return client<MealSchedule[]>(`/production/schedules${qs ? '?' + qs : ''}`);

};



export const createMealSchedule = (data: { cliente_id: string; client_meal_plan_id: string; fecha_programada: string; recetas_ids: string[] }) =>

    client<MealSchedule>('/production/schedules', { method: 'POST', body: data });



export const updateMealSchedule = (id: string, data: { recetas_ids?: string[]; estado?: MealScheduleStatus; motivo_postergacion?: string }) =>

    client<MealSchedule>(`/production/schedules/${id}`, { method: 'PUT', body: data });

export const markScheduleAsDelivered = (id: string) =>

    client<MealSchedule>(`/production/schedules/${id}/deliver`, { method: 'POST' });



// ─── Proveedores ──────────────────────────────────────────────────────────

import type { Proveedor } from './types';



export const getProveedores = (page: number = 1, limit: number = 50, q: string = '') => {

    const skip = (page - 1) * limit;

    let url = `/proveedores?skip=${skip}&limit=${limit}`;

    if (q) url += `&q=${encodeURIComponent(q)}`;

    return client<Proveedor[]>(url);

};



export const getProveedorById = (id: string) => 

    client<Proveedor>(`/proveedores/${id}`);



export const createProveedor = (data: Partial<Proveedor>) => 

    client<Proveedor>('/proveedores', { method: 'POST', body: data });



export const updateProveedor = (id: string, data: Partial<Proveedor>) => 

    client<Proveedor>(`/proveedores/${id}`, { method: 'PUT', body: data });



export const deleteProveedor = (id: string) => 

    client<{ message: string }>(`/proveedores/${id}`, { method: 'DELETE' });



// ─── SAAS STAFF (SuperAdmin Collaborators) ──────────────────────────────────

export const getSaasStaff = () => client<any[]>('/saas-staff/');

export const inviteSaasStaff = (data: { email: string; full_name?: string }) =>
    client<{ email_sent: boolean; message: string }>('/saas-staff/invite', { method: 'POST', body: data, handlesUserError: true });

export const updateSaasStaff = (id: string, data: any) => client<any>(`/saas-staff/${id}`, { method: 'PUT', body: data });

export const deleteSaasStaff = (id: string) => client<{ message: string }>(`/saas-staff/${id}`, { method: 'DELETE' });

export const changePassword = (data: { current_password: string; new_password: string }) => client<{ message: string }>('/auth/change-password', { method: 'POST', body: data });

export const requestAccountActivation = (data: { email: string; full_name: string; business_name?: string }) =>
    client<{ status: string; message: string; email: string }>('/auth/request-activation', { method: 'POST', body: data });

export const verifyActivationToken = (token: string) =>
    client<{ valid: boolean; email: string; full_name: string; business_name: string }>(`/auth/verify-activation-token?token=${encodeURIComponent(token)}`);

export const completeAccountActivation = (data: { token: string; password: string; password_confirm: string }) =>
    client<{ status: string; message: string; access_token: string; token_type: string; role: string; username: string; email: string }>('/auth/complete-activation', { method: 'POST', body: data });

export const updateMyProfile = (data: { full_name?: string; avatar_url?: string }) => client<{ message: string; user: any }>('/users/me/profile', { method: 'PUT', body: data });



// ─── COMPRAS (Purchase Orders & Receptions) ─────────────────────────────────

export const createPurchaseOrder = (data: any) => client<any>('/compras/orders', { method: 'POST', body: data });

export const getPurchaseOrders = (sucursalId: string) => client<any[]>(`/compras/orders/${sucursalId}`);

export const getPurchaseOrder = (sucursalId: string, orderId: string) => client<any>(`/compras/orders/detail/${sucursalId}/${orderId}`);

export const updatePurchaseOrderStatus = (sucursalId: string, orderId: string, status: string) => client<any>(`/compras/orders/${sucursalId}/${orderId}/status`, { method: 'PUT', body: { estado: status } });



export const createPurchaseReception = (data: any) => client<any>('/compras/receptions', { method: 'POST', body: data });

export const getPurchaseReceptions = (sucursalId: string) => client<any[]>(`/compras/receptions/${sucursalId}`);
export const updateSaleDate = (saleId: string, nueva_fecha: string) => client<any>(`/sales/${saleId}/fecha`, { method: 'PATCH', body: { nueva_fecha: new Date(nueva_fecha).toISOString() } });

export interface DashboardMatrizMetrics {
    ventas_hoy: number;
    transacciones_ventas: number;
    transacciones_compras: number;
    anulaciones_hoy: number;
    personal_activo: { id: string; nombre: string; ventas_hoy: number; transacciones: number }[];
    productos_mas_vendidos: { producto_id: string; nombre: string; cantidad: number; ingresos: number }[];
    grafico_mensual: { mes: string; mes_index: number; ventas_totales: number; margen_distribuidor: number; margen_cliente: number }[];
    grafico_diario: { dia: number; ventas_totales: number; margen_distribuidor: number; margen_cliente: number }[];
    mes_actual: number;
    dia_actual: number;
}

export const getDashboardMatriz = (sucursal_id?: string) => {
    const url = sucursal_id && sucursal_id !== 'all' ? `/dashboard-matriz?sucursal_id=${sucursal_id}` : '/dashboard-matriz';
    return client<DashboardMatrizMetrics>(url);
};

export async function exportInventarioExcel(): Promise<void> {
    const token = useAuthStore.getState().token;
    if (!token) throw new Error("No token");
    
    const response = await fetch(`${BASE_URL}/inventario/exportar-excel`, {
        headers: {
            'Authorization': `Bearer ${token}`
        }
    });

    if (!response.ok) throw new Error("Error al exportar");
    
    const blob = await response.blob();
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `Inventario_Completo_${new Date().getTime()}.xlsx`;
    document.body.appendChild(a);
    a.click();
    window.URL.revokeObjectURL(url);
    document.body.removeChild(a);
}


// ═══════════════════════════════════════════════════════════════════════════
// Cotizaciones / Presupuestos B2B
// ═══════════════════════════════════════════════════════════════════════════

export interface CotizacionItemPayload {
    producto_id: string;
    descripcion?: string;
    codigo_corto?: string;
    cantidad: number;
    precio_unitario: number;
    descuento_unitario?: number;
    subtotal?: number;
}

export interface CotizacionClientePayload {
    cliente_id?: string;
    nombre_razon_social: string;
    nit_ci?: string;
    telefono?: string;
    email?: string;
    direccion?: string;
}

export interface CotizacionPayload {
    sucursal_id: string;
    almacen_id?: string;
    cliente: CotizacionClientePayload;
    items: CotizacionItemPayload[];
    validez_dias?: number;
    notas?: string;
    condiciones_comerciales?: string;
}

export const getCotizaciones = (sucursal_id?: string, estado?: string, search?: string) => {
    const params = new URLSearchParams();
    if (sucursal_id && sucursal_id !== 'ALL') params.append('sucursal_id', sucursal_id);
    if (estado) params.append('estado', estado);
    if (search) params.append('search', search);
    return client<any[]>(`/cotizaciones?${params.toString()}`);
};

export const getCotizacion = (id: string) => client<any>(`/cotizaciones/${id}`);

export const createCotizacion = (data: CotizacionPayload) =>
    client<any>('/cotizaciones', {
        method: 'POST',
        body: data
    });

export const cambiarEstadoCotizacion = (id: string, nuevoEstado: string) =>
    client<any>(`/cotizaciones/${id}/estado?nuevo_estado=${nuevoEstado}`, {
        method: 'PUT'
    });

export const convertirCotizacionAVenta = (id: string, metodoPago: string = 'EFECTIVO') =>
    client<{ message: string, sale_id: string, cotizacion_id: string, numero_cotizacion: string }>(`/cotizaciones/${id}/convertir-a-venta`, {
        method: 'POST',
        body: { metodo_pago: metodoPago }
    });

export const getLoginBranding = async (slug?: string): Promise<LoginBrandingResponse> => {
    const query = slug ? `?slug=${encodeURIComponent(slug)}` : '';
    return client<LoginBrandingResponse>(`/auth/login-branding${query}`);
};


// ── WhatsApp App API (Odoo Style) ──────────────────────────────
import type { 
    WhatsAppAccountStatus, 
    WhatsAppTemplate, 
    WhatsAppLog, 
    WhatsAppSendPayload,
    PremioMomentosTaboada,
    CanjeMomentosTaboada,
    ClienteSellosResponse,
    MetricasMomentosTaboada,
    CajaChicaTaboadaResponse,
    PromocionCajeroResponse,
    AfiliarTarjetaResponse,
    GoogleWalletPassResponse,
    EnviarWhatsAppWalletResponse,
    MovimientoStockPremio,
    ResumenLogisticoPremios,
    EstadoCampanaTaboada
} from './types';

export const getWhatsAppStatus = (): Promise<WhatsAppAccountStatus> =>
    client<WhatsAppAccountStatus>('/whatsapp/status');

export const updateWhatsAppConfig = (data: Partial<WhatsAppAccountStatus>): Promise<WhatsAppAccountStatus> =>
    client<WhatsAppAccountStatus>('/whatsapp/config', {
        method: 'POST',
        body: data,
    });

export const getWhatsAppTemplates = (): Promise<WhatsAppTemplate[]> =>
    client<WhatsAppTemplate[]>('/whatsapp/templates');

export const createWhatsAppTemplate = (data: Omit<WhatsAppTemplate, 'id' | '_id' | 'created_at'>): Promise<WhatsAppTemplate> =>
    client<WhatsAppTemplate>('/whatsapp/templates', {
        method: 'POST',
        body: data,
    });

export const updateWhatsAppTemplate = (id: string, data: Partial<WhatsAppTemplate>): Promise<WhatsAppTemplate> =>
    client<WhatsAppTemplate>(`/whatsapp/templates/${id}`, {
        method: 'PUT',
        body: data,
    });

export const deleteWhatsAppTemplate = (id: string): Promise<{ status: string }> =>
    client<{ status: string }>(`/whatsapp/templates/${id}`, {
        method: 'DELETE',
    });

export const sendWhatsAppCustomMessage = (payload: WhatsAppSendPayload): Promise<{ success: boolean; log_id: string; phone: string }> =>
    client<{ success: boolean; log_id: string; phone: string }>('/whatsapp/send', {
        method: 'POST',
        body: payload,
    });

export const getWhatsAppLogs = (page: number = 1, limit: number = 30, origen?: string, estado?: string): Promise<{ items: WhatsAppLog[]; total: number; page: number; pages: number }> => {
    const params = new URLSearchParams({ page: String(page), limit: String(limit) });
    if (origen) params.append('origen', origen);
    if (estado) params.append('estado', estado);
    return client<{ items: WhatsAppLog[]; total: number; page: number; pages: number }>(`/whatsapp/logs?${params.toString()}`);
};

// ── Momentos Taboada (Campaña de Fidelización Exclusiva) ────────
export const getMomentosTaboadaPremios = (): Promise<PremioMomentosTaboada[]> =>
    client<PremioMomentosTaboada[]>('/momentos-taboada/premios');

export const createMomentosTaboadaPremio = (data: {
    nombre: string;
    descripcion?: string;
    sellos_requeridos: number;
    copago_bs: number;
    imagen_url?: string;
    codigo?: string;
    stock_por_sucursal?: Record<string, number>;
}): Promise<PremioMomentosTaboada> =>
    client<PremioMomentosTaboada>('/momentos-taboada/premios', {
        method: 'POST',
        body: data,
    });

export const updateMomentosTaboadaPremio = (
    premioId: string,
    data: Partial<{
        nombre: string;
        descripcion: string;
        sellos_requeridos: number;
        copago_bs: number;
        imagen_url: string;
        codigo: string;
        stock_por_sucursal: Record<string, number>;
        is_active: boolean;
    }>
): Promise<PremioMomentosTaboada> =>
    client<PremioMomentosTaboada>(`/momentos-taboada/premios/${premioId}`, {
        method: 'PUT',
        body: data,
    });

export const deleteMomentosTaboadaPremio = (premioId: string): Promise<{ ok: boolean; message: string }> =>
    client<{ ok: boolean; message: string }>(`/momentos-taboada/premios/${premioId}`, {
        method: 'DELETE',
    });

export const updateMomentosTaboadaStock = (premioId: string, sucursalId: string, nuevoStock: number): Promise<PremioMomentosTaboada> =>
    client<PremioMomentosTaboada>(`/momentos-taboada/premios/${premioId}/stock`, {
        method: 'PUT',
        body: { sucursal_id: sucursalId, nuevo_stock: nuevoStock },
    });

export const getMomentosTaboadaClienteSellos = (query: string): Promise<ClienteSellosResponse> =>
    client<ClienteSellosResponse>(`/momentos-taboada/cliente-sellos?query=${encodeURIComponent(query)}`);

export const registrarMomentosTaboadaCanje = (data: {
    premio_id: string;
    sucursal_id: string;
    cliente_telefono: string;
    cliente_nombre?: string;
    metodo_pago?: string;
    notas?: string;
}): Promise<{ status: string; message: string; canje_id: string; sellos_descontados: number; sellos_restantes: number; copago_recaudado_bs: number }> =>
    client('/momentos-taboada/canjes', {
        method: 'POST',
        body: data,
    });

export const getMomentosTaboadaCanjes = (): Promise<CanjeMomentosTaboada[]> =>
    client<CanjeMomentosTaboada[]>('/momentos-taboada/canjes');

export const getMomentosTaboadaMetricas = (): Promise<MetricasMomentosTaboada> =>
    client<MetricasMomentosTaboada>('/momentos-taboada/metricas');

export const getMomentosTaboadaCajaChica = (sucursalId?: string): Promise<CajaChicaTaboadaResponse> => {
    const q = sucursalId ? `?sucursal_id=${encodeURIComponent(sucursalId)}` : '';
    return client<CajaChicaTaboadaResponse>(`/momentos-taboada/caja-chica${q}`);
};

export const getMomentosTaboadaParticipantes = (
    sucursalId?: string,
    search?: string
): Promise<PromocionCajeroResponse> => {
    const params = new URLSearchParams();
    if (sucursalId && sucursalId !== 'TODAS') params.append('sucursal_id', sucursalId);
    if (search && search.trim()) params.append('search', search.trim());
    const qs = params.toString() ? `?${params.toString()}` : '';
    return client<PromocionCajeroResponse>(`/momentos-taboada/participantes${qs}`);
};

export const afiliarTarjetaTaboada = (
    telefono: string,
    nombre?: string
): Promise<AfiliarTarjetaResponse> => {
    return client<AfiliarTarjetaResponse>('/momentos-taboada/afiliar-tarjeta', {
        method: 'POST',
        body: { telefono, nombre },
    });
};

export const generarPaseGoogleWallet = (data: {
    telefono?: string;
    numero_tarjeta?: string;
    cliente_id?: string;
    nombre?: string;
}): Promise<GoogleWalletPassResponse> => {
    return client<GoogleWalletPassResponse>('/momentos-taboada/google-wallet/generar-pase', {
        method: 'POST',
        body: data,
    });
};

export const enviarPaseGoogleWalletWhatsApp = (data: {
    telefono: string;
    save_url: string;
    short_url?: string;
    cliente_nombre: string;
    numero_tarjeta: string;
}): Promise<EnviarWhatsAppWalletResponse> => {
    return client<EnviarWhatsAppWalletResponse>('/momentos-taboada/google-wallet/enviar-whatsapp', {
        method: 'POST',
        body: data,
    });
};

export const surtirMomentosTaboadaStock = (
    premioId: string,
    sucursalId: string,
    cantidad: number,
    motivo?: string
): Promise<{ status: string; message: string; nuevo_stock: number }> => {
    return client(`/momentos-taboada/premios/${premioId}/surtir`, {
        method: 'POST',
        body: { sucursal_id: sucursalId, cantidad, motivo },
    });
};

export const trasladarMomentosTaboadaStock = (
    premioId: string,
    sucursalOrigenId: string,
    sucursalDestinoId: string,
    cantidad: number,
    motivo?: string
): Promise<{ status: string; message: string; stock_origen_restante: number; stock_destino_nuevo: number }> => {
    return client(`/momentos-taboada/premios/${premioId}/trasladar`, {
        method: 'POST',
        body: {
            sucursal_origen_id: sucursalOrigenId,
            sucursal_destino_id: sucursalDestinoId,
            cantidad,
            motivo,
        },
    });
};

export const getMomentosTaboadaMovimientosStock = (
    premioId?: string,
    sucursalId?: string
): Promise<MovimientoStockPremio[]> => {
    const params = new URLSearchParams();
    if (premioId) params.append('premio_id', premioId);
    if (sucursalId && sucursalId !== 'TODAS') params.append('sucursal_id', sucursalId);
    const qs = params.toString() ? `?${params.toString()}` : '';
    return client<MovimientoStockPremio[]>(`/momentos-taboada/premios/movimientos-stock${qs}`);
};

export const getMomentosTaboadaResumenLogistico = (): Promise<ResumenLogisticoPremios> => {
    return client<ResumenLogisticoPremios>('/momentos-taboada/premios/resumen-logistico');
};

export const registrarEgresoMomentosTaboadaCajaChica = (data: {
    sucursal_id: string;
    monto: number;
    metodo_pago?: string;
    descripcion: string;
}): Promise<{ status: string; message: string }> => {
    return client('/momentos-taboada/caja-chica/egreso', {
        method: 'POST',
        body: data,
    });
};

export const getMomentosTaboadaEstadoCampana = (): Promise<EstadoCampanaTaboada> => {
    return client<EstadoCampanaTaboada>('/momentos-taboada/estado-campana');
};

export const toggleMomentosTaboadaCampana = (data: {
    activa: boolean;
    mensaje_inactivo?: string;
}): Promise<{ status: string; activa: boolean; message: string }> => {
    return client('/momentos-taboada/activacion', {
        method: 'PUT',
        body: data,
    });
};

// ─── Recordatorios e Incidencias ──────────────────────────────────────────

export const getRecordatorios = (params?: {
    sucursal_id?: string;
    categoria?: string;
    prioridad?: string;
    estado?: string;
    search?: string;
    limit?: number;
    skip?: number;
}): Promise<Recordatorio[]> => {
    const searchParams = new URLSearchParams();
    if (params?.sucursal_id && params.sucursal_id !== 'TODAS') {
        searchParams.append('sucursal_id', params.sucursal_id);
    }
    if (params?.categoria && params.categoria !== 'Todas') {
        searchParams.append('categoria', params.categoria);
    }
    if (params?.prioridad && params.prioridad !== 'TODAS') {
        searchParams.append('prioridad', params.prioridad);
    }
    if (params?.estado && params.estado !== 'TODOS') {
        searchParams.append('estado', params.estado);
    }
    if (params?.search && params.search.trim()) {
        searchParams.append('search', params.search.trim());
    }
    if (params?.limit) searchParams.append('limit', String(params.limit));
    if (params?.skip) searchParams.append('skip', String(params.skip));

    const qs = searchParams.toString() ? `?${searchParams.toString()}` : '';
    return client<Recordatorio[]>(`/recordatorios${qs}`);
};

export const getRecordatorioKPIs = (sucursal_id?: string): Promise<RecordatorioKPIs> => {
    const qs = sucursal_id && sucursal_id !== 'TODAS' ? `?sucursal_id=${encodeURIComponent(sucursal_id)}` : '';
    return client<RecordatorioKPIs>(`/recordatorios/kpis${qs}`);
};

export const getRecordatorioCategorias = (): Promise<string[]> => {
    return client<string[]>('/recordatorios/categorias');
};

export const createRecordatorioCategoria = (
    data: CategoriaRecordatorioCreatePayload
): Promise<CategoriaRecordatorio> => {
    return client<CategoriaRecordatorio>('/recordatorios/categorias', {
        method: 'POST',
        body: data,
    });
};

export const createRecordatorio = (data: RecordatorioCreatePayload): Promise<Recordatorio> => {
    return client<Recordatorio>('/recordatorios', {
        method: 'POST',
        body: data,
    });
};

export const getRecordatorioById = (id: string): Promise<Recordatorio> => {
    return client<Recordatorio>(`/recordatorios/${id}`);
};

export const updateRecordatorio = (
    id: string,
    data: RecordatorioUpdatePayload
): Promise<Recordatorio> => {
    return client<Recordatorio>(`/recordatorios/${id}`, {
        method: 'PUT',
        body: data,
    });
};

export const changeRecordatorioEstado = (
    id: string,
    data: RecordatorioEstadoPayload
): Promise<Recordatorio> => {
    return client<Recordatorio>(`/recordatorios/${id}/estado`, {
        method: 'PATCH',
        body: data,
    });
};

export const deleteRecordatorio = (id: string): Promise<{ ok: boolean; message: string }> => {
    return client<{ ok: boolean; message: string }>(`/recordatorios/${id}`, {
        method: 'DELETE',
    });
};
