import {
  useEffect,
  useRef,
  useState,
  type DragEvent,
  type KeyboardEvent,
  type MouseEvent,
} from 'react';
import type {
  PDFDocumentProxy,
  PDFPageProxy,
  RenderTask,
} from 'pdfjs-dist/types/src/display/api';
import type { PageRotation } from '../../types/pageOperations';
import { CheckIcon, GripVerticalIcon } from '../Icons';

const THUMBNAIL_WIDTH = 168;

export type DropPosition = 'before' | 'after';

export interface SelectionModifiers {
  shiftKey: boolean;
  metaKey: boolean;
  ctrlKey: boolean;
}

interface PageThumbnailProps {
  pdfDoc: PDFDocumentProxy;
  /** Stable plan-item identity; duplicates share `sourcePage` but not `itemId`. */
  itemId: string;
  /** 1-based page number in the source PDF used for PDF.js rendering. */
  sourcePage: number;
  /** 1-based position in the current organized plan (changes on reorder). */
  displayNumber: number;
  rotation: PageRotation;
  selected: boolean;
  dragging: boolean;
  dropPosition: DropPosition | null;
  disabled: boolean;
  onSelect: (itemId: string, modifiers: SelectionModifiers) => void;
  onDragStart: (itemId: string, event: DragEvent<HTMLDivElement>) => void;
  onDragOverCard: (itemId: string, position: DropPosition) => void;
  onDropCard: (itemId: string) => void;
  onDragEnd: () => void;
}

/**
 * Reusable PDF.js thumbnail card. Renders one source page at a small fixed width
 * and applies the local (unsaved) rotation without touching the original PDF.
 */
export function PageThumbnail({
  pdfDoc,
  itemId,
  sourcePage,
  displayNumber,
  rotation,
  selected,
  dragging,
  dropPosition,
  disabled,
  onSelect,
  onDragStart,
  onDragOverCard,
  onDropCard,
  onDragEnd,
}: PageThumbnailProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [rendering, setRendering] = useState(true);
  const [renderFailed, setRenderFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    let task: RenderTask | null = null;
    let page: PDFPageProxy | null = null;
    const canvas = canvasRef.current;

    if (!canvas) return undefined;

    setRendering(true);
    setRenderFailed(false);

    (async () => {
      try {
        page = await pdfDoc.getPage(sourcePage);
        if (cancelled) return;

        const baseViewport = page.getViewport({ scale: 1 });
        const scale = THUMBNAIL_WIDTH / Math.max(1, baseViewport.width);
        const viewport = page.getViewport({ scale, rotation });

        const ratio = Math.min(window.devicePixelRatio || 1, 1.5);
        canvas.width = Math.max(1, Math.floor(viewport.width * ratio));
        canvas.height = Math.max(1, Math.floor(viewport.height * ratio));
        canvas.style.width = `${Math.floor(viewport.width)}px`;
        canvas.style.height = `${Math.floor(viewport.height)}px`;

        const renderViewport =
          ratio === 1 ? viewport : page.getViewport({ scale: scale * ratio, rotation });
        task = page.render({ canvas, viewport: renderViewport });
        await task.promise;
      } catch (err) {
        if (!cancelled) {
          setRenderFailed(true);
        }
      } finally {
        if (!cancelled) {
          setRendering(false);
        }
        if (page && (!task || !cancelled)) {
          page.cleanup();
        }
      }
    })();

    return () => {
      cancelled = true;
      // PDF.js must not be cleaned up while a render task is still running;
      // cancelling the task is enough here, and finally{} cleans up on success.
      if (task) {
        task.cancel();
      }
    };
  }, [pdfDoc, sourcePage, rotation]);

  function handleClick(event: MouseEvent<HTMLDivElement>) {
    if (disabled) return;
    onSelect(itemId, {
      shiftKey: event.shiftKey,
      metaKey: event.metaKey,
      ctrlKey: event.ctrlKey,
    });
  }

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (disabled || (event.key !== 'Enter' && event.key !== ' ')) return;
    event.preventDefault();
    onSelect(itemId, {
      shiftKey: event.shiftKey,
      metaKey: event.metaKey,
      ctrlKey: event.ctrlKey,
    });
  }

  function handleDragStart(event: DragEvent<HTMLDivElement>) {
    if (disabled) {
      event.preventDefault();
      return;
    }
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData('text/plain', itemId);
    onDragStart(itemId, event);
  }

  function handleDragOver(event: DragEvent<HTMLDivElement>) {
    if (disabled || dragging) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
    const rect = event.currentTarget.getBoundingClientRect();
    const position: DropPosition =
      event.clientY < rect.top + rect.height / 2 ? 'before' : 'after';
    onDragOverCard(itemId, position);
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    if (disabled) return;
    event.preventDefault();
    onDropCard(itemId);
  }

  const classNames = [
    'page-thumbnail',
    selected ? 'page-thumbnail--selected' : '',
    dragging ? 'page-thumbnail--dragging' : '',
    dropPosition ? `page-thumbnail--drop-${dropPosition}` : '',
    disabled ? 'page-thumbnail--disabled' : '',
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <div className="page-thumbnail-slot" role="listitem">
      <div
        className={classNames}
        role="button"
        tabIndex={disabled ? -1 : 0}
        aria-pressed={selected}
        aria-label={`Page ${displayNumber}${rotation ? `, rotated ${rotation} degrees` : ''}`}
        draggable={!disabled}
        onClick={handleClick}
        onKeyDown={handleKeyDown}
        onDragStart={handleDragStart}
        onDragOver={handleDragOver}
        onDrop={handleDrop}
        onDragEnd={onDragEnd}
      >
        <div className="page-thumbnail__frame">
          <canvas ref={canvasRef} className="page-thumbnail__canvas" />
          {rendering && <span className="page-thumbnail__rendering">Rendering…</span>}
          {renderFailed && (
            <span className="page-thumbnail__failed">Preview unavailable</span>
          )}
        </div>

        <span className="page-thumbnail__number">{displayNumber}</span>
        {selected && (
          <span className="page-thumbnail__check" aria-hidden="true">
            <CheckIcon width={14} height={14} />
          </span>
        )}
        {rotation !== 0 && (
          <span className="page-thumbnail__rotation" aria-hidden="true">
            {rotation}°
          </span>
        )}
        <span className="page-thumbnail__drag" aria-hidden="true">
          <GripVerticalIcon width={14} height={14} />
        </span>
        {sourcePage !== displayNumber && (
          <span className="page-thumbnail__source" title={`Original page ${sourcePage}`}>
            p.{sourcePage}
          </span>
        )}
      </div>
    </div>
  );
}
