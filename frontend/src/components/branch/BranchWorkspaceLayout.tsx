import React, { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { motion, AnimatePresence } from 'framer-motion';
import { LogOut } from 'lucide-react';
import { BranchBrowserBar } from './BranchBrowserBar';
import { useBranchTabStore } from './branchTabStore';
import { useAuthStore } from '../../store/authStore';
import ViewSearchModal from '../ViewSearchModal';
import WhatsNewModal from '../WhatsNewModal';
import ImpersonationBanner from '../ImpersonationBanner';
import { AppMenuBar } from '../launchpad/AppMenuBar';

interface Props {
    children: React.ReactNode;
}

export const BranchWorkspaceLayout: React.FC<Props> = ({ children }) => {
    const location = useLocation();
    const navigate = useNavigate();
    const { logout, user } = useAuthStore();
    const { syncWithRoute, bindOwner } = useBranchTabStore();

    const [searchModalOpen, setSearchModalOpen] = useState(false);
    const [whatsNewOpen, setWhatsNewOpen] = useState(false);
    const [showLogoutConfirm, setShowLogoutConfirm] = useState(false);

    // Pestañas guardadas por usuario+tenant: otro usuario en este navegador no las hereda
    const ownerKey = `${user?.tenant_id ?? ''}:${user?._id ?? ''}`;
    useEffect(() => {
        bindOwner(ownerKey);
    }, [ownerKey, bindOwner]);

    // Sincronizar ruta actual con la barra de pestañas
    useEffect(() => {
        syncWithRoute(location.pathname, location.search);
    }, [location.pathname, location.search, syncWithRoute]);

    // Listener para Ctrl+K / Cmd+K
    useEffect(() => {
        const handleKeyDown = (e: KeyboardEvent) => {
            if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
                e.preventDefault();
                setSearchModalOpen(prev => !prev);
            }
        };
        window.addEventListener('keydown', handleKeyDown);
        return () => window.removeEventListener('keydown', handleKeyDown);
    }, []);

    const isLauncherPath = location.pathname === '/apps' || location.pathname === '/apps/';

    const handleConfirmLogout = () => {
        logout();
        setShowLogoutConfirm(false);
        navigate('/login');
    };

    return (
        <div className="flex flex-col h-screen w-screen bg-[#080a11] text-white overflow-hidden select-none">
            {/* Banner de Suplantación SuperAdmin SaaS */}
            <ImpersonationBanner />

            {/* Top Browser Bar (Odoo 9-dots + Tabs + Controles) */}
            <BranchBrowserBar
                onOpenSearch={() => setSearchModalOpen(true)}
                onOpenLogout={() => setShowLogoutConfirm(true)}
                onOpenProfile={() => setWhatsNewOpen(true)}
            />

            {/* Main Canvas (100% de la pantalla sin sidebar abrumador) */}
            {!isLauncherPath && <AppMenuBar />}

            <main className="flex-1 w-full min-h-0 relative overflow-hidden bg-[#0c0f17]">
                <div
                    className={`h-full w-full overflow-y-auto custom-scrollbar ${
                        isLauncherPath ? 'bg-[#0c0f17]' : 'bg-[#f4f6f8] text-gray-900'
                    }`}
                >
                    {children}
                </div>
            </main>

            {/* Buscador Rápido Global (⌘K) */}
            <ViewSearchModal isOpen={searchModalOpen} onClose={() => setSearchModalOpen(false)} />

            {/* Modal de Novedades */}
            <WhatsNewModal isOpen={whatsNewOpen} onClose={() => setWhatsNewOpen(false)} />

            {/* Modal de Confirmación de Cierre de Sesión */}
            <AnimatePresence>
                {showLogoutConfirm && (
                    <motion.div
                        initial={{ opacity: 0 }}
                        animate={{ opacity: 1 }}
                        exit={{ opacity: 0 }}
                        className="fixed inset-0 z-[200] flex items-center justify-center bg-gray-950/70 backdrop-blur-sm p-4"
                    >
                        <motion.div
                            initial={{ scale: 0.95, opacity: 0 }}
                            animate={{ scale: 1, opacity: 1 }}
                            exit={{ scale: 0.95, opacity: 0 }}
                            className="bg-[#121622] border border-white/10 rounded-3xl shadow-2xl w-full max-w-sm overflow-hidden flex flex-col p-6 text-white"
                        >
                            <div className="flex justify-center mb-4">
                                <div className="w-12 h-12 bg-red-500/10 border border-red-500/20 text-red-400 rounded-2xl flex items-center justify-center">
                                    <LogOut size={22} />
                                </div>
                            </div>
                            <h3 className="text-base font-bold text-center mb-1">
                                ¿Cerrar sesión de Sucursal?
                            </h3>
                            <p className="text-xs text-gray-400 text-center mb-6 leading-relaxed">
                                Tu sesión de trabajo se cerrará de forma segura.
                            </p>

                            <div className="flex gap-3 w-full">
                                <button
                                    type="button"
                                    onClick={() => setShowLogoutConfirm(false)}
                                    className="flex-1 py-2.5 rounded-xl font-bold text-xs text-gray-300 bg-white/5 hover:bg-white/10 transition-colors cursor-pointer border border-white/5"
                                >
                                    Cancelar
                                </button>
                                <button
                                    type="button"
                                    onClick={handleConfirmLogout}
                                    className="flex-1 py-2.5 rounded-xl font-bold text-xs text-white bg-red-600 hover:bg-red-700 transition-colors cursor-pointer shadow-lg shadow-red-600/30"
                                >
                                    Cerrar Sesión
                                </button>
                            </div>
                        </motion.div>
                    </motion.div>
                )}
            </AnimatePresence>
        </div>
    );
};
