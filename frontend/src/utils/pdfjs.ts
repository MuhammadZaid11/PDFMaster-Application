import * as pdfjsLib from 'pdfjs-dist';
import pdfjsWorkerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url';

/**
 * Bind PDF.js to the exact worker bundled from the installed pdfjs-dist package.
 * This avoids CDN dependencies and prevents main-thread / worker version mismatches.
 */
pdfjsLib.GlobalWorkerOptions.workerSrc = pdfjsWorkerUrl;

const UUID_REGEX =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function isValidDocumentUuid(value: string): boolean {
  return UUID_REGEX.test(value.trim());
}

export { pdfjsLib };
