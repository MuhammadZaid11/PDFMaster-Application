/**
 * Client contract for async page operations.
 *
 * `POST /documents/{id}/page-ops` returns an accepted job (API-031). The browser
 * then polls `GET /jobs/{job_id}` (API-035) and refreshes PDF.js thumbnails only
 * after the worker commits a new immutable document version.
 */

export type PageRotation = 0 | 90 | 180 | 270;

export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled';

export interface PageOperationItem {
  /** 1-based page number in the current committed PDF (never a UI array index). */
  /** Repeating a source page in the list creates an independent copy. */
  source_page: number;
  /** Clockwise rotation to apply to that source page. */
  rotation: PageRotation;
}

export interface PageOperationsRequest {
  /** Final page order; omitted source pages are treated as deleted. */
  operations: PageOperationItem[];
  /** Optional optimistic-concurrency guard when version IDs become available. */
  expected_base_version_id?: string;
}

export interface PageOperationsAccepted {
  document_id: string;
  job_id: string;
  status: JobStatus;
  queue_name: string;
  created_at: string;
}

/** Kept as an alias so existing callers remain source-compatible. */
export type PageOperationsResponse = PageOperationsAccepted;

export interface PageOperationResult {
  document_id: string;
  job_id: string;
  version_id: string;
  version_number: number;
  parent_version_id: string | null;
  page_count: number;
  is_likely_scanned: boolean;
  scanned_page_count: number;
}

export interface JobStatusResponse {
  job_id: string;
  document_id: string;
  job_type: string;
  status: JobStatus;
  progress_pct: number;
  attempts: number;
  error_code: string | null;
  error_message: string | null;
  result: PageOperationResult | null;
  celery_task_id: string | null;
  cancel_requested_at: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface JobCancelResponse {
  job_id: string;
  status: JobStatus;
  cancel_requested_at: string | null;
}
