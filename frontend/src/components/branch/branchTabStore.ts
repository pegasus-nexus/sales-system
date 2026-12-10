import { createWorkspaceTabStore, type WorkspaceTab } from '../../navigation/createWorkspaceTabStore';

export type BranchTabItem = WorkspaceTab;

export const useBranchTabStore = createWorkspaceTabStore('pegasus_branch_tab_storage');
