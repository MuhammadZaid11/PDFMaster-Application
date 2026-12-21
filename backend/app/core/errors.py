"""Consistent JSON error handling (SEC-020: never leak stack traces)."""

import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.schemas.errors import ErrorDetail, ErrorEnvelope

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Domain-level error that serializes to the standard PDFMaster error envelope."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        *,
        active_job_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.active_job_id = active_job_id


def _build_error_response(
    request: Request,
    *,
    code: str,
    message: str,
    status_code: int,
    active_job_id: str | None = None,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None)
    payload = ErrorEnvelope(
        error=ErrorDetail(
            code=code,
            message=message,
            request_id=request_id,
            active_job_id=active_job_id,
        )
    )
    return JSONResponse(status_code=status_code, content=payload.model_dump())


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers returning uniform JSON envelopes."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return _build_error_response(
            request,
            code=exc.code,
            message=exc.message,
            status_code=exc.status_code,
            active_job_id=exc.active_job_id,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        detail: Any = exc.detail
        message = detail if isinstance(detail, str) else "Request could not be completed."
        code = "NOT_FOUND" if exc.status_code == status.HTTP_404_NOT_FOUND else "HTTP_ERROR"
        return _build_error_response(
            request,
            code=code,
            message=message,
            status_code=exc.status_code,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        logger.warning("Request validation error on %s: %s", request.url.path, exc.errors())
        return _build_error_response(
            request,
            code="VALIDATION_ERROR",
            message="One or more request parameters are invalid.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s: %s", request.url.path, exc)
        return _build_error_response(
            request,
            code="INTERNAL_ERROR",
            message="An unexpected server error occurred.",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
