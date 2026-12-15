"""Install on the Phase 03 FastAPI application before it receives requests."""

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException

from .wire import BadRequest


def bad_request(reason: str, details: str) -> JSONResponse:
    error = BadRequest(accepted=False, reason=reason, details=details)
    return JSONResponse(status_code=400, content=error.model_dump(mode="json"))


async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Never echo request bodies, unknown ID values or arbitrary external field names.
    errors = exc.errors()
    if any(e["type"] == "json_invalid" for e in errors):
        return bad_request("invalid_json", "Expected valid UTF-8 JSON.")
    if request.url.path == "/v1/context" and isinstance(exc.body, dict):
        if exc.body.get("scope") not in ("category", "merchant", "customer", "trigger"):
            return bad_request("invalid_scope", "Expected category, merchant, customer or trigger.")
    return bad_request(
        "invalid_request", "Check required fields, types, timestamps and identifiers."
    )


async def http_error(request: Request, exc: HTTPException) -> Response:
    if exc.status_code == 400 and request.url.path.startswith("/v1/"):
        return bad_request("invalid_request", "Malformed request body.")
    return await http_exception_handler(request, exc)


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(HTTPException, http_error)
