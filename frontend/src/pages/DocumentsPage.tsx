import { useMemo, useRef, useState } from 'react';
import { NavLink, useNavigate, useOutletContext } from 'react-router-dom';
import { DocumentList } from '../components/DocumentList';
import { EmptyState } from '../components/EmptyState';
import { GridIcon, ListIcon, SlidersIcon, TrashIcon, UploadCloudIcon } from '../components/Icons';
import { UploadDropzone } from '../components/UploadDropzone';
import type { WorkspaceOutletContext } from '../layouts/AppLayout';
import type { DocumentViewSection } from '../types/document';

interface DocumentsPageProps {
  section: DocumentViewSection;
}

type StatusFilter = 'all' | 'ready' | 'processing';
type SortKey = 'recent' | 'name' | 'size';

const SECTION_COPY: Record<
  DocumentViewSection,
  { title: string; subtitle: string; emptyTitle: string; emptyDescription: string }
> = {
  all: {
    title: 'All Documents',
    subtitle: 'Browse, organize, and export every active PDF in your workspace.',
    emptyTitle: 'No documents yet',
    emptyDescription: 'Upload a PDF above to start building your document library.',
  },
  recent: {
    title: 'Recent Documents',
    subtitle: 'The files you touched most recently, ready to pick up where you left off.',
    emptyTitle: 'No recent activity',
    emptyDescription: 'Recently viewed and updated PDFs will appear here.',
  },
  starred: {
    title: 'Starred',
    subtitle: 'Quick access to the PDFs you marked as important.',
    emptyTitle: 'No starred documents',
    emptyDescription: 'Click the star on any document card or row to pin it here.',
  },
  shared: {
    title: 'Shared with Me',
    subtitle: 'Preview of team-shared PDFs. Multi-user workspaces and RBAC arrive later.',
    emptyTitle: 'Nothing shared yet',
    emptyDescription: 'Documents shared inside team workspaces will appear here.',
  },
  trash: {
    title: 'Trash',
    subtitle: 'Soft-deleted documents are retained before permanent cleanup.',
    emptyTitle: 'Trash is empty',
    emptyDescription: 'Deleted documents will appear here so you can restore them later.',
  },
};

const LIBRARY_TABS: Array<{ to: string; label: string; end?: boolean }> = [
  { to: '/documents', label: 'All files', end: true },
  { to: '/recent', label: 'Recent' },
  { to: '/starred', label: 'Starred' },
  { to: '/shared', label: 'Shared' },
  { to: '/trash', label: 'Trash' },
];

const STATUS_FILTERS: Array<{ value: StatusFilter; label: string }> = [
  { value: 'all', label: 'All' },
  { value: 'ready', label: 'Ready' },
  { value: 'processing', label: 'Processing' },
];

const SORT_LABELS: Record<SortKey, string> = {
  recent: 'Recently updated',
  name: 'Name (A–Z)',
  size: 'Largest first',
};

export function DocumentsPage({ section }: DocumentsPageProps) {
  const {
    documents,
    searchQuery,
    onClearSearch,
    displayMode,
    onDisplayModeChange,
    onToggleStar,
    onDocumentUploaded,
  } = useOutletContext<WorkspaceOutletContext>();

  const navigate = useNavigate();
  const uploadInputRef = useRef<HTMLInputElement>(null);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');
  const [sortBy, setSortBy] = useState<SortKey>('recent');

  const copy = SECTION_COPY[section];

  const visibleDocuments = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    let list = documents.filter((doc) => {
      if (section === 'trash') return doc.isTrashed;
      if (doc.isTrashed) return false;
      if (section === 'starred') return doc.isStarred;
      if (section === 'shared') return doc.isShared;
      return true;
    });

    if (query) {
      list = list.filter(
        (doc) =>
          doc.title.toLowerCase().includes(query) ||
          doc.folderName.toLowerCase().includes(query),
      );
    }

    if (statusFilter !== 'all') {
      list = list.filter((doc) => doc.status === statusFilter);
    }

    return [...list].sort((a, b) => {
      if (sortBy === 'name') return a.title.localeCompare(b.title);
      if (sortBy === 'size') return b.sizeBytes - a.sizeBytes;
      return new Date(b.updatedAt).getTime() - new Date(a.updatedAt).getTime();
    });
  }, [documents, section, searchQuery, statusFilter, sortBy]);

  return (
    <div className="page-stack">
      <section className="page-heading-panel">
        <div>
          <p className="eyebrow">Document Library</p>
          <h1 className="page-title">{copy.title}</h1>
          <p className="page-subtitle">{copy.subtitle}</p>
        </div>

        {section !== 'trash' && (
          <button
            type="button"
            className="btn-primary btn-with-icon"
            onClick={() => uploadInputRef.current?.click()}
          >
            <UploadCloudIcon width={18} height={18} />
            Upload PDF
          </button>
        )}
      </section>

      <nav className="library-tabs" aria-label="Library sections">
        {LIBRARY_TABS.map((tab) => (
          <NavLink
            key={tab.to}
            to={tab.to}
            end={tab.end}
            className={({ isActive }) =>
              `library-tab ${isActive ? 'library-tab--active' : ''}`
            }
          >
            {tab.label}
          </NavLink>
        ))}
      </nav>

      {section !== 'trash' && (
        <UploadDropzone
          externalInputRef={uploadInputRef}
          onUploadSuccess={onDocumentUploaded}
        />
      )}

      <section className="section-card library-card">
        <div className="library-toolbar">
          <div className="library-toolbar__info">
            <span className="library-count">
              {visibleDocuments.length}{' '}
              {visibleDocuments.length === 1 ? 'document' : 'documents'}
            </span>
            {searchQuery && (
              <span className="library-query">matching “{searchQuery}”</span>
            )}
          </div>

          <div className="library-toolbar__controls">
            {section !== 'trash' && (
              <div className="filter-chips" role="group" aria-label="Filter by status">
                <SlidersIcon width={15} height={15} />
                {STATUS_FILTERS.map((filter) => (
                  <button
                    key={filter.value}
                    type="button"
                    className={`filter-chip ${statusFilter === filter.value ? 'filter-chip--active' : ''}`}
                    onClick={() => setStatusFilter(filter.value)}
                    aria-pressed={statusFilter === filter.value}
                  >
                    {filter.label}
                  </button>
                ))}
              </div>
            )}

            <label className="sort-select">
              <span className="sr-only">Sort documents</span>
              <select
                value={sortBy}
                onChange={(event) => setSortBy(event.target.value as SortKey)}
              >
                {(Object.keys(SORT_LABELS) as SortKey[]).map((key) => (
                  <option key={key} value={key}>
                    {SORT_LABELS[key]}
                  </option>
                ))}
              </select>
            </label>

            <div className="view-toggle" role="group" aria-label="Document view mode">
              <button
                type="button"
                className={`view-toggle__btn ${displayMode === 'grid' ? 'view-toggle__btn--active' : ''}`}
                onClick={() => onDisplayModeChange('grid')}
                aria-label="Grid view"
                aria-pressed={displayMode === 'grid'}
              >
                <GridIcon width={16} height={16} />
              </button>
              <button
                type="button"
                className={`view-toggle__btn ${displayMode === 'table' ? 'view-toggle__btn--active' : ''}`}
                onClick={() => onDisplayModeChange('table')}
                aria-label="Table view"
                aria-pressed={displayMode === 'table'}
              >
                <ListIcon width={16} height={16} />
              </button>
            </div>
          </div>
        </div>

        {visibleDocuments.length === 0 ? (
          <EmptyState
            title={searchQuery || statusFilter !== 'all' ? 'No matching documents' : copy.emptyTitle}
            description={
              searchQuery
                ? `No documents in ${copy.title} match “${searchQuery}”.`
                : statusFilter !== 'all'
                  ? `No documents here are currently marked ${statusFilter}.`
                  : copy.emptyDescription
            }
            icon={section === 'trash' ? <TrashIcon width={28} height={28} /> : undefined}
            action={
              searchQuery ? (
                <button type="button" className="btn-secondary" onClick={onClearSearch}>
                  Clear Search
                </button>
              ) : statusFilter !== 'all' ? (
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setStatusFilter('all')}
                >
                  Clear Filter
                </button>
              ) : (
                <NavLink to="/" className="btn-secondary">
                  Back to Dashboard
                </NavLink>
              )
            }
          />
        ) : (
          <DocumentList
            documents={visibleDocuments}
            displayMode={displayMode}
            onToggleStar={onToggleStar}
            onOpenDocument={(doc) => navigate(`/documents/${encodeURIComponent(doc.id)}`)}
          />
        )}
      </section>
    </div>
  );
}
