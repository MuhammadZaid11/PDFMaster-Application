export type DocumentStatus = 'ready' | 'processing' | 'error';

export type DocumentViewSection = 'all' | 'recent' | 'starred' | 'shared' | 'trash';

export type DocumentDisplayMode = 'grid' | 'table';

/**
 * Frontend document summary aligned with backend ENT-04 / ENT-05 planning schema.
 */
export interface PdfDocumentItem {
  id: string;
  title: string;
  status: DocumentStatus;
  pageCount: number | null;
  sizeBytes: number;
  versionNumber: number;
  isLikelyScanned: boolean;
  isStarred: boolean;
  isShared: boolean;
  isTrashed: boolean;
  updatedAt: string;
  ownerName: string;
  folderName: string;
  description?: string | null;
}

/**
 * Matches backend POST /api/v1/documents/upload response schema.
 */
export interface DocumentUploadResponse {
  document_id: string;
  original_filename: string;
  file_size: number;
  content_type: 'application/pdf';
  upload_status: 'uploaded';
  created_at: string;
}

/** Matches backend GET /documents, GET /documents/{id}, PATCH, DELETE, and restore responses. */
export interface DocumentResponse {
  document_id: string;
  title: string;
  original_filename: string;
  description: string | null;
  file_size: number;
  content_type: 'application/pdf';
  upload_status: string;
  page_count: number | null;
  version_number: number;
  is_starred: boolean;
  is_trashed: boolean;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
}

/** Mutable metadata accepted by PATCH /documents/{id}. */
export interface DocumentUpdateRequest {
  title?: string;
  description?: string | null;
  is_starred?: boolean;
}

/** Convert an API document record into the shape used by workspace cards and rows. */
export function adaptDocumentRecord(record: DocumentResponse): PdfDocumentItem {
  return {
    id: record.document_id,
    title: record.title,
    status: 'ready',
    pageCount: record.page_count,
    sizeBytes: record.file_size,
    versionNumber: record.version_number,
    isLikelyScanned: false,
    isStarred: record.is_starred,
    isShared: false,
    isTrashed: record.is_trashed,
    updatedAt: record.updated_at,
    ownerName: 'You',
    folderName: 'Uploads',
    description: record.description,
  };
}

/** Build a library item immediately after a successful upload response. */
export function adaptUploadResult(result: DocumentUploadResponse): PdfDocumentItem {
  return {
    id: result.document_id,
    title: result.original_filename,
    status: 'ready',
    pageCount: null,
    sizeBytes: result.file_size,
    versionNumber: 1,
    isLikelyScanned: false,
    isStarred: false,
    isShared: false,
    isTrashed: false,
    updatedAt: result.created_at,
    ownerName: 'You',
    folderName: 'Uploads',
    description: null,
  };
}

export interface NotificationItem {
  id: string;
  title: string;
  description: string;
  timeAgo: string;
  unread: boolean;
}

export interface WorkspaceUserProfile {
  name: string;
  email: string;
  roleLabel: string;
  initials: string;
  workspaceName: string;
}
