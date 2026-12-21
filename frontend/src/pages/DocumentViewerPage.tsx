import { useState } from 'react';
import { useNavigate, useOutletContext, useParams } from 'react-router-dom';
import { PageOrganizer } from '../components/PdfViewer/PageOrganizer';
import { PdfViewer } from '../components/PdfViewer/PdfViewer';
import { FileTextIcon, GripVerticalIcon } from '../components/Icons';
import type { WorkspaceOutletContext } from '../layouts/AppLayout';

type ViewerMode = 'view' | 'organize';

export function DocumentViewerPage() {
  const { documentId = '' } = useParams<{ documentId: string }>();
  const navigate = useNavigate();
  const { documents } = useOutletContext<WorkspaceOutletContext>();
  const [mode, setMode] = useState<ViewerMode>('view');

  const matched = documents.find((doc) => doc.id === documentId);
  const handleBack = () => navigate('/documents');

  return (
    <div className="document-workspace">
      <div className="viewer-mode-switch" role="group" aria-label="Document viewer mode">
        <button
          type="button"
          className={`viewer-mode-switch__btn ${mode === 'view' ? 'viewer-mode-switch__btn--active' : ''}`}
          aria-pressed={mode === 'view'}
          onClick={() => setMode('view')}
        >
          <FileTextIcon width={16} height={16} />
          View PDF
        </button>
        <button
          type="button"
          className={`viewer-mode-switch__btn viewer-mode-switch__btn--edit ${mode === 'organize' ? 'viewer-mode-switch__btn--active' : ''}`}
          aria-pressed={mode === 'organize'}
          title="Reorder, rotate, duplicate, or delete pages"
          onClick={() => setMode('organize')}
        >
          <GripVerticalIcon width={16} height={16} />
          Edit PDF
        </button>
      </div>

      {mode === 'view' ? (
        <PdfViewer
          documentId={documentId}
          title={matched?.title}
          onBack={handleBack}
        />
      ) : (
        <PageOrganizer
          key={documentId}
          documentId={documentId}
          title={matched?.title}
          onBack={handleBack}
        />
      )}
    </div>
  );
}
