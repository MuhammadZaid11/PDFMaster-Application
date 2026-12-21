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
import type {
  TextEditDraft,
  TextEditMode,
  TextEditsRequest,
  TextEditOperation,
} from '../../types/textEdits';
import {
  AlertCircleIcon,
  ArrowLeftIcon,
  CrosshairIcon,
  SaveIcon,
  TypeIcon,
  UndoIcon,
} from '../Icons';
import { PdfCanvasPage } from './PdfCanvasPage';
import { PdfToolbar } from './PdfToolbar';
import { TextEditBox } from './TextEditBox';

type PlanStatus = 'idle' | 'saving' | 'success' | 'error';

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

function createDraft(page: number, x: number, y: number, pageSize: PageSize): TextEditDraft {
  return {
    id: createDraftId(),
    page,
    text: '',
    x,
    y,
    find: '',
    occurrence: 1,
    replace_all: false,
    font_family: 'Helvetica',
    font_size: 12,
    color: '#111827',
    bold: false,
    italic: false,
    align: 'left',
    max_width: clamp(pageSize.width - x - 12, 40, 2000),
    cover: true,
  };
}

function toOperation(draft: TextEditDraft, mode: TextEditMode): TextEditOperation {
  const base: TextEditOperation = {
    page: draft.page,
    text: draft.text,
    font_family: draft.font_family,
    font_size: draft.font_size,
    color: draft.color,
    bold: draft.bold,
    italic: draft.italic,
    align: draft.align,
  };
  if (mode === 'inplace') {
    return {
      ...base,
      find: draft.find,
      occurrence: draft.occurrence,
      replace_all: draft.replace_all,
    };
  }
  return {
    ...base,
    x: draft.x,
    y: draft.y,
    max_width: draft.max_width,
    cover: draft.cover,
  };
}

function planSignature(drafts: TextEditDraft[], mode: TextEditMode): string {
  return JSON.stringify(drafts.map((draft) => toOperation(draft, mode)));
}

export interface TextEditorProps {
  documentId: string;
  title?: string;
  onBack: () => void;
}

/**
 * Professional text editor with two real engines:
 *
 * - Overlay draws styled text on top of the page.
 * - In-place rewrites matched text operators in the PDF content stream and
 *   commits a new immutable version. Unsupported PDFs fail honestly.
 */
export function TextEditor({ documentId, title, onBack }: TextEditorProps) {
  const { pdfDoc, loading, error, reload } = usePdfDocument(documentId);
  const [renderDoc, setRenderDoc] = useState<PDFDocumentProxy | null>(null);
  const [mode, setMode] = useState<TextEditMode>('overlay');
  const [picking, setPicking] = useState(false);
  const [drafts, setDrafts] = useState<TextEditDraft[]>([]);
  const [baseline, setBaseline] = useState<TextEditDraft[]>([]);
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
    () => planSignature(drafts, mode) !== planSignature(baseline, mode),
    [drafts, baseline, mode],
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

  const markError = useCallback((code: string, detail: string) => {
    setStatus('error');
    setProgress(0);
    setErrorCode(code);
    setMessage(`${detail} Your text edits are preserved locally and the original PDF was not modified.`);
  }, []);

  const handleModeChange = useCallback(
    (nextMode: TextEditMode) => {
      if (busy || nextMode === mode) return;
      setMode(nextMode);
      setPicking(nextMode === 'inplace');
      setDrafts([]);
      setBaseline([]);
      setSelectedId(null);
      clearFeedback();
    },
    [busy, clearFeedback, mode],
  );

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

  const pickTextAt = useCallback(
    async (pdfX: number, pdfY: number) => {
      if (!renderDoc) return;
      try {
        const page = await renderDoc.getPage(pageNumber);
        const content = await page.getTextContent();
        let best: { str: string; x: number; y: number; width: number; size: number } | null = null;
        let bestDistance = Number.POSITIVE_INFINITY;

        for (const item of content.items) {
          if (!('str' in item) || !item.str.trim()) continue;
          const transform = item.transform;
          const x = transform[4];
          const y = transform[5];
          const width = item.width || 0;
          const height = item.height || 0;
          const distance = (x + width / 2 - pdfX) ** 2 + (y + height / 2 - pdfY) ** 2;
          if (distance < bestDistance) {
            bestDistance = distance;
            best = {
              str: item.str.trim(),
              x,
              y,
              width,
              size: clamp(Math.hypot(transform[2], transform[3]) || 12, 4, 96),
            };
          }
        }

        if (!best || bestDistance > 60 ** 2) {
          markError(
            'NO_TEXT_UNDER_CURSOR',
            'No selectable text was found near that point. Scanned pages cannot be rewritten in place.',
          );
          return;
        }

        clearFeedback();
        const draft = createDraft(pageNumber, best.x, best.y, pageSize);
        draft.find = best.str;
        draft.text = best.str;
        draft.font_size = best.size;
        draft.max_width = clamp(best.width + 40, 40, 2000);
        draft.cover = false;
        setDrafts((previous) => [...previous, draft]);
        setSelectedId(draft.id);
      } catch {
        markError('TEXT_PICK_FAILED', 'This page could not be inspected for selectable text.');
      }
    },
    [clearFeedback, markError, pageNumber, pageSize, renderDoc],
  );

  const handleLayerClick = useCallback(
    (event: ReactMouseEvent<HTMLDivElement>) => {
      if (busy) return;
      const rect = event.currentTarget.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return;

      const fractionX = clamp((event.clientX - rect.left) / rect.width, 0, 1);
      const fractionY = clamp((event.clientY - rect.top) / rect.height, 0, 1);
      const x = clamp(fractionX * pageSize.width, 4, Math.max(4, pageSize.width - 24));
      const y = clamp((1 - fractionY) * pageSize.height, 16, pageSize.height);

      if (mode === 'inplace' && picking) {
        void pickTextAt(x, y);
        return;
      }

      clearFeedback();
      const draft = createDraft(pageNumber, x, y, pageSize);
      setDrafts((previous) => [...previous, draft]);
      setSelectedId(draft.id);
    },
    [busy, clearFeedback, mode, pageNumber, pageSize, pickTextAt, picking],
  );

  const updateDraft = useCallback(
    (id: string, patch: Partial<TextEditDraft>) => {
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
    (event: ReactPointerEvent<HTMLSpanElement>, draft: TextEditDraft) => {
      if (busy || mode !== 'overlay' || !layerRef.current) return;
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
    [busy, mode],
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

  const handleSave = useCallback(async () => {
    if (!renderDoc || !isDirty || savingRef.current || jobId) return;

    const operations = drafts
      .filter((draft) =>
        mode === 'inplace'
          ? draft.text.trim().length > 0 && draft.find.trim().length > 0
          : draft.text.trim().length > 0,
      )
      .map((draft) => toOperation(draft, mode));

    if (operations.length === 0) {
      markError(
        'EMPTY_TEXT_PLAN',
        mode === 'inplace'
          ? 'Pick source text and enter a replacement before saving.'
          : 'Add text to at least one box before saving.',
      );
      return;
    }
    if (mode === 'inplace' && operations.some((operation) => !operation.find?.trim())) {
      markError('FIND_TEXT_REQUIRED', 'Every in-place edit needs its source text.');
      return;
    }
    if (mode === 'inplace' && new Set(operations.map((item) => item.find?.trim())).size !== operations.length) {
      markError('AMBIGUOUS_TEXT_EDIT', 'Use one edit per exact source text.');
      return;
    }
    if (
      operations.some(
        (operation) => /[^\x00-\xFF]/.test(operation.text) || /[^\x00-\xFF]/.test(operation.find ?? ''),
      )
    ) {
      markError(
        'UNSUPPORTED_TEXT_CHARACTER',
        'Built-in PDF fonts support Latin letters, numbers, and common punctuation only.',
      );
      return;
    }

    savingRef.current = true;
    const controller = new AbortController();
    saveControllerRef.current = controller;
    const idempotencyKey = createIdempotencyKey();
    const payload: TextEditsRequest = { mode, operations };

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
  }, [drafts, documentId, isDirty, jobId, markError, mode, reload, renderDoc]);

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
        <div className="text-editor-mode-switch" role="group" aria-label="Text edit mode">
          <button
            type="button"
            className={mode === 'overlay' ? 'is-active' : ''}
            onClick={() => handleModeChange('overlay')}
            disabled={busy}
            aria-pressed={mode === 'overlay'}
          >
            <TypeIcon width={15} height={15} />
            Overlay
          </button>
          <button
            type="button"
            className={mode === 'inplace' ? 'is-active' : ''}
            onClick={() => handleModeChange('inplace')}
            disabled={busy}
            aria-pressed={mode === 'inplace'}
          >
            Replace existing
          </button>
        </div>

        {mode === 'inplace' && (
          <button
            type="button"
            className={`btn-secondary btn-sm btn-with-icon ${picking ? 'is-active' : ''}`}
            onClick={() => setPicking((previous) => !previous)}
            disabled={busy}
            aria-pressed={picking}
            title="Click existing PDF text to select it for replacement"
          >
            <CrosshairIcon width={15} height={15} />
            {picking ? 'Pick text: on' : 'Pick text: off'}
          </button>
        )}

        <span className="text-editor-toolbar__hint">
          {mode === 'inplace'
            ? 'Pick text, edit the replacement, then choose font, style, color and alignment.'
            : 'Click the page to add a styled text box. Drag its handle to move it.'}
        </span>
        <span className="text-editor-toolbar__count">{currentDrafts.length} on this page</span>
      </div>

      <p className="organizer-hint">
        {mode === 'inplace' ? (
          <>
            <strong>Replace existing</strong> rewrites matched text operators in a new immutable
            PDF version. It needs simple text with a plain built-in font; embedded fonts, kerning,
            spacing, or scanned pages are rejected instead of corrupting the line. Use{' '}
            <strong>Overlay</strong> with <strong>Cover</strong> for those PDFs.
          </>
        ) : (
          <>
            <strong>Overlay</strong> draws on top of the page. Enable <strong>Cover</strong> to hide
            the old text beneath your box. The original upload is never overwritten.
          </>
        )}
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
            className={`text-edit-layer ${mode === 'inplace' && picking ? 'text-edit-layer--pick' : ''}`}
            onClick={handleLayerClick}
            role="presentation"
            aria-hidden="true"
          />
          {currentDrafts.map((draft, index) => (
            <TextEditBox
              key={draft.id}
              draft={draft}
              index={index}
              active={selectedId === draft.id}
              mode={mode}
              pageSize={pageSize}
              displayScale={displayScale}
              busy={busy}
              canDrag={mode === 'overlay'}
              onSelect={() => setSelectedId(draft.id)}
              onChange={(patch) => updateDraft(draft.id, patch)}
              onRemove={() => handleRemoveDraft(draft.id)}
              onDragStart={handleDragStart}
              onDragMove={handleDragMove}
              onDragEnd={handleDragEnd}
            />
          ))}
        </PdfCanvasPage>
      </div>

      {currentDrafts.length === 0 && (
        <div className="text-editor-empty" role="status">
          <TypeIcon width={22} height={22} />
          <span>
            {mode === 'inplace'
              ? 'Enable Pick text, then click the existing text you want to replace.'
              : 'Click anywhere on the page to place your first text edit.'}
          </span>
        </div>
      )}
    </section>
  );
}
