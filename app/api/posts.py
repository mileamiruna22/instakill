"""HTTP endpoints for creating posts and updating their content."""
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.domain.models import Post
from app.services.post_service import PostApplicationService

router = APIRouter()


class CreatePostRequest(BaseModel):
    user_id: int
    content: str


class UpdatePostRequest(BaseModel):
    content: str


def get_post_application_service(request: Request) -> PostApplicationService:
    return request.app.state.post_application_service


@router.post("/posts", response_model=Post, status_code=201)
def create_post(
    payload: CreatePostRequest,
    service: PostApplicationService = Depends(get_post_application_service),
) -> Post:
    return service.create_post(payload.user_id, payload.content)


@router.patch("/posts/{post_id}", response_model=Post)
def update_post(
    post_id: int,
    payload: UpdatePostRequest,
    service: PostApplicationService = Depends(get_post_application_service),
) -> Post:
    return service.update_content(post_id, payload.content)
