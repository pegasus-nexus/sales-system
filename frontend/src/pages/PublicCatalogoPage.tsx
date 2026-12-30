import { useEffect, useMemo, useState } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertCircle, ArrowRight, Search, ShoppingBag, X } from 'lucide-react';
import { toast } from 'sonner';
import { getPublicCatalog } from '../api/catalogoApi';
import type { CatalogoProducto } from '../api/catalogoApi';
import CartSheet from '../components/catalogo/tienda/CartSheet';
import CatalogHeader from '../components/catalogo/tienda/CatalogHeader';
import ProductCard from '../components/catalogo/tienda/ProductCard';
import ProductSheet from '../components/catalogo/tienda/ProductSheet';
import { useCatalogCart } from '../hooks/useCatalogCart';
import { catalogTheme } from '../utils/catalogTheme';
import { greetingText, inquiryText, orderText, whatsAppUrl } from '../utils/catalogWhatsApp';

/** Con pocos productos el buscador estorba más de lo que ayuda. */
const MIN_PRODUCTS_FOR_SEARCH = 7;
const NO_PRODUCTS: CatalogoProducto[] = [];
const NO_CATEGORIES: string[] = [];

const FEATURED_GRID: Record<number, string> = {
    2: 'sm:grid-cols-2',
    3: 'sm:grid-cols-3',
};

const normalize = (text: string) => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();

export default function PublicCatalogoPage() {
    const { slug } = useParams<{ slug: string }>();
    const navigate = useNavigate();
    const queryClient = useQueryClient();
    const cart = useCatalogCart();

    const [isCartOpen, setIsCartOpen] = useState(false);
    const [searchQuery, setSearchQuery] = useState('');
    const [selectedCategory, setSelectedCategory] = useState<string | null>(null);
    const [activeProduct, setActiveProduct] = useState<CatalogoProducto | null>(null);

    const { data, isLoading, isError } = useQuery({
        queryKey: ['public-catalog', slug],
        queryFn: () => getPublicCatalog(slug || ''),
        enabled: !!slug,
        staleTime: 60_000,
    });

    const config = data?.config;
    const products = data?.products ?? NO_PRODUCTS;
    const categories = data?.categories ?? NO_CATEGORIES;

    // Si entraron por un enlace anterior del negocio, mostrar el actual sin recargar
    useEffect(() => {
        if (!data || !slug || data.config.slug === slug) return;
        queryClient.setQueryData(['public-catalog', data.config.slug], data);
        navigate(`/c/${data.config.slug}${window.location.search}`, { replace: true });
    }, [data, slug, navigate, queryClient]);

    // Dynamically update page title, favicon and meta tags with merchant branding
    useEffect(() => {
        if (!config) return;

        const originalTitle = document.title;
        const iconLink: HTMLLinkElement | null = document.querySelector("link[rel*='icon']");
        const originalIcon = iconLink?.href;

        // 1. Update Document Title
        document.title = `${config.business_name} | Catálogo Digital`;

        // 2. Update Favicon with Merchant Logo
        if (config.logo_url && iconLink) {
            iconLink.href = config.logo_url;
        }

        // 3. Helper to update or inject Open Graph / Twitter Meta Tags
        const updateMeta = (propOrName: string, content: string) => {
            let el = document.querySelector(`meta[property="${propOrName}"], meta[name="${propOrName}"]`);
            if (!el) {
                el = document.createElement('meta');
                if (propOrName.startsWith('twitter:')) {
                    el.setAttribute('name', propOrName);
                } else {
                    el.setAttribute('property', propOrName);
                }
                document.head.appendChild(el);
            }
            el.setAttribute('content', content);
        };

        updateMeta('og:title', `${config.business_name} | Catálogo Digital`);
        updateMeta('og:description', config.description || `Explora el catálogo digital de ${config.business_name} y haz tu pedido directamente por WhatsApp.`);
        updateMeta('og:type', 'website');
        updateMeta('og:url', window.location.href);
        updateMeta('twitter:card', 'summary_large_image');
        updateMeta('twitter:title', `${config.business_name} | Catálogo Digital`);
        updateMeta('twitter:description', config.description || `Explora nuestro catálogo digital y realiza tu pedido.`);

        if (config.logo_url) {
            updateMeta('og:image', config.logo_url);
            updateMeta('twitter:image', config.logo_url);
        }

        return () => {
            document.title = originalTitle;
            if (iconLink && originalIcon) {
                iconLink.href = originalIcon;
            }
        };
    }, [config]);

    const isFiltering = searchQuery.trim() !== '' || selectedCategory !== null;
    const visibleProducts = useMemo(() => {
        const query = normalize(searchQuery.trim());
        return products.filter(
            (p) =>
                (selectedCategory === null || p.category === selectedCategory) &&
                normalize(`${p.title} ${p.description ?? ''}`).includes(query)
        );
    }, [products, searchQuery, selectedCategory]);

    // Al buscar o filtrar, los destacados se mezclan con el resto
    const featured = isFiltering ? NO_PRODUCTS : visibleProducts.filter((p) => p.is_featured);
    const regular = isFiltering ? visibleProducts : visibleProducts.filter((p) => !p.is_featured);

    if (isLoading) {
        return (
            <div className="min-h-dvh bg-slate-50" role="status" aria-label="Cargando catálogo">
                <div className="h-24 bg-slate-200 sm:h-36" />
                <div className="mx-auto grid max-w-6xl animate-pulse grid-cols-2 gap-4 px-4 pt-28 motion-reduce:animate-none sm:grid-cols-3 lg:grid-cols-4">
                    {Array.from({ length: 4 }, (_, index) => (
                        <div key={index} className="aspect-square rounded-2xl bg-slate-200" />
                    ))}
                </div>
            </div>
        );
    }

    if (isError || !config) {
        return (
            <div className="flex min-h-dvh items-center justify-center bg-slate-50 p-4">
                <div className="w-full max-w-md space-y-4 rounded-3xl bg-white p-8 text-center ring-1 ring-slate-900/5">
                    <AlertCircle size={36} className="mx-auto text-rose-500" />
                    <h1 className="text-xl font-bold text-slate-900">Catálogo no disponible</h1>
                    <p className="text-sm text-slate-600">
                        El catálogo que buscas no existe o está inactivo en este momento.
                    </p>
                    <Link
                        to="/catalogo/auth"
                        className="inline-flex h-11 items-center gap-2 rounded-full bg-indigo-600 px-5 text-sm font-semibold text-white hover:bg-indigo-700"
                    >
                        Crear mi propio catálogo
                        <ArrowRight size={16} />
                    </Link>
                </div>
            </div>
        );
    }

    const theme = catalogTheme(config.primary_color, config.secondary_color);
    const currency = config.currency_symbol || 'Bs.';

    const openWhatsApp = (text: string): boolean => {
        if (!config.whatsapp_number) {
            toast.warning('Este negocio aún no configuró su número de WhatsApp.');
            return false;
        }
        window.open(whatsAppUrl(config.whatsapp_number, text), '_blank');
        return true;
    };

    const handleShare = async () => {
        if (navigator.share) {
            // Si la persona cancela, no hay nada que avisar
            await navigator.share({ title: config.business_name, url: window.location.href }).catch(() => undefined);
            return;
        }
        await navigator.clipboard.writeText(window.location.href);
        toast.success('Enlace del catálogo copiado');
    };

    const card = (product: CatalogoProducto, extra: { wide?: boolean } = {}) => (
        <ProductCard
            key={product.id}
            product={product}
            theme={theme}
            quantity={cart.quantityOf(product.id)}
            onOpen={() => setActiveProduct(product)}
            onAdd={() => cart.add(product)}
            onDecrease={() => cart.change(product.id, -1)}
            badge={isFiltering && product.is_featured ? 'Destacado' : undefined}
            {...extra}
        />
    );

    const showSearch = products.length >= MIN_PRODUCTS_FOR_SEARCH;
    const showCategories = categories.length > 1;

    return (
        <div className="min-h-dvh bg-slate-50 pb-32 font-sans text-slate-900">
            <CatalogHeader
                name={config.business_name}
                description={config.description}
                logo={config.logo_url}
                banner={config.banner_url}
                theme={theme}
                onShare={handleShare}
                whatsAppHref={
                    config.whatsapp_number ? whatsAppUrl(config.whatsapp_number, greetingText(config)) : undefined
                }
            />

            <div className={`border-b border-slate-200 bg-white ${showSearch || showCategories ? 'sticky top-0 z-20' : ''}`}>
                <div className="mx-auto max-w-6xl px-4 sm:px-6">
                    {showSearch && (
                        <div className="relative pt-3">
                            <Search size={18} className="absolute left-4 top-1/2 mt-1.5 -translate-y-1/2 text-slate-500" />
                            <input
                                type="search"
                                autoComplete="off"
                                aria-label="Buscar productos"
                                value={searchQuery}
                                onChange={(event) => setSearchQuery(event.target.value)}
                                placeholder="Buscar productos"
                                className="h-11 w-full rounded-full bg-slate-100 pl-11 pr-12 text-base text-gray-900 placeholder-slate-500 outline-none focus:bg-white focus:ring-2 focus:ring-slate-900 sm:text-sm [&::-webkit-search-cancel-button]:hidden"
                            />
                            {searchQuery && (
                                <button
                                    type="button"
                                    onClick={() => setSearchQuery('')}
                                    aria-label="Borrar búsqueda"
                                    className="absolute bottom-0 right-0 grid size-11 cursor-pointer place-items-center text-slate-500"
                                >
                                    <X size={18} />
                                </button>
                            )}
                        </div>
                    )}
                    {showCategories && (
                        <div className="-mx-4 flex gap-2 overflow-x-auto px-4 py-3 [scrollbar-width:none] sm:mx-0 sm:px-0">
                            {[null, ...categories].map((category) => {
                                const isActive = selectedCategory === category;
                                return (
                                    <button
                                        key={category ?? 'todos'}
                                        type="button"
                                        aria-pressed={isActive}
                                        onClick={() => setSelectedCategory(category)}
                                        className={`h-11 shrink-0 cursor-pointer rounded-full px-4 text-sm font-medium ${
                                            isActive ? 'text-white' : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
                                        }`}
                                        style={isActive ? { backgroundColor: theme.strong } : undefined}
                                    >
                                        {category ?? 'Todos'}
                                    </button>
                                );
                            })}
                        </div>
                    )}
                    {showSearch && !showCategories && <div className="h-3" />}
                </div>
            </div>

            <main className="mx-auto max-w-6xl space-y-8 px-4 py-6 sm:px-6 sm:py-8">
                {featured.length > 0 && (
                    <section aria-labelledby="destacados">
                        <h2 id="destacados" className="mb-3 text-lg font-bold sm:mb-4 sm:text-xl">
                            Destacados
                        </h2>
                        {featured.length === 1 ? (
                            card(featured[0], { wide: true })
                        ) : (
                            <div
                                className={`-mx-4 grid snap-x snap-mandatory scroll-px-4 auto-cols-[68%] grid-flow-col gap-4 overflow-x-auto px-4 pb-1 [scrollbar-width:none] sm:mx-0 sm:grid-flow-row sm:auto-cols-auto sm:overflow-visible sm:px-0 sm:gap-6 *:snap-start ${FEATURED_GRID[featured.length] ?? 'sm:grid-cols-3'}`}
                            >
                                {featured.map((product) => card(product))}
                            </div>
                        )}
                    </section>
                )}

                {regular.length > 0 && (
                    <section aria-label="Productos">
                        {featured.length > 0 && (
                            <h2 className="mb-3 text-lg font-bold sm:mb-4 sm:text-xl">Más productos</h2>
                        )}
                        <div className="grid grid-cols-2 gap-x-4 gap-y-6 sm:grid-cols-3 sm:gap-x-6 sm:gap-y-8 lg:grid-cols-4">
                            {regular.map((product) => card(product))}
                        </div>
                    </section>
                )}

                {visibleProducts.length === 0 && (
                    <div className="py-16 text-center">
                        <p className="font-semibold">
                            {isFiltering ? 'No encontramos productos' : 'Todavía no hay productos'}
                        </p>
                        <p className="mt-1 text-sm text-slate-600">
                            {isFiltering ? 'Prueba con otra palabra o categoría.' : 'Vuelve pronto para ver las novedades.'}
                        </p>
                        {isFiltering && (
                            <button
                                type="button"
                                onClick={() => {
                                    setSearchQuery('');
                                    setSelectedCategory(null);
                                }}
                                className="mt-4 h-11 cursor-pointer rounded-full px-5 text-sm font-semibold ring-1 ring-slate-300 hover:bg-white"
                            >
                                Ver todos
                            </button>
                        )}
                    </div>
                )}
            </main>

            {cart.count > 0 && !isCartOpen && !activeProduct && (
                <div className="fixed inset-x-0 bottom-0 z-40 p-4 pb-[calc(1rem+env(safe-area-inset-bottom))]">
                    <button
                        type="button"
                        onClick={() => setIsCartOpen(true)}
                        className="mx-auto flex h-14 w-full max-w-md cursor-pointer items-center gap-3 rounded-full px-5 text-sm font-semibold text-white shadow-xl"
                        style={{ backgroundColor: theme.strong }}
                    >
                        <ShoppingBag size={20} />
                        <span aria-live="polite">
                            Ver pedido ({cart.count})
                        </span>
                        <span className="ml-auto text-base font-bold tabular-nums">
                            {currency} {cart.price.toFixed(2)}
                        </span>
                    </button>
                </div>
            )}

            {activeProduct && (
                <ProductSheet
                    product={activeProduct}
                    theme={theme}
                    onClose={() => setActiveProduct(null)}
                    onAdd={(quantity) => {
                        cart.add(activeProduct, quantity);
                        setActiveProduct(null);
                    }}
                    onAsk={() => openWhatsApp(inquiryText(config, activeProduct, window.location.href))}
                />
            )}

            {isCartOpen && cart.count > 0 && (
                <CartSheet
                    items={cart.items}
                    total={cart.price}
                    currency={currency}
                    onChange={(productId, delta) => {
                        cart.change(productId, delta);
                        if (cart.count + delta === 0) setIsCartOpen(false);
                    }}
                    onRemove={(productId) => {
                        cart.remove(productId);
                        if (cart.items.length === 1) setIsCartOpen(false);
                    }}
                    onClose={() => setIsCartOpen(false)}
                    onSend={(customer) => {
                        if (openWhatsApp(orderText(config, cart.items, cart.price, customer, window.location.href))) {
                            setIsCartOpen(false);
                        }
                    }}
                />
            )}
        </div>
    );
}
