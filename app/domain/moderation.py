"""Shared result shapes for post moderation."""
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

SpamCategory = Literal["none", "scam", "promotion", "engagement_bait"]


class SpamFilterError(Exception):
    """A filter could not produce a trustworthy verdict."""


class SpamDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_spam: bool
    category: SpamCategory | None = None
    reason: str | None = Field(default=None, max_length=300)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class SpamFilter(Protocol):
    def check(self, text: str) -> SpamDecision: ...
