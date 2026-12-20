import { useRef, useState, type DragEvent, type RefObject } from 'react';
import { formatFileSize } from '../data/mockDocuments';
import { usePdfUpload } from '../hooks/usePdfUpload';
import type { DocumentUploadResponse } from '../types/document';
import { FileTextIcon, UploadCloudIcon } from './Icons';

interface UploadDropzoneProps {
  onUploadSuccess: (result: DocumentUploadResponse) => void;
  externalInputRef?: RefObject<HTMLInputElement>;
}

export function UploadDropzone({
  onUploadSuccess,
  externalInputRef,
}: UploadDropzoneProps) {
  const [isDragging, setIsDragging] = useState(false);
  const internalInputRef = useRef<HTMLInputElement>(null);
  const inputRef = externalInputRef ?? internalInputRef;

  const {
    selectedFile,
    status,
    progress,
    message,
    isUploading,
    selectFile,
    startUpload,
    reset,
  } = usePdfUpload({ onSuccess: onUploadSuccess });

  function handleSelection(files: FileList | null) {
    if (isUploading || !files || files.length === 0) return;
    selectFile(files[0]);
  }

  function handleDragOver(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    if (isUploading) return;
    if (!isDragging) setIsDragging(true);
  }

  function handleDragLeave(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setIsDragging(false);
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setIsDragging(false);
    handleSelection(event.dataTransfer.files);
  }

  return (
    <div
      className={`dropzone-card ${isDragging ? 'dropzone-card--active' : ''} ${isUploading ? 'dropzone-card--busy' : ''}`}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
      role="region"
      aria-label="PDF file upload"
      aria-busy={isUploading}
    >
      <input
        ref={inputRef}
        type="file"
        accept="application/pdf,.pdf"
        className="sr-only"
        disabled={isUploading}
        aria-label="Choose a PDF file to upload"
        onChange={(e) => {
          handleSelection(e.target.files);
          e.target.value = '';
        }}
      />

      <div className="dropzone-card__row">
        <div className="dropzone__icon">
          <UploadCloudIcon width={24} height={24} />
        </div>
        <div className="dropzone__body">
          <div className="dropzone__title-row">
            <p className="dropzone__title">
              Drag and drop a PDF here, or{' '}
              <button
                type="button"
                className="link-btn"
                disabled={isUploading}
                onClick={() => inputRef.current?.click()}
              >
                browse your computer
              </button>
            </p>
            <span className="dropzone-card__badge">PDF · MAX 50 MB</span>
          </div>
          <p className="dropzone__hint">
            The backend verifies file signature, MIME type, and size before storing your document.
          </p>
        </div>
      </div>

      {selectedFile && (
        <div className="upload-file-row">
          <div className="upload-file-row__info">
            <span className="doc-thumb doc-thumb--sm" aria-hidden="true">
              <FileTextIcon width={16} height={16} />
            </span>
            <div>
              <strong className="upload-file-row__name">{selectedFile.name}</strong>
              <span className="upload-file-row__size">
                {formatFileSize(selectedFile.size)}
              </span>
            </div>
          </div>

          <div className="upload-file-row__actions">
            <button
              type="button"
              className="btn-secondary btn-sm"
              disabled={isUploading}
              onClick={reset}
            >
              Remove
            </button>
            <button
              type="button"
              className="btn-primary btn-sm"
              disabled={isUploading}
              onClick={() => void startUpload()}
            >
              {isUploading ? `Uploading (${progress}%)…` : 'Upload PDF'}
            </button>
          </div>
        </div>
      )}

      {isUploading && (
        <div className="upload-progress" aria-live="polite">
          <progress
            className="upload-progress__bar"
            value={progress}
            max={100}
            aria-label="PDF upload progress"
          />
          <span className="upload-progress__label">{progress}%</span>
        </div>
      )}

      {status === 'success' && message && (
        <div className="upload-feedback upload-feedback--success" role="status" aria-live="polite">
          <span>{message}</span>
          <button type="button" className="link-btn" onClick={reset}>
            Dismiss
          </button>
        </div>
      )}

      {status === 'error' && message && (
        <div className="upload-feedback upload-feedback--error" role="alert">
          <span>{message}</span>
          <button type="button" className="link-btn" onClick={reset}>
            Dismiss
          </button>
        </div>
      )}
    </div>
  );
}
