import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { ConnectionError } from '../api/client';
import { updateMyCatalogConfig, type CatalogoConfig } from '../api/catalogoApi';

export interface CatalogBranding {
    business_name: string;
    description: string;
    whatsapp_number: string;
    primary_color: string;
    secondary_color: string;
    logo_url: string;
    banner_url: string;
}

function saved(config?: CatalogoConfig): CatalogBranding {
    return {
        business_name: config?.business_name ?? '',
        description: config?.description ?? '',
        whatsapp_number: config?.whatsapp_number ?? '',
        primary_color: config?.primary_color || '#4f46e5',
        secondary_color: config?.secondary_color || '#06b6d4',
        logo_url: config?.logo_url ?? '',
        banner_url: config?.banner_url ?? '',
    };
}

const CONNECTION_TOAST = 'catalog-branding-connection';

/** Guarda aparte solo lo editado: cambiar el enlace o de pestaña no borra lo que se está escribiendo. */
export function useCatalogBranding(config?: CatalogoConfig) {
    const queryClient = useQueryClient();
    const [edits, setEdits] = useState<Partial<CatalogBranding>>({});
    const [isSaving, setIsSaving] = useState(false);

    const current = saved(config);
    const form: CatalogBranding = { ...current, ...edits };
    const isDirty = (Object.keys(form) as (keyof CatalogBranding)[]).some((key) => form[key] !== current[key]);

    useEffect(() => {
        if (!isDirty) return;
        const warn = (event: BeforeUnloadEvent) => event.preventDefault();
        window.addEventListener('beforeunload', warn);
        return () => window.removeEventListener('beforeunload', warn);
    }, [isDirty]);

    const save = async () => {
        setIsSaving(true);
        try {
            const updated = await updateMyCatalogConfig({
                ...form,
                business_name: form.business_name.trim(),
                description: form.description.trim(),
                whatsapp_number: form.whatsapp_number.trim(),
            });
            queryClient.setQueryData(['my-catalog-config'], updated);
            setEdits({});
            toast.dismiss(CONNECTION_TOAST);
            toast.success('Cambios publicados en tu tienda');
        } catch (err: unknown) {
            // Los demás errores ya los muestra el cliente HTTP
            if (err instanceof ConnectionError) {
                toast.error('Se cortó la conexión y no pudimos confirmar la publicación.', {
                    description: 'Tus cambios siguen aquí. Revisa tu internet y toca "Publicar cambios" otra vez.',
                    duration: 10000,
                    id: CONNECTION_TOAST,
                });
            }
        } finally {
            setIsSaving(false);
        }
    };

    return {
        form,
        isDirty,
        isSaving,
        change: (changes: Partial<CatalogBranding>) => setEdits((prev) => ({ ...prev, ...changes })),
        discard: () => setEdits({}),
        save,
    };
}
