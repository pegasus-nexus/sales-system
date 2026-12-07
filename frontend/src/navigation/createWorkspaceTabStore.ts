import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { getAppById, findMenuForLocation } from './navAccess';

/** Una pestaña = una app. Recuerda la última vista abierta dentro de la app. */
export interface WorkspaceTab {
    id: string;
    shortTitle: string;
    path: string;
}

export interface WorkspaceTabState {
    tabs: WorkspaceTab[];
    activeTabId: string | null;
    isWorkspaceMode: boolean;
    /** Usuario+tenant dueño de las pestañas guardadas. */
    ownerKey: string | null;
    setWorkspaceMode: (enabled: boolean) => void;
    bindOwner: (ownerKey: string) => void;
    openApp: (appId: string, path: string) => void;
    closeTab: (tabId: string) => string;
    closeAllTabs: () => void;
    setActiveTab: (tabId: string) => void;
    syncWithRoute: (pathname: string, search?: string) => void;
}

const LAUNCHER_PATH = '/apps';

const isLauncher = (pathname: string) => pathname === LAUNCHER_PATH || pathname === `${LAUNCHER_PATH}/`;

function upsertTab(tabs: WorkspaceTab[], appId: string, path: string): WorkspaceTab[] {
    const app = getAppById(appId);
    if (!app) return tabs;
    const exists = tabs.some(t => t.id === appId);
    if (exists) return tabs.map(t => (t.id === appId ? { ...t, path } : t));
    return [...tabs, { id: appId, shortTitle: app.shortTitle, path }];
}

export function createWorkspaceTabStore(storageKey: string) {
    return create<WorkspaceTabState>()(
        persist(
            (set, get) => ({
                tabs: [],
                activeTabId: null,
                isWorkspaceMode: true,
                ownerKey: null,

                setWorkspaceMode: enabled => set({ isWorkspaceMode: enabled }),

                bindOwner: ownerKey => {
                    if (get().ownerKey === ownerKey) return;
                    // Otro usuario en el mismo navegador: no heredar sus pestañas.
                    set({ ownerKey, tabs: [], activeTabId: null });
                },

                openApp: (appId, path) => {
                    set({ tabs: upsertTab(get().tabs, appId, path), activeTabId: appId });
                },

                closeTab: tabId => {
                    const { tabs, activeTabId } = get();
                    const index = tabs.findIndex(t => t.id === tabId);
                    const remaining = tabs.filter(t => t.id !== tabId);
                    let nextActive = activeTabId;
                    if (activeTabId === tabId) {
                        nextActive = remaining.length ? remaining[Math.min(index, remaining.length - 1)].id : null;
                    }
                    set({ tabs: remaining, activeTabId: nextActive });
                    return remaining.find(t => t.id === nextActive)?.path ?? LAUNCHER_PATH;
                },

                closeAllTabs: () => set({ tabs: [], activeTabId: null }),

                setActiveTab: tabId => set({ activeTabId: tabId }),

                syncWithRoute: (pathname, search = '') => {
                    if (isLauncher(pathname)) {
                        set({ activeTabId: null });
                        return;
                    }
                    const menu = findMenuForLocation(pathname, search);
                    if (!menu) return;
                    const path = search ? `${pathname}${search}` : pathname;
                    set({ tabs: upsertTab(get().tabs, menu.appId, path), activeTabId: menu.appId });
                },
            }),
            {
                name: storageKey,
                // v2: las pestañas pasan a ser apps del registro único.
                version: 2,
                migrate: (persisted: unknown) => {
                    const prev = (persisted || {}) as Partial<WorkspaceTabState>;
                    return { isWorkspaceMode: prev.isWorkspaceMode ?? true, tabs: [] as WorkspaceTab[], activeTabId: null, ownerKey: null };
                },
                partialize: s => ({ tabs: s.tabs, activeTabId: s.activeTabId, isWorkspaceMode: s.isWorkspaceMode, ownerKey: s.ownerKey }),
            },
        ),
    );
}
