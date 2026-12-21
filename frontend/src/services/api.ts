import type { ApiErrorEnvelope, HealthResponse } from '../types/api';
import type {
  DocumentResponse,
  DocumentUpdateRequest,
  DocumentUploadResponse,
} from '../types/document';
import type {
  JobCancelResponse,
  JobStatusResponse,
  PageOperationsAccepted,
  PageOperationsRequest,
} from '../types/pageOperations';
import type { TextEditsRequest } from '../types/textEdits';

const DEFAULT_API_BASE_URL = 'http://127.0.0.1:8000/api/v1';
const DEFAULT_TIMEOUT_MS = 10_000;
const UPLOAD_TIMEOUT_MS = 60_000;

/**
 * Resolved API base URL with trailing slashes removed.
 * Always sourced from VITE_API_BASE_URL with a safe local development fallback.
 */
export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL?.trim() || DEFAULT_API_BASE_URL
).replace(/\/+$/, '');

export interface ApiRequestOptions extends Omit<RequestInit, 'body'> {
  /** Optional JSON payload; automatically serialized with Content-Type: application/json. */
  body?: unknown;
  /** Optional request timeout in milliseconds (defaults to 10,000 ms). */
  timeoutMs?: number;
}

/**
 * Normalized error thrown for network failures, timeouts, and non-2xx HTTP responses.
 */
export class ApiError extends Error {
  public readonly status: number;
  public readonly code: string;
  public readonly requestId?: string | null;
  public readonly activeJobId?: string | null;

  constructor(
    message: string,
    status = 0,
    code = 'NETWORK_ERROR',
    requestId?: string | null,
    activeJobId?: string | null,
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.activeJobId = activeJobId;
  }
}

/** Convert an unknown failure into a safe, user-facing message. */
export function describeApiError(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function buildUrl(path: string): string {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  return `${API_BASE_URL}${normalizedPath}`;
}

async function parseErrorResponse(response: Response): Promise<ApiError> {
  let message = `Request failed with status ${response.status}.`;
  let code = 'HTTP_ERROR';
  let requestId: string | null | undefined = response.headers.get('X-Request-ID');
  let activeJobId: string | null | undefined;

  try {
    const payload = (await response.json()) as Partial<ApiErrorEnvelope>;
    if (payload.error) {
      message = payload.error.message || message;
      code = payload.error.code || code;
      requestId = payload.error.request_id ?? requestId;
      activeJobId = payload.error.active_job_id;
    }
  } catch {
    // Non-JSON error body (e.g., proxy HTML error page) — keep fallback message.
  }

  return new ApiError(message, response.status, code, requestId, activeJobId);
}

/**
 * Reusable typed HTTP request wrapper for the PDFMaster API.
 * Centralizes base URL resolution, headers, timeouts, abort handling, and error parsing.
 */
export async function apiRequest<T>(
  path: string,
  options: ApiRequestOptions = {},
): Promise<T> {
  const { body, headers: customHeaders, timeoutMs = DEFAULT_TIMEOUT_MS, signal, ...rest } = options;

  const headers = new Headers(customHeaders);
  if (!headers.has('Accept')) {
    headers.set('Accept', 'application/json');
  }

  let serializedBody: BodyInit | undefined;
  if (body !== undefined) {
    if (!headers.has('Content-Type')) {
      headers.set('Content-Type', 'application/json');
    }
    serializedBody = JSON.stringify(body);
  }

  const controller = new AbortController();
  let timedOut = false;
  const timeoutId = window.setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  const forwardAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) {
      controller.abort();
    } else {
      signal.addEventListener('abort', forwardAbort, { once: true });
    }
  }

  let response: Response;
  try {
    response = await fetch(buildUrl(path), {
      ...rest,
      headers,
      body: serializedBody,
      signal: controller.signal,
    });
  } catch (err) {
    if (timedOut) {
      throw new ApiError(
        'The request to the PDFMaster API timed out. Please try again.',
        0,
        'TIMEOUT_ERROR',
      );
    }
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err;
    }
    throw new ApiError(
      'Unable to reach the PDFMaster API. Make sure the backend server is running.',
      0,
      'NETWORK_ERROR',
    );
  } finally {
    window.clearTimeout(timeoutId);
    signal?.removeEventListener('abort', forwardAbort);
  }

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  try {
    return (await response.json()) as T;
  } catch {
    throw new ApiError(
      'Received an invalid response format from the PDFMaster API.',
      response.status,
      'INVALID_RESPONSE',
      response.headers.get('X-Request-ID'),
    );
  }
}

/**
 * Convenience helper for typed HTTP GET requests.
 */
export function apiGet<T>(path: string, signal?: AbortSignal): Promise<T> {
  return apiRequest<T>(path, { method: 'GET', signal });
}

/**
 * Typed call to GET /health on the PDFMaster backend API.
 */
export function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return apiGet<HealthResponse>('/health', signal);
}

const PDF_UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/**
 * Fetch raw PDF bytes from GET /documents/{documentId}/content via the centralized API base URL.
 * Rejects non-UUID identifiers client-side so arbitrary paths/URLs are never requested.
 */
export async function getDocumentContent(
  documentId: string,
  signal?: AbortSignal,
): Promise<ArrayBuffer> {
  const cleanId = documentId.trim();
  if (!PDF_UUID_PATTERN.test(cleanId)) {
    throw new ApiError(
      'Invalid document identifier. Expected a valid document UUID.',
      422,
      'INVALID_DOCUMENT_ID',
    );
  }

  const controller = new AbortController();
  let timedOut = false;
  const timeoutId = window.setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, UPLOAD_TIMEOUT_MS);

  const forwardAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) {
      controller.abort();
    } else {
      signal.addEventListener('abort', forwardAbort, { once: true });
    }
  }

  let response: Response;
  try {
    response = await fetch(buildUrl(`/documents/${encodeURIComponent(cleanId)}/content`), {
      method: 'GET',
      headers: { Accept: 'application/pdf' },
      signal: controller.signal,
    });
  } catch (err) {
    if (timedOut) {
      throw new ApiError(
        'Loading the PDF timed out. Please try again.',
        0,
        'TIMEOUT_ERROR',
      );
    }
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err;
    }
    throw new ApiError(
      'Unable to reach the PDFMaster API. Make sure the backend server is running.',
      0,
      'NETWORK_ERROR',
    );
  } finally {
    window.clearTimeout(timeoutId);
    signal?.removeEventListener('abort', forwardAbort);
  }

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  const contentType = response.headers.get('Content-Type') ?? '';
  if (!contentType.toLowerCase().includes('application/pdf')) {
    throw new ApiError(
      'The server did not return a valid PDF document.',
      response.status,
      'INVALID_CONTENT_TYPE',
      response.headers.get('X-Request-ID'),
    );
  }

  return response.arrayBuffer();
}

export interface UploadPdfOptions {
  /** Called with upload progress percentage (0–100) when total size is computable. */
  onProgress?: (percent: number) => void;
  /** Optional abort signal to cancel an in-flight upload. */
  signal?: AbortSignal;
  /** Optional timeout in milliseconds (defaults to 60,000 ms). */
  timeoutMs?: number;
}

function parseErrorText(
  rawText: string,
  status: number,
  requestIdHeader: string | null,
): ApiError {
  let message = `Request failed with status ${status}.`;
  let code = 'HTTP_ERROR';
  let requestId: string | null | undefined = requestIdHeader;
  let activeJobId: string | null | undefined;

  if (rawText) {
    try {
      const payload = JSON.parse(rawText) as Partial<ApiErrorEnvelope>;
      if (payload.error) {
        message = payload.error.message || message;
        code = payload.error.code || code;
        requestId = payload.error.request_id ?? requestId;
        activeJobId = payload.error.active_job_id;
      }
    } catch {
      // Non-JSON error body — keep safe fallback message.
    }
  }

  return new ApiError(message, status, code, requestId, activeJobId);
}

/**
 * Upload a PDF file to POST /documents/upload using XMLHttpRequest so the UI receives
 * real byte-level upload progress events (fetch() does not expose upload progress).
 */
export function uploadPdfDocument(
  file: File,
  options: UploadPdfOptions = {},
): Promise<DocumentUploadResponse> {
  const { onProgress, signal, timeoutMs = UPLOAD_TIMEOUT_MS } = options;

  return new Promise<DocumentUploadResponse>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const formData = new FormData();
    formData.append('file', file);

    const handleAbort = () => xhr.abort();

    if (signal) {
      if (signal.aborted) {
        reject(new DOMException('Upload aborted.', 'AbortError'));
        return;
      }
      signal.addEventListener('abort', handleAbort, { once: true });
    }

    const cleanup = () => {
      signal?.removeEventListener('abort', handleAbort);
    };

    xhr.open('POST', buildUrl('/documents/upload'));
    xhr.timeout = timeoutMs;
    xhr.setRequestHeader('Accept', 'application/json');

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && onProgress) {
        const percent = Math.min(100, Math.round((event.loaded / event.total) * 100));
        onProgress(percent);
      }
    };

    xhr.onload = () => {
      cleanup();
      const requestIdHeader = xhr.getResponseHeader('X-Request-ID');

      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          const data = JSON.parse(xhr.responseText) as DocumentUploadResponse;
          onProgress?.(100);
          resolve(data);
        } catch {
          reject(
            new ApiError(
              'Received an invalid response format from the PDFMaster API.',
              xhr.status,
              'INVALID_RESPONSE',
              requestIdHeader,
            ),
          );
        }
        return;
      }

      reject(parseErrorText(xhr.responseText, xhr.status, requestIdHeader));
    };

    xhr.onerror = () => {
      cleanup();
      reject(
        new ApiError(
          'Unable to reach the PDFMaster API. Make sure the backend server is running.',
          0,
          'NETWORK_ERROR',
        ),
      );
    };

    xhr.ontimeout = () => {
      cleanup();
      reject(
        new ApiError(
          'The PDF upload timed out. Please check your connection and try again.',
          0,
          'TIMEOUT_ERROR',
        ),
      );
    };

    xhr.onabort = () => {
      cleanup();
      reject(new DOMException('Upload aborted.', 'AbortError'));
    };

    xhr.send(formData);
  });
}

export interface JobRequestOptions {
  /** Optional abort signal for the in-flight request. */
  signal?: AbortSignal;
  /** Unique per save attempt; the backend replays duplicates safely. */
  idempotencyKey?: string;
}

function validateJobUuid(value: string, code: string, label: string): string {
  const cleanId = value.trim();
  if (!PDF_UUID_PATTERN.test(cleanId)) {
    throw new ApiError(`Invalid ${label}. Expected a valid UUID.`, 422, code);
  }
  return cleanId;
}

/**
 * Submit an ordered page-operation plan to API-031.
 *
 * Returns an accepted job; actual PDF work happens in the Celery `pdf_ops`
 * worker. A 503/envelope error is surfaced honestly if the broker is down.
 */
export function savePageOperations(
  documentId: string,
  payload: PageOperationsRequest,
  options: JobRequestOptions = {},
): Promise<PageOperationsAccepted> {
  const cleanId = validateJobUuid(documentId, 'INVALID_DOCUMENT_ID', 'document identifier');
  const headers = new Headers();
  if (options.idempotencyKey) {
    headers.set('Idempotency-Key', options.idempotencyKey);
  }

  return apiRequest<PageOperationsAccepted>(
    `/documents/${encodeURIComponent(cleanId)}/page-ops`,
    {
      method: 'POST',
      body: payload,
      headers,
      signal: options.signal,
    },
  );
}

/**
 * Submit an overlay text-edit plan.
 *
 * The worker writes a new immutable PDF version; the original upload is never
 * overwritten. Broker/edit failures are surfaced as real API errors.
 */
export function saveTextEdits(
  documentId: string,
  payload: TextEditsRequest,
  options: JobRequestOptions = {},
): Promise<PageOperationsAccepted> {
  const cleanId = validateJobUuid(documentId, 'INVALID_DOCUMENT_ID', 'document identifier');
  const headers = new Headers();
  if (options.idempotencyKey) {
    headers.set('Idempotency-Key', options.idempotencyKey);
  }

  return apiRequest<PageOperationsAccepted>(
    `/documents/${encodeURIComponent(cleanId)}/text-edit`,
    {
      method: 'POST',
      body: payload,
      headers,
      signal: options.signal,
    },
  );
}

/** Poll API-035 for safe job status, progress, errors, and commit metadata. */
export function getJobStatus(jobId: string, signal?: AbortSignal): Promise<JobStatusResponse> {
  const cleanId = validateJobUuid(jobId, 'INVALID_JOB_ID', 'job identifier');
  return apiGet<JobStatusResponse>(`/jobs/${encodeURIComponent(cleanId)}`, signal);
}

/** Request cooperative cancellation of a queued or running job (API-035). */
export function cancelJob(jobId: string, signal?: AbortSignal): Promise<JobCancelResponse> {
  const cleanId = validateJobUuid(jobId, 'INVALID_JOB_ID', 'job identifier');
  return apiRequest<JobCancelResponse>(`/jobs/${encodeURIComponent(cleanId)}/cancel`, {
    method: 'POST',
    signal,
  });
}

/** List active documents, or include soft-deleted documents for the trash view. */
export function listDocuments(
  options: { includeDeleted?: boolean; signal?: AbortSignal } = {},
): Promise<DocumentResponse[]> {
  const query = options.includeDeleted ? '?include_deleted=true' : '';
  return apiGet<DocumentResponse[]>(`/documents${query}`, options.signal);
}

/** Fetch safe document detail without exposing storage keys or checksums. */
export function getDocument(documentId: string, signal?: AbortSignal): Promise<DocumentResponse> {
  const cleanId = validateJobUuid(
    documentId,
    'INVALID_DOCUMENT_ID',
    'document identifier',
  );
  return apiGet<DocumentResponse>(`/documents/${encodeURIComponent(cleanId)}`, signal);
}

/** Update title, description, or star state. PDF bytes and versions stay immutable. */
export function updateDocument(
  documentId: string,
  payload: DocumentUpdateRequest,
  signal?: AbortSignal,
): Promise<DocumentResponse> {
  const cleanId = validateJobUuid(
    documentId,
    'INVALID_DOCUMENT_ID',
    'document identifier',
  );
  return apiRequest<DocumentResponse>(`/documents/${encodeURIComponent(cleanId)}`, {
    method: 'PATCH',
    body: payload,
    signal,
  });
}

/** Soft-delete a document; original file and immutable versions are retained. */
export function deleteDocument(
  documentId: string,
  signal?: AbortSignal,
): Promise<DocumentResponse> {
  const cleanId = validateJobUuid(
    documentId,
    'INVALID_DOCUMENT_ID',
    'document identifier',
  );
  return apiRequest<DocumentResponse>(`/documents/${encodeURIComponent(cleanId)}`, {
    method: 'DELETE',
    signal,
  });
}

/** Restore a soft-deleted document without changing its PDF bytes. */
export function restoreDocument(
  documentId: string,
  signal?: AbortSignal,
): Promise<DocumentResponse> {
  const cleanId = validateJobUuid(
    documentId,
    'INVALID_DOCUMENT_ID',
    'document identifier',
  );
  return apiRequest<DocumentResponse>(`/documents/${encodeURIComponent(cleanId)}/restore`, {
    method: 'POST',
    signal,
  });
}
