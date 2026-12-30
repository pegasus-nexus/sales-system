import { useMemo, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Loader2, Package, Plus, Search } from 'lucide-react';
import { toast } from 'sonner';
import {
    MAX_FEATURED_PRODUCTS,
    deleteCatalogProduct,
    updateCatalogProduct,
    type CatalogoProducto,
    type CatalogoProductoUpdate,
} from '../../../api/catalogoApi';
import { normalizeText } from '../../../utils/normalizeText';
import PhotoLightbox from '../tienda/PhotoLightbox';
import ProductRow from './ProductRow';
import { INPUT, PRIMARY_BUTTON } from './styles';

interface Props {
    products: CatalogoProducto[];
    isLoading: boolean;
    onCreate: () => void;
    onEdit: (product: CatalogoProducto) => void;
}

const MIN_PRODUCTS_FOR_SEARCH = 7;

export default function ProductsTab({ products, isLoading, onCreate, onEdit }: Props) {
    const queryClient = useQueryClient();
    const [searchQuery, setSearchQuery] = useState('');
    const [zoomedProduct, setZoomedProduct] = useState<CatalogoProducto | null>(null);

    const featuredCount = products.filter((p) => p.is_featured).length;
    const visibleProducts = useMemo(() => {
        const query = normalizeText(searchQuery.trim());
        return products.filter((p) => normalizeText(`${p.title} ${p.category}`).includes(query));
    }, [products, searchQuery]);

    const refresh = () => queryClient.invalidateQueries({ queryKey: ['my-catalog-products'] });

    const update = async (product: CatalogoProducto, changes: CatalogoProductoUpdate, message: string) => {
        try {
            await updateCatalogProduct(product.id, changes);
            toast.success(message);
        } catch {
            // El cliente HTTP ya muestra el motivo
        } finally {
            await refresh();
        }
    };

    const toggleFeatured = (product: CatalogoProducto) => {
        if (!product.is_featured && featuredCount >= MAX_FEATURED_PRODUCTS) {
            toast.info(`Ya tienes ${MAX_FEATURED_PRODUCTS} productos destacados. Quita uno para destacar este.`);
            return;
        }
        void update(
            product,
            { is_featured: !product.is_featured },
            product.is_featured ? 'El producto ya no está destacado' : 'Producto fijado al inicio de tu tienda'
        );
    };

    const remove = async (product: CatalogoProducto) => {
        if (!window.confirm(`¿Eliminar "${product.title}" de tu tienda?`)) return;
        try {
            await deleteCatalogProduct(product.id);
            toast.success('Producto eliminado');
        } catch {
            // El cliente HTTP ya muestra el motivo
        } finally {
            await refresh();
        }
    };

    if (isLoading) {
        return (
            <div role="status" className="py-16 text-center text-sm text-slate-600">
                <Loader2 size={24} className="mx-auto mb-2 animate-spin text-indigo-600" />
                Cargando tus productos...
            </div>
        );
    }

    if (products.length === 0) {
        return (
            <div className="rounded-2xl bg-white px-6 py-14 text-center ring-1 ring-slate-200">
                <Package size={36} className="mx-auto text-slate-400" />
                <h2 className="mt-3 text-lg font-bold">Agrega tu primer producto</h2>
                <p className="mx-auto mt-1 max-w-sm text-sm text-slate-600">
                    Con una foto, un nombre y un precio ya puedes recibir pedidos.
                </p>
                <button type="button" onClick={onCreate} className={`mt-5 ${PRIMARY_BUTTON}`}>
                    <Plus size={18} />
                    Agregar producto
                </button>
            </div>
        );
    }

    return (
        <section aria-label="Productos" className="space-y-4">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <p className="text-sm text-slate-600">
                    Destacados: <b className="font-semibold text-slate-900">{featuredCount} de {MAX_FEATURED_PRODUCTS}</b>. Salen primero en tu tienda.
                </p>
                {products.length >= MIN_PRODUCTS_FOR_SEARCH && (
                    <div className="relative sm:w-72">
                        <Search size={18} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-500" />
                        <input
                            type="search"
                            autoComplete="off"
                            aria-label="Buscar en tus productos"
                            placeholder="Buscar en tus productos"
                            value={searchQuery}
                            onChange={(event) => setSearchQuery(event.target.value)}
                            className={`${INPUT} pl-10`}
                        />
                    </div>
                )}
            </div>

            {visibleProducts.length === 0 && (
                <p className="py-12 text-center text-sm text-slate-600">No encontramos productos con esa búsqueda.</p>
            )}
            <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 lg:gap-4">
                {visibleProducts.map((product) => (
                    <ProductRow
                        key={product.id}
                        product={product}
                        onZoom={() => setZoomedProduct(product)}
                        onEdit={() => onEdit(product)}
                        onToggleFeatured={() => toggleFeatured(product)}
                        onToggleAvailable={() =>
                            void update(
                                product,
                                { is_available: !product.is_available },
                                product.is_available ? 'Producto oculto para tus clientes' : 'Producto visible en tu tienda'
                            )
                        }
                        onDelete={() => void remove(product)}
                    />
                ))}
            </ul>

            {zoomedProduct && (
                <PhotoLightbox images={zoomedProduct.images} title={zoomedProduct.title} onClose={() => setZoomedProduct(null)} />
            )}
        </section>
    );
}
