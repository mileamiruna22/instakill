"""Environment-backed local model configuration."""
from dataclasses import dataclass
import math
import os
from urllib.parse import urlparse


@dataclass(frozen=True)
class Settings:
    llm_url: str
    llm_model: str
    llm_timeout_seconds: float
    spam_filter: str


def load_settings() -> Settings:
    timeout_value = os.environ.get("LLM_TIMEOUT_SECONDS", "30")
    try:
        timeout = float(timeout_value)
    except ValueError as exc:
        raise ValueError("LLM_TIMEOUT_SECONDS must be a positive number") from exc
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("LLM_TIMEOUT_SECONDS must be a positive number")

    llm_url = os.environ.get(
        "LLM_URL", "http://localhost:1234/v1/chat/completions"
    )
    parsed_url = urlparse(llm_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        raise ValueError("LLM_URL must be a full HTTP or HTTPS URL")
    llm_model = os.environ.get("LLM_MODEL", "google/gemma-4-e2b").strip()
    if not llm_model:
        raise ValueError("LLM_MODEL must not be empty")

    spam_filter = os.environ.get("SPAM_FILTER", "classifier").strip().lower()
    if spam_filter not in {"classifier", "llm", "off"}:
        raise ValueError("SPAM_FILTER must be classifier, llm, or off")

    return Settings(
        llm_url=llm_url,
        llm_model=llm_model,
        llm_timeout_seconds=timeout,
        spam_filter=spam_filter,
    )
