import { useEffect, useState, type FormEvent } from 'react';
import {
  ArrowLeftIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  DownloadIcon,
  FitWidthIcon,
  ZoomInIcon,
  ZoomOutIcon,
} from '../Icons';

interface PdfToolbarProps {
  title: string;
  pageNumber: number;
  numPages: number;
  scale: number;
  fitToWidth: boolean;
  disabled: boolean;
  canZoomIn: boolean;
  canZoomOut: boolean;
  onBack: () => void;
  onPageChange: (page: number) => void;
  onZoomIn: () => void;
  onZoomOut: () => void;
  onToggleFitWidth: () => void;
  onDownload?: () => void;
}

export function PdfToolbar({
  title,
  pageNumber,
  numPages,
  scale,
  fitToWidth,
  disabled,
  canZoomIn,
  canZoomOut,
  onBack,
  onPageChange,
  onZoomIn,
  onZoomOut,
  onToggleFitWidth,
  onDownload,
}: PdfToolbarProps) {
  const [pageInput, setPageInput] = useState(String(pageNumber));

  useEffect(() => {
    setPageInput(String(pageNumber));
  }, [pageNumber]);

  function commitPageInput() {
    if (numPages <= 0) return;
    const parsed = Number.parseInt(pageInput, 10);
    if (Number.isNaN(parsed)) {
      setPageInput(String(pageNumber));
      return;
    }
    const clamped = Math.min(Math.max(1, parsed), numPages);
    setPageInput(String(clamped));
    if (clamped !== pageNumber) {
      onPageChange(clamped);
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    commitPageInput();
  }

  const zoomPercent = Math.round(scale * 100);

  return (
    <div className="pdf-toolbar" role="toolbar" aria-label="PDF viewer controls">
      <div className="pdf-toolbar__group pdf-toolbar__title-group">
        <button type="button" className="btn-secondary btn-sm btn-with-icon" onClick={onBack}>
          <ArrowLeftIcon width={15} height={15} />
          Back
        </button>
        <h1 className="pdf-toolbar__title" title={title}>
          {title}
        </h1>
      </div>

      <div className="pdf-toolbar__group" aria-label="Page navigation">
        <button
          type="button"
          className="icon-btn icon-btn--bordered"
          onClick={() => onPageChange(pageNumber - 1)}
          disabled={disabled || pageNumber <= 1}
          aria-label="Previous page"
        >
          <ChevronLeftIcon width={16} height={16} />
        </button>

        <form onSubmit={handleSubmit} className="pdf-page-form">
          <input
            type="text"
            inputMode="numeric"
            value={pageInput}
            onChange={(e) => setPageInput(e.target.value)}
            onBlur={commitPageInput}
            disabled={disabled || numPages <= 0}
            className="pdf-page-input"
            aria-label="Current page number"
          />
          <span className="pdf-page-total">/ {numPages || '—'}</span>
        </form>

        <button
          type="button"
          className="icon-btn icon-btn--bordered"
          onClick={() => onPageChange(pageNumber + 1)}
          disabled={disabled || pageNumber >= numPages}
          aria-label="Next page"
        >
          <ChevronRightIcon width={16} height={16} />
        </button>
      </div>

      <div className="pdf-toolbar__group" aria-label="Zoom controls">
        <button
          type="button"
          className="icon-btn icon-btn--bordered"
          onClick={onZoomOut}
          disabled={disabled || !canZoomOut}
          aria-label="Zoom out"
        >
          <ZoomOutIcon width={16} height={16} />
        </button>

        <span className="pdf-zoom-label" aria-live="polite">
          {zoomPercent}%
        </span>

        <button
          type="button"
          className="icon-btn icon-btn--bordered"
          onClick={onZoomIn}
          disabled={disabled || !canZoomIn}
          aria-label="Zoom in"
        >
          <ZoomInIcon width={16} height={16} />
        </button>

        <button
          type="button"
          className={`btn-sm btn-with-icon ${fitToWidth ? 'btn-primary' : 'btn-secondary'}`}
          onClick={onToggleFitWidth}
          disabled={disabled}
          aria-pressed={fitToWidth}
        >
          <FitWidthIcon width={15} height={15} />
          Fit Width
        </button>

        {onDownload && (
          <button
            type="button"
            className="btn-secondary btn-sm btn-with-icon"
            onClick={onDownload}
            disabled={disabled}
            title="Download latest PDF version"
          >
            <DownloadIcon width={15} height={15} />
            Download
          </button>
        )}
      </div>
    </div>
  );
}
