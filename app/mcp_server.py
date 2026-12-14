"""In-process and Streamable HTTP MCP tools for InstaKill."""

import os
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations

from app.adapters.encoder import SentenceTransformerEncoder
from app.adapters.like_model import NumpyLikeModel
from app.adapters.local_llm import LocalChatCompletions
from app.adapters.spam_filters import ClassifierSpamFilter, LLMSpamFilter
from app.config import load_settings
from app.db.database import init_db
from app.db.feed_repository import SqliteFeedRepository
from app.db.post_repository import SqlitePostRepository
from app.services.feed_service import FeedService
from app.services.funnyfy_service import FunnyfyService, LLMUnavailableError
from app.services.moderation_service import ModerationService
from app.services.post_service import (
    MAX_CONTENT_LENGTH,
    PostApplicationService,
    PostService,
)
from app.services.search_service import SearchService


def _demo_user_id() -> int:
    raw = os.getenv("MCP_USER_ID", "1").strip()
    try:
        user_id = int(raw)
    except ValueError as exc:
        raise ValueError("MCP_USER_ID must be a positive integer") from exc
    if user_id < 1:
        raise ValueError("MCP_USER_ID must be a positive integer")
    return user_id


def _clean_text(text: str, max_length: int, name: str) -> str:
    cleaned = text.strip()
    if not cleaned:
        raise ToolError(f"{name} must not be empty")
    if len(cleaned) > max_length:
        raise ToolError(f"{name} must be at most {max_length} characters")
    return cleaned


def _tool_error(exc: Exception) -> ToolError:
    message = getattr(exc, "message", None) or str(exc)
    if not message:
        message = "the operation could not be completed"
    return ToolError(message)


def create_mcp_server(
    *,
    search_service: SearchService | Any | None = None,
    feed_service: FeedService | Any | None = None,
    funnyfy_service: FunnyfyService | Any | None = None,
    moderation_service: ModerationService | Any | None = None,
    post_service: PostApplicationService | Any | None = None,
    user_id: int | None = None,
) -> MCPServer:
    """Create the server. Optional services make the server easy to test in memory."""
    services: dict[str, Any] = {
        "search": search_service,
        "feed": feed_service,
        "funnyfy": funnyfy_service,
        "moderation": moderation_service,
        "post": post_service,
    }

    def production_services() -> dict[str, Any]:
        if not any(value is None for value in services.values()):
            return services
        init_db()
        settings = load_settings()

        post_repository = SqlitePostRepository()
        if services["search"] is None:
            search = SearchService(
                post_repository,
                SentenceTransformerEncoder(),
            )
            search.build_index()
            services["search"] = search
        if services["post"] is None:
            classifier_filter = ClassifierSpamFilter()
            llm_client = LocalChatCompletions(
                settings.llm_url,
                settings.llm_model,
                settings.llm_timeout_seconds,
            )
            llm_filter = LLMSpamFilter(llm_client)
            selected_filter = {
                "classifier": classifier_filter,
                "llm": llm_filter,
                "off": None,
            }[settings.spam_filter]
            services["post"] = PostApplicationService(
                post_repository,
                PostService(post_repository),
                selected_filter,
            )
            if services["funnyfy"] is None:
                services["funnyfy"] = FunnyfyService(llm_client)
            if services["moderation"] is None:
                services["moderation"] = ModerationService(classifier_filter, llm_filter)
        if services["feed"] is None:
            services["feed"] = FeedService(
                SqliteFeedRepository(),
                learned_model=NumpyLikeModel.load(),
            )
        return services

    demo_user_id = user_id if user_id is not None else _demo_user_id()
    if demo_user_id < 1:
        raise ValueError("MCP_USER_ID must be a positive integer")

    server = MCPServer("InstaKill", description="Tools for searching, feeding, moderating and posting.")

    @server.tool(
        name="search_posts",
        description="Search posts by meaning. Returns the closest posts in relevance order.",
        annotations=ToolAnnotations(read_only_hint=True),
    )
    def search_posts(query: str, limit: int = 10) -> dict:
        """Search posts semantically; query is text and limit is from 1 to 20."""
        if type(limit) is not int or not 1 <= limit <= 20:
            raise ToolError("limit must be between 1 and 20")
        cleaned = _clean_text(query, 500, "query")
        try:
            service = production_services()["search"]
            hits = service.search(cleaned, limit)
            return {
                "query": cleaned,
                "results": [vars(hit) for hit in hits],
            }
        except Exception as exc:
            raise _tool_error(exc) from exc

    @server.tool(
        name="get_feed",
        description="Read the demo user's feed using a supported ranking strategy.",
        annotations=ToolAnnotations(read_only_hint=True),
    )
    def get_feed(strategy: str = "for_you", limit: int = 20) -> dict:
        """Get the feed; allowed strategies are for_you, chronological, and learned."""
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ToolError("limit must be between 1 and 50")
        if strategy not in {"for_you", "chronological", "learned"}:
            raise ToolError("strategy must be for_you, chronological, or learned")
        try:
            service = production_services()["feed"]
            items = service.get_feed(demo_user_id, limit, strategy)
            return {
                "user_id": demo_user_id,
                "strategy": strategy,
                "posts": [vars(item) for item in items],
            }
        except Exception as exc:
            raise _tool_error(exc) from exc

    @server.tool(
        name="funnyfy",
        description="Suggest a humorous rewrite of text without saving anything.",
        annotations=ToolAnnotations(read_only_hint=True),
    )
    def funnyfy(text: str) -> dict:
        """Rewrite text; text is untrusted and must contain 1 to 500 characters."""
        cleaned = _clean_text(text, 500, "text")
        try:
            service = production_services()["funnyfy"]
            return service.rewrite(cleaned)
        except LLMUnavailableError as exc:
            raise ToolError("local LLM server is unavailable") from exc
        except Exception as exc:
            raise _tool_error(exc) from exc

    @server.tool(
        name="check_spam",
        description="Check text with both spam filters without saving anything.",
        annotations=ToolAnnotations(read_only_hint=True),
    )
    def check_spam(text: str) -> dict:
        """Check untrusted text; text must contain 1 to 500 characters."""
        cleaned = _clean_text(text, 500, "text")
        try:
            service = production_services()["moderation"]
            results = service.check_both(cleaned)
            return {
                name: {
                    "verdict": verdict.verdict.model_dump() if verdict.verdict is not None else None,
                    "latency_ms": verdict.latency_ms,
                    "error": verdict.error,
                }
                for name, verdict in results.items()
            }
        except Exception as exc:
            raise _tool_error(exc) from exc

    @server.tool(
        name="create_post",
        description="Create and save a post for the fixed demo user. Requires confirmation.",
        annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False),
    )
    def create_post(content: str) -> dict:
        """Create a post for the demo user; content must contain 1 to 280 characters."""
        cleaned = _clean_text(content, MAX_CONTENT_LENGTH, "content")
        try:
            service = production_services()["post"]
            post = service.create_post(demo_user_id, cleaned)
            return post.model_dump()
        except Exception as exc:
            raise _tool_error(exc) from exc

    return server


def create_server() -> MCPServer:
    return create_mcp_server()


mcp_server = create_mcp_server()
server = mcp_server
mcp = mcp_server


def _allowed_hosts() -> list[str]:
    hosts = ["localhost:*", "127.0.0.1:*"]
    extra = os.getenv("MCP_ALLOWED_HOSTS", "")
    for host in extra.replace(",", " ").split():
        host = host.removeprefix("https://").removeprefix("http://").rstrip("/")
        if host not in hosts:
            hosts.append(host)
    return hosts


def _allowed_origins() -> list[str]:
    origins = []
    extra = os.getenv("MCP_ALLOWED_ORIGINS", "")
    for origin in extra.replace(",", " ").split():
        origin = origin.rstrip("/")
        if origin and origin not in origins:
            origins.append(origin)
    return origins


def main() -> None:
    mcp_server.run(
        transport="streamable-http",
        host="0.0.0.0",
        port=8001,
        streamable_http_path="/mcp",
        transport_security=TransportSecuritySettings(
            allowed_hosts=_allowed_hosts(),
            allowed_origins=_allowed_origins(),
        ),
    )


if __name__ == "__main__":
    main()
