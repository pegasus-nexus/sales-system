import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { ChevronDown } from 'lucide-react';
import { useNavContext } from '../../navigation/useNavContext';
import { findMenuForLocation, getVisibleApps, isMenuActive } from '../../navigation/navAccess';
import type { NavMenu } from '../../navigation/navTypes';

type Entry = { kind: 'menu'; menu: NavMenu } | { kind: 'group'; name: string; menus: NavMenu[] };

/** Menús sueltos quedan como links; los que comparten `group` van en un desplegable. */
function buildEntries(menus: NavMenu[]): Entry[] {
    const entries: Entry[] = [];
    for (const menu of menus) {
        if (!menu.group) {
            entries.push({ kind: 'menu', menu });
            continue;
        }
        const existing = entries.find((e): e is Extract<Entry, { kind: 'group' }> => e.kind === 'group' && e.name === menu.group);
        if (existing) existing.menus.push(menu);
        else entries.push({ kind: 'group', name: menu.group, menus: [menu] });
    }
    // Un grupo de un solo menú no necesita desplegable.
    return entries.map(e => (e.kind === 'group' && e.menus.length === 1 ? { kind: 'menu', menu: e.menus[0] } : e));
}

const linkClass = (active: boolean) =>
    `h-8 px-3 rounded-lg flex items-center gap-1.5 text-xs font-semibold whitespace-nowrap transition-colors ${
        active ? 'bg-indigo-50 text-indigo-700' : 'text-gray-600 hover:text-gray-900 hover:bg-gray-100'
    }`;

/**
 * Barra de la app actual (idea del navbar de Odoo): muestra TODAS las vistas
 * de la app abierta, así nada queda escondido detrás de un solo ícono.
 */
export const AppMenuBar: React.FC = () => {
    const location = useLocation();
    const ctx = useNavContext();
    // El desplegable abierto queda atado a la URL: al navegar se cierra solo.
    const locationKey = location.pathname + location.search;
    const [openState, setOpenState] = useState<{ key: string; name: string } | null>(null);
    const openGroup = openState?.key === locationKey ? openState.name : null;
    const setOpenGroup = (name: string | null) => setOpenState(name ? { key: locationKey, name } : null);
    // El desplegable vive fuera del contenedor con scroll horizontal (que lo recortaría).
    const [dropdownLeft, setDropdownLeft] = useState(0);
    const barRef = useRef<HTMLDivElement>(null);

    const current = findMenuForLocation(location.pathname, location.search);
    const app = useMemo(
        () => (current ? getVisibleApps(ctx).find(a => a.id === current.appId) : undefined),
        [ctx, current],
    );

    useEffect(() => {
        const onClick = (e: MouseEvent) => {
            if (barRef.current && !barRef.current.contains(e.target as Node)) setOpenState(null);
        };
        document.addEventListener('mousedown', onClick);
        return () => document.removeEventListener('mousedown', onClick);
    }, []);

    if (!app || app.menus.length < 2) return null;

    const Icon = app.icon;
    const entries = buildEntries(app.menus);
    const active = (m: NavMenu) => isMenuActive(m, location.pathname, location.search);

    return (
        <nav
            ref={barRef}
            aria-label={`Menú de ${app.title}`}
            className="h-11 shrink-0 bg-white border-b border-gray-200 flex items-center gap-1 px-3 sm:px-4 text-gray-900 relative z-30"
        >
            <div className="flex items-center gap-2 pr-3 mr-1 border-r border-gray-200 shrink-0">
                <div className={`w-6 h-6 rounded-md bg-gradient-to-br ${app.gradient} text-white flex items-center justify-center`}>
                    <Icon size={13} />
                </div>
                <span className="text-sm font-bold hidden sm:inline">{app.title}</span>
            </div>

            <div className="flex items-center gap-0.5 min-w-0 overflow-x-auto hide-scrollbar">
                {entries.map(entry => {
                    if (entry.kind === 'menu') {
                        return (
                            <Link key={entry.menu.id} to={entry.menu.path} className={linkClass(active(entry.menu))}>
                                {entry.menu.label}
                            </Link>
                        );
                    }
                    const groupActive = entry.menus.some(active);
                    const isOpen = openGroup === entry.name;
                    return (
                        <button
                            key={entry.name}
                            type="button"
                            aria-haspopup="menu"
                            aria-expanded={isOpen}
                            onClick={e => {
                                const rect = (e.currentTarget as HTMLElement).getBoundingClientRect();
                                setDropdownLeft(rect.left - (barRef.current?.getBoundingClientRect().left ?? 0));
                                setOpenGroup(isOpen ? null : entry.name);
                            }}
                            className={linkClass(groupActive)}
                        >
                            {entry.name}
                            <ChevronDown size={13} className={`transition-transform ${isOpen ? 'rotate-180' : ''}`} />
                        </button>
                    );
                })}
            </div>

            {entries.map(entry =>
                entry.kind === 'group' && openGroup === entry.name ? (
                    <div
                        key={`dd-${entry.name}`}
                        role="menu"
                        style={{ left: dropdownLeft }}
                        className="absolute top-full mt-1 min-w-[220px] bg-white border border-gray-200 rounded-xl shadow-xl p-1.5"
                    >
                        {entry.menus.map(menu => {
                            const MenuIcon = menu.icon;
                            return (
                                <Link
                                    key={menu.id}
                                    role="menuitem"
                                    to={menu.path}
                                    className={`flex items-center gap-2 px-2.5 py-2 rounded-lg text-xs font-semibold ${
                                        active(menu) ? 'bg-indigo-50 text-indigo-700' : 'text-gray-700 hover:bg-gray-100'
                                    }`}
                                >
                                    <MenuIcon size={14} className="text-gray-400" />
                                    {menu.label}
                                </Link>
                            );
                        })}
                    </div>
                ) : null,
            )}
        </nav>
    );
};
