import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { PDFDocumentProxy } from 'pdfjs-dist/types/src/display/api';
import { usePdfDocument } from '../../hooks/usePdfDocument';
import { ApiError, cancelJob, getJobStatus, savePageOperations } from '../../services/api';
import type {
  JobStatus,
  JobStatusResponse,
  PageOperationsRequest,
  PageRotation,
} from '../../types/pageOperations';
import {
  AlertCircleIcon,
  ArrowLeftIcon,
  CloseIcon,
  LayersIcon,
  RotateCcwIcon,
  RotateCwIcon,
  SaveIcon,
  TrashIcon,
  UndoIcon,
} from '../Icons';
import {
  PageThumbnail,
  type DropPosition,
  type SelectionModifiers,
} from './PageThumbnail';

type PlanStatus = 'idle' | 'saving' | 'success' | 'error';

const JOB_POLL_INTERVAL_MS = 1_500;
const JOB_POLL_MAX_ATTEMPTS = 200;
const TERMINAL_JOB_STATUSES: ReadonlySet<JobStatus> = new Set<JobStatus>([
  'succeeded',
  'failed',
  'cancelled',
]);

function createIdempotencyKey(): string {
  if (typeof globalThis.crypto?.randomUUID === 'function') {
    return `page-op-${globalThis.crypto.randomUUID()}`;
  }
  return `page-op-${Date.now()}-${Math.random().toString(36).slice(2)}`;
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
    return `Worker is applying page changes (${job.progress_pct}%).`;
  }
  if (job.status === 'queued') {
    return `Job ${job.job_id.slice(0, 8)} is queued on the worker.`;
  }
  return `Job status: ${job.status}.`;
}

interface PageItem {
  /** Stable identity for this plan slot; duplicates share a source page but not an id. */
  id: string;
  /** 1-based page number in the current committed PDF. */
  sourcePage: number;
  /** Unsaved clockwise rotation relative to that source page. */
  rotation: PageRotation;
}

function createInitialPages(pageCount: number): PageItem[] {
  return Array.from({ length: pageCount }, (_, index) => ({
    id: `source-${index + 1}`,
    sourcePage: index + 1,
    rotation: 0,
  }));
}

interface PageOrganizerProps {
  documentId: string;
  title?: string;
  onBack: () => void;
}

function normalizeRotation(value: number): PageRotation {
  return (((value % 360) + 360) % 360) as PageRotation;
}

function samePlan(a: PageItem[], b: PageItem[]): boolean {
  return (
    a.length === b.length &&
    a.every(
      (page, index) =>
        page.sourcePage === b[index].sourcePage && page.rotation === b[index].rotation,
    )
  );
}

/**
 * PDF page organizer built on the existing PDF.js document hook.
 *
 * All edits live in a local page plan. The source PDF is never rewritten here;
 * Save submits the plan to documented API-031 and refetches thumbnails only
 * after the backend confirms success.
 */
export function PageOrganizer({ documentId, title, onBack }: PageOrganizerProps) {
  const { pdfDoc, loading, error, reload } = usePdfDocument(documentId);

  // Keep the last good PDF.js document so a failed refresh never wipes the
  // visible thumbnails or the unsaved plan.
  const [renderDoc, setRenderDoc] = useState<PDFDocumentProxy | null>(null);
  const [pages, setPages] = useState<PageItem[]>([]);
  const [baseline, setBaseline] = useState<PageItem[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [draggingId, setDraggingId] = useState<string | null>(null);
  const [dropTarget, setDropTarget] = useState<{
    itemId: string;
    position: DropPosition;
  } | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [status, setStatus] = useState<PlanStatus>('idle');
  const [progress, setProgress] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const [errorCode, setErrorCode] = useState<string | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const [cancelRequested, setCancelRequested] = useState(false);

  const lastSelectedRef = useRef<string | null>(null);
  const duplicateCounterRef = useRef(0);
  const didDragRef = useRef(false);
  const savingRef = useRef(false);
  const saveControllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    if (pdfDoc) setRenderDoc(pdfDoc);
  }, [pdfDoc]);

  // Re-baseline only when a real PDF.js document resolves. A failed reload must
  // not discard the user's unsaved page plan.
  useEffect(() => {
    if (!pdfDoc) return;
    const initial = createInitialPages(pdfDoc.numPages);
    setPages(initial);
    setBaseline(initial);
    setSelected(new Set());
    lastSelectedRef.current = null;
    setStatus('idle');
    setProgress(0);
    setMessage(null);
    setErrorCode(null);
    setJobId(null);
    setCancelRequested(false);
  }, [pdfDoc]);

  useEffect(() => {
    return () => saveControllerRef.current?.abort();
  }, []);

  useEffect(() => {
    if (!confirmOpen) return undefined;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setConfirmOpen(false);
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [confirmOpen]);

  const isDirty = useMemo(() => !samePlan(pages, baseline), [pages, baseline]);
  const selectedPages = useMemo(
    () => pages.filter((page) => selected.has(page.id)),
    [pages, selected],
  );
  const selectedCount = selectedPages.length;
  const selectedPageNumbers = useMemo(
    () => selectedPages.map((page) => page.sourcePage).sort((a, b) => a - b),
    [selectedPages],
  );

  const clearFeedback = useCallback(() => {
    setStatus((current) => (current === 'error' || current === 'success' ? 'idle' : current));
    setMessage(null);
    setErrorCode(null);
    setCancelRequested(false);
  }, []);

  const handleSelect = useCallback(
    (itemId: string, modifiers: SelectionModifiers) => {
      if (didDragRef.current) {
        didDragRef.current = false;
        return;
      }
      if (status === 'saving') return;

      clearFeedback();
      setSelected((previous) => {
        const next = new Set(previous);
        const anchor = lastSelectedRef.current;

        if (modifiers.shiftKey && anchor !== null) {
          const anchorIndex = pages.findIndex((page) => page.id === anchor);
          const targetIndex = pages.findIndex((page) => page.id === itemId);
          if (anchorIndex >= 0 && targetIndex >= 0) {
            const [start, end] =
              anchorIndex < targetIndex ? [anchorIndex, targetIndex] : [targetIndex, anchorIndex];
            pages.slice(start, end + 1).forEach((page) => next.add(page.id));
          } else {
            next.add(itemId);
          }
        } else if (modifiers.metaKey || modifiers.ctrlKey) {
          if (next.has(itemId)) next.delete(itemId);
          else next.add(itemId);
        } else {
          next.clear();
          next.add(itemId);
        }

        lastSelectedRef.current = itemId;
        return next;
      });
    },
    [clearFeedback, pages, status],
  );

  const handleSelectAll = useCallback(() => {
    if (status === 'saving') return;
    clearFeedback();
    setSelected(new Set(pages.map((page) => page.id)));
  }, [clearFeedback, pages, status]);

  const handleClearSelection = useCallback(() => {
    setSelected(new Set());
    lastSelectedRef.current = null;
  }, []);

  const handleRotate = useCallback(
    (delta: -90 | 90 | 180) => {
      if (selectedCount === 0 || status === 'saving') return;
      clearFeedback();
      setPages((previous) =>
        previous.map((page) =>
          selected.has(page.id)
            ? { ...page, rotation: normalizeRotation(page.rotation + delta) }
            : page,
        ),
      );
    },
    [clearFeedback, selected, selectedCount, status],
  );

  const handleDuplicate = useCallback(() => {
    if (selectedCount === 0 || status === 'saving') return;
    clearFeedback();

    const chosen = pages.filter((page) => selected.has(page.id));
    const copies = chosen.map((page) => {
      duplicateCounterRef.current += 1;
      return { ...page, id: `copy-${duplicateCounterRef.current}` };
    });
    const lastIndex = pages.reduce(
      (last, page, index) => (selected.has(page.id) ? index : last),
      -1,
    );
    if (lastIndex < 0) return;

    const next = [...pages];
    next.splice(lastIndex + 1, 0, ...copies);
    setPages(next);
    setSelected(new Set(copies.map((page) => page.id)));
    lastSelectedRef.current = copies[copies.length - 1]?.id ?? null;
  }, [clearFeedback, pages, selected, selectedCount, status]);

  const handleDeleteConfirmed = useCallback(() => {
    if (selectedCount === 0 || status === 'saving') return;
    clearFeedback();
    setPages((previous) => previous.filter((page) => !selected.has(page.id)));
    setSelected(new Set());
    lastSelectedRef.current = null;
    setConfirmOpen(false);
  }, [clearFeedback, selected, selectedCount, status]);

  const handleDragStart = useCallback((itemId: string) => {
    didDragRef.current = true;
    setDraggingId(itemId);
    setDropTarget(null);
  }, []);

  const handleDragOverCard = useCallback((itemId: string, position: DropPosition) => {
    setDropTarget((previous) =>
      previous?.itemId === itemId && previous.position === position
        ? previous
        : { itemId, position },
    );
  }, []);

  const handleDropCard = useCallback(
    (targetItemId: string) => {
      const dragged = draggingId;
      const position = dropTarget?.itemId === targetItemId ? dropTarget.position : 'before';
      setDraggingId(null);
      setDropTarget(null);
      queueMicrotask(() => {
        didDragRef.current = false;
      });

      if (dragged === null || dragged === targetItemId || status === 'saving') return;

      clearFeedback();
      setPages((previous) => {
        const from = previous.findIndex((page) => page.id === dragged);
        const targetIndex = previous.findIndex((page) => page.id === targetItemId);
        if (from < 0 || targetIndex < 0) return previous;

        const next = [...previous];
        const [moved] = next.splice(from, 1);
        let insertAt = targetIndex;
        if (from < targetIndex) insertAt -= 1;
        if (position === 'after') insertAt += 1;
        insertAt = Math.max(0, Math.min(next.length, insertAt));
        next.splice(insertAt, 0, moved);
        return next;
      });
    },
    [clearFeedback, draggingId, dropTarget, status],
  );

  const handleDragEnd = useCallback(() => {
    setDraggingId(null);
    setDropTarget(null);
    queueMicrotask(() => {
      didDragRef.current = false;
    });
  }, []);

  const handleReset = useCallback(() => {
    if (status === 'saving') return;
    setPages(baseline.map((page) => ({ ...page })));
    setSelected(new Set());
    lastSelectedRef.current = null;
    setStatus('idle');
    setProgress(0);
    setMessage(null);
    setErrorCode(null);
  }, [baseline, status]);

  const handleSave = useCallback(async () => {
    if (!renderDoc || pages.length === 0 || !isDirty || savingRef.current || jobId) return;

    savingRef.current = true;
    const controller = new AbortController();
    saveControllerRef.current = controller;

    // A fresh key per save attempt makes retries safe without making repeated
    // failures permanently un-retryable.
    const idempotencyKey = createIdempotencyKey();
    const payload: PageOperationsRequest = {
      operations: pages.map((page) => ({
        source_page: page.sourcePage,
        rotation: page.rotation,
      })),
    };

    setStatus('saving');
    setProgress(20);
    setMessage('Submitting the page plan to the worker…');
    setErrorCode(null);
    setCancelRequested(false);

    const markError = (code: string, detail: string) => {
      setStatus('error');
      setProgress(0);
      setErrorCode(code);
      setMessage(`${detail} Your page plan is preserved locally and the original PDF was not modified.`);
    };

    try {
      const accepted = await savePageOperations(documentId, payload, {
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
        setJobId(null);
        if (accepted.status === 'succeeded') {
          setStatus('success');
          setProgress(100);
          setMessage('Page changes saved. Refreshing thumbnails from the new version…');
          setSelected(new Set());
          reload();
          return;
        }
        markError(
          accepted.status === 'cancelled' ? 'JOB_CANCELLED' : 'JOB_FAILED',
          accepted.status === 'cancelled'
            ? 'The job was cancelled before it started.'
            : 'The worker could not apply the page changes.',
        );
        return;
      }

      for (let attempt = 0; attempt < JOB_POLL_MAX_ATTEMPTS; attempt += 1) {
        await waitForNextPoll(JOB_POLL_INTERVAL_MS, controller.signal);
        const job = await getJobStatus(accepted.job_id, controller.signal);
        setProgress(Math.max(35, Math.min(95, job.progress_pct || 35)));
        setMessage(describeJobStatus(job));

        if (!TERMINAL_JOB_STATUSES.has(job.status)) continue;

        setJobId(null);
        if (job.status === 'succeeded') {
          const version = job.result?.version_number;
          setStatus('success');
          setProgress(100);
          setMessage(
            version
              ? `Saved as version ${version}. Refreshing thumbnails from the new version…`
              : 'Page changes saved. Refreshing thumbnails from the new version…',
          );
          setSelected(new Set());
          reload();
          return;
        }

        markError(
          job.error_code || (job.status === 'cancelled' ? 'JOB_CANCELLED' : 'JOB_FAILED'),
          job.error_message || 'The worker could not apply the page changes.',
        );
        return;
      }

      // Keep the job id so the user can still request cancellation; the worker
      // may legitimately outlive the browser's polling window.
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
          ? 'POST /api/v1/documents/{id}/page-ops is not available in this backend.'
          : apiError?.message ?? 'Unable to save page changes.',
      );
    } finally {
      savingRef.current = false;
      saveControllerRef.current = null;
    }
  }, [documentId, isDirty, jobId, pages, renderDoc, reload]);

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
      setMessage(`${apiError?.message ?? 'Unable to request cancellation.'} Your page plan is preserved locally.`);
    }
  }, [cancelRequested, jobId]);

  const displayTitle = title || `Document ${documentId.slice(0, 8)}`;
  const busy = status === 'saving' || jobId !== null;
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
      <section className="organizer" aria-label="Page organizer">
        <div className="organizer-state">
          <div className="spinner" aria-hidden="true" />
          <p>Loading pages…</p>
        </div>
      </section>
    );
  }

  if (error && !renderDoc) {
    return (
      <section className="organizer" aria-label="Page organizer">
        <div className="organizer-state organizer-state--error" role="alert">
          <AlertCircleIcon width={30} height={30} />
          <h2>Unable to load pages</h2>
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
      <section className="organizer" aria-label="Page organizer">
        <div className="organizer-state">
          <div className="spinner" aria-hidden="true" />
          <p>Loading pages…</p>
        </div>
      </section>
    );
  }

  return (
    <section className="organizer" aria-label={`Page organizer for ${displayTitle}`}>
      <header className="organizer-header">
        <button type="button" className="btn-secondary btn-sm btn-with-icon" onClick={onBack}>
          <ArrowLeftIcon width={15} height={15} />
          Back
        </button>
        <div className="organizer-header__title">
          <h1>Organize pages</h1>
          <p title={displayTitle}>
            {displayTitle} · {pages.length} {pages.length === 1 ? 'page' : 'pages'}
          </p>
        </div>
        <div className="organizer-header__actions">
          <span
            className={`dirty-badge ${isDirty ? 'dirty-badge--dirty' : ''}`}
            role="status"
          >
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
            disabled={!isDirty || busy || pages.length === 0}
          >
            <SaveIcon width={15} height={15} />
            {busy ? 'Saving…' : 'Save & Export'}
          </button>
        </div>
      </header>

      <div className="organizer-toolbar">
        <div className="organizer-toolbar__group">
          <strong className="organizer-selection-count">
            {selectedCount} {selectedCount === 1 ? 'page' : 'pages'} selected
          </strong>
          <button
            type="button"
            className="btn-secondary btn-sm"
            onClick={handleSelectAll}
            disabled={busy || pages.length === 0}
          >
            Select all
          </button>
          <button
            type="button"
            className="btn-secondary btn-sm"
            onClick={handleClearSelection}
            disabled={busy || selectedCount === 0}
          >
            Clear
          </button>
        </div>

        <div className="organizer-toolbar__group">
          <button
            type="button"
            className="btn-secondary btn-sm btn-with-icon"
            onClick={() => handleRotate(-90)}
            disabled={busy || selectedCount === 0}
          >
            <RotateCcwIcon width={15} height={15} />
            Rotate left
          </button>
          <button
            type="button"
            className="btn-secondary btn-sm"
            onClick={() => handleRotate(180)}
            disabled={busy || selectedCount === 0}
          >
            180°
          </button>
          <button
            type="button"
            className="btn-secondary btn-sm btn-with-icon"
            onClick={() => handleRotate(90)}
            disabled={busy || selectedCount === 0}
          >
            <RotateCwIcon width={15} height={15} />
            Rotate right
          </button>
          <button
            type="button"
            className="btn-secondary btn-sm btn-with-icon"
            onClick={handleDuplicate}
            disabled={busy || selectedCount === 0}
          >
            <LayersIcon width={15} height={15} />
            Duplicate
          </button>
          <button
            type="button"
            className="btn-secondary btn-sm btn-with-icon organizer-delete"
            onClick={() => setConfirmOpen(true)}
            disabled={busy || selectedCount === 0}
          >
            <TrashIcon width={15} height={15} />
            Delete
          </button>
        </div>
      </div>

      <p className="organizer-hint">
        Click to select · Ctrl/Cmd-click to toggle · Shift-click for a range · drag to reorder ·
        Duplicate copies the selected pages. Changes stay local until Save succeeds; the original
        PDF is never overwritten here.
      </p>

      {status === 'saving' && (
        <div className="organizer-feedback organizer-feedback--info" role="status" aria-live="polite">
          <div className="spinner spinner--sm" aria-hidden="true" />
          <div className="organizer-feedback__body">
            <strong>Saving page changes</strong>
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

      {error && renderDoc && (
        <div className="organizer-feedback organizer-feedback--error" role="alert">
          <AlertCircleIcon width={18} height={18} />
          <div className="organizer-feedback__body">
            <strong>Thumbnail refresh failed</strong>
            <span>{error} Your page plan is still here.</span>
          </div>
        </div>
      )}

      <div className="page-grid" role="list" aria-label="Page thumbnails">
        {pages.map((page, index) => (
          <PageThumbnail
            key={page.id}
            pdfDoc={renderDoc}
            itemId={page.id}
            sourcePage={page.sourcePage}
            displayNumber={index + 1}
            rotation={page.rotation}
            selected={selected.has(page.id)}
            dragging={draggingId === page.id}
            dropPosition={dropTarget?.itemId === page.id ? dropTarget.position : null}
            disabled={busy}
            onSelect={handleSelect}
            onDragStart={handleDragStart}
            onDragOverCard={handleDragOverCard}
            onDropCard={handleDropCard}
            onDragEnd={handleDragEnd}
          />
        ))}
      </div>

      {confirmOpen && (
        <div
          className="modal-backdrop"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setConfirmOpen(false);
          }}
        >
          <div
            className="modal-card"
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="delete-pages-title"
            aria-describedby="delete-pages-description"
          >
            <div className="modal-card__icon">
              <TrashIcon width={24} height={24} />
            </div>
            <h2 id="delete-pages-title">
              Delete {selectedCount} {selectedCount === 1 ? 'page' : 'pages'}?
            </h2>
            <p id="delete-pages-description">
              These pages will be removed from the unsaved plan. The original PDF stays intact
              unless a later Save succeeds.
            </p>
            <p className="modal-card__pages">
              Source pages: {selectedPageNumbers.join(', ')}
            </p>
            <div className="modal-card__actions">
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setConfirmOpen(false)}
              >
                Cancel
              </button>
              <button type="button" className="btn-primary" onClick={handleDeleteConfirmed}>
                Delete pages
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
