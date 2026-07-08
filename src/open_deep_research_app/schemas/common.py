from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    app: str
    env: str
    schema_version: str | None = None


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict = {}


class ErrorResponse(BaseModel):
    error: ErrorBody
