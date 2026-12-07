"""Runs the configured post filter and the two-filter comparison."""
from dataclasses import dataclass
import logging
from time import perf_counter

from app.domain.moderation import SpamDecision, SpamFilter

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TimedVerdict:
    verdict: SpamDecision | None
    latency_ms: float
    error: str | None = None


class ModerationService:
    def __init__(self, classifier: SpamFilter, llm: SpamFilter) -> None:
        self._classifier = classifier
        self._llm = llm

    @staticmethod
    def _timed_check(name: str, spam_filter: SpamFilter, text: str) -> TimedVerdict:
        start = perf_counter()
        try:
            verdict = spam_filter.check(text)
        except Exception:
            logger.exception("%s spam filter failed during moderation check", name)
            return TimedVerdict(
                verdict=None,
                latency_ms=(perf_counter() - start) * 1000,
                error="filter_unavailable",
            )
        return TimedVerdict(
            verdict=verdict,
            latency_ms=(perf_counter() - start) * 1000,
        )

    def check_both(self, text: str) -> dict[str, TimedVerdict]:
        return {
            "classifier": self._timed_check("classifier", self._classifier, text),
            "llm": self._timed_check("llm", self._llm, text),
        }
