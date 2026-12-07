import { useMemo } from 'react';
import { useAuthStore } from '../store/authStore';
import type { NavContext } from './navTypes';

interface HistoricoInput {
    role: string | null;
    username?: string;
    email?: string;
    fullName?: string;
    sucursalName?: string;
    permisosEspeciales?: string[];
}

/**
 * Ingreso Histórico: roles de matriz, permiso especial explícito o
 * sucursales de rubro supermercado (misma regla que tenía el sidebar).
 */
export function computeHistoricoAccess(input: HistoricoInput): boolean {
    if (['SUPERADMIN', 'ADMIN_MATRIZ', 'ADMIN'].includes(input.role || '')) return true;
    if (input.permisosEspeciales?.includes('INGRESO_HISTORICO_INVENTARIO')) return true;
    const sucursal = (input.sucursalName || '').toLowerCase();
    const text = `${input.username || ''} ${input.email || ''} ${input.fullName || ''} ${sucursal}`.toLowerCase();
    return text.includes('super') || sucursal.includes('mercado');
}

/** Contexto de navegación del usuario logueado. */
export function useNavContext(sucursalNameOverride?: string): NavContext {
    const role = useAuthStore(s => s.role);
    const user = useAuthStore(s => s.user);
    const modulosActivos = useAuthStore(s => s.modulos_activos);
    const features = useAuthStore(s => s.features);
    const hasFeature = useAuthStore(s => s.hasFeature);

    return useMemo<NavContext>(() => ({
        role,
        hasFeature,
        modulosActivos: modulosActivos || [],
        hasHistoricoAccess: computeHistoricoAccess({
            role,
            username: user?.username,
            email: user?.email,
            fullName: user?.full_name,
            sucursalName: sucursalNameOverride || user?.sucursal_nombre,
            permisosEspeciales: user?.permisos_especiales,
        }),
    // `features` cambia cuando se cargan los flags del plan → recalcular.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    }), [role, user, modulosActivos, features, hasFeature, sucursalNameOverride]);
}
