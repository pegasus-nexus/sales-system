import React, { useEffect, lazy, Suspense } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Lock } from 'lucide-react';
import Layout from './components/Layout';
import SaasWorkspaceLayout from './components/saas/SaasWorkspaceLayout';

const LoginPage = lazy(() => import('./pages/LoginPage'));
const SetupPasswordPage = lazy(() => import('./pages/SetupPasswordPage'));
const ActivateAccountPage = lazy(() => import('./pages/ActivateAccountPage'));
const RegisterRequestPage = lazy(() => import('./pages/RegisterRequestPage'));
const TenantsAdminPage = lazy(() => import('./pages/TenantsAdminPage'));
const PlanesAdminPage = lazy(() => import('./pages/PlanesAdminPage'));
const SystemHealthPage = lazy(() => import('./pages/SystemHealthPage'));
const AdminDashboardPage = lazy(() => import('./pages/AdminDashboardPage'));
const SaasCollaboratorsPage = lazy(() => import('./pages/SaasCollaboratorsPage'));
const SaasAppsLauncher = lazy(() => import('./components/saas/SaasAppsLauncher'));
const TenantDashboard = lazy(() => import('./pages/TenantDashboard'));
const SucursalesPage = lazy(() => import('./pages/SucursalesPage'));
const CatalogoPage = lazy(() => import('./pages/CatalogoPage'));
const InventarioPage = lazy(() => import('./pages/InventarioPage'));
const InventarioTrasladosPage = lazy(() => import('./pages/InventarioTrasladosPage'));
const ControlInventarioPage = lazy(() => import('./pages/ControlInventarioPage'));
const PedidosPage = lazy(() => import('./pages/PedidosPage'));
const POSPage = lazy(() => import('./pages/POSPage'));
const CajaPage = lazy(() => import('./pages/CajaPage'));
const CategoriesPage = lazy(() => import('./pages/CategoriesPage'));
const CatalogoWebPage = lazy(() => import('./pages/CatalogoWebPage'));
const PublicCatalogoPage = lazy(() => import('./pages/PublicCatalogoPage'));
const CatalogoAuthPage = lazy(() => import('./pages/CatalogoAuthPage'));
const CatalogoAdminPage = lazy(() => import('./pages/CatalogoAdminPage'));
const WebConfigPage = lazy(() => import('./pages/WebConfigPage'));
const PremiosWebPage = lazy(() => import('./pages/PremiosWebPage'));
const UsersPage = lazy(() => import('./pages/UsersPage'));
const DescuentosPage = lazy(() => import('./pages/DescuentosPage'));
const DashboardSucursal = lazy(() => import('./pages/DashboardSucursal'));
const VentasPage = lazy(() => import('./pages/VentasPage'));
const CotizacionesPage = lazy(() => import('./pages/CotizacionesPage'));
const ControlQRPage = lazy(() => import('./pages/ControlQRPage'));
const PriceRequestsPage = lazy(() => import('./pages/PriceRequestsPage'));
const ReportsPage = lazy(() => import('./pages/ReportsPage'));
const ClientesPage = lazy(() => import('./pages/ClientesPage'));
const ProveedoresPage = lazy(() => import('./pages/ProveedoresPage'));
const CreditosPage = lazy(() => import('./pages/CreditosPage'));
const RecipesPage = lazy(() => import('./pages/RecipesPage'));
const MealPlansPage = lazy(() => import('./pages/MealPlansPage'));
const ProductionCalendarPage = lazy(() => import('./pages/ProductionCalendarPage'));
const ReclamosFabrica = lazy(() => import('./pages/b2b/ReclamosFabrica'));
const ComunidadPage = lazy(() => import('./pages/ComunidadPage'));
const ConfiguracionPage = lazy(() => import('./pages/ConfiguracionPage'));
const AuditLogsPage = lazy(() => import('./pages/AuditLogsPage'));
const PedidosCompraPage = lazy(() => import('./pages/PedidosCompraPage'));
const IngresoMercaderiaPage = lazy(() => import('./pages/IngresoMercaderiaPage'));
const IngresoHistoricoPage = lazy(() => import('./pages/IngresoHistoricoPage'));
const RecepcionesCompraPage = lazy(() => import('./pages/RecepcionesCompraPage'));
const CuentasPorPagarPage = lazy(() => import('./pages/CuentasPorPagarPage'));
const ContabilidadPage = lazy(() => import('./pages/ContabilidadPage'));
const CalculadoraMargenesPage = lazy(() => import('./pages/CalculadoraMargenesPage'));
const WhatsAppPage = lazy(() => import('./pages/WhatsAppPage'));
const MarketingStudioPage = lazy(() => import('./pages/MarketingStudioPage'));
const MomentosTaboadaPage = lazy(() => import('./pages/MomentosTaboadaPage'));
import { RequireCustomModule } from './components/RequireCustomModule';
import { MODULO_MOMENTOS_TABOADA } from './utils/tenantModules';
const RecordatoriosPage = lazy(() => import('./pages/RecordatoriosPage'));
const BranchAppsLauncher = lazy(() => import('./components/branch/BranchAppsLauncher').then(m => ({ default: m.BranchAppsLauncher })));
const MatrizAppsLauncher = lazy(() => import('./components/matriz/MatrizAppsLauncher').then(m => ({ default: m.MatrizAppsLauncher })));

const AppsLauncherDispatcher: React.FC = () => {
  const { role } = useAuthStore();
  if (['ADMIN_MATRIZ', 'ADMIN'].includes(role ?? '')) {
    return <MatrizAppsLauncher />;
  }
  return <BranchAppsLauncher />;
};
import { useAuthStore } from './store/authStore';
import { getMyFeatures, getMyTenant, getMe } from './api/api';
import { Toaster } from 'sonner';
import { ErrorModalProvider, useErrorModal } from './components/ErrorModal';
import { ConfirmProvider } from './components/ConfirmModal';

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 30_000 } },
});

/**
 * Bridges the imperative window CustomEvent from client.ts
 * into the React ErrorModal context — keeping concerns separated.
 */
function ErrorEventBridge() {
  const { showError } = useErrorModal();
  useEffect(() => {
    const handler = (e: Event) => {
      const { message, statusCode, retryFn } = (e as CustomEvent).detail;
      showError(message, { statusCode, retryFn });
    };
    window.addEventListener('api:critical-error', handler);
    return () => window.removeEventListener('api:critical-error', handler);
  }, [showError]);
  return null;
}

/**
 * Carga los feature flags del tenant al iniciar la app (si hay sesión activa).
 * Se ejecuta una sola vez por sesión, persistido en el store.
 */
function FeaturesFetcher() {
  const { isAuthenticated, setFeatures, features, setTenantSettings, setPlanExpiresAt, user } = useAuthStore();

  useEffect(() => {
    if (!isAuthenticated() || !user) return;
    
    // Evitar llamadas a /tenants/me si es SUPERADMIN SaaS sin tenant
    if (!user.tenant_id && (user.role === 'SUPERADMIN' || user.role === 'SUPERADMIN_STAFF')) {
        return;
    }

    if (features.length === 0) {
      getMyFeatures()
        .then(res => setFeatures(res.features, res.plan_name, res.rubro, res.modulos_activos))
        .catch(() => {});
    }

    // Siempre refrescar settings y usuario al iniciar
    getMyTenant()
      .then(tenant => {
          if (tenant.settings) {
              setTenantSettings(tenant.settings);
              if (tenant.settings.brand_color) {
                  document.documentElement.style.setProperty('--brand-color', tenant.settings.brand_color);
              }
          }
          if (tenant.plan_expires_at !== undefined) {
              setPlanExpiresAt(tenant.plan_expires_at);
          }
      })
      .catch(() => {});

    getMe()
      .then(freshUser => {
          if (freshUser) {
              useAuthStore.setState({ user: freshUser, role: freshUser.role });
          }
      })
      .catch(() => {});

  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isAuthenticated()]);

  return null;
}

function SoftLockBlocker() {
    const { isAuthenticated, planExpiresAt, role, logout } = useAuthStore();
    if (!isAuthenticated() || role === 'SUPERADMIN' || role === 'SUPERADMIN_STAFF' || !planExpiresAt) return null;

    // Check if expired
    const today = new Date();
    // planExpiresAt is full ISO from backend
    const expiry = new Date(planExpiresAt);
    if (today <= expiry) return null;

    return (
        <div className="fixed inset-0 z-[9999] bg-black/90 backdrop-blur-sm flex flex-col items-center justify-center p-6 text-center">
            <div className="bg-white rounded-[32px] p-10 max-w-md w-full shadow-2xl flex flex-col items-center animate-in zoom-in-95 duration-200">
                <div className="w-24 h-24 bg-red-50 text-red-600 rounded-full flex items-center justify-center mb-6 border-8 border-red-100/50">
                    <Lock size={40} />
                </div>
                <h1 className="text-3xl font-black text-gray-900 mb-3 tracking-tight">Acceso Bloqueado</h1>
                <p className="text-gray-500 mb-8 font-medium leading-relaxed">Tu suscripción ha finalizado el <strong className="text-gray-900">{expiry.toLocaleDateString()}</strong>. Por favor, contacta con tu proveedor para renovar tu plan y recuperar el acceso a tu información.</p>
                <button onClick={() => { logout(); window.location.href = '/login'; }} className="w-full bg-black text-white font-bold py-4 rounded-xl hover:bg-gray-800 transition-colors shadow-lg shadow-black/10">
                    Cerrar Sesión
                </button>
            </div>
        </div>
    );
}

// ─── Route Guard (autenticación + rol) ───────────────────────────────────────
const ProtectedRoute = ({
  children,
  allowedRoles,
  requiredFeature,
  customCondition,
  redirectTo,
}: {
  children: React.ReactNode;
  allowedRoles?: string[];
  requiredFeature?: string;
  customCondition?: boolean;
  redirectTo?: string;
}) => {
  const { isAuthenticated, role, hasFeature } = useAuthStore();

  if (!isAuthenticated()) {
    if (redirectTo) return <Navigate to={redirectTo} replace />;
    if (window.location.pathname.startsWith('/catalogo')) {
      return <Navigate to="/catalogo/auth?mode=login" replace />;
    }
    return <Navigate to="/login" replace />;
  }
  
  if (customCondition === false) return <Navigate to="/" replace />;

  // Aislamiento estricto: Comercio de Catálogo sólo puede acceder a rutas que admitan CATALOGO_MERCHANT
  if (role === 'CATALOGO_MERCHANT') {
    if (!allowedRoles || !allowedRoles.includes('CATALOGO_MERCHANT')) {
      return <Navigate to="/catalogo/admin" replace />;
    }
  }

  if (allowedRoles && role && !allowedRoles.includes(role)) {
    if (role === 'SUPERADMIN' || role === 'SUPERADMIN_STAFF') return <Navigate to="/admin" replace />;
    if (['ADMIN_MATRIZ', 'ADMIN'].includes(role)) return <Navigate to="/dashboard" replace />;
    if (role === 'ADMIN_SUCURSAL') return <Navigate to="/dashboard-sucursal" replace />;
    if (['SUPERVISOR', 'VENDEDOR'].includes(role)) return <Navigate to="/inventario" replace />;
    if (role === 'FACTURADOR') return <Navigate to="/ventas" replace />;
    return <Navigate to="/pos" replace />;
  }

  // Verificar feature flag si se especificó
  if (requiredFeature && !hasFeature(requiredFeature)) {
    // Módulos operativos principales (ventas, caja, inventario, pedidos internos, créditos, control qr) siempre están disponibles para roles autorizados
    if (['VENTAS', 'CAJA', 'INVENTARIO', 'CREDITOS', 'CONTROL_QR', 'PEDIDOS_INTERNOS', 'PEDIDOS'].includes(requiredFeature)) {
      return children;
    }
    return <Navigate to="/" replace />;
  }

  return children;
};

// ─── Role Dispatcher ─────────────────────────────────────────────────────────
const DashboardDispatch = () => {
  const { role } = useAuthStore();
  if (role === 'CATALOGO_MERCHANT') return <Navigate to="/catalogo/admin" replace />;
  if (role === 'SUPERADMIN' || role === 'SUPERADMIN_STAFF') return <Navigate to="/admin" replace />;
  if (['ADMIN_MATRIZ', 'ADMIN'].includes(role ?? '')) return <Navigate to="/dashboard" replace />;
  if (role === 'ADMIN_SUCURSAL') return <Navigate to="/dashboard-sucursal" replace />;
  if (['SUPERVISOR', 'VENDEDOR'].includes(role ?? '')) return <Navigate to="/inventario" replace />;
  if (role === 'FACTURADOR') return <Navigate to="/ventas" replace />;
  return <Navigate to="/pos" replace />;
};

const MATRIZ_ROLES = ['ADMIN_MATRIZ', 'ADMIN', 'SUPERADMIN', 'SUPERADMIN_STAFF'];
const BRANCH_ROLES = ['ADMIN_SUCURSAL', 'ADMIN_MATRIZ', 'ADMIN', 'SUPERADMIN', 'SUPERADMIN_STAFF'];
const MOBILE_MANAGEMENT_ROLES = [...BRANCH_ROLES, 'SUPERVISOR', 'VENDEDOR', 'CAJERO'];
const ALL_STAFF = ['ADMIN_MATRIZ', 'ADMIN_SUCURSAL', 'CAJERO', 'ADMIN', 'USER', 'SUPERADMIN', 'SUPERADMIN_STAFF', 'SUPERVISOR', 'VENDEDOR'];
const STAFF_NO_CAJERO = ['ADMIN_MATRIZ', 'ADMIN_SUCURSAL', 'ADMIN', 'USER', 'SUPERADMIN', 'SUPERADMIN_STAFF', 'SUPERVISOR', 'VENDEDOR'];


function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ErrorModalProvider>
        <ConfirmProvider>
          <ErrorEventBridge />
          <FeaturesFetcher />
          <SoftLockBlocker />
          <Toaster position="top-right" richColors theme="light" />
          <BrowserRouter>
            <Suspense fallback={
              <div className="flex h-screen items-center justify-center bg-[#0a0a0a] text-neutral-400 font-medium">
                Cargando...
              </div>
            }>
              <Routes>
                {/* 1. Ruta de Login fuera del Layout */}
                <Route path="/login" element={<LoginPage />} />
                <Route path="/registro" element={<RegisterRequestPage />} />
                <Route path="/activar-cuenta" element={<ActivateAccountPage />} />
                <Route path="/crear-password" element={<SetupPasswordPage />} />

                {/* Rutas Públicas de Micro-Catálogo Digital y WhatsApp */}
                <Route path="/c/:slug" element={<PublicCatalogoPage />} />
                <Route path="/catalogo/auth" element={<CatalogoAuthPage />} />
                <Route path="/catalogo/login" element={<CatalogoAuthPage />} />
                <Route path="/catalogo/registro" element={<CatalogoAuthPage />} />
                <Route path="/catalogo/admin" element={
                  <ProtectedRoute 
                    allowedRoles={['CATALOGO_MERCHANT', 'ADMIN_MATRIZ', 'ADMIN', 'SUPERADMIN']}
                    redirectTo="/catalogo/auth?mode=login"
                  >
                    <CatalogoAdminPage />
                  </ProtectedRoute>
                } />

                {/* 2. Rutas del SuperAdmin SaaS dentro de SaasWorkspaceLayout */}
                <Route path="/admin/*" element={
                  <ProtectedRoute allowedRoles={['SUPERADMIN', 'SUPERADMIN_STAFF']}>
                    <SaasWorkspaceLayout>
                      <Routes>
                        <Route index element={<SaasAppsLauncher />} />
                        <Route path="dashboard" element={<AdminDashboardPage />} />
                        <Route path="empresas" element={<TenantsAdminPage />} />
                        <Route path="planes" element={<PlanesAdminPage />} />
                        <Route path="health" element={<SystemHealthPage />} />
                        <Route path="monitor" element={<SystemHealthPage />} />
                        <Route path="colaboradores" element={<SaasCollaboratorsPage />} />
                        <Route path="auditoria" element={<AuditLogsPage />} />
                        <Route path="whatsapp" element={<WhatsAppPage />} />
                        <Route path="marketing" element={<MarketingStudioPage />} />
                        <Route path="*" element={<SaasAppsLauncher />} />
                      </Routes>
                    </SaasWorkspaceLayout>
                  </ProtectedRoute>
                } />

                {/* 3. Todas las demás rutas dentro del Layout */}
                <Route path="/*" element={
                  <Layout>
                    <Routes>
                      <Route path="/" element={<ProtectedRoute><DashboardDispatch /></ProtectedRoute>} />

                      <Route path="/dashboard" element={
                        <ProtectedRoute allowedRoles={MATRIZ_ROLES}>
                          <TenantDashboard />
                        </ProtectedRoute>
                      } />

                      <Route path="/reportes" element={
                        <ProtectedRoute allowedRoles={BRANCH_ROLES}>
                          <ReportsPage />
                        </ProtectedRoute>
                      } />

                      <Route path="/inteligencia" element={<Navigate to="/reportes?tab=bi" replace />} />

                      <Route path="/sucursales" element={
                        <ProtectedRoute allowedRoles={MATRIZ_ROLES} requiredFeature="MULTI_SUCURSAL">
                          <SucursalesPage />
                        </ProtectedRoute>
                      } />

                      <Route path="/apps" element={
                        <ProtectedRoute allowedRoles={ALL_STAFF}>
                          <AppsLauncherDispatcher />
                        </ProtectedRoute>
                      } />

                      <Route path="/dashboard-sucursal" element={
                        <ProtectedRoute allowedRoles={['ADMIN_SUCURSAL']}>
                          <DashboardSucursal />
                        </ProtectedRoute>
                      } />

                      <Route path="/catalogo" element={
                        <ProtectedRoute allowedRoles={STAFF_NO_CAJERO} requiredFeature="INVENTARIO">
                          <CatalogoPage />
                        </ProtectedRoute>
                      } />

                      <Route path="/inventario" element={
                        <ProtectedRoute allowedRoles={[...STAFF_NO_CAJERO, 'CAJERO']} requiredFeature="INVENTARIO">
                          <InventarioPage />
                        </ProtectedRoute>
                      } />
                      <Route path="/auditoria-inventario" element={
                        <ProtectedRoute allowedRoles={[...STAFF_NO_CAJERO, 'CAJERO']} requiredFeature="INVENTARIO">
                          <ControlInventarioPage />
                        </ProtectedRoute>
                      } />

                      {/* Traslados de Inventario */}
                      <Route path="/traslados" element={
                        <ProtectedRoute allowedRoles={MOBILE_MANAGEMENT_ROLES} requiredFeature="INVENTARIO">
                          <InventarioTrasladosPage />
                        </ProtectedRoute>
                      } />

                      {/* Compras e Ingresos */}
                      <Route path="/compras/pedidos" element={
                        <ProtectedRoute allowedRoles={STAFF_NO_CAJERO} requiredFeature="INVENTARIO">
                          <PedidosCompraPage />
                        </ProtectedRoute>
                      } />
                      <Route path="/compras/recepciones" element={
                        <ProtectedRoute allowedRoles={[...STAFF_NO_CAJERO, 'CAJERO']} requiredFeature="INVENTARIO">
                          <IngresoMercaderiaPage />
                        </ProtectedRoute>
                      } />
                      <Route path="/compras/historico" element={
                        <ProtectedRoute allowedRoles={ALL_STAFF} requiredFeature="INVENTARIO">
                          <IngresoHistoricoPage />
                        </ProtectedRoute>
                      } />
                      <Route path="/compras/historial" element={
                        <ProtectedRoute allowedRoles={[...STAFF_NO_CAJERO, 'CAJERO']} requiredFeature="INVENTARIO">
                          <RecepcionesCompraPage />
                        </ProtectedRoute>
                      } />
                      <Route path="/compras/cuentas-por-pagar" element={
                        <ProtectedRoute allowedRoles={['SUPERADMIN', 'ADMIN_MATRIZ', 'ADMIN', 'ADMIN_SUCURSAL']} requiredFeature="INVENTARIO">
                          <CuentasPorPagarPage />
                        </ProtectedRoute>
                      } />

                      {/* B2B Orders */}
                      <Route path="/pedidos" element={
                        <ProtectedRoute allowedRoles={MOBILE_MANAGEMENT_ROLES} requiredFeature="PEDIDOS_INTERNOS">
                          <PedidosPage />
                        </ProtectedRoute>
                      } />

                      {/* Historial de Ventas */}
                      <Route path="/ventas" element={
                        <ProtectedRoute allowedRoles={[...ALL_STAFF, 'FACTURADOR']} requiredFeature="VENTAS">
                          <VentasPage />
                        </ProtectedRoute>
                      } />
                      <Route path="/cotizaciones" element={
                        <ProtectedRoute allowedRoles={[...ALL_STAFF, 'FACTURADOR']} requiredFeature="COTIZACIONES">
                          <CotizacionesPage />
                        </ProtectedRoute>
                      } />

                      <Route path="/qr-control" element={
                        <ProtectedRoute allowedRoles={ALL_STAFF} requiredFeature="CONTROL_QR">
                          <ControlQRPage />
                        </ProtectedRoute>
                      } />

                      {/* Créditos */}
                      <Route path="/creditos" element={
                        <ProtectedRoute allowedRoles={[...STAFF_NO_CAJERO, 'CAJERO']} requiredFeature="CREDITOS">
                          <CreditosPage />
                        </ProtectedRoute>
                      } />

                      {/* Clientes */}
                      <Route path="/clientes" element={
                        <ProtectedRoute allowedRoles={STAFF_NO_CAJERO}>
                          <ClientesPage />
                        </ProtectedRoute>
                      } />

                      {/* Proveedores */}
                      <Route path="/proveedores" element={
                        <ProtectedRoute allowedRoles={MOBILE_MANAGEMENT_ROLES}>
                          <ProveedoresPage />
                        </ProtectedRoute>
                      } />

                      {/* Dark Kitchen */}
                      <Route path="/recetas" element={
                        <ProtectedRoute allowedRoles={MATRIZ_ROLES} requiredFeature="INVENTARIO">
                          <RecipesPage />
                        </ProtectedRoute>
                      } />
                      <Route path="/planes-comida" element={
                        <ProtectedRoute allowedRoles={MATRIZ_ROLES} requiredFeature="INVENTARIO">
                          <MealPlansPage />
                        </ProtectedRoute>
                      } />
                      <Route path="/produccion" element={
                        <ProtectedRoute allowedRoles={STAFF_NO_CAJERO} requiredFeature="INVENTARIO">
                          <ProductionCalendarPage />
                        </ProtectedRoute>
                      } />

                      {/* B2B / Reclamos Fábrica */}
                      <Route path="/b2b/mermas" element={
                        <ProtectedRoute allowedRoles={MATRIZ_ROLES}>
                          <ReclamosFabrica />
                        </ProtectedRoute>
                      } />

                      {/* Comunidad FEXCO */}
                      <Route path="/comunidad" element={
                        <ProtectedRoute allowedRoles={ALL_STAFF}>
                          <ComunidadPage />
                        </ProtectedRoute>
                      } />

                      {/* Configuración */}
                      <Route path="/configuracion" element={
                        <ProtectedRoute allowedRoles={MATRIZ_ROLES}>
                          <ConfiguracionPage />
                        </ProtectedRoute>
                      } />
                      <Route path="/contabilidad" element={
                        <ProtectedRoute allowedRoles={MATRIZ_ROLES}>
                          <ContabilidadPage />
                        </ProtectedRoute>
                      } />
                      <Route path="/calculadora-margenes" element={
                        <ProtectedRoute allowedRoles={MATRIZ_ROLES}>
                          <CalculadoraMargenesPage />
                        </ProtectedRoute>
                      } />

                      {/* Auditoria */}
                      <Route path="/auditoria" element={
                        <ProtectedRoute allowedRoles={['SUPERADMIN', 'ADMIN_MATRIZ', 'ADMIN']}>
                          <AuditLogsPage />
                        </ProtectedRoute>
                      } />

                      {/* Descuentos */}
                      <Route path="/descuentos" element={
                        <ProtectedRoute allowedRoles={BRANCH_ROLES}>
                          <DescuentosPage />
                        </ProtectedRoute>
                      } />

                      <Route path="/solicitudes-precio" element={
                        <ProtectedRoute allowedRoles={MATRIZ_ROLES} requiredFeature="LISTAS_PRECIOS">
                          <PriceRequestsPage />
                        </ProtectedRoute>
                      } />

                      {/* Categories (parte de INVENTARIO) */}
                      <Route path="/categories" element={
                        <ProtectedRoute allowedRoles={MATRIZ_ROLES} requiredFeature="INVENTARIO">
                          <CategoriesPage />
                        </ProtectedRoute>
                      } />
                      
                      {/* Catalogo Web */}
                      <Route path="/catalogo-web" element={
                        <ProtectedRoute allowedRoles={MATRIZ_ROLES} requiredFeature="INVENTARIO">
                          <CatalogoWebPage />
                        </ProtectedRoute>
                      } />
                      
                      {/* Web Config */}
                      <Route path="/web-config" element={
                        <ProtectedRoute allowedRoles={MATRIZ_ROLES}>
                          <WebConfigPage />
                        </ProtectedRoute>
                      } />

                      {/* Premios Web */}
                      <Route path="/premios-web" element={
                        <ProtectedRoute allowedRoles={MATRIZ_ROLES}>
                          <PremiosWebPage />
                        </ProtectedRoute>
                      } />

                      {/* WhatsApp Nexus */}
                      <Route path="/whatsapp" element={
                        <ProtectedRoute allowedRoles={ALL_STAFF}>
                          <WhatsAppPage />
                        </ProtectedRoute>
                      } />

                      {/* Momentos Taboada (Exclusivo Chocolates Taboada) */}
                      <Route path="/momentos-taboada" element={
                        <ProtectedRoute allowedRoles={MOBILE_MANAGEMENT_ROLES}>
                          <RequireCustomModule modulo={MODULO_MOMENTOS_TABOADA}>
                            <MomentosTaboadaPage />
                          </RequireCustomModule>
                        </ProtectedRoute>
                      } />

                      {/* Recordatorios e Incidencias */}
                      <Route path="/recordatorios" element={
                        <ProtectedRoute allowedRoles={ALL_STAFF}>
                          <RecordatoriosPage />
                        </ProtectedRoute>
                      } />


                      {/* Users */}
                      <Route path="/usuarios" element={
                        <ProtectedRoute allowedRoles={MOBILE_MANAGEMENT_ROLES}>
                          <UsersPage />
                        </ProtectedRoute>
                      } />

                      <Route path="/caja" element={
                        <ProtectedRoute allowedRoles={ALL_STAFF} requiredFeature="CAJA">
                          <CajaPage />
                        </ProtectedRoute>
                      } />

                      <Route path="/pos" element={
                        <ProtectedRoute allowedRoles={ALL_STAFF} requiredFeature="VENTAS">
                          <POSPage />
                        </ProtectedRoute>
                      } />

                      {/* Restaurante (Fase 1 Infraestructura) */}
                      <Route path="/mesas" element={
                        <ProtectedRoute allowedRoles={ALL_STAFF} requiredFeature="MESAS">
                          <div className="p-8 bg-[#0d0d0d] rounded-2xl border border-neutral-800/40 m-6">
                            <h2 className="text-2xl font-black text-white tracking-tight mb-2">Gestión de Mesas</h2>
                            <p className="text-neutral-400 text-sm">Este módulo está en desarrollo y se activará próximamente.</p>
                          </div>
                        </ProtectedRoute>
                      } />
                      <Route path="/comandas" element={
                        <ProtectedRoute allowedRoles={ALL_STAFF} requiredFeature="COMANDAS">
                          <div className="p-8 bg-[#0d0d0d] rounded-2xl border border-neutral-800/40 m-6">
                            <h2 className="text-2xl font-black text-white tracking-tight mb-2">Pantalla de Comandas (KDS)</h2>
                            <p className="text-neutral-400 text-sm">Este módulo está en desarrollo y se activará próximamente.</p>
                          </div>
                        </ProtectedRoute>
                      } />
                    </Routes>
                  </Layout>
                } />
              </Routes>
            </Suspense>
          </BrowserRouter>
        </ConfirmProvider>
      </ErrorModalProvider>
    </QueryClientProvider>
  );
}

export default App;
