import { useCallback, useMemo, useState } from 'react';
import { Outlet } from 'react-router-dom';
import { SparklesIcon } from '../components/Icons';
import { Sidebar } from '../components/Sidebar';
import { TopHeader } from '../components/TopHeader';
import { MOCK_NOTIFICATIONS, MOCK_USER_PROFILE } from '../data/mockDocuments';
import { useApiHealth, type HealthState } from '../hooks/useApiHealth';
import { useDocuments } from '../hooks/useDocuments';
import { describeApiError } from '../services/api';
import type {
  DocumentDisplayMode,
  DocumentUpdateRequest,
  DocumentUploadResponse,
  PdfDocumentItem,
} from '../types/document';

export interface WorkspaceOutletContext {
  documents: PdfDocumentItem[];
  searchQuery: string;
  onClearSearch: () => void;
  displayMode: DocumentDisplayMode;
  onDisplayModeChange: (mode: DocumentDisplayMode) => void;
  onToggleStar: (id: string) => Promise<void>;
  onUpdateMetadata: (id: string, payload: DocumentUpdateRequest) => Promise<void>;
  onDeleteDocument: (id: string) => Promise<void>;
  onRestoreDocument: (id: string) => Promise<void>;
  onDocumentUploaded: (result: DocumentUploadResponse) => void;
  onShowNotice: (message: string) => void;
  documentsLoading: boolean;
  documentsError: string | null;
  pendingDocumentIds: ReadonlySet<string>;
  onRefreshDocuments: () => void;
  healthState: HealthState;
  retryHealth: () => void;
}

export function AppLayout() {
  const { state: healthState, retry: retryHealth } = useApiHealth();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [displayMode, setDisplayMode] = useState<DocumentDisplayMode>('grid');
  const [notice, setNotice] = useState<string | null>(null);
  const {
    documents,
    isLoading: documentsLoading,
    error: documentsError,
    pendingIds,
    refresh,
    addUploadedDocument,
    updateMetadata,
    toggleStar,
    deleteOne,
    restoreOne,
  } = useDocuments();

  const onShowNotice = useCallback((message: string) => {
    setNotice(message);
  }, []);

  const onToggleStar = useCallback(
    async (id: string) => {
      try {
        await toggleStar(id);
      } catch (err: unknown) {
        onShowNotice(describeApiError(err, 'Unable to update the star state.'));
      }
    },
    [onShowNotice, toggleStar],
  );

  const onUpdateMetadata = useCallback(
    async (id: string, payload: DocumentUpdateRequest) => {
      await updateMetadata(id, payload);
    },
    [updateMetadata],
  );

  const onDeleteDocument = useCallback(
    async (id: string) => {
      await deleteOne(id);
    },
    [deleteOne],
  );

  const onRestoreDocument = useCallback(
    async (id: string) => {
      await restoreOne(id);
    },
    [restoreOne],
  );

  const onDocumentUploaded = useCallback(
    (result: DocumentUploadResponse) => {
      addUploadedDocument(result);
    },
    [addUploadedDocument],
  );

  const onRefreshDocuments = useCallback(() => {
    void refresh().catch((err: unknown) => {
      onShowNotice(describeApiError(err, 'Unable to refresh documents.'));
    });
  }, [onShowNotice, refresh]);

  const counts = useMemo(
    () => ({
      all: documents.filter((d) => !d.isTrashed).length,
      starred: documents.filter((d) => !d.isTrashed && d.isStarred).length,
      shared: documents.filter((d) => !d.isTrashed && d.isShared).length,
      trash: documents.filter((d) => d.isTrashed).length,
    }),
    [documents],
  );

  const storageBytes = useMemo(
    () => documents.reduce((total, doc) => total + doc.sizeBytes, 0),
    [documents],
  );

  const outletContext: WorkspaceOutletContext = useMemo(
    () => ({
      documents,
      searchQuery,
      onClearSearch: () => setSearchQuery(''),
      displayMode,
      onDisplayModeChange: setDisplayMode,
      onToggleStar,
      onUpdateMetadata,
      onDeleteDocument,
      onRestoreDocument,
      onDocumentUploaded,
      onShowNotice,
      documentsLoading,
      documentsError,
      pendingDocumentIds: pendingIds,
      onRefreshDocuments,
      healthState,
      retryHealth,
    }),
    [
      documents,
      searchQuery,
      displayMode,
      onToggleStar,
      onUpdateMetadata,
      onDeleteDocument,
      onRestoreDocument,
      onDocumentUploaded,
      onShowNotice,
      documentsLoading,
      documentsError,
      pendingIds,
      onRefreshDocuments,
      healthState,
      retryHealth,
    ],
  );

  return (
    <div className="dashboard-shell">
      <Sidebar
        isOpen={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        counts={counts}
        storageBytes={storageBytes}
      />

      <div className="dashboard-main">
        <TopHeader
          searchQuery={searchQuery}
          onSearchChange={setSearchQuery}
          onOpenMenu={() => setSidebarOpen(true)}
          apiStatus={healthState.status}
          notifications={MOCK_NOTIFICATIONS}
          user={MOCK_USER_PROFILE}
        />

        {documentsError && (
          <div className="preview-banner preview-banner--error" role="alert">
            <span className="preview-banner__icon" aria-hidden="true">
              <SparklesIcon width={17} height={17} />
            </span>
            <span>Document library unavailable: {documentsError}</span>
            <button
              type="button"
              className="preview-banner__dismiss"
              onClick={onRefreshDocuments}
            >
              Retry
            </button>
          </div>
        )}

        {notice && (
          <div className="preview-banner" role="status" aria-live="polite">
            <span className="preview-banner__icon" aria-hidden="true">
              <SparklesIcon width={17} height={17} />
            </span>
            <span>{notice}</span>
            <button
              type="button"
              className="preview-banner__dismiss"
              onClick={() => setNotice(null)}
              aria-label="Dismiss notice"
            >
              Dismiss
            </button>
          </div>
        )}

        <main className="workspace-content">
          <Outlet context={outletContext} />
        </main>

        <footer className="workspace-footer">
          <span>PDFMaster · Professional PDF Workspace</span>
          <span>
            Built with{' '}
            <a
              href="http://muhammadzaidportfolio.netlify.app/"
              target="_blank"
              rel="noopener noreferrer"
            >
              Muhammad Zaid
            </a>{' '}
            · Document CRUD + Async Processing
          </span>
        </footer>
      </div>
    </div>
  );
}
