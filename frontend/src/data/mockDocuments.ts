import type { FeaturePreview } from '../types/api';
import type {
  NotificationItem,
  PdfDocumentItem,
  WorkspaceUserProfile,
} from '../types/document';

/**
 * Centralized UI-only placeholder data for Day 4 Dashboard preview.
 * Replace with real API calls via src/services/api.ts in R1/R2 milestones.
 */
export const MOCK_USER_PROFILE: WorkspaceUserProfile = {
  name: 'Alex Morgan',
  email: 'alex.morgan@company.example',
  roleLabel: 'Workspace Owner (Preview)',
  initials: 'AM',
  workspaceName: 'Personal Workspace',
};

export const MOCK_NOTIFICATIONS: NotificationItem[] = [
  {
    id: 'notif-1',
    title: 'UI Preview Mode Active',
    description: 'Dashboard displays sample documents until R1 backend storage connects.',
    timeAgo: 'Just now',
    unread: true,
  },
  {
    id: 'notif-2',
    title: 'Scanned PDF Reminder',
    description: 'Image-only scans require OCR (R2) before text search and word highlighting.',
    timeAgo: '1h ago',
    unread: true,
  },
  {
    id: 'notif-3',
    title: 'API Health Connected',
    description: 'Frontend communicates with FastAPI via VITE_API_BASE_URL.',
    timeAgo: 'Today',
    unread: false,
  },
];

export const MOCK_FEATURES: FeaturePreview[] = [
  {
    title: 'Visual annotations',
    description: 'Highlight, comment, and draw over PDFs without altering the source file.',
    tier: 'R1',
    tierLabel: 'R1 · Next',
  },
  {
    title: 'Team workspaces',
    description: 'Share documents with role-based access and a complete audit trail.',
    tier: 'R2',
    tierLabel: 'R2 · Later',
  },
  {
    title: 'Enterprise signing',
    description: 'PAdES signatures, SSO, legal hold, and SIEM-ready audit streaming.',
    tier: 'R3',
    tierLabel: 'R3 · Enterprise',
  },
];

export const MOCK_DOCUMENTS: PdfDocumentItem[] = [
  {
    id: 'doc-001',
    title: 'Q4_Financial_Summary_2026.pdf',
    status: 'ready',
    pageCount: 24,
    sizeBytes: 4_820_000,
    versionNumber: 3,
    isLikelyScanned: false,
    isStarred: true,
    isShared: true,
    isTrashed: false,
    updatedAt: '2026-12-20T12:15:00Z',
    ownerName: 'Alex Morgan',
    folderName: 'Finance',
  },
  {
    id: 'doc-002',
    title: 'Master_Service_Agreement_Draft.pdf',
    status: 'ready',
    pageCount: 16,
    sizeBytes: 1_940_000,
    versionNumber: 2,
    isLikelyScanned: false,
    isStarred: true,
    isShared: true,
    isTrashed: false,
    updatedAt: '2026-12-19T16:40:00Z',
    ownerName: 'Alex Morgan',
    folderName: 'Legal',
  },
  {
    id: 'doc-003',
    title: 'Scanned_Vendor_Invoice_1042.pdf',
    status: 'ready',
    pageCount: 3,
    sizeBytes: 6_250_000,
    versionNumber: 1,
    isLikelyScanned: true,
    isStarred: false,
    isShared: false,
    isTrashed: false,
    updatedAt: '2026-12-18T09:20:00Z',
    ownerName: 'Alex Morgan',
    folderName: 'Invoices',
  },
  {
    id: 'doc-004',
    title: 'Product_Architecture_Brief.pdf',
    status: 'ready',
    pageCount: 42,
    sizeBytes: 8_410_000,
    versionNumber: 4,
    isLikelyScanned: false,
    isStarred: false,
    isShared: true,
    isTrashed: false,
    updatedAt: '2026-12-17T14:05:00Z',
    ownerName: 'Alex Morgan',
    folderName: 'Engineering',
  },
  {
    id: 'doc-005',
    title: 'Employee_Onboarding_Handbook.pdf',
    status: 'processing',
    pageCount: 31,
    sizeBytes: 3_120_000,
    versionNumber: 1,
    isLikelyScanned: false,
    isStarred: false,
    isShared: false,
    isTrashed: false,
    updatedAt: '2026-12-16T11:30:00Z',
    ownerName: 'Alex Morgan',
    folderName: 'Operations',
  },
  {
    id: 'doc-006',
    title: 'Signed_NDA_Acme_Corp.pdf',
    status: 'ready',
    pageCount: 5,
    sizeBytes: 890_000,
    versionNumber: 2,
    isLikelyScanned: true,
    isStarred: true,
    isShared: false,
    isTrashed: false,
    updatedAt: '2026-12-14T08:55:00Z',
    ownerName: 'Alex Morgan',
    folderName: 'Legal',
  },
];

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const kb = bytes / 1024;
  if (kb < 1024) return `${kb.toFixed(0)} KB`;
  const mb = kb / 1024;
  return `${mb.toFixed(1)} MB`;
}

export function formatShortDate(isoDate: string): string {
  return new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  }).format(new Date(isoDate));
}
