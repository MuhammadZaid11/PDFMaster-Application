import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, uploadPdfDocument } from '../services/api';
import type { DocumentUploadResponse } from '../types/document';

export type UploadStatus = 'idle' | 'selected' | 'uploading' | 'success' | 'error';

interface UsePdfUploadOptions {
  onSuccess?: (result: DocumentUploadResponse) => void;
}

function looksLikePdf(file: File): boolean {
  const hasPdfExtension = file.name.toLowerCase().endsWith('.pdf');
  const hasPdfMime = !file.type || file.type === 'application/pdf';
  return hasPdfExtension && hasPdfMime;
}

/**
 * Manages PDF selection, progress, duplicate-submit protection, and upload error handling.
 * Frontend file checks are UX hints only — the FastAPI backend enforces all security validation.
 */
export function usePdfUpload({ onSuccess }: UsePdfUploadOptions = {}) {
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [status, setStatus] = useState<UploadStatus>('idle');
  const [progress, setProgress] = useState(0);
  const [message, setMessage] = useState<string | null>(null);

  const inFlightRef = useRef(false);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const selectFile = useCallback((file: File | null) => {
    if (inFlightRef.current) return;

    if (!file) {
      setSelectedFile(null);
      setStatus('idle');
      setProgress(0);
      setMessage(null);
      return;
    }

    if (!looksLikePdf(file)) {
      setSelectedFile(null);
      setStatus('error');
      setProgress(0);
      setMessage(
        `"${file.name}" does not look like a PDF file. Please choose a valid .pdf document.`,
      );
      return;
    }

    setSelectedFile(file);
    setStatus('selected');
    setProgress(0);
    setMessage(null);
  }, []);

  const startUpload = useCallback(async () => {
    if (!selectedFile || inFlightRef.current) {
      return;
    }

    inFlightRef.current = true;
    const controller = new AbortController();
    abortRef.current = controller;

    setStatus('uploading');
    setProgress(0);
    setMessage(null);

    try {
      const result = await uploadPdfDocument(selectedFile, {
        signal: controller.signal,
        onProgress: (percent) => setProgress(percent),
      });

      setStatus('success');
      setProgress(100);
      setMessage(`Uploaded "${result.original_filename}" successfully.`);
      setSelectedFile(null);
      onSuccess?.(result);
    } catch (err: unknown) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        return;
      }

      const errorText =
        err instanceof ApiError
          ? err.message
          : 'An unexpected error occurred while uploading the PDF.';
      setStatus('error');
      setProgress(0);
      setMessage(errorText);
    } finally {
      inFlightRef.current = false;
      abortRef.current = null;
    }
  }, [selectedFile, onSuccess]);

  const reset = useCallback(() => {
    if (inFlightRef.current) return;
    setSelectedFile(null);
    setStatus('idle');
    setProgress(0);
    setMessage(null);
  }, []);

  return {
    selectedFile,
    status,
    progress,
    message,
    isUploading: status === 'uploading',
    selectFile,
    startUpload,
    reset,
  };
}
