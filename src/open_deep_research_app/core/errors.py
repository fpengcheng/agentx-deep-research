from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse

from open_deep_research_app.core.request_context import get_request_id


class AppError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}
        super().__init__(message)


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    details = dict(exc.details)
    request_id = get_request_id()
    if request_id is not None and "request_id" not in details:
        details["request_id"] = request_id
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "details": details,
            }
        },
    )
