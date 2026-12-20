import { useCallback, useEffect, useState } from 'react';
import type { PDFDocumentLoadingTask, PDFDocumentProxy } from 'pdfjs-dist/types/src/display/api';
import { ApiError, getDocumentContent } from '../services/api';
import { pdfjsLib } from '../utils/pdfjs';

export interface UsePdfDocumentResult {
  pdfDoc: PDFDocumentProxy | null;
  numPages: number;
  loading: boolean;
  error: string | null;
  reload: () => void;
}

/**
 * Fetches a PDF from FastAPI and manages the PDF.js document lifecycle cleanly.
 * Aborts in-flight fetches and destroys obsolete PDF.js loading tasks on switch/unmount.
 */
export function usePdfDocument(documentId: string | undefined): UsePdfDocumentResult {
  const [pdfDoc, setPdfDoc] = useState<PDFDocumentProxy | null>(null);
  const [numPages, setNumPages] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);

  const reload = useCallback(() => {
    setReloadToken((count) => count + 1);
  }, []);

  useEffect(() => {
    if (!documentId) {
      setPdfDoc(null);
      setNumPages(0);
      setLoading(false);
      setError('No document ID was provided.');
      return;
    }

    let cancelled = false;
    const abortController = new AbortController();
    let loadingTask: PDFDocumentLoadingTask | null = null;

    setLoading(true);
    setError(null);
    setPdfDoc(null);
    setNumPages(0);

    (async () => {
      try {
        const buffer = await getDocumentContent(documentId, abortController.signal);
        if (cancelled) return;

        loadingTask = pdfjsLib.getDocument({
          data: new Uint8Array(buffer),
          // XFA forms are intentionally disabled (PRD §7 / SEC-008).
          enableXfa: false,
        });

        const doc = await loadingTask.promise;
        if (cancelled) {
          await loadingTask.destroy();
          return;
        }

        setPdfDoc(doc);
        setNumPages(doc.numPages);
        setLoading(false);
      } catch (err: unknown) {
        if (cancelled) return;
        if (err instanceof DOMException && err.name === 'AbortError') return;

        let message = 'Unable to open this PDF document.';
        if (err instanceof ApiError) {
          message = err.message;
        } else if (err instanceof Error && err.name === 'InvalidPDFException') {
          message = 'This file is corrupted or not a valid PDF document.';
        } else if (err instanceof Error && err.name === 'PasswordException') {
          message = 'Password-protected PDFs are not supported yet.';
        }

        setError(message);
        setLoading(false);
      }
    })();

    return () => {
      cancelled = true;
      abortController.abort();
      if (loadingTask) {
        void loadingTask.destroy();
      }
    };
  }, [documentId, reloadToken]);

  return { pdfDoc, numPages, loading, error, reload };
}
