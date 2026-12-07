"""HTTP edge for rewrite suggestions and side-effect-free spam checks."""
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, field_validator

from app.domain.moderation import SpamDecision
from app.services.funnyfy_service import FunnyfyService
from app.services.moderation_service import ModerationService, TimedVerdict

router = APIRouter()


class TextRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)

    @field_validator("text")
    @classmethod
    def reject_blank_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text must not be empty")
        return value


class FunnyfyResponse(BaseModel):
    original: str
    rewritten: str = Field(min_length=1, max_length=500)
    style: Literal["pun", "sarcasm", "absurd"]
    model: str


class TimedVerdictResponse(BaseModel):
    verdict: SpamDecision | None
    latency_ms: float
    error: str | None = None


class ModerationResponse(BaseModel):
    classifier: TimedVerdictResponse
    llm: TimedVerdictResponse


def get_funnyfy_service(request: Request) -> FunnyfyService:
    return request.app.state.funnyfy_service


def get_moderation_service(request: Request) -> ModerationService:
    return request.app.state.moderation_service


@router.post("/funnyfy", response_model=FunnyfyResponse)
def funnyfy(
    payload: TextRequest,
    service: FunnyfyService = Depends(get_funnyfy_service),
) -> FunnyfyResponse:
    return FunnyfyResponse(**service.rewrite(payload.text))


def _timed_response(result: TimedVerdict) -> TimedVerdictResponse:
    return TimedVerdictResponse(
        verdict=result.verdict,
        latency_ms=result.latency_ms,
        error=result.error,
    )


@router.post("/moderation/check", response_model=ModerationResponse)
def check_moderation(
    payload: TextRequest,
    service: ModerationService = Depends(get_moderation_service),
) -> ModerationResponse:
    results = service.check_both(payload.text)
    return ModerationResponse(
        classifier=_timed_response(results["classifier"]),
        llm=_timed_response(results["llm"]),
    )
