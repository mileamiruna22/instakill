"""HTTP edge for feed requests and response formatting."""
from datetime import datetime

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.services.feed_service import (
    DEFAULT_LIMIT,
    FeedService,
    FeedUnavailableError,
)

router = APIRouter()


class FeedPostResponse(BaseModel):
    post_id: int
    user_id: int
    content: str
    created_at: datetime
    score: float | None = None


class FeedResponse(BaseModel):
    user_id: int
    strategy: str
    posts: list[FeedPostResponse]


def get_feed_service(request: Request) -> FeedService:
    service = getattr(request.app.state, "feed_service", None)
    if service is None:
        raise FeedUnavailableError("feed service is not available")
    return service


@router.get(
    "/feed",
    response_model=FeedResponse,
    response_model_exclude_none=True,
)
def get_feed(
    user_id: int,
    limit: int = DEFAULT_LIMIT,
    strategy: str = "for_you",
    service: FeedService = Depends(get_feed_service),
) -> FeedResponse:
    items = service.get_feed(user_id, limit, strategy)
    return FeedResponse(
        user_id=user_id,
        strategy=strategy,
        posts=[
            FeedPostResponse(
                post_id=item.post_id,
                user_id=item.user_id,
                content=item.content,
                created_at=item.created_at,
                score=item.score,
            )
            for item in items
        ],
    )
