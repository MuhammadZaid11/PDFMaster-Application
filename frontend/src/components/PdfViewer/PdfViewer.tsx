import { useCallback, useEffect, useRef, useState } from 'react';
import { usePdfDocument } from '../../hooks/usePdfDocument';
import { ApiError, getDocumentContent } from '../../services/api';
import { AlertCircleIcon } from '../Icons';
import { PdfCanvasPage } from './PdfCanvasPage';
import { PdfToolbar } from './PdfToolbar';

export interface PdfViewerProps {
  documentId: string;
  title?: string;
  onBack: () => void;
}

const MIN_ZOOM = 0.25;
const MAX_ZOOM = 4.0;
const ZOOM_STEP = 0.25;

/**
 * Reusable, standalone PDF.js viewer decoupled from dashboard state.
 * SECURITY NOTE: Authentication/RBAC are not implemented yet (dev preview only).
 */
export function PdfViewer({ documentId, title, onBack }: PdfViewerProps) {
  const { pdfDoc, numPages, loading, error, reload } = usePdfDocument(documentId);
  const [pageNumber, setPageNumber] = useState(1);
  const [manualScale, setManualScale] = useState(1);
  const [displayScale, setDisplayScale] = useState(1);
  const [fitToWidth, setFitToWidth] = useState(true);
  const [renderError, setRenderError] = useState<string | null>(null);
  const [containerWidth, setContainerWidth] = useState(0);

  const stageRef = useRef<HTMLDivElement>(null);

  // Reset pagination/errors cleanly whenever switching to a different document.
  useEffect(() => {
    setPageNumber(1);
    setRenderError(null);
    setFitToWidth(true);
    setManualScale(1);
    setDisplayScale(1);
  }, [documentId]);

  // Track responsive viewport width so Fit Width recalculates on resize.
  useEffect(() => {
    const element = stageRef.current;
    if (!element) return undefined;

    const updateWidth = () => setContainerWidth(element.clientWidth);
    updateWidth();

    if (typeof ResizeObserver === 'undefined') {
      window.addEventListener('resize', updateWidth);
      return () => window.removeEventListener('resize', updateWidth);
    }

    const observer = new ResizeObserver((entries) => {
      const width = entries[0]?.contentRect.width;
      if (width && width > 0) {
        setContainerWidth(width);
      }
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const handlePageChange = useCallback(
    (nextPage: number) => {
      if (numPages <= 0) return;
      const clamped = Math.min(Math.max(1, nextPage), numPages);
      setRenderError(null);
      setPageNumber(clamped);
    },
    [numPages],
  );

  const handleZoomIn = useCallback(() => {
    setFitToWidth(false);
    setManualScale(Math.min(MAX_ZOOM, Math.round((displayScale + ZOOM_STEP) * 100) / 100));
  }, [displayScale]);

  const handleZoomOut = useCallback(() => {
    setFitToWidth(false);
    setManualScale(Math.max(MIN_ZOOM, Math.round((displayScale - ZOOM_STEP) * 100) / 100));
  }, [displayScale]);

  const handleToggleFitWidth = useCallback(() => {
    setFitToWidth((prev) => {
      if (prev) {
        setManualScale(Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, displayScale)));
      }
      return !prev;
    });
  }, [displayScale]);

  const handleEffectiveScaleChange = useCallback((nextScale: number) => {
    setDisplayScale(nextScale);
  }, []);

  const handleRenderError = useCallback((message: string) => {
    setRenderError(message);
  }, []);

  const displayTitle = title || `Document ${documentId.slice(0, 8)}`;
  const activeError = error || renderError;

  const handleDownload = useCallback(async () => {
    try {
      const buffer = await getDocumentContent(documentId);
      const blob = new Blob([buffer], { type: 'application/pdf' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = displayTitle.toLowerCase().endsWith('.pdf')
        ? displayTitle
        : `${displayTitle}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      setRenderError(
        err instanceof ApiError ? err.message : 'Unable to download this PDF right now.',
      );
    }
  }, [displayTitle, documentId]);

  return (
    <section className="pdf-viewer" aria-label={`PDF viewer for ${displayTitle}`}>
      <PdfToolbar
        title={displayTitle}
        pageNumber={pageNumber}
        numPages={numPages}
        scale={displayScale}
        fitToWidth={fitToWidth}
        disabled={loading || Boolean(error) || !pdfDoc}
        canZoomIn={displayScale < MAX_ZOOM}
        canZoomOut={displayScale > MIN_ZOOM}
        onBack={onBack}
        onPageChange={handlePageChange}
        onZoomIn={handleZoomIn}
        onZoomOut={handleZoomOut}
        onToggleFitWidth={handleToggleFitWidth}
        onDownload={() => void handleDownload()}
      />

      <div className="pdf-viewer__notice">
        Local demo mode · Sign-in and workspace access controls are not enabled yet (R1). Use <strong>Edit PDF</strong> for page changes or <strong>Edit Text</strong> for page content.
      </div>

      <div ref={stageRef} className="pdf-stage">
        {loading && (
          <div className="pdf-state" role="status" aria-live="polite">
            <div className="spinner" aria-hidden="true" />
            <p>Loading PDF document…</p>
          </div>
        )}

        {!loading && activeError && (
          <div className="pdf-state pdf-state--error" role="alert">
            <AlertCircleIcon width={32} height={32} />
            <h2>Unable to display PDF</h2>
            <p>{activeError}</p>
            <div className="pdf-state__actions">
              <button type="button" className="btn-secondary" onClick={onBack}>
                Back to Documents
              </button>
              <button
                type="button"
                className="btn-primary"
                onClick={() => {
                  setRenderError(null);
                  reload();
                }}
              >
                Try Again
              </button>
            </div>
          </div>
        )}

        {!loading && !error && pdfDoc && (
          <PdfCanvasPage
            pdfDoc={pdfDoc}
            pageNumber={pageNumber}
            scale={manualScale}
            fitToWidth={fitToWidth}
            containerWidth={containerWidth}
            onEffectiveScaleChange={handleEffectiveScaleChange}
            onRenderError={handleRenderError}
          />
        )}
      </div>
    </section>
  );
}
