import { useCallback, useMemo, useState } from 'react';
import { Outlet } from 'react-router-dom';
import { SparklesIcon } from '../components/Icons';
import { Sidebar } from '../components/Sidebar';
import { TopHeader } from '../components/TopHeader';
import {
  MOCK_DOCUMENTS,
  MOCK_NOTIFICATIONS,
  MOCK_USER_PROFILE,
} from '../data/mockDocuments';
import { useApiHealth, type HealthState } from '../hooks/useApiHealth';
import type {
  DocumentDisplayMode,
  DocumentUploadResponse,
  PdfDocumentItem,
} from '../types/document';

export interface WorkspaceOutletContext {
  documents: PdfDocumentItem[];
  searchQuery: string;
  onClearSearch: () => void;
  displayMode: DocumentDisplayMode;
  onDisplayModeChange: (mode: DocumentDisplayMode) => void;
  onToggleStar: (id: string) => void;
  onDocumentUploaded: (result: DocumentUploadResponse) => void;
  onShowNotice: (message: string) => void;
  healthState: HealthState;
  retryHealth: () => void;
}

export function AppLayout() {
  const { state: healthState, retry: retryHealth } = useApiHealth();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [displayMode, setDisplayMode] = useState<DocumentDisplayMode>('grid');
  const [documents, setDocuments] = useState<PdfDocumentItem[]>(MOCK_DOCUMENTS);
  const [notice, setNotice] = useState<string | null>(null);

  const onShowNotice = useCallback((message: string) => {
    setNotice(message);
  }, []);

  const onToggleStar = useCallback((id: string) => {
    setDocuments((prev) =>
      prev.map((doc) => (doc.id === id ? { ...doc, isStarred: !doc.isStarred } : doc)),
    );
  }, []);

  const onDocumentUploaded = useCallback((result: DocumentUploadResponse) => {
    const newDoc: PdfDocumentItem = {
      id: result.document_id,
      title: result.original_filename,
      status: 'ready',
      pageCount: null,
      sizeBytes: result.file_size,
      versionNumber: 1,
      isLikelyScanned: false,
      isStarred: false,
      isShared: false,
      isTrashed: false,
      updatedAt: result.created_at,
      ownerName: MOCK_USER_PROFILE.name,
      folderName: 'Uploads',
    };
    setDocuments((prev) => [newDoc, ...prev]);
  }, []);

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
      onDocumentUploaded,
      onShowNotice,
      healthState,
      retryHealth,
    }),
    [
      documents,
      searchQuery,
      displayMode,
      onToggleStar,
      onDocumentUploaded,
      onShowNotice,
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
            · Day 8 Async Processing
          </span>
        </footer>
      </div>
    </div>
  );
}
