import React, { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion, AnimatePresence } from 'framer-motion';
import { Search, Sparkles, Building2, Shield } from 'lucide-react';
import { useAuthStore } from '../../store/authStore';
import { useNavContext } from '../../navigation/useNavContext';
import { getVisibleApps } from '../../navigation/navAccess';
import type { ResolvedApp } from '../../navigation/navTypes';
import { useMatrizTabStore } from '../matriz/matrizTabStore';
import { useBranchTabStore } from '../branch/branchTabStore';

interface Props {
    variant: 'matriz' | 'branch';
}

const normalize = (s: string) => s.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');

function matchesQuery(app: ResolvedApp, q: string): boolean {
    if (!q) return true;
    const haystack = [
        app.title, app.shortTitle, app.description,
        ...app.menus.flatMap(m => [m.label, ...(m.keywords || [])]),
    ].map(normalize).join(' ');
    return haystack.includes(q);
}

export const AppsLauncher: React.FC<Props> = ({ variant }) => {
    const navigate = useNavigate();
    const { user, tenantSettings } = useAuthStore();
    const ctx = useNavContext();
    const matrizTabs = useMatrizTabStore(s => s.tabs);
    const branchTabs = useBranchTabStore(s => s.tabs);
    const tabs = variant === 'matriz' ? matrizTabs : branchTabs;

    const [searchQuery, setSearchQuery] = useState('');
    const [selectedCategory, setSelectedCategory] = useState<string>('Todas');

    const apps = useMemo(() => getVisibleApps(ctx), [ctx]);
    const categories = useMemo(
        () => ['Todas', ...Array.from(new Set(apps.map(a => a.category)))],
        [apps],
    );

    const q = normalize(searchQuery.trim());
    const filteredApps = apps.filter(app =>
        (selectedCategory === 'Todas' || app.category === selectedCategory) && matchesQuery(app, q),
    );

    const handleLaunchApp = (app: ResolvedApp) => {
        // Como en Odoo: si la app ya estaba abierta, volver a la última vista usada.
        const existing = tabs.find(t => t.id === app.id);
        navigate(existing?.path ?? app.path);
    };

    const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
        if (e.key === 'Enter' && filteredApps.length > 0) handleLaunchApp(filteredApps[0]);
        if (e.key === 'Escape') setSearchQuery('');
    };

    const accent = variant === 'matriz' ? 'indigo' : 'purple';
    const heading = variant === 'matriz' ? 'Centro de Comando Matriz' : 'Aplicaciones de Sucursal';
    const workplace = variant === 'matriz'
        ? (tenantSettings?.slug ? tenantSettings.slug.toUpperCase() : (user?.sucursal_nombre || 'Matriz Central'))
        : (user?.sucursal_nombre || 'Mi Sucursal');

    return (
        <div className="relative min-h-full w-full bg-gradient-to-br from-[#0c0f17] via-[#080a10] to-[#040508] text-white flex flex-col items-center justify-start px-4 sm:px-6 py-8 sm:py-12 select-none overflow-x-hidden">
            <div className={`absolute top-1/4 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[650px] h-[360px] ${accent === 'indigo' ? 'bg-indigo-600/10' : 'bg-purple-600/10'} blur-[140px] rounded-full pointer-events-none`} />

            <motion.div
                initial={{ opacity: 0, y: -20 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.35 }}
                className="w-full max-w-4xl flex flex-col items-center text-center mb-8 relative z-10"
            >
                <div className={`inline-flex items-center gap-2 px-3 py-1 rounded-full text-xs font-semibold mb-4 ${accent === 'indigo' ? 'bg-indigo-500/10 border border-indigo-500/20 text-indigo-300' : 'bg-purple-500/10 border border-purple-500/20 text-purple-300'}`}>
                    <Sparkles size={14} />
                    <span>Pegasus Nexus OS</span>
                    <span className="text-gray-500">•</span>
                    <span className="text-gray-300 font-mono text-[11px] flex items-center gap-1">
                        <Building2 size={11} />
                        {workplace}
                    </span>
                </div>

                <h1 className="text-2xl sm:text-4xl font-extrabold tracking-tight text-white mb-2">{heading}</h1>
                <p className="text-xs sm:text-sm text-gray-400 max-w-lg">
                    Hola, <span className="text-gray-200 font-medium">{user?.full_name || user?.username}</span>.
                    {' '}Tienes {apps.length} apps con {apps.reduce((n, a) => n + a.menus.length, 0)} vistas disponibles.
                </p>

                <div className="mt-6 w-full max-w-md relative">
                    <Search size={18} className="absolute left-4 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none" />
                    <input
                        type="text"
                        value={searchQuery}
                        onChange={e => setSearchQuery(e.target.value)}
                        onKeyDown={handleKeyDown}
                        placeholder="Buscar app o vista (Enter abre la primera)..."
                        autoFocus
                        aria-label="Buscar app o vista"
                        className="w-full pl-11 pr-10 py-3 rounded-2xl bg-white/[0.06] hover:bg-white/[0.09] focus:bg-white/[0.1] border border-white/10 focus:border-indigo-500/60 text-white placeholder-gray-500 text-sm shadow-xl focus:outline-hidden transition-all"
                    />
                </div>

                <div className="flex overflow-x-auto hide-scrollbar sm:flex-wrap items-center justify-start sm:justify-center gap-1.5 sm:gap-2 mt-5 max-w-full sm:max-w-3xl px-2 py-1">
                    {categories.map(cat => (
                        <button
                            key={cat}
                            type="button"
                            onClick={() => setSelectedCategory(cat)}
                            className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition-all shrink-0 cursor-pointer ${
                                selectedCategory === cat
                                    ? 'bg-indigo-600 text-white shadow-xs shadow-indigo-600/30'
                                    : 'bg-white/5 hover:bg-white/10 text-gray-400 hover:text-white'
                            }`}
                        >
                            {cat}
                        </button>
                    ))}
                </div>
            </motion.div>

            <div className="w-full max-w-6xl grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3 sm:gap-5 relative z-10">
                <AnimatePresence>
                    {filteredApps.map((app, index) => {
                        const Icon = app.icon;
                        const matchedMenus = q ? app.menus.filter(m => normalize(m.label).includes(q)) : [];
                        return (
                            <motion.button
                                type="button"
                                key={app.id}
                                layout
                                initial={{ opacity: 0, y: 15 }}
                                animate={{ opacity: 1, y: 0 }}
                                exit={{ opacity: 0, scale: 0.9 }}
                                transition={{ duration: 0.22, delay: index * 0.02 }}
                                onClick={() => handleLaunchApp(app)}
                                className="group relative text-left bg-[#121622]/85 hover:bg-[#181d2e] border border-white/10 hover:border-indigo-500/50 focus-visible:border-indigo-400 focus-visible:outline-hidden rounded-2xl sm:rounded-3xl p-3.5 sm:p-5 flex flex-col items-start justify-between cursor-pointer transition-all duration-300 hover:shadow-2xl hover:-translate-y-1 overflow-hidden"
                            >
                                {app.badge && (
                                    <span className="absolute top-3.5 right-3.5 text-[9px] font-black uppercase tracking-wider bg-indigo-500/20 border border-indigo-500/30 text-indigo-300 px-2 py-0.5 rounded-full">
                                        {app.badge}
                                    </span>
                                )}
                                <div className="w-full">
                                    <div
                                        className={`w-12 h-12 rounded-2xl bg-gradient-to-br ${app.gradient} flex items-center justify-center text-white mb-3 shadow-lg group-hover:scale-110 transition-transform duration-300`}
                                        style={{ boxShadow: `0 8px 24px -4px ${app.shadowColor}` }}
                                    >
                                        <Icon size={24} />
                                    </div>
                                    <h3 className="text-sm font-bold text-white group-hover:text-indigo-300 transition-colors">{app.title}</h3>
                                    <p className="text-[11px] text-gray-400 mt-1 line-clamp-2 leading-relaxed">{app.description}</p>
                                    {matchedMenus.length > 0 && (
                                        <p className="text-[11px] text-indigo-300 mt-1.5 truncate">
                                            → {matchedMenus.map(m => m.label).join(', ')}
                                        </p>
                                    )}
                                </div>
                                <div className="mt-4 pt-3 border-t border-white/5 w-full flex items-center justify-between text-[11px] text-gray-500 group-hover:text-indigo-400 font-semibold transition-colors">
                                    <span>{app.menus.length === 1 ? '1 vista' : `${app.menus.length} vistas`}</span>
                                    <span>→</span>
                                </div>
                            </motion.button>
                        );
                    })}
                </AnimatePresence>
            </div>

            {filteredApps.length === 0 && (
                <div className="text-center py-16 text-gray-500 relative z-10">
                    <Shield size={36} className="mx-auto text-gray-600 mb-2 opacity-40" />
                    <p className="text-sm">No hay apps ni vistas que coincidan con "{searchQuery}".</p>
                </div>
            )}
        </div>
    );
};
