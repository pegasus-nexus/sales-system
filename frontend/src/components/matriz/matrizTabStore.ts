import { createWorkspaceTabStore, type WorkspaceTab } from '../../navigation/createWorkspaceTabStore';

export type MatrizTabItem = WorkspaceTab;

export const useMatrizTabStore = createWorkspaceTabStore('pegasus_matriz_tab_storage');
