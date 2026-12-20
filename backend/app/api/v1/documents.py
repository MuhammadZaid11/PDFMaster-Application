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
from app.schemas.documents import DocumentUploadResponse
from app.services.document_retrieval import retrieve_pdf_content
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
