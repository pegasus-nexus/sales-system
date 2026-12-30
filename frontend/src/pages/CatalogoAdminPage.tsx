import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, ExternalLink, Loader2, LogOut, Package, Plus, Store } from 'lucide-react';
import { toast } from 'sonner';
import { getMe } from '../api/api';
import { getMyCatalogConfig, getMyCatalogProducts, type CatalogoProducto } from '../api/catalogoApi';
import CatalogoProductModal from '../components/catalogo/CatalogoProductModal';
import ProductsTab from '../components/catalogo/panel/ProductsTab';
import ShareCard from '../components/catalogo/panel/ShareCard';
import StoreTab from '../components/catalogo/panel/StoreTab';
import { PRIMARY_BUTTON, SECONDARY_BUTTON } from '../components/catalogo/panel/styles';
import { useCatalogBranding } from '../hooks/useCatalogBranding';
import { useAuthStore } from '../store/authStore';
import { logoUrl } from '../utils/catalogImages';
import { phoneProblem } from '../utils/catalogWhatsApp';

type Tab = 'products' | 'store';

const NO_PRODUCTS: CatalogoProducto[] = [];

const TABS: { value: Tab; label: string; icon: typeof Package }[] = [
    { value: 'products', label: 'Productos', icon: Package },
    { value: 'store', label: 'Mi tienda', icon: Store },
];

export default function CatalogoAdminPage() {
    const queryClient = useQueryClient();
    const navigate = useNavigate();
    const logout = useAuthStore((state) => state.logout);
    const impersonationChain = useAuthStore((state) => state.impersonationChain) || [];
    const isImpersonating = impersonationChain.length > 0;

    const [activeTab, setActiveTab] = useState<Tab>('products');
    const [isProductModalOpen, setIsProductModalOpen] = useState(false);
    const [editingProduct, setEditingProduct] = useState<CatalogoProducto | null>(null);

    useEffect(() => {
        document.title = 'Panel de mi tienda | Pegasus';
    }, []);

    const {
        data: config,
        isLoading: isConfigLoading,
        refetch: refetchConfig,
    } = useQuery({
        queryKey: ['my-catalog-config'],
        queryFn: getMyCatalogConfig,
    });
    const { data: products = NO_PRODUCTS, isLoading: isProductsLoading } = useQuery({
        queryKey: ['my-catalog-products'],
        queryFn: getMyCatalogProducts,
    });
    const branding = useCatalogBranding(config);

    const handleRevertImpersonation = async () => {
        const store = useAuthStore.getState();
        const target = store.revertToImpersonationIndex(impersonationChain.length - 1);
        if (target) {
            useAuthStore.setState({ token: target.token });
            try {
                const me = await getMe();
                store.login(target.token, me);
                toast.success(`Sesión restaurada como ${target.username || 'Superadmin'}`);
                window.location.href = '/admin/empresas';
            } catch {
                store.clearImpersonation?.();
                window.location.href = '/login';
            }
        }
    };

    const handleLogout = () => {
        if (branding.isDirty && !window.confirm('Tienes cambios sin publicar. ¿Cerrar sesión y perderlos?')) return;
        logout();
        // Evita mostrar los datos de esta cuenta a la próxima que inicie sesión
        queryClient.clear();
        navigate('/catalogo/auth?mode=login');
    };

    const openTab = (tab: Tab) => {
        setActiveTab(tab);
        window.scrollTo({ top: 0 });
    };

    const openProduct = (product: CatalogoProducto | null) => {
        setEditingProduct(product);
        setIsProductModalOpen(true);
    };

    if (isConfigLoading) {
        return (
            <div role="status" aria-label="Cargando" className="flex min-h-dvh items-center justify-center bg-slate-50">
                <Loader2 size={32} className="animate-spin text-indigo-600" />
            </div>
        );
    }

    if (!config) {
        return (
            <div className="flex min-h-dvh flex-col items-center justify-center gap-4 bg-slate-50 p-6 text-center">
                <p className="text-sm text-slate-700">No pudimos cargar tu tienda.</p>
                <div className="flex gap-2">
                    <button type="button" onClick={handleLogout} className={SECONDARY_BUTTON}>
                        Cerrar sesión
                    </button>
                    <button type="button" onClick={() => void refetchConfig()} className={PRIMARY_BUTTON}>
                        Reintentar
                    </button>
                </div>
            </div>
        );
    }

    const publicUrl = `${window.location.origin}/c/${config.slug}`;
    const whatsAppProblem = phoneProblem(config.whatsapp_number);

    return (
        <div className="min-h-dvh bg-slate-50 pb-24 font-sans text-slate-900 md:pb-12">
            <div className="sticky top-0 z-30">
                {isImpersonating && (
                    <div className="flex items-center justify-between gap-3 bg-amber-400 px-4 py-2 text-sm font-medium text-slate-950">
                        <span className="min-w-0">
                            Viendo la tienda de <b>{config.business_name}</b> como administrador.
                        </span>
                        <button
                            type="button"
                            onClick={handleRevertImpersonation}
                            className="h-11 shrink-0 cursor-pointer rounded-xl bg-slate-950 px-4 font-semibold text-white"
                        >
                            Volver
                        </button>
                    </div>
                )}
                <header className="border-b border-slate-200 bg-white">
                    <div className="mx-auto flex h-16 max-w-6xl items-center gap-3 px-4 md:px-6">
                        {config.logo_url ? (
                            <img src={logoUrl(config.logo_url)} alt="" className="size-10 shrink-0 object-contain" />
                        ) : (
                            <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-indigo-600 text-white">
                                <Store size={20} />
                            </span>
                        )}
                        <h1 className="min-w-0 truncate text-base font-bold">{config.business_name}</h1>

                        <nav aria-label="Secciones" className="ml-6 hidden h-full gap-1 md:flex">
                            {TABS.map(({ value, label }) => (
                                <button
                                    key={value}
                                    type="button"
                                    aria-current={activeTab === value ? 'page' : undefined}
                                    onClick={() => openTab(value)}
                                    className={`h-full cursor-pointer border-b-2 px-4 text-sm font-semibold ${
                                        activeTab === value
                                            ? 'border-indigo-600 text-indigo-700'
                                            : 'border-transparent text-slate-600 hover:text-slate-900'
                                    }`}
                                >
                                    {label}
                                </button>
                            ))}
                        </nav>

                        <div className="ml-auto flex shrink-0 items-center gap-1">
                            <a
                                href={publicUrl}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex h-11 items-center gap-2 rounded-xl px-3 text-sm font-semibold text-slate-700 hover:bg-slate-100"
                            >
                                <ExternalLink size={18} />
                                Ver tienda
                            </a>
                            <button
                                type="button"
                                onClick={handleLogout}
                                aria-label="Cerrar sesión"
                                title="Cerrar sesión"
                                className="grid size-11 cursor-pointer place-items-center rounded-xl text-slate-600 hover:bg-slate-100"
                            >
                                <LogOut size={18} />
                            </button>
                            <button type="button" onClick={() => openProduct(null)} className={`ml-2 max-md:hidden ${PRIMARY_BUTTON}`}>
                                <Plus size={18} />
                                Agregar producto
                            </button>
                        </div>
                    </div>
                </header>
            </div>

            <main className="mx-auto max-w-6xl space-y-4 px-4 py-4 md:space-y-6 md:px-6 md:py-6">
                {whatsAppProblem && (
                    <div role="alert" className="flex flex-col gap-3 rounded-2xl bg-amber-50 p-4 text-sm text-amber-950 ring-1 ring-amber-300 sm:flex-row sm:items-center">
                        <AlertTriangle size={20} className="shrink-0 text-amber-700" />
                        <p className="flex-1">{whatsAppProblem}</p>
                        {activeTab !== 'store' && (
                            <button type="button" onClick={() => openTab('store')} className={SECONDARY_BUTTON}>
                                Corregir número
                            </button>
                        )}
                    </div>
                )}

                {activeTab === 'products' ? (
                    <>
                        <ShareCard url={publicUrl} businessName={config.business_name} />
                        <ProductsTab
                            products={products}
                            isLoading={isProductsLoading}
                            onCreate={() => openProduct(null)}
                            onEdit={openProduct}
                        />
                    </>
                ) : (
                    <StoreTab config={config} branding={branding} />
                )}
            </main>

            <nav
                aria-label="Navegación"
                className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-3 border-t border-slate-200 bg-white pb-[env(safe-area-inset-bottom)] md:hidden"
            >
                {[TABS[0], null, TABS[1]].map((tab) =>
                    tab ? (
                        <button
                            key={tab.value}
                            type="button"
                            aria-current={activeTab === tab.value ? 'page' : undefined}
                            onClick={() => openTab(tab.value)}
                            className={`flex h-16 cursor-pointer touch-manipulation flex-col items-center justify-center gap-1 text-xs font-semibold ${
                                activeTab === tab.value ? 'text-indigo-700' : 'text-slate-600'
                            }`}
                        >
                            <tab.icon size={22} />
                            {tab.label}
                        </button>
                    ) : (
                        <button
                            key="add"
                            type="button"
                            onClick={() => openProduct(null)}
                            className="flex h-16 cursor-pointer touch-manipulation flex-col items-center justify-center gap-0.5 text-xs font-semibold text-indigo-700"
                        >
                            <span className="grid h-8 w-12 place-items-center rounded-full bg-indigo-600 text-white">
                                <Plus size={20} />
                            </span>
                            Agregar
                        </button>
                    )
                )}
            </nav>

            <CatalogoProductModal
                isOpen={isProductModalOpen}
                onClose={() => setIsProductModalOpen(false)}
                onSaved={() => void queryClient.invalidateQueries({ queryKey: ['my-catalog-products'] })}
                productToEdit={editingProduct}
                featuredCount={products.filter((p) => p.is_featured).length}
                currencySymbol={config.currency_symbol || 'Bs.'}
                categories={[...new Set(products.map((p) => p.category))]}
            />
        </div>
    );
}
