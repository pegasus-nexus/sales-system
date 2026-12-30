import React, { useState, useEffect } from 'react';
import { Loader2 } from 'lucide-react';
import { toast } from 'sonner';
import { ConnectionError } from '../../api/client';
import { MAX_FEATURED_PRODUCTS, uploadCatalogImage } from '../../api/catalogoApi';
import type { 
    CatalogoProducto, 
    CatalogoProductoCreate, 
    CatalogoProductoUpdate 
} from '../../api/catalogoApi';
import { squarePhoto } from '../../utils/catalogImages';
import CatalogPhotosField, { type CatalogPhoto } from './CatalogPhotosField';
import { INPUT, LABEL, PRIMARY_BUTTON, SECONDARY_BUTTON } from './panel/styles';
import Sheet from './tienda/Sheet';

interface Props {
    isOpen: boolean;
    onClose: () => void;
    onSaved: () => void;
    productToEdit?: CatalogoProducto | null;
    currencySymbol?: string;
    /** Productos destacados que ya tiene el catálogo */
    featuredCount?: number;
    /** Categorías ya usadas, para sugerirlas */
    categories?: string[];
}

const CONNECTION_TOAST = 'catalog-product-connection';

export default function CatalogoProductModal({
    isOpen,
    onClose,
    onSaved,
    productToEdit,
    currencySymbol = 'Bs.',
    featuredCount = 0,
    categories = []
}: Props) {
    const [title, setTitle] = useState('');
    const [description, setDescription] = useState('');
    const [price, setPrice] = useState<string>('');
    const [category, setCategory] = useState('General');
    const [photos, setPhotos] = useState<CatalogPhoto[]>([]);
    const [isAvailable, setIsAvailable] = useState(true);
    const [isFeatured, setIsFeatured] = useState(false);

    const [isSaving, setIsSaving] = useState(false);

    useEffect(() => {
        if (productToEdit) {
            setTitle(productToEdit.title);
            setDescription(productToEdit.description || '');
            setPrice(productToEdit.price.toString());
            setCategory(productToEdit.category || 'General');
            setPhotos(productToEdit.images.map((url) => ({ id: url, preview: url, fit: 'cover' })));
            setIsAvailable(productToEdit.is_available);
            setIsFeatured(productToEdit.is_featured);
        } else {
            setTitle('');
            setDescription('');
            setPrice('');
            setCategory('General');
            setPhotos([]);
            setIsAvailable(true);
            setIsFeatured(false);
        }
    }, [productToEdit, isOpen]);

    if (!isOpen) return null;

    const isFeaturedFull = featuredCount >= MAX_FEATURED_PRODUCTS && !productToEdit?.is_featured;

    /** Sube las fotos nuevas y las conserva como subidas, para no repetirlas si falla el guardado. */
    const uploadPhotos = async (): Promise<string[]> => {
        const current = [...photos];
        for (const [index, photo] of current.entries()) {
            if (!photo.file) continue;
            const url = await uploadCatalogImage(await squarePhoto(photo.file, photo.fit));
            URL.revokeObjectURL(photo.preview);
            current[index] = { id: url, preview: url, fit: 'cover' };
            setPhotos([...current]);
        }
        return current.map((photo) => photo.preview);
    };

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        const numPrice = parseFloat(price);
        if (isNaN(numPrice) || numPrice < 0) {
            toast.error('Por favor ingresa un precio válido.');
            return;
        }

        setIsSaving(true);
        try {
            const { createCatalogProduct, updateCatalogProduct } = await import('../../api/catalogoApi');
            const images = await uploadPhotos();

            if (productToEdit) {
                const updateData: CatalogoProductoUpdate = {
                    title: title.trim(),
                    description: description.trim(),
                    price: numPrice,
                    category: category.trim() || 'General',
                    images,
                    is_available: isAvailable,
                    is_featured: isFeatured,
                };
                await updateCatalogProduct(productToEdit.id, updateData);
                toast.success('Producto actualizado con éxito');
            } else {
                const createData: CatalogoProductoCreate = {
                    title: title.trim(),
                    description: description.trim() || undefined,
                    price: numPrice,
                    currency_symbol: currencySymbol,
                    category: category.trim() || 'General',
                    images,
                    is_available: isAvailable,
                    is_featured: isFeatured,
                };
                await createCatalogProduct(createData);
                toast.success('Producto creado y visible en tu catálogo');
            }

            toast.dismiss(CONNECTION_TOAST);
            onSaved();
            onClose();
        } catch (err: unknown) {
            if (err instanceof ConnectionError) {
                toast.error('Se cortó la conexión y no pudimos confirmar el guardado.', {
                    description: `Tus datos y fotos siguen aquí. Revisa tu internet y toca "${productToEdit ? 'Guardar cambios' : 'Agregar producto'}" otra vez.`,
                    duration: 10000,
                    id: CONNECTION_TOAST,
                });
                return;
            }
            const msg = err instanceof Error ? err.message : 'Error al guardar producto';
            toast.error(msg);
        } finally {
            setIsSaving(false);
        }
    };

    return (
        <Sheet label={productToEdit ? 'Editar producto' : 'Nuevo producto'} onClose={onClose} dismissible={false} className="sm:max-w-xl">
            <h2 className="border-b border-slate-200 px-5 py-4.5 text-lg font-bold">
                {productToEdit ? 'Editar producto' : 'Nuevo producto'}
            </h2>

            <form onSubmit={handleSubmit} className="flex min-h-0 flex-1 flex-col">
                {/* El scroll va en un div: un fieldset con scroll deja ver su contenido debajo de los botones */}
                <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain">
                    <fieldset disabled={isSaving} className="min-w-0 space-y-5 p-5">
                        <CatalogPhotosField
                            photos={photos}
                            onChange={setPhotos}
                            title={title}
                            priceLabel={`${productToEdit?.currency_symbol || currencySymbol} ${(parseFloat(price) || 0).toFixed(2)}`}
                            disabled={isSaving}
                        />

                        <div>
                            <label htmlFor="product-title" className={LABEL}>
                                Nombre
                            </label>
                            <input
                                id="product-title"
                                type="text"
                                required
                                minLength={2}
                                maxLength={150}
                                autoComplete="off"
                                value={title}
                                onChange={(e) => setTitle(e.target.value)}
                                placeholder="Ej. Torta de tres leches"
                                className={INPUT}
                            />
                        </div>

                        <div className="grid grid-cols-2 gap-3">
                            <div className="min-w-0">
                                <label htmlFor="product-price" className={LABEL}>
                                    Precio ({currencySymbol})
                                </label>
                                <input
                                    id="product-price"
                                    type="number"
                                    inputMode="decimal"
                                    step="any"
                                    min="0"
                                    required
                                    value={price}
                                    onChange={(e) => setPrice(e.target.value)}
                                    placeholder="0.00"
                                    className={`${INPUT} font-semibold`}
                                />
                            </div>
                            <div className="min-w-0">
                                <label htmlFor="product-category" className={LABEL}>
                                    Categoría
                                </label>
                                <input
                                    id="product-category"
                                    type="text"
                                    maxLength={60}
                                    list="product-categories"
                                    autoComplete="off"
                                    value={category}
                                    onChange={(e) => setCategory(e.target.value)}
                                    placeholder="Ej. Tortas"
                                    className={INPUT}
                                />
                                <datalist id="product-categories">
                                    {categories.map((name) => (
                                        <option key={name} value={name} />
                                    ))}
                                </datalist>
                            </div>
                        </div>

                        <div>
                            <label htmlFor="product-description" className={LABEL}>
                                Descripción (opcional)
                            </label>
                            <textarea
                                id="product-description"
                                rows={3}
                                maxLength={1000}
                                value={description}
                                onChange={(e) => setDescription(e.target.value)}
                                placeholder="Ingredientes, tallas, medidas..."
                                className={`${INPUT} resize-none`}
                            />
                        </div>

                        <div className="divide-y divide-slate-200 rounded-xl ring-1 ring-slate-200">
                            <label className="flex min-h-12 cursor-pointer items-center justify-between gap-3 px-4 py-2 text-sm font-medium">
                                Visible en tu tienda
                                <input
                                    type="checkbox"
                                    checked={isAvailable}
                                    onChange={(e) => setIsAvailable(e.target.checked)}
                                    className="size-5 cursor-pointer accent-indigo-600"
                                />
                            </label>
                            <label className={`flex min-h-12 items-center justify-between gap-3 px-4 py-2 text-sm font-medium ${isFeaturedFull ? '' : 'cursor-pointer'}`}>
                                <span>
                                    Destacar al inicio
                                    {isFeaturedFull && (
                                        <span className="block text-xs font-normal text-slate-600">
                                            Ya tienes {MAX_FEATURED_PRODUCTS} productos destacados. Quita uno para destacar este.
                                        </span>
                                    )}
                                </span>
                                <input
                                    type="checkbox"
                                    checked={isFeatured}
                                    disabled={isFeaturedFull}
                                    onChange={(e) => setIsFeatured(e.target.checked)}
                                    className="size-5 cursor-pointer accent-indigo-600"
                                />
                            </label>
                        </div>
                    </fieldset>
                </div>

                <div className="flex gap-3 border-t border-slate-200 p-4 pb-[calc(1rem+env(safe-area-inset-bottom))] sm:justify-end">
                    <button type="button" onClick={onClose} disabled={isSaving} className={SECONDARY_BUTTON}>
                        Cancelar
                    </button>
                    <button type="submit" disabled={isSaving} className={`flex-1 sm:flex-none ${PRIMARY_BUTTON}`}>
                        {isSaving && <Loader2 size={16} className="animate-spin" />}
                        {isSaving ? 'Guardando...' : productToEdit ? 'Guardar cambios' : 'Agregar producto'}
                    </button>
                </div>
            </form>
        </Sheet>
    );
}
