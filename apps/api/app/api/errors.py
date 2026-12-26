"""Shared HTTP exception conversion for structured guardrail/commerce errors."""

from fastapi import HTTPException

from app.services.guardrails import GuardrailError


def to_http_exception(err: GuardrailError) -> HTTPException:
    return HTTPException(status_code=err.http_status, detail=err.to_dict())
