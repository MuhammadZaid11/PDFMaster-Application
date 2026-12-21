import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type MouseEvent as ReactMouseEvent,
  type PointerEvent as ReactPointerEvent,
} from 'react';
import type { PDFDocumentProxy } from 'pdfjs-dist/types/src/display/api';
import { usePdfDocument } from '../../hooks/usePdfDocument';
import { ApiError, cancelJob, getJobStatus, saveTextEdits } from '../../services/api';
import type {
  JobStatus,
  JobStatusResponse,
  PageOperationsAccepted,
} from '../../types/pageOperations';
import type { TextEditOperation, TextEditsRequest } from '../../types/textEdits';
import {
  AlertCircleIcon,
  ArrowLeftIcon,
  CloseIcon,
  GripVerticalIcon,
  SaveIcon,
  TypeIcon,
  UndoIcon,
} from '../Icons';
import { PdfCanvasPage } from './PdfCanvasPage';
import { PdfToolbar } from './PdfToolbar';

type PlanStatus = 'idle' | 'saving' | 'success' | 'error';

interface Draft extends TextEditOperation {
  /** Stable React key; never sent to the API. */
  id: string;
}

interface PageSize {
  width: number;
  height: number;
}

interface DragState {
  id: string;
  startClientX: number;
  startClientY: number;
  originX: number;
  originY: number;
  rect: DOMRect;
}

const MIN_ZOOM = 0.25;
const MAX_ZOOM = 4.0;
const ZOOM_STEP = 0.25;
const JOB_POLL_INTERVAL_MS = 1_500;
const JOB_POLL_MAX_ATTEMPTS = 200;
const TERMINAL_JOB_STATUSES: ReadonlySet<JobStatus> = new Set<JobStatus>([
  'succeeded',
  'failed',
  'cancelled',
]);

function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), Math.max(min, max));
}

function createDraftId(): string {
  if (typeof globalThis.crypto?.randomUUID === 'function') {
    return `text-${globalThis.crypto.randomUUID()}`;
  }
  return `text-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function createIdempotencyKey(): string {
  if (typeof globalThis.crypto?.randomUUID === 'function') {
    return `text-edit-${globalThis.crypto.randomUUID()}`;
  }
  return `text-edit-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function waitForNextPoll(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(new DOMException('Job polling was aborted.', 'AbortError'));
      return;
    }

    let timer = 0;
    const onAbort = () => {
      window.clearTimeout(timer);
      reject(new DOMException('Job polling was aborted.', 'AbortError'));
    };
    timer = window.setTimeout(() => {
      signal.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    signal.addEventListener('abort', onAbort, { once: true });
  });
}

function describeJobStatus(job: JobStatusResponse): string {
  if (job.cancel_requested_at) {
    return 'Cancellation requested. Waiting for the worker to stop safely…';
  }
  if (job.status === 'running') {
    return `Worker is applying text edits (${job.progress_pct}%).`;
  }
  if (job.status === 'queued') {
    return `Job ${job.job_id.slice(0, 8)} is queued on the worker.`;
  }
  return `Job status: ${job.status}.`;
}

function toOperation(draft: Draft): TextEditOperation {
  return {
    page: draft.page,
    text: draft.text,
    x: draft.x,
    y: draft.y,
    font_size: draft.font_size,
    color: draft.color,
    max_width: draft.max_width,
    cover: draft.cover,
  };
}

function planSignature(drafts: Draft[]): string {
  return JSON.stringify(drafts.map(toOperation));
}

export interface TextEditorProps {
  documentId: string;
  title?: string;
  onBack: () => void;
}

/**
 * Overlay text editor for one PDF page at a time.
 *
 * Native PDF content streams are not rewritten in place. Each edit is a
 * deterministic, server-side overlay: with `cover` enabled the target region
 * is whitened and new Helvetica text is drawn on top. Every save commits a new
 * immutable version; failures keep the local plan and never touch the original.
 */
export function TextEditor({ documentId, title, onBack }: TextEditorProps) {
  const { pdfDoc, loading, error, reload } = usePdfDocument(documentId);
  const [renderDoc, setRenderDoc] = useState<PDFDocumentProxy | null>(null);
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [baseline, setBaseline] = useState<Draft[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [pageNumber, setPageNumber] = useState(1);
  const [pageSize, setPageSize] = useState<PageSize>({ width: 612, height: 792 });
  const [manualScale, setManualScale] = useState(1);
  const [displayScale, setDisplayScale] = useState(1);
  const [fitToWidth, setFitToWidth] = useState(true);
  const [containerWidth, setContainerWidth] = useState(0);
  const [renderError, setRenderError] = useState<string | null>(null);
  const [status, setStatus] = useState<PlanStatus>('idle');
  const [progress, setProgress] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const [errorCode, setErrorCode] = useState<string | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const [cancelRequested, setCancelRequested] = useState(false);

  const stageRef = useRef<HTMLDivElement>(null);
  const layerRef = useRef<HTMLDivElement>(null);
  const dragRef = useRef<DragState | null>(null);
  const savingRef = useRef(false);
  const saveControllerRef = useRef<AbortController | null>(null);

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
      if (width && width > 0) setContainerWidth(width);
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!pdfDoc) return;
    setRenderDoc(pdfDoc);
    setDrafts([]);
    setBaseline([]);
    setSelectedId(null);
    setPageNumber(1);
    setRenderError(null);
    setStatus('idle');
    setProgress(0);
    setMessage(null);
    setErrorCode(null);
    setJobId(null);
    setCancelRequested(false);
  }, [pdfDoc]);

  useEffect(() => {
    let cancelled = false;
    if (!pdfDoc) return undefined;

    void pdfDoc
      .getPage(pageNumber)
      .then((page) => {
        if (cancelled) return;
        const viewport = page.getViewport({ scale: 1 });
        setPageSize({ width: viewport.width, height: viewport.height });
      })
      .catch(() => {
        // The viewer already surfaces document-level errors; keep the last size.
      });

    return () => {
      cancelled = true;
    };
  }, [pdfDoc, pageNumber]);

  useEffect(() => () => saveControllerRef.current?.abort(), []);

  const isDirty = useMemo(
    () => planSignature(drafts) !== planSignature(baseline),
    [drafts, baseline],
  );
  const currentDrafts = useMemo(
    () => drafts.filter((draft) => draft.page === pageNumber),
    [drafts, pageNumber],
  );
  const busy = status === 'saving' || jobId !== null;
  const displayTitle = title || `Document ${documentId.slice(0, 8)}`;

  const clearFeedback = useCallback(() => {
    setStatus((current) => (current === 'error' || current === 'success' ? 'idle' : current));
    setMessage(null);
    setErrorCode(null);
    setCancelRequested(false);
  }, []);

  const handlePageChange = useCallback(
    (nextPage: number) => {
      if (!renderDoc) return;
      const clamped = clamp(nextPage, 1, renderDoc.numPages);
      setRenderError(null);
      setPageNumber(clamped);
      setSelectedId(null);
    },
    [renderDoc],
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
    setFitToWidth((previous) => {
      if (previous) setManualScale(clamp(displayScale, MIN_ZOOM, MAX_ZOOM));
      return !previous;
    });
  }, [displayScale]);

  const handleLayerClick = useCallback(
    (event: ReactMouseEvent<HTMLDivElement>) => {
      if (busy) return;
      const rect = event.currentTarget.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return;

      const fractionX = clamp((event.clientX - rect.left) / rect.width, 0, 1);
      const fractionY = clamp((event.clientY - rect.top) / rect.height, 0, 1);
      const x = clamp(fractionX * pageSize.width, 4, Math.max(4, pageSize.width - 24));
      const y = clamp((1 - fractionY) * pageSize.height, 16, pageSize.height);
      const draft: Draft = {
        id: createDraftId(),
        page: pageNumber,
        text: '',
        x,
        y,
        font_size: 12,
        color: '#111827',
        max_width: clamp(pageSize.width - x - 12, 40, 2000),
        cover: true,
      };

      clearFeedback();
      setDrafts((previous) => [...previous, draft]);
      setSelectedId(draft.id);
    },
    [busy, clearFeedback, pageNumber, pageSize],
  );

  const updateDraft = useCallback(
    (id: string, patch: Partial<Draft>) => {
      if (busy) return;
      clearFeedback();
      setDrafts((previous) =>
        previous.map((draft) => (draft.id === id ? { ...draft, ...patch } : draft)),
      );
    },
    [busy, clearFeedback],
  );

  const handleRemoveDraft = useCallback(
    (id: string) => {
      if (busy) return;
      clearFeedback();
      setDrafts((previous) => previous.filter((draft) => draft.id !== id));
      setSelectedId((current) => (current === id ? null : current));
    },
    [busy, clearFeedback],
  );

  const handleDragStart = useCallback(
    (event: ReactPointerEvent<HTMLSpanElement>, draft: Draft) => {
      if (busy || !layerRef.current) return;
      event.stopPropagation();
      event.currentTarget.setPointerCapture(event.pointerId);
      dragRef.current = {
        id: draft.id,
        startClientX: event.clientX,
        startClientY: event.clientY,
        originX: draft.x,
        originY: draft.y,
        rect: layerRef.current.getBoundingClientRect(),
      };
      setSelectedId(draft.id);
    },
    [busy],
  );

  const handleDragMove = useCallback(
    (event: ReactPointerEvent<HTMLSpanElement>) => {
      const drag = dragRef.current;
      if (!drag || drag.rect.width <= 0 || drag.rect.height <= 0) return;

      const deltaX = ((event.clientX - drag.startClientX) / drag.rect.width) * pageSize.width;
      const deltaY = -((event.clientY - drag.startClientY) / drag.rect.height) * pageSize.height;
      updateDraft(drag.id, {
        x: clamp(drag.originX + deltaX, 0, Math.max(0, pageSize.width - 20)),
        y: clamp(drag.originY + deltaY, 16, pageSize.height),
      });
    },
    [pageSize, updateDraft],
  );

  const handleDragEnd = useCallback((event: ReactPointerEvent<HTMLSpanElement>) => {
    dragRef.current = null;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
  }, []);

  const handleReset = useCallback(() => {
    if (busy) return;
    setDrafts(baseline.map((draft) => ({ ...draft })));
    setSelectedId(null);
    setStatus('idle');
    setProgress(0);
    setMessage(null);
    setErrorCode(null);
  }, [baseline, busy]);

  const markError = useCallback((code: string, detail: string) => {
    setStatus('error');
    setProgress(0);
    setErrorCode(code);
    setMessage(`${detail} Your text edits are preserved locally and the original PDF was not modified.`);
  }, []);

  const handleSave = useCallback(async () => {
    if (!renderDoc || !isDirty || savingRef.current || jobId) return;

    const operations = drafts
      .filter((draft) => draft.text.trim().length > 0)
      .map(toOperation);

    if (operations.length === 0) {
      markError('EMPTY_TEXT_PLAN', 'Add text to at least one box before saving.');
      return;
    }
    if (operations.some((operation) => /[^\x00-\xFF]/.test(operation.text))) {
      markError(
        'UNSUPPORTED_TEXT_CHARACTER',
        'The built-in PDF font supports Latin letters, numbers, and common punctuation only.',
      );
      return;
    }

    savingRef.current = true;
    const controller = new AbortController();
    saveControllerRef.current = controller;
    const idempotencyKey = createIdempotencyKey();
    const payload: TextEditsRequest = { operations };

    setStatus('saving');
    setProgress(20);
    setMessage('Submitting text edits to the worker…');
    setErrorCode(null);
    setCancelRequested(false);

    const finishSuccess = (job: JobStatusResponse | PageOperationsAccepted) => {
      const version = 'result' in job ? job.result?.version_number : undefined;
      setJobId(null);
      setStatus('success');
      setProgress(100);
      setMessage(
        version
          ? `Saved as version ${version}. Refreshing the PDF from the new version…`
          : 'Text edits saved. Refreshing the PDF from the new version…',
      );
      reload();
    };

    try {
      const accepted = await saveTextEdits(documentId, payload, {
        signal: controller.signal,
        idempotencyKey,
      });
      if (!accepted.job_id) {
        throw new ApiError(
          'The server accepted the request but did not return a job id.',
          502,
          'INVALID_RESPONSE',
        );
      }

      setJobId(accepted.job_id);
      setProgress(35);
      setMessage(`Job ${accepted.job_id.slice(0, 8)} queued on the ${accepted.queue_name} worker.`);

      if (TERMINAL_JOB_STATUSES.has(accepted.status)) {
        if (accepted.status === 'succeeded') {
          finishSuccess(accepted);
          return;
        }
        markError(
          accepted.status === 'cancelled' ? 'JOB_CANCELLED' : 'JOB_FAILED',
          accepted.status === 'cancelled'
            ? 'The job was cancelled before it started.'
            : 'The worker could not apply the text edits.',
        );
        return;
      }

      for (let attempt = 0; attempt < JOB_POLL_MAX_ATTEMPTS; attempt += 1) {
        await waitForNextPoll(JOB_POLL_INTERVAL_MS, controller.signal);
        const job = await getJobStatus(accepted.job_id, controller.signal);
        setProgress(Math.max(35, Math.min(95, job.progress_pct || 35)));
        setMessage(describeJobStatus(job));

        if (!TERMINAL_JOB_STATUSES.has(job.status)) continue;

        if (job.status === 'succeeded') {
          finishSuccess(job);
          return;
        }
        markError(
          job.error_code || (job.status === 'cancelled' ? 'JOB_CANCELLED' : 'JOB_FAILED'),
          job.error_message || 'The worker could not apply the text edits.',
        );
        return;
      }

      setStatus('error');
      setErrorCode('JOB_POLL_TIMEOUT');
      setProgress(0);
      setMessage('The job is still processing. You can cancel it or keep this page open to keep waiting.');
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      const apiError = err instanceof ApiError ? err : null;
      markError(
        apiError?.code ?? 'UNKNOWN_ERROR',
        apiError?.status === 404
          ? 'POST /api/v1/documents/{id}/text-edit is not available in this backend.'
          : apiError?.message ?? 'Unable to save text edits.',
      );
    } finally {
      savingRef.current = false;
      saveControllerRef.current = null;
    }
  }, [drafts, documentId, isDirty, jobId, markError, reload, renderDoc]);

  const handleCancelJob = useCallback(async () => {
    if (!jobId || cancelRequested) return;
    setCancelRequested(true);
    setMessage('Requesting job cancellation…');
    try {
      await cancelJob(jobId);
      setMessage('Cancellation requested. Waiting for the worker to stop safely…');
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      const apiError = err instanceof ApiError ? err : null;
      setCancelRequested(false);
      setStatus('error');
      setErrorCode(apiError?.code ?? 'CANCEL_FAILED');
      setMessage(`${apiError?.message ?? 'Unable to request cancellation.'} Your text edits are preserved locally.`);
    }
  }, [cancelRequested, jobId]);

  const cancelButton = jobId ? (
    <button
      type="button"
      className="btn-secondary btn-sm btn-with-icon organizer-feedback__cancel"
      onClick={() => void handleCancelJob()}
      disabled={cancelRequested}
    >
      <CloseIcon width={14} height={14} />
      {cancelRequested ? 'Cancelling…' : 'Cancel job'}
    </button>
  ) : null;

  if (loading && !renderDoc) {
    return (
      <section className="organizer text-editor" aria-label="Text editor">
        <div className="organizer-state">
          <div className="spinner" aria-hidden="true" />
          <p>Loading PDF for text editing…</p>
        </div>
      </section>
    );
  }

  if (error && !renderDoc) {
    return (
      <section className="organizer text-editor" aria-label="Text editor">
        <div className="organizer-state organizer-state--error" role="alert">
          <AlertCircleIcon width={30} height={30} />
          <h2>Unable to load PDF</h2>
          <p>{error}</p>
          <div className="organizer-state__actions">
            <button type="button" className="btn-secondary btn-sm" onClick={onBack}>
              Back to Documents
            </button>
            <button type="button" className="btn-primary btn-sm" onClick={reload}>
              Try Again
            </button>
          </div>
        </div>
      </section>
    );
  }

  if (!renderDoc) {
    return (
      <section className="organizer text-editor" aria-label="Text editor">
        <div className="organizer-state">
          <div className="spinner" aria-hidden="true" />
          <p>Loading PDF for text editing…</p>
        </div>
      </section>
    );
  }

  return (
    <section className="organizer text-editor" aria-label={`Text editor for ${displayTitle}`}>
      <PdfToolbar
        title={displayTitle}
        pageNumber={pageNumber}
        numPages={renderDoc.numPages}
        scale={displayScale}
        fitToWidth={fitToWidth}
        disabled={busy}
        canZoomIn={displayScale < MAX_ZOOM}
        canZoomOut={displayScale > MIN_ZOOM}
        onBack={onBack}
        onPageChange={handlePageChange}
        onZoomIn={handleZoomIn}
        onZoomOut={handleZoomOut}
        onToggleFitWidth={handleToggleFitWidth}
      />

      <header className="organizer-header">
        <button type="button" className="btn-secondary btn-sm btn-with-icon" onClick={onBack}>
          <ArrowLeftIcon width={15} height={15} />
          Back
        </button>
        <div className="organizer-header__title">
          <h1>Edit text</h1>
          <p title={displayTitle}>
            Page {pageNumber} of {renderDoc.numPages} · {drafts.length}{' '}
            {drafts.length === 1 ? 'edit' : 'edits'} in this plan
          </p>
        </div>
        <div className="organizer-header__actions">
          <span className={`dirty-badge ${isDirty ? 'dirty-badge--dirty' : ''}`} role="status">
            {isDirty ? 'Unsaved changes' : 'No unsaved changes'}
          </span>
          <button
            type="button"
            className="btn-secondary btn-sm btn-with-icon"
            onClick={handleReset}
            disabled={!isDirty || busy}
          >
            <UndoIcon width={15} height={15} />
            Reset
          </button>
          <button
            type="button"
            className="btn-primary btn-sm btn-with-icon"
            onClick={() => void handleSave()}
            disabled={!isDirty || busy || drafts.length === 0}
          >
            <SaveIcon width={15} height={15} />
            {busy ? 'Saving…' : 'Save & Export'}
          </button>
        </div>
      </header>

      <div className="text-editor-toolbar">
        <span className="text-editor-toolbar__hint">
          <TypeIcon width={16} height={16} />
          Click the page to add a text box. Drag its handle to move it.
        </span>
        <span className="text-editor-toolbar__count">
          {currentDrafts.length} on this page
        </span>
      </div>

      <p className="organizer-hint">
        Text is drawn as a safe overlay on a new PDF version. Enable <strong>Cover</strong> to hide
        the old text beneath your box. The original upload is never overwritten; failed saves keep
        this local edit plan.
      </p>

      {status === 'saving' && (
        <div className="organizer-feedback organizer-feedback--info" role="status" aria-live="polite">
          <div className="spinner spinner--sm" aria-hidden="true" />
          <div className="organizer-feedback__body">
            <strong>Saving text edits</strong>
            <span>{message}</span>
            <div
              className="progress-track"
              role="progressbar"
              aria-valuenow={progress}
              aria-valuemin={0}
              aria-valuemax={100}
            >
              <div className="progress-track__fill" style={{ width: `${progress}%` }} />
            </div>
          </div>
          {cancelButton}
        </div>
      )}

      {status === 'success' && (
        <div className="organizer-feedback organizer-feedback--ok" role="status" aria-live="polite">
          <strong>Saved</strong>
          <span>{message}</span>
        </div>
      )}

      {status === 'error' && (
        <div className="organizer-feedback organizer-feedback--error" role="alert">
          <AlertCircleIcon width={18} height={18} />
          <div className="organizer-feedback__body">
            <strong>Save failed ({errorCode})</strong>
            <span>{message}</span>
          </div>
          {cancelButton}
        </div>
      )}

      {renderError && (
        <div className="organizer-feedback organizer-feedback--error" role="alert">
          <AlertCircleIcon width={18} height={18} />
          <div className="organizer-feedback__body">
            <strong>Page render failed</strong>
            <span>{renderError}</span>
          </div>
        </div>
      )}

      <div ref={stageRef} className="pdf-stage text-editor-stage">
        <PdfCanvasPage
          pdfDoc={renderDoc}
          pageNumber={pageNumber}
          scale={manualScale}
          fitToWidth={fitToWidth}
          containerWidth={containerWidth}
          onEffectiveScaleChange={setDisplayScale}
          onRenderError={setRenderError}
        >
          <div
            ref={layerRef}
            className="text-edit-layer"
            onClick={handleLayerClick}
            role="presentation"
            aria-hidden="true"
          />
          {currentDrafts.map((draft, index) => (
            <div
              key={draft.id}
              className={`text-edit-box ${selectedId === draft.id ? 'text-edit-box--active' : ''}`}
              style={{
                left: `${(draft.x / pageSize.width) * 100}%`,
                top: `${((pageSize.height - draft.y) / pageSize.height) * 100}%`,
                fontSize: `${clamp(draft.font_size * displayScale, 8, 96)}px`,
                color: draft.color,
              }}
              onMouseDown={(event) => event.stopPropagation()}
            >
              <div className="text-edit-box__handle">
                <span
                  className="text-edit-box__drag"
                  onPointerDown={(event) => handleDragStart(event, draft)}
                  onPointerMove={handleDragMove}
                  onPointerUp={handleDragEnd}
                  onPointerCancel={handleDragEnd}
                  title="Drag to move"
                >
                  <GripVerticalIcon width={13} height={13} />
                  Text {index + 1}
                </span>
                <button
                  type="button"
                  className="text-edit-box__remove"
                  onClick={() => handleRemoveDraft(draft.id)}
                  disabled={busy}
                  aria-label={`Remove text edit ${index + 1}`}
                >
                  <CloseIcon width={13} height={13} />
                </button>
              </div>

              <textarea
                className="text-edit-box__input"
                value={draft.text}
                rows={Math.max(1, Math.min(6, Math.ceil(draft.text.length / 28) || 1))}
                placeholder="Type replacement text…"
                onChange={(event) => updateDraft(draft.id, { text: event.target.value })}
                onFocus={() => setSelectedId(draft.id)}
                disabled={busy}
                aria-label={`Text for edit ${index + 1}`}
              />

              <div className="text-edit-box__controls">
                <label>
                  Size
                  <input
                    type="number"
                    min={4}
                    max={96}
                    value={draft.font_size}
                    onChange={(event) =>
                      updateDraft(draft.id, { font_size: Number(event.target.value) || 12 })
                    }
                    disabled={busy}
                  />
                </label>
                <label>
                  Color
                  <input
                    type="color"
                    value={draft.color}
                    onChange={(event) => updateDraft(draft.id, { color: event.target.value })}
                    disabled={busy}
                  />
                </label>
                <label className="text-edit-box__cover">
                  <input
                    type="checkbox"
                    checked={draft.cover}
                    onChange={(event) => updateDraft(draft.id, { cover: event.target.checked })}
                    disabled={busy}
                  />
                  Cover
                </label>
              </div>
            </div>
          ))}
        </PdfCanvasPage>
      </div>

      {currentDrafts.length === 0 && (
        <div className="text-editor-empty" role="status">
          <TypeIcon width={22} height={22} />
          <span>Click anywhere on the page to place your first text edit.</span>
        </div>
      )}
    </section>
  );
}
