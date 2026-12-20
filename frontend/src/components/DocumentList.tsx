import { formatFileSize, formatShortDate } from '../data/mockDocuments';
import type { DocumentDisplayMode, PdfDocumentItem } from '../types/document';
import { ArrowRightIcon, FileTextIcon, StarIcon, UsersIcon } from './Icons';

interface DocumentListProps {
  documents: PdfDocumentItem[];
  displayMode: DocumentDisplayMode;
  onToggleStar: (id: string) => void;
  onOpenDocument: (doc: PdfDocumentItem) => void;
}

function StatusLabel({ status }: { status: PdfDocumentItem['status'] }) {
  const labels = {
    ready: 'Ready',
    processing: 'Processing',
    error: 'Error',
  };
  return <span className={`doc-status doc-status--${status}`}>{labels[status]}</span>;
}

export function DocumentList({
  documents,
  displayMode,
  onToggleStar,
  onOpenDocument,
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
                  <button
                    type="button"
                    className={`star-btn ${doc.isStarred ? 'star-btn--active' : ''}`}
                    onClick={() => onToggleStar(doc.id)}
                    aria-label={
                      doc.isStarred ? `Unstar ${doc.title}` : `Star ${doc.title}`
                    }
                    aria-pressed={doc.isStarred}
                  >
                    <StarIcon width={16} height={16} filled={doc.isStarred} />
                  </button>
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
            <button
              type="button"
              className={`star-btn ${doc.isStarred ? 'star-btn--active' : ''}`}
              onClick={() => onToggleStar(doc.id)}
              aria-label={doc.isStarred ? `Unstar ${doc.title}` : `Star ${doc.title}`}
              aria-pressed={doc.isStarred}
            >
              <StarIcon width={16} height={16} filled={doc.isStarred} />
            </button>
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
              <span>
                {doc.pageCount === null
                  ? 'Pages pending'
                  : `${doc.pageCount} pages`}
              </span>
              <span>·</span>
              <span>{formatFileSize(doc.sizeBytes)}</span>
              <span>·</span>
              <span>{doc.folderName}</span>
            </div>
            <p className="doc-card__date">Updated {formatShortDate(doc.updatedAt)}</p>
          </div>
        </article>
      ))}
    </div>
  );
}
