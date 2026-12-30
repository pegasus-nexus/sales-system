import { useState, type ChangeEvent, type ReactNode } from 'react';
import { Image as ImageIcon, Loader2, Monitor, Smartphone, Upload } from 'lucide-react';
import { toast } from 'sonner';
import { uploadCatalogImage } from '../../../api/catalogoApi';
import { cropBanner, readImageSize } from '../../../utils/catalogImages';
import { catalogTheme } from '../../../utils/catalogTheme';
import type { CatalogBranding } from '../../../hooks/useCatalogBranding';
import CatalogHeader from '../tienda/CatalogHeader';
import BannerCropSheet, { type BannerDraft } from './BannerCropSheet';
import { SECONDARY_BUTTON } from './styles';

interface Props {
    form: CatalogBranding;
    onChange: (changes: Partial<CatalogBranding>) => void;
}

const MIN_LOGO_SIZE = 500;

interface ImageControlProps {
    title: string;
    hint: ReactNode;
    action: string;
    icon: ReactNode;
    isUploading: boolean;
    onFile: (file: File) => void;
    onRemove?: () => void;
    warning?: string;
}

function ImageControl({ title, hint, action, icon, isUploading, onFile, onRemove, warning }: ImageControlProps) {
    const handleChange = (event: ChangeEvent<HTMLInputElement>) => {
        const file = event.target.files?.[0];
        event.target.value = '';
        if (file) onFile(file);
    };

    return (
        <div className="min-w-0">
            <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
            <p className="mt-0.5 text-sm text-slate-600">{hint}</p>
            <div className="mt-3 flex flex-wrap items-center gap-2">
                <label
                    className={`${SECONDARY_BUTTON} focus-within:ring-2 focus-within:ring-indigo-600 ${isUploading ? 'pointer-events-none opacity-60' : ''}`}
                >
                    {isUploading ? <Loader2 size={16} className="animate-spin" /> : icon}
                    {isUploading ? 'Subiendo...' : action}
                    <input
                        type="file"
                        accept="image/png,image/jpeg,image/webp"
                        aria-label={action}
                        onChange={handleChange}
                        disabled={isUploading}
                        className="sr-only"
                    />
                </label>
                {onRemove && (
                    <button
                        type="button"
                        onClick={onRemove}
                        disabled={isUploading}
                        className="h-11 cursor-pointer rounded-xl px-3 text-sm font-semibold text-rose-700 hover:bg-rose-50"
                    >
                        Quitar
                    </button>
                )}
            </div>
            {warning && (
                <p role="status" className="mt-2 text-sm font-medium text-amber-700">
                    {warning}
                </p>
            )}
        </div>
    );
}

/** Logo y banner, con la portada tal como la verán los clientes. */
export default function CoverEditor({ form, onChange }: Props) {
    const [isMobilePreview, setIsMobilePreview] = useState(false);
    const [uploading, setUploading] = useState<'logo' | 'banner' | null>(null);
    const [bannerDraft, setBannerDraft] = useState<BannerDraft | null>(null);
    const [logoWarning, setLogoWarning] = useState('');

    const readSize = async (file: File) => {
        const size = await readImageSize(file).catch(() => null);
        if (!size) toast.error('No pudimos abrir esa imagen. Usa un archivo PNG, JPG o WebP.');
        return size;
    };

    const upload = async (kind: 'logo' | 'banner', getFile: () => Promise<File>): Promise<string | null> => {
        setUploading(kind);
        try {
            return await uploadCatalogImage(await getFile());
        } catch (err: unknown) {
            toast.error(err instanceof Error ? err.message : 'Error al subir la imagen.');
            return null;
        } finally {
            setUploading(null);
        }
    };

    const handleLogo = async (file: File) => {
        const size = await readSize(file);
        if (!size) return;
        const url = await upload('logo', async () => file);
        if (!url) return;
        onChange({ logo_url: url });
        setLogoWarning(
            Math.max(size.width, size.height) < MIN_LOGO_SIZE
                ? `Tu logo mide ${size.width} × ${size.height} px y puede verse borroso. Si tienes uno más grande, úsalo.`
                : ''
        );
    };

    const handleBanner = async (file: File) => {
        const size = await readSize(file);
        if (size) setBannerDraft({ file, ...size });
    };

    const confirmBanner = async (position: number) => {
        if (!bannerDraft) return;
        const url = await upload('banner', () => cropBanner(bannerDraft.file, position));
        if (!url) return;
        onChange({ banner_url: url });
        setBannerDraft(null);
    };

    return (
        <div className="space-y-5">
            <div>
                <div className="mb-3 flex items-center justify-between gap-3">
                    <p className="text-sm text-slate-600">Así la verán tus clientes</p>
                    <div role="group" aria-label="Tamaño de la vista previa" className="hidden rounded-xl bg-slate-100 p-1 sm:flex">
                        {[
                            { mobile: false, label: 'Computadora', icon: <Monitor size={16} /> },
                            { mobile: true, label: 'Celular', icon: <Smartphone size={16} /> },
                        ].map(({ mobile, label, icon }) => (
                            <button
                                key={label}
                                type="button"
                                aria-pressed={isMobilePreview === mobile}
                                onClick={() => setIsMobilePreview(mobile)}
                                className={`flex h-9 cursor-pointer items-center gap-1.5 rounded-lg px-3 text-sm font-medium ${
                                    isMobilePreview === mobile ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-600'
                                }`}
                            >
                                {icon}
                                {label}
                            </button>
                        ))}
                    </div>
                </div>
                <div className={`mx-auto overflow-hidden rounded-2xl ring-1 ring-slate-200 ${isMobilePreview ? 'max-w-94' : ''}`}>
                    <CatalogHeader
                        name={form.business_name || 'Tu negocio'}
                        description={form.description}
                        logo={form.logo_url}
                        banner={form.banner_url}
                        theme={catalogTheme(form.primary_color, form.secondary_color)}
                    />
                </div>
            </div>

            <div className="grid gap-6 sm:grid-cols-2">
                <ImageControl
                    title="Logo"
                    hint="Ideal: PNG cuadrado de 1000 × 1000 px, con fondo blanco o transparente."
                    action={form.logo_url ? 'Cambiar logo' : 'Subir logo'}
                    icon={<Upload size={16} />}
                    isUploading={uploading === 'logo'}
                    onFile={handleLogo}
                    onRemove={
                        form.logo_url
                            ? () => {
                                  onChange({ logo_url: '' });
                                  setLogoWarning('');
                              }
                            : undefined
                    }
                    warning={logoWarning}
                />
                <ImageControl
                    title="Banner"
                    hint="Ideal: 1800 × 600 px. Sin banner, usamos tus colores."
                    action={form.banner_url ? 'Cambiar banner' : 'Subir banner'}
                    icon={<ImageIcon size={16} />}
                    isUploading={uploading === 'banner'}
                    onFile={handleBanner}
                    onRemove={form.banner_url ? () => onChange({ banner_url: '' }) : undefined}
                />
            </div>

            {bannerDraft && (
                <BannerCropSheet
                    draft={bannerDraft}
                    isUploading={uploading === 'banner'}
                    onCancel={() => setBannerDraft(null)}
                    onConfirm={confirmBanner}
                />
            )}
        </div>
    );
}
