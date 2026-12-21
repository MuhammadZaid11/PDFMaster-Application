import { useCallback, useEffect, useState } from 'react';
import {
  deleteDocument,
  describeApiError,
  listDocuments,
  restoreDocument,
  updateDocument,
} from '../services/api';
import type {
  DocumentResponse,
  DocumentUpdateRequest,
  DocumentUploadResponse,
  PdfDocumentItem,
} from '../types/document';
import { adaptDocumentRecord, adaptUploadResult } from '../types/document';

interface UseDocumentsResult {
  documents: PdfDocumentItem[];
  isLoading: boolean;
  error: string | null;
  pendingIds: ReadonlySet<string>;
  refresh: () => Promise<void>;
  addUploadedDocument: (result: DocumentUploadResponse) => void;
  updateMetadata: (id: string, payload: DocumentUpdateRequest) => Promise<void>;
  toggleStar: (id: string) => Promise<void>;
  deleteOne: (id: string) => Promise<void>;
  restoreOne: (id: string) => Promise<void>;
}

/**
 * Owns the real document library state. Reads include soft-deleted records so the
 * Trash view works locally; active sections filter `isTrashed` themselves.
 */
export function useDocuments(): UseDocumentsResult {
  const [documents, setDocuments] = useState<PdfDocumentItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pendingIds, setPendingIds] = useState<Set<string>>(() => new Set());

  const load = useCallback(async (signal?: AbortSignal) => {
    setIsLoading(true);
    setError(null);
    try {
      const records = await listDocuments({ includeDeleted: true, signal });
      setDocuments(records.map(adaptDocumentRecord));
    } catch (err: unknown) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      // Keep the last successful list visible if a later refresh fails.
      setError(describeApiError(err, 'Unable to load documents from the API.'));
    } finally {
      if (!signal?.aborted) setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const markPending = useCallback((id: string, pending: boolean) => {
    setPendingIds((previous) => {
      const next = new Set(previous);
      if (pending) next.add(id);
      else next.delete(id);
      return next;
    });
  }, []);

  const applyRecord = useCallback((record: DocumentResponse) => {
    const updated = adaptDocumentRecord(record);
    setDocuments((previous) =>
      previous.map((item) => (item.id === updated.id ? updated : item)),
    );
  }, []);

  const withPending = useCallback(
    async (id: string, work: () => Promise<DocumentResponse>) => {
      markPending(id, true);
      try {
        const record = await work();
        applyRecord(record);
      } finally {
        markPending(id, false);
      }
    },
    [applyRecord, markPending],
  );

  const refresh = useCallback(async () => {
    await load();
  }, [load]);

  const addUploadedDocument = useCallback((result: DocumentUploadResponse) => {
    setError(null);
    setDocuments((previous) => [adaptUploadResult(result), ...previous]);
  }, []);

  const updateMetadata = useCallback(
    async (id: string, payload: DocumentUpdateRequest) => {
      await withPending(id, () => updateDocument(id, payload));
    },
    [withPending],
  );

  const toggleStar = useCallback(
    async (id: string) => {
      const current = documents.find((item) => item.id === id);
      if (!current) return;
      await updateMetadata(id, { is_starred: !current.isStarred });
    },
    [documents, updateMetadata],
  );

  const deleteOne = useCallback(
    async (id: string) => {
      await withPending(id, () => deleteDocument(id));
    },
    [withPending],
  );

  const restoreOne = useCallback(
    async (id: string) => {
      await withPending(id, () => restoreDocument(id));
    },
    [withPending],
  );

  return {
    documents,
    isLoading,
    error,
    pendingIds,
    refresh,
    addUploadedDocument,
    updateMetadata,
    toggleStar,
    deleteOne,
    restoreOne,
  };
}
