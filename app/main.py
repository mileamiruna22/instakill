from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.adapters.encoder import SentenceTransformerEncoder
from app.adapters.local_llm import LocalChatCompletions
from app.adapters.like_model import NumpyLikeModel
from app.adapters.spam_filters import ClassifierSpamFilter, LLMSpamFilter
from app.api.errors import register_error_handlers
from app.api.feed import router as feed_router
from app.api.moderation import router as moderation_router
from app.api.posts import router as posts_router
from app.api.search import router as search_router
from app.config import load_settings
from app.db.database import init_db
from app.db.feed_repository import SqliteFeedRepository
from app.db.post_repository import SqlitePostRepository
from app.services.feed_service import FeedService
from app.services.funnyfy_service import FunnyfyService
from app.services.moderation_service import ModerationService
from app.services.post_service import PostApplicationService, PostService
from app.services.search_service import SearchService


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    init_db()
    # Composition root: this is the one place where the concrete pieces are wired together.
    # The search index is built ONCE here, from the posts currently in SQLite.
    search_service = SearchService(SqlitePostRepository(), SentenceTransformerEncoder())
    search_service.build_index()
    app.state.search_service = search_service
    post_repository = SqlitePostRepository()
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
    app.state.funnyfy_service = FunnyfyService(llm_client)
    app.state.moderation_service = ModerationService(classifier_filter, llm_filter)
    app.state.post_application_service = PostApplicationService(
        post_repository,
        PostService(post_repository),
        selected_filter,
    )
    app.state.feed_service = FeedService(
        SqliteFeedRepository(),
        learned_model=NumpyLikeModel.load(),
    )
    yield


app = FastAPI(title="InstaKill", lifespan=lifespan)
register_error_handlers(app)
app.include_router(search_router)
app.include_router(feed_router)
app.include_router(posts_router)
app.include_router(moderation_router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}