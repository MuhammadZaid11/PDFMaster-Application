"""PDF document upload and retrieval endpoints (Day 5 & Day 6 dev foundation).

SECURITY WARNING: Authentication, workspace RBAC (API-014 / API-020), rate limiting (SEC-005),
and PostgreSQL metadata persistence (ENT-04/ENT-05) are NOT implemented yet.
These development endpoints are NOT production-ready for public internet exposure.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, File, UploadFile, status
from fastapi.responses import StreamingResponse

from app.core.config import Settings, get_settings
from app.repositories.documents import DocumentMetadataRepository, JsonFileDocumentRepository
from app.repositories.versions import DocumentVersionRepository, JsonFileDocumentVersionRepository
from app.schemas.documents import (
    DocumentResponse,
    DocumentUpdateRequest,
    DocumentUploadResponse,
)
from app.services.document_retrieval import retrieve_pdf_content
from app.services.document_service import DocumentService, create_document_service
from app.services.document_upload import upload_pdf_document
from app.services.storage import LocalStorageBackend, StorageBackend

router = APIRouter(prefix="/documents", tags=["Documents"])


def get_storage_backend(settings: Settings = Depends(get_settings)) -> StorageBackend:
    """Provide the configured storage backend adapter (Local FS in R1)."""
    return LocalStorageBackend(settings.upload_storage_dir)


def get_document_repository(
    settings: Settings = Depends(get_settings),
) -> DocumentMetadataRepository:
    """Provide the server-side document metadata repository (JSON adapter pre-PostgreSQL)."""
    return JsonFileDocumentRepository(settings.resolved_upload_metadata_dir)


def get_version_repository(
    settings: Settings = Depends(get_settings),
) -> DocumentVersionRepository:
    """Provide the immutable version metadata repository."""
    return JsonFileDocumentVersionRepository(settings.resolved_version_metadata_dir)


def get_version_storage(settings: Settings = Depends(get_settings)) -> StorageBackend:
    """Provide storage for immutable versions produced by background jobs."""
    return LocalStorageBackend(settings.resolved_version_storage_dir)


def get_document_service(settings: Settings = Depends(get_settings)) -> DocumentService:
    """Provide the document CRUD service wired to local repositories."""
    return create_document_service(settings)


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a PDF document (dev foundation — unauthenticated)",
    description=(
        "Validates extension, MIME type, %PDF- signature, non-empty content, and size limit "
        "(default 50 MB per SRS FR-005), then stores the PDF privately under a server-generated "
        "UUID. **Development endpoint only:** authentication, workspace RBAC, rate limiting, and "
        "database persistence are not enabled yet."
    ),
)
async def upload_document(
    file: UploadFile = File(..., description="PDF file (.pdf) to upload"),
    settings: Settings = Depends(get_settings),
    storage: StorageBackend = Depends(get_storage_backend),
    repository: DocumentMetadataRepository = Depends(get_document_repository),
) -> DocumentUploadResponse:
    """Accept and safely persist a validated PDF upload and its metadata."""
    return await upload_pdf_document(
        file,
        storage=storage,
        repository=repository,
        settings=settings,
    )


@router.get(
    "",
    response_model=list[DocumentResponse],
    summary="List documents with immutable-version metadata",
    description=(
        "Returns active document metadata newest-first. Pass `include_deleted=true` for "
        "trash views. Storage keys and checksums are never exposed."
    ),
)
def list_documents(
    include_deleted: bool = False,
    service: DocumentService = Depends(get_document_service),
) -> list[DocumentResponse]:
    """List active documents, or all documents when explicitly including trash."""
    views = service.list_documents(include_deleted=include_deleted)
    return [DocumentResponse(**view.__dict__) for view in views]


@router.get(
    "/{document_id}",
    response_model=DocumentResponse,
    summary="Get document detail",
    responses={
        404: {"description": "Document not found or soft-deleted"},
        422: {"description": "Invalid document UUID"},
    },
)
def get_document(
    document_id: UUID,
    service: DocumentService = Depends(get_document_service),
) -> DocumentResponse:
    """Return safe metadata for one active document."""
    return DocumentResponse(**service.get_document(str(document_id)).__dict__)


@router.patch(
    "/{document_id}",
    response_model=DocumentResponse,
    summary="Update mutable document metadata",
    description=(
        "Changes title/description/star state only. PDF bytes and versions are immutable."
    ),
)
def update_document(
    document_id: UUID,
    request: DocumentUpdateRequest,
    service: DocumentService = Depends(get_document_service),
) -> DocumentResponse:
    """Rename, describe, or star a document without changing its PDF bytes."""
    view = service.update_document(
        str(document_id),
        title=request.title,
        description=request.description,
        is_starred=request.is_starred,
        clear_description=(
            "description" in request.model_fields_set and request.description is None
        ),
    )
    return DocumentResponse(**view.__dict__)


@router.delete(
    "/{document_id}",
    response_model=DocumentResponse,
    summary="Move a document to trash (soft delete)",
    description=(
        "Marks metadata as deleted. Original bytes and every immutable version are retained."
    ),
)
def delete_document(
    document_id: UUID,
    service: DocumentService = Depends(get_document_service),
) -> DocumentResponse:
    """Soft-delete a document so active reads and page operations reject it."""
    return DocumentResponse(**service.delete_document(str(document_id)).__dict__)


@router.post(
    "/{document_id}/restore",
    response_model=DocumentResponse,
    summary="Restore a soft-deleted document",
)
def restore_document(
    document_id: UUID,
    service: DocumentService = Depends(get_document_service),
) -> DocumentResponse:
    """Reverse a soft delete without touching the stored PDF or version history."""
    return DocumentResponse(**service.restore_document(str(document_id)).__dict__)


@router.get(
    "/{document_id}/content",
    response_class=StreamingResponse,
    summary="Stream stored PDF content inline (dev foundation — unauthenticated)",
    description=(
        "Looks up trusted server-side metadata by UUID and streams the stored PDF inline "
        "(`Content-Type: application/pdf`, `Content-Disposition: inline`). "
        "**Development endpoint only:** authentication, workspace RBAC (FR-024), and rate "
        "limiting are not enabled yet — do not expose publicly."
    ),
    responses={
        200: {"content": {"application/pdf": {}}, "description": "PDF binary stream"},
        404: {"description": "Document or stored PDF file not found"},
        422: {"description": "Invalid document UUID"},
        500: {"description": "Stored document corrupted or unreadable"},
    },
)
def get_document_content(
    document_id: UUID,
    settings: Settings = Depends(get_settings),
    storage: StorageBackend = Depends(get_storage_backend),
    repository: DocumentMetadataRepository = Depends(get_document_repository),
    version_repository: DocumentVersionRepository = Depends(get_version_repository),
    version_storage: StorageBackend = Depends(get_version_storage),
) -> StreamingResponse:
    """Retrieve and stream the latest committed PDF inline by its canonical UUID."""
    retrieved = retrieve_pdf_content(
        document_id,
        repository=repository,
        storage=storage,
        settings=settings,
        version_repository=version_repository,
        version_storage=version_storage,
    )

    headers = {
        "Content-Disposition": retrieved.content_disposition,
        "Content-Length": str(retrieved.stream.file_size),
        "Cache-Control": "private, no-store",
    }

    return StreamingResponse(
        retrieved.stream.iter_chunks(),
        media_type=retrieved.content_type,
        headers=headers,
    )
