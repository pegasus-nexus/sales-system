import { useState, useEffect, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion, AnimatePresence } from 'framer-motion';
import {
    X, Package, Search, Sparkles, ArrowRight,
} from 'lucide-react';
import { useNavContext } from '../navigation/useNavContext';
import { getVisibleApps } from '../navigation/navAccess';

interface AppLauncherModalProps {
    isOpen: boolean;
    onClose: () => void;
}

export default function AppLauncherModal({ isOpen, onClose }: AppLauncherModalProps) {
    const navigate = useNavigate();
    const navCtx = useNavContext();
    const apps = useMemo(() => getVisibleApps(navCtx), [navCtx]);
    const [searchQuery, setSearchQuery] = useState('');

    useEffect(() => {
        const handleKeyDown = (e: KeyboardEvent) => {
            if (e.key === 'Escape' && isOpen) {
                onClose();
            }
        };
        window.addEventListener('keydown', handleKeyDown);
        return () => window.removeEventListener('keydown', handleKeyDown);
    }, [isOpen, onClose]);

    if (!isOpen) return null;

    const q = searchQuery.trim().toLowerCase();
    const filteredApps = apps.filter(app => !q || [
        app.title, app.description, ...app.menus.map(m => m.label),
    ].some(t => t.toLowerCase().includes(q)));

    const handleSelectApp = (path: string) => {
        onClose();
        navigate(path);
    };

    return (
        <AnimatePresence>
            <div className="fixed inset-0 z-[150] flex items-center justify-center p-4 sm:p-6">
                {/* Backdrop con desenfoque */}
                <motion.div
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    exit={{ opacity: 0 }}
                    onClick={onClose}
                    className="fixed inset-0 bg-[#07090e]/80 backdrop-blur-md"
                />

                {/* Modal Container */}
                <motion.div
                    initial={{ opacity: 0, scale: 0.95, y: 15 }}
                    animate={{ opacity: 1, scale: 1, y: 0 }}
                    exit={{ opacity: 0, scale: 0.95, y: 15 }}
                    transition={{ type: 'spring', damping: 25, stiffness: 300 }}
                    className="relative w-full max-w-4xl bg-[#0f131c] border border-white/10 rounded-3xl shadow-2xl overflow-hidden flex flex-col max-h-[90vh]"
                >
                    {/* Header estilo Odoo */}
                    <div className="px-6 py-5 border-b border-white/10 flex items-center justify-between gap-4 bg-gradient-to-r from-white/[0.03] to-transparent">
                        <div className="flex items-center gap-3">
                            <div className="w-10 h-10 rounded-2xl bg-indigo-600/20 border border-indigo-500/30 flex items-center justify-center text-indigo-400">
                                <Sparkles size={20} />
                            </div>
                            <div>
                                <h3 className="text-base font-bold text-white flex items-center gap-2">
                                    Aplicaciones del Sistema
                                    <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
                                        Ecosistema Modular
                                    </span>
                                </h3>
                                <p className="text-xs text-gray-400">
                                    Selecciona el módulo de trabajo operativo que deseas gestionar
                                </p>
                            </div>
                        </div>

                        <button
                            onClick={onClose}
                            className="w-9 h-9 rounded-xl bg-white/5 hover:bg-white/10 text-gray-400 hover:text-white flex items-center justify-center transition-colors border border-white/5"
                        >
                            <X size={18} />
                        </button>
                    </div>

                    {/* Barra de búsqueda interactiva */}
                    <div className="px-6 pt-4 pb-2">
                        <div className="relative">
                            <Search size={16} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-gray-400" />
                            <input
                                type="text"
                                value={searchQuery}
                                onChange={(e) => setSearchQuery(e.target.value)}
                                placeholder="Buscar aplicación o herramienta..."
                                autoFocus
                                className="w-full pl-10 pr-4 py-2.5 rounded-xl bg-white/5 border border-white/10 text-sm text-white placeholder-gray-500 focus:outline-hidden focus:border-indigo-500/50 transition-colors"
                            />
                        </div>
                    </div>

                    {/* Grilla de Aplicaciones */}
                    <div className="p-6 overflow-y-auto grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
                        {filteredApps.map((app) => {
                            const Icon = app.icon;
                            return (
                                <button
                                    key={app.id}
                                    onClick={() => handleSelectApp(app.path)}
                                    title={app.menus.map(m => m.label).join(' · ')}
                                    className={`group text-left p-4 rounded-2xl border transition-all duration-200 cursor-pointer flex items-start gap-3.5 relative overflow-hidden bg-white/[0.03] hover:bg-white/[0.07] border-white/10`}
                                >
                                    <div className={`w-11 h-11 rounded-xl bg-gradient-to-br ${app.gradient} text-white flex items-center justify-center shrink-0 transition-transform duration-200 group-hover:scale-110`}>
                                        <Icon size={22} />
                                    </div>
                                    <div className="flex-1 min-w-0 pr-4">
                                        <div className="flex items-center gap-2">
                                            <h4 className="text-sm font-bold text-white group-hover:text-indigo-200 transition-colors truncate">
                                                {app.title}
                                            </h4>
                                            {app.badge && (
                                                <span className="text-[9px] font-extrabold uppercase px-1.5 py-0.5 rounded bg-white/10 text-emerald-400 border border-white/10">
                                                    {app.badge}
                                                </span>
                                            )}
                                        </div>
                                        <p className="text-xs text-gray-400 line-clamp-2 mt-0.5 leading-snug">
                                            {app.description}
                                        </p>
                                    </div>
                                    <ArrowRight size={14} className="absolute right-3.5 top-1/2 -translate-y-1/2 text-gray-500 opacity-0 group-hover:opacity-100 group-hover:translate-x-0.5 transition-all" />
                                </button>
                            );
                        })}

                        {filteredApps.length === 0 && (
                            <div className="col-span-full py-12 text-center text-gray-400">
                                <Package size={32} className="mx-auto text-gray-600 mb-2 opacity-50" />
                                <p className="text-sm">No se encontraron aplicaciones con ese término.</p>
                            </div>
                        )}
                    </div>

                    {/* Footer informativo */}
                    <div className="px-6 py-3 border-t border-white/10 bg-black/20 flex items-center justify-between text-[11px] text-gray-400">
                        <span>💡 Tip: Presiona <kbd className="px-1.5 py-0.5 rounded bg-white/10 font-mono text-gray-300">ESC</kbd> para cerrar</span>
                        <span className="font-mono text-gray-500">Pegasus Modular Architecture</span>
                    </div>
                </motion.div>
            </div>
        </AnimatePresence>
    );
}
