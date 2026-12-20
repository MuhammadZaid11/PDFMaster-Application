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
