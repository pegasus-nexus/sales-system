import { useState, type ChangeEvent } from 'react';
import { Loader2, Upload } from 'lucide-react';
import { toast } from 'sonner';
import { uploadCatalogImage } from '../../api/catalogoApi';
import { readImageSize } from '../../utils/catalogImages';
import { catalogTheme } from '../../utils/catalogTheme';
import CatalogHeader from './tienda/CatalogHeader';

interface Props {
    logoUrl: string;
    onChange: (url: string) => void;
    businessName: string;
    description: string;
    bannerUrl?: string | null;
    primaryColor: string;
    secondaryColor: string;
}

const MIN_LOGO_SIZE = 500;

/** Logo del negocio con la portada tal como la verán los clientes. */
export default function CatalogLogoField({
    logoUrl,
    onChange,
    businessName,
    description,
    bannerUrl,
    primaryColor,
    secondaryColor,
}: Props) {
    const [isUploading, setIsUploading] = useState(false);
    const [warning, setWarning] = useState('');

    const handleFile = async (event: ChangeEvent<HTMLInputElement>) => {
        const file = event.target.files?.[0];
        event.target.value = '';
        if (!file) return;

        const size = await readImageSize(file).catch(() => null);
        if (!size) {
            toast.error('No pudimos abrir esa imagen. Usa un archivo PNG, JPG o WebP.');
            return;
        }

        setIsUploading(true);
        try {
            onChange(await uploadCatalogImage(file));
            setWarning(
                Math.max(size.width, size.height) < MIN_LOGO_SIZE
                    ? `Tu logo mide ${size.width} × ${size.height} px y puede verse borroso. Si tienes uno más grande, úsalo.`
                    : ''
            );
            toast.success('Logo listo. Guarda los cambios para publicarlo.');
        } catch (err: unknown) {
            toast.error(err instanceof Error ? err.message : 'Error al subir el logo.');
        } finally {
            setIsUploading(false);
        }
    };

    return (
        <div>
            <p className="mb-2 text-sm font-semibold text-slate-700">Así verán tu portada</p>
            <div className="overflow-hidden rounded-2xl border border-slate-200">
                <CatalogHeader
                    name={businessName || 'Tu negocio'}
                    description={description}
                    logo={logoUrl}
                    banner={bannerUrl}
                    theme={catalogTheme(primaryColor, secondaryColor)}
                />
            </div>

            <div className="mt-3 flex flex-col gap-3 sm:flex-row sm:items-start">
                <label
                    className={`inline-flex h-11 shrink-0 items-center justify-center gap-2 rounded-xl bg-slate-100 px-4 text-sm font-semibold text-slate-800 focus-within:ring-2 focus-within:ring-indigo-500 hover:bg-slate-200 ${
                        isUploading ? 'opacity-60' : 'cursor-pointer'
                    }`}
                >
                    {isUploading ? <Loader2 size={16} className="animate-spin" /> : <Upload size={16} />}
                    {isUploading ? 'Subiendo...' : logoUrl ? 'Cambiar logo' : 'Subir logo'}
                    <input
                        type="file"
                        accept="image/png,image/jpeg,image/webp"
                        onChange={handleFile}
                        disabled={isUploading}
                        className="sr-only"
                    />
                </label>
                <div className="text-xs leading-relaxed text-slate-600">
                    <p>
                        <b className="font-semibold text-slate-800">Lo ideal: PNG cuadrado de 1000 × 1000 px</b>, con fondo
                        blanco o transparente. Mínimo {MIN_LOGO_SIZE} × {MIN_LOGO_SIZE} px.
                    </p>
                    <p>Los logos horizontales también sirven. Quitamos solos los márgenes blancos.</p>
                    {warning && (
                        <p role="status" className="mt-1 font-medium text-amber-700">
                            {warning}
                        </p>
                    )}
                </div>
            </div>
        </div>
    );
}
