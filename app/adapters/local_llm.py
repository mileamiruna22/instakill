"""HTTP adapter for an OpenAI-compatible local chat-completions server."""
import json
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class ChatCompletionClient(Protocol):
    model: str

    def complete(self, payload: dict) -> dict: ...


class LocalLLMError(Exception):
    """Base error for local LLM requests."""


class LocalLLMUnavailableError(LocalLLMError):
    """The configured server could not complete a request."""


class LocalLLMResponseError(LocalLLMError):
    """The server returned a response that was not valid JSON."""


class LocalChatCompletions:
    def __init__(
        self,
        url: str,
        model: str,
        timeout_seconds: float,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("LLM_TIMEOUT_SECONDS must be greater than zero")
        self.url = url
        self.model = model
        self.timeout_seconds = timeout_seconds

    def complete(self, payload: dict) -> dict:
        body = {**payload, "model": self.model}
        request = Request(
            self.url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                raw = response.read()
        except HTTPError as exc:
            if exc.code in {408, 429} or exc.code >= 500:
                raise LocalLLMUnavailableError(
                    "local LLM server is unavailable or timed out"
                ) from exc
            raise LocalLLMResponseError(
                "local LLM rejected the request"
            ) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise LocalLLMUnavailableError(
                "local LLM server is unavailable or timed out"
            ) from exc

        try:
            result = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise LocalLLMResponseError(
                "local LLM returned an invalid response"
            ) from exc
        if not isinstance(result, dict):
            raise LocalLLMResponseError("local LLM returned an invalid response")
        return result
