import { useMemo, useRef } from 'react';
import { Link, useNavigate, useOutletContext } from 'react-router-dom';
import { DocumentList } from '../components/DocumentList';
import { EmptyState } from '../components/EmptyState';
import { FeatureCard } from '../components/FeatureCard';
import {
  ActivityIcon,
  ArrowRightIcon,
  BoltIcon,
  FileTextIcon,
  GridIcon,
  ListIcon,
  ShieldCheckIcon,
  SparklesIcon,
  StarIcon,
  UploadCloudIcon,
  UsersIcon,
} from '../components/Icons';
import { StatusBadge } from '../components/StatusBadge';
import { UploadDropzone } from '../components/UploadDropzone';
import { MOCK_FEATURES, MOCK_USER_PROFILE } from '../data/mockDocuments';
import type { WorkspaceOutletContext } from '../layouts/AppLayout';

export function DashboardPage() {
  const {
    documents,
    searchQuery,
    onClearSearch,
    displayMode,
    onDisplayModeChange,
    onToggleStar,
    onDocumentUploaded,
    healthState,
    retryHealth,
  } = useOutletContext<WorkspaceOutletContext>();

  const navigate = useNavigate();
  const uploadInputRef = useRef<HTMLInputElement>(null);

  const activeDocuments = useMemo(
    () => documents.filter((doc) => !doc.isTrashed),
    [documents],
  );

  const filteredRecent = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    const sorted = [...activeDocuments].sort(
      (a, b) => new Date(b.updatedAt).getTime() - new Date(a.updatedAt).getTime(),
    );
    const matching = query
      ? sorted.filter(
          (doc) =>
            doc.title.toLowerCase().includes(query) ||
            doc.folderName.toLowerCase().includes(query),
        )
      : sorted;
    return matching.slice(0, 6);
  }, [activeDocuments, searchQuery]);

  const stats = useMemo(() => {
    const total = activeDocuments.length;
    const starred = activeDocuments.filter((d) => d.isStarred).length;
    const shared = activeDocuments.filter((d) => d.isShared).length;
    const scanned = activeDocuments.filter((d) => d.isLikelyScanned).length;

    return [
      {
        label: 'Total Documents',
        value: total,
        hint: 'Active PDFs in library',
        trend: '+2 this week',
        tone: 'red',
        icon: FileTextIcon,
      },
      {
        label: 'Starred',
        value: starred,
        hint: 'Pinned for quick access',
        trend: 'Ready',
        tone: 'amber',
        icon: StarIcon,
      },
      {
        label: 'Shared',
        value: shared,
        hint: 'Team workspace preview',
        trend: 'R2',
        tone: 'blue',
        icon: UsersIcon,
      },
      {
        label: 'Scanned',
        value: scanned,
        hint: 'OCR recommended',
        trend: 'R2',
        tone: 'violet',
        icon: BoltIcon,
      },
    ];
  }, [activeDocuments]);

  const firstName = MOCK_USER_PROFILE.name.split(' ')[0];

  return (
    <div className="page-stack">
      <section className="hero-panel">
        <div className="hero-panel__glow" aria-hidden="true" />
        <div className="hero-panel__content">
          <span className="hero-panel__badge">
            <SparklesIcon width={14} height={14} />
            Day 7 · Polished Workspace
          </span>
          <p className="eyebrow">Workspace Overview</p>
          <h1 className="page-title">Welcome back, {firstName}</h1>
          <p className="page-subtitle">
            Organize, review, and prepare PDFs in one focused browser workspace.
          </p>
          <div className="hero-panel__actions">
            <button
              type="button"
              className="btn-primary btn-with-icon"
              onClick={() => uploadInputRef.current?.click()}
            >
              <UploadCloudIcon width={18} height={18} />
              Upload PDF
            </button>
            <Link to="/documents" className="btn-ghost btn-with-icon">
              Browse library
              <ArrowRightIcon width={16} height={16} />
            </Link>
          </div>
        </div>

        <div className="hero-panel__visual" aria-hidden="true">
          <div className="hero-sheet hero-sheet--back" />
          <div className="hero-sheet hero-sheet--front">
            <div className="hero-sheet__bar" />
            <span className="hero-sheet__line" />
            <span className="hero-sheet__line" />
            <span className="hero-sheet__line hero-sheet__line--short" />
            <span className="hero-sheet__tag">PDF</span>
          </div>
          <span className="hero-orb hero-orb--one" />
          <span className="hero-orb hero-orb--two" />
        </div>
      </section>

      <UploadDropzone
        externalInputRef={uploadInputRef}
        onUploadSuccess={onDocumentUploaded}
      />

      <section className="kpi-grid" aria-label="Workspace summary">
        {stats.map(({ label, value, hint, trend, tone, icon: Icon }) => (
          <article key={label} className={`kpi-card kpi-card--${tone}`}>
            <div className="kpi-card__top">
              <span className="kpi-card__icon">
                <Icon width={18} height={18} />
              </span>
              <span className="kpi-card__trend">{trend}</span>
            </div>
            <span className="kpi-card__label">{label}</span>
            <strong className="kpi-card__value">{value}</strong>
            <span className="kpi-card__hint">{hint}</span>
          </article>
        ))}
      </section>

      <section className="section-card" aria-labelledby="recent-docs-heading">
        <div className="section-card__header">
          <div>
            <p className="section-eyebrow">Your workspace</p>
            <h2 id="recent-docs-heading">Recent Documents</h2>
            <p className="section-card__meta">
              Originals stay untouched. Organize pages locally, then export as a new version.
            </p>
          </div>
          <div className="section-card__controls">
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
            <Link to="/documents" className="btn-secondary btn-sm btn-with-icon">
              View all
              <ArrowRightIcon width={14} height={14} />
            </Link>
          </div>
        </div>

        {filteredRecent.length === 0 ? (
          <EmptyState
            title="No matching documents"
            description={
              searchQuery
                ? `No sample documents match "${searchQuery}". Try clearing your search filter.`
                : 'Upload your first PDF to get started.'
            }
            action={
              searchQuery ? (
                <button type="button" className="btn-secondary" onClick={onClearSearch}>
                  Clear Search
                </button>
              ) : undefined
            }
          />
        ) : (
          <DocumentList
            documents={filteredRecent}
            displayMode={displayMode}
            onToggleStar={onToggleStar}
            onOpenDocument={(doc) => navigate(`/documents/${encodeURIComponent(doc.id)}`)}
          />
        )}
      </section>

      <section className="section-card" aria-labelledby="roadmap-heading">
        <div className="section-card__header">
          <div>
            <p className="section-eyebrow">Coming next</p>
            <h2 id="roadmap-heading">Built for the full PDF lifecycle</h2>
            <p className="section-card__meta">
              The shell is ready for the planned editor, workspace, and enterprise milestones.
            </p>
          </div>
          <Link to="/settings" className="btn-secondary btn-sm btn-with-icon">
            See roadmap
            <ArrowRightIcon width={14} height={14} />
          </Link>
        </div>
        <div className="feature-grid">
          {MOCK_FEATURES.map((feature) => (
            <FeatureCard key={feature.title} feature={feature} />
          ))}
        </div>
      </section>

      <section className="section-card section-card--compact" aria-labelledby="api-health-heading">
        <div className="api-health-panel">
          <span className="api-health-panel__icon" aria-hidden="true">
            {healthState.status === 'online' ? (
              <ShieldCheckIcon width={22} height={22} />
            ) : (
              <ActivityIcon width={22} height={22} />
            )}
          </span>
          <div className="api-health-panel__body">
            <p className="section-eyebrow">Backend connection</p>
            <h2 id="api-health-heading">API Connectivity</h2>
            <p className="section-card__meta">
              {healthState.status === 'online'
                ? `${healthState.data.service} v${healthState.data.version} · ${healthState.data.environment}`
                : healthState.status === 'offline'
                  ? healthState.error
                  : 'Checking FastAPI health endpoint…'}
            </p>
          </div>
          <div className="api-row__actions">
            <StatusBadge status={healthState.status} />
            <button type="button" className="btn-secondary btn-sm" onClick={retryHealth}>
              Retry
            </button>
          </div>
        </div>
      </section>
    </div>
  );
}
