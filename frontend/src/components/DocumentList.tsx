import { formatFileSize, formatShortDate } from '../data/mockDocuments';
import type { DocumentDisplayMode, PdfDocumentItem } from '../types/document';
import {
  ArrowRightIcon,
  FileTextIcon,
  PencilIcon,
  RotateCcwIcon,
  StarIcon,
  TrashIcon,
  UsersIcon,
} from './Icons';

type DocumentAction = (doc: PdfDocumentItem) => void | Promise<void>;

interface DocumentListProps {
  documents: PdfDocumentItem[];
  displayMode: DocumentDisplayMode;
  onToggleStar: (id: string) => void | Promise<void>;
  onOpenDocument: (doc: PdfDocumentItem) => void;
  onRename?: DocumentAction;
  onDelete?: DocumentAction;
  onRestore?: DocumentAction;
  busyIds?: ReadonlySet<string>;
}

function StatusLabel({ status }: { status: PdfDocumentItem['status'] }) {
  const labels = {
    ready: 'Ready',
    processing: 'Processing',
    error: 'Error',
  };
  return <span className={`doc-status doc-status--${status}`}>{labels[status]}</span>;
}

interface RowActionsProps {
  doc: PdfDocumentItem;
  onToggleStar: (id: string) => void | Promise<void>;
  onRename?: DocumentAction;
  onDelete?: DocumentAction;
  onRestore?: DocumentAction;
  isBusy: boolean;
  includeStar?: boolean;
}

function RowActions({
  doc,
  onToggleStar,
  onRename,
  onDelete,
  onRestore,
  isBusy,
  includeStar = true,
}: RowActionsProps) {
  if (isBusy) {
    return <span className="doc-action-busy">Saving…</span>;
  }

  return (
    <div className="doc-action-group">
      {includeStar && !doc.isTrashed && (
        <button
          type="button"
          className={`star-btn ${doc.isStarred ? 'star-btn--active' : ''}`}
          onClick={() => void onToggleStar(doc.id)}
          aria-label={doc.isStarred ? `Unstar ${doc.title}` : `Star ${doc.title}`}
          aria-pressed={doc.isStarred}
          title={doc.isStarred ? 'Remove star' : 'Star document'}
        >
          <StarIcon width={16} height={16} filled={doc.isStarred} />
        </button>
      )}
      {doc.isTrashed ? (
        onRestore && (
          <button
            type="button"
            className="icon-action-btn"
            onClick={() => void onRestore(doc)}
            aria-label={`Restore ${doc.title}`}
            title="Restore document"
          >
            <RotateCcwIcon width={16} height={16} />
          </button>
        )
      ) : (
        <>
          {onRename && (
            <button
              type="button"
              className="icon-action-btn"
              onClick={() => onRename(doc)}
              aria-label={`Rename ${doc.title}`}
              title="Rename document"
            >
              <PencilIcon width={16} height={16} />
            </button>
          )}
          {onDelete && (
            <button
              type="button"
              className="icon-action-btn icon-action-btn--danger"
              onClick={() => onDelete(doc)}
              aria-label={`Move ${doc.title} to trash`}
              title="Move to trash"
            >
              <TrashIcon width={16} height={16} />
            </button>
          )}
        </>
      )}
    </div>
  );
}

export function DocumentList({
  documents,
  displayMode,
  onToggleStar,
  onOpenDocument,
  onRename,
  onDelete,
  onRestore,
  busyIds,
}: DocumentListProps) {
  if (displayMode === 'table') {
    return (
      <div className="table-wrap">
        <table className="doc-table">
          <thead>
            <tr>
              <th scope="col">Document</th>
              <th scope="col">Folder</th>
              <th scope="col">Status</th>
              <th scope="col">Pages</th>
              <th scope="col">Size</th>
              <th scope="col">Modified</th>
              <th scope="col" className="col-actions">
                Actions
              </th>
            </tr>
          </thead>
          <tbody>
            {documents.map((doc) => (
              <tr key={doc.id}>
                <td>
                  <div className="doc-cell">
                    <span className="doc-thumb doc-thumb--sm" aria-hidden="true">
                      <FileTextIcon width={16} height={16} />
                    </span>
                    <div className="doc-cell__text">
                      <button
                        type="button"
                        className="doc-title-btn"
                        onClick={() => onOpenDocument(doc)}
                      >
                        {doc.title}
                      </button>
                      <div className="doc-badges">
                        <span className="mini-tag">v{doc.versionNumber}</span>
                        {doc.isLikelyScanned && (
                          <span className="mini-tag mini-tag--warn">Scanned · OCR in R2</span>
                        )}
                        {doc.isShared && (
                          <span className="mini-tag mini-tag--info">
                            <UsersIcon width={11} height={11} /> Shared
                          </span>
                        )}
                      </div>
                    </div>
                  </div>
                </td>
                <td>{doc.folderName}</td>
                <td>
                  <StatusLabel status={doc.status} />
                </td>
                <td>{doc.pageCount === null ? '—' : doc.pageCount}</td>
                <td>{formatFileSize(doc.sizeBytes)}</td>
                <td>{formatShortDate(doc.updatedAt)}</td>
                <td className="col-actions">
                  <RowActions
                    doc={doc}
                    onToggleStar={onToggleStar}
                    onRename={onRename}
                    onDelete={onDelete}
                    onRestore={onRestore}
                    isBusy={busyIds?.has(doc.id) ?? false}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  return (
    <div className="doc-grid">
      {documents.map((doc) => (
        <article key={doc.id} className="doc-card">
          <div className="doc-card__preview">
            <div className="doc-preview-sheet" aria-hidden="true">
              <span className="doc-preview-sheet__bar" />
              <span className="doc-preview-sheet__line" />
              <span className="doc-preview-sheet__line" />
              <span className="doc-preview-sheet__line doc-preview-sheet__line--short" />
              <span className="doc-preview-sheet__tag">PDF</span>
            </div>
            <button
              type="button"
              className="doc-card__open"
              onClick={() => onOpenDocument(doc)}
              aria-label={`Open ${doc.title}`}
            >
              Open
              <ArrowRightIcon width={14} height={14} />
            </button>
            {!doc.isTrashed && !(busyIds?.has(doc.id) ?? false) && (
              <button
                type="button"
                className={`star-btn ${doc.isStarred ? 'star-btn--active' : ''}`}
                onClick={() => void onToggleStar(doc.id)}
                aria-label={doc.isStarred ? `Unstar ${doc.title}` : `Star ${doc.title}`}
                aria-pressed={doc.isStarred}
              >
                <StarIcon width={16} height={16} filled={doc.isStarred} />
              </button>
            )}
          </div>

          <div className="doc-card__body">
            <button
              type="button"
              className="doc-title-btn doc-card__title"
              onClick={() => onOpenDocument(doc)}
            >
              {doc.title}
            </button>

            <div className="doc-badges">
              <StatusLabel status={doc.status} />
              <span className="mini-tag">v{doc.versionNumber}</span>
              {doc.isLikelyScanned && (
                <span className="mini-tag mini-tag--warn">Scanned</span>
              )}
              {doc.isShared && (
                <span className="mini-tag mini-tag--info">
                  <UsersIcon width={11} height={11} /> Shared
                </span>
              )}
            </div>

            <div className="doc-card__meta">
              <span>{doc.pageCount === null ? 'Pages pending' : `${doc.pageCount} pages`}</span>
              <span>·</span>
              <span>{formatFileSize(doc.sizeBytes)}</span>
              <span>·</span>
              <span>{doc.folderName}</span>
            </div>
            <p className="doc-card__date">Updated {formatShortDate(doc.updatedAt)}</p>
            <RowActions
              doc={doc}
              onToggleStar={onToggleStar}
              onRename={onRename}
              onDelete={onDelete}
              onRestore={onRestore}
              isBusy={busyIds?.has(doc.id) ?? false}
              includeStar={false}
            />
          </div>
        </article>
      ))}
    </div>
  );
}
