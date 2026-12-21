import { useEffect, useRef, useState, type ReactNode } from 'react';
import type { PDFDocumentProxy, PDFPageProxy, RenderTask } from 'pdfjs-dist/types/src/display/api';

interface PdfCanvasPageProps {
  pdfDoc: PDFDocumentProxy;
  pageNumber: number;
  scale: number;
  fitToWidth: boolean;
  containerWidth: number;
  onEffectiveScaleChange: (scale: number) => void;
  onRenderError: (message: string) => void;
  /** Optional absolutely-positioned overlay, sized to the rendered canvas. */
  children?: ReactNode;
}

const MIN_FIT_SCALE = 0.25;
const MAX_FIT_SCALE = 4.0;
const MAX_PIXEL_RATIO = 2;

/**
 * Renders exactly one PDF page onto a single HTML5 canvas.
 * Cancels obsolete PDF.js RenderTasks immediately when page, zoom, or document changes
 * so simultaneous renders never collide on the same canvas.
 */
export function PdfCanvasPage({
  pdfDoc,
  pageNumber,
  scale,
  fitToWidth,
  containerWidth,
  onEffectiveScaleChange,
  onRenderError,
  children,
}: PdfCanvasPageProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const renderTaskRef = useRef<RenderTask | null>(null);
  const [rendering, setRendering] = useState(false);

  useEffect(() => {
    let cancelled = false;
    let loadedPage: PDFPageProxy | null = null;

    if (renderTaskRef.current) {
      renderTaskRef.current.cancel();
      renderTaskRef.current = null;
    }

    const canvas = canvasRef.current;
    if (!canvas) return undefined;

    const safePage = Math.min(Math.max(1, pageNumber), pdfDoc.numPages);
    setRendering(true);

    (async () => {
      try {
        const page = await pdfDoc.getPage(safePage);
        if (cancelled) return;
        loadedPage = page;

        let targetScale = scale;
        if (fitToWidth && containerWidth > 0) {
          const baseViewport = page.getViewport({ scale: 1 });
          const paddedWidth = Math.max(200, containerWidth - 32);
          targetScale = Math.min(
            MAX_FIT_SCALE,
            Math.max(MIN_FIT_SCALE, paddedWidth / baseViewport.width),
          );
        }

        if (Math.abs(targetScale - scale) > 0.005) {
          onEffectiveScaleChange(targetScale);
        }

        const cssViewport = page.getViewport({ scale: targetScale });
        // Cap devicePixelRatio to keep huge pages within safe browser RAM limits (RISK-014).
        const pixelRatio = Math.min(window.devicePixelRatio || 1, MAX_PIXEL_RATIO);

        canvas.width = Math.max(1, Math.floor(cssViewport.width * pixelRatio));
        canvas.height = Math.max(1, Math.floor(cssViewport.height * pixelRatio));
        canvas.style.width = `${Math.floor(cssViewport.width)}px`;
        canvas.style.height = `${Math.floor(cssViewport.height)}px`;

        const renderViewport =
          pixelRatio === 1
            ? cssViewport
            : page.getViewport({ scale: targetScale * pixelRatio });

        const renderTask = page.render({
          canvas,
          viewport: renderViewport,
        });
        renderTaskRef.current = renderTask;

        await renderTask.promise;
        if (!cancelled) {
          setRendering(false);
        }
      } catch (err: unknown) {
        if (cancelled) return;
        if (err instanceof Error && err.name === 'RenderingCancelledException') {
          return;
        }
        setRendering(false);
        onRenderError('Failed to render this PDF page.');
      } finally {
        if (renderTaskRef.current && cancelled) {
          renderTaskRef.current = null;
        }
        if (loadedPage && !cancelled) {
          loadedPage.cleanup();
        }
      }
    })();

    return () => {
      cancelled = true;
      if (renderTaskRef.current) {
        renderTaskRef.current.cancel();
        renderTaskRef.current = null;
      }
    };
  }, [pdfDoc, pageNumber, scale, fitToWidth, containerWidth, onEffectiveScaleChange, onRenderError]);

  return (
    <div className="pdf-canvas-wrap">
      <div className="pdf-canvas-frame">
        <canvas
          ref={canvasRef}
          className="pdf-canvas"
          aria-label={`PDF page ${pageNumber}`}
        />
        {rendering && (
          <div className="pdf-page-overlay" role="status" aria-live="polite">
            Rendering page {pageNumber}…
          </div>
        )}
        {children}
      </div>
    </div>
  );
}
