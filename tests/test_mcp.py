import anyio
from mcp import Client

from app.domain.models import Post
from app.mcp_server import create_mcp_server


class FakeSearch:
    def search(self, query, limit):
        return []


class FakeFeed:
    def get_feed(self, user_id, limit, strategy):
        return []


class FakeFunnyfy:
    def rewrite(self, text):
        return {"original": text, "rewritten": "Very funny", "style": "pun", "model": "fake"}


class FakeModeration:
    def check_both(self, text):
        return {}


class FakePostService:
    def __init__(self):
        self.saved = None

    def create_post(self, user_id, content):
        self.saved = Post(id=99, user_id=user_id, content=content, spam_status="unchecked")
        return self.saved


def test_lists_exactly_five_tools_without_user_id():
    posts = FakePostService()
    server = create_mcp_server(
        search_service=FakeSearch(),
        feed_service=FakeFeed(),
        funnyfy_service=FakeFunnyfy(),
        moderation_service=FakeModeration(),
        post_service=posts,
        user_id=7,
    )

    async def check():
        async with Client(server) as client:
            result = await client.list_tools()
            return {tool.name: tool for tool in result.tools}

    tools = anyio.run(check)

    assert set(tools) == {
        "search_posts",
        "get_feed",
        "funnyfy",
        "check_spam",
        "create_post",
    }
    assert all(tool.annotations.read_only_hint is True for name, tool in tools.items() if name != "create_post")
    assert tools["create_post"].annotations.read_only_hint is False
    assert all("user_id" not in tool.input_schema.get("properties", {}) for tool in tools.values())


def test_create_post_uses_demo_user():
    posts = FakePostService()
    server = create_mcp_server(
        search_service=FakeSearch(),
        feed_service=FakeFeed(),
        funnyfy_service=FakeFunnyfy(),
        moderation_service=FakeModeration(),
        post_service=posts,
        user_id=7,
    )

    async def check():
        async with Client(server, raise_exceptions=True) as client:
            return await client.call_tool("create_post", {"content": "  hello  "})

    result = anyio.run(check)

    assert posts.saved.user_id == 7
    assert posts.saved.content == "hello"
    assert result.is_error is False


def test_funnyfy_unavailable_returns_clean_error():
    class UnavailableFunnyfy:
        def rewrite(self, text):
            from app.adapters.local_llm import LocalLLMUnavailableError
            from app.services.funnyfy_service import LLMUnavailableError

            raise LLMUnavailableError("local LLM server is unavailable or timed out")

    server = create_mcp_server(
        search_service=FakeSearch(),
        feed_service=FakeFeed(),
        funnyfy_service=UnavailableFunnyfy(),
        moderation_service=FakeModeration(),
        post_service=FakePostService(),
        user_id=7,
    )

    async def check():
        async with Client(server) as client:
            return await client.call_tool("funnyfy", {"text": "hello"})

    result = anyio.run(check)

    assert result.is_error is True
