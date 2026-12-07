import logging
from typing import Protocol

from app.domain.models import Post, SpamStatus
from app.domain.moderation import SpamFilter

MAX_CONTENT_LENGTH = 280
logger = logging.getLogger(__name__)


class PostServiceError(Exception):
    """Base class for expected, caller-facing errors of this service."""

    code: str = "post_service_error"

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.field = field


class ContentEmptyError(PostServiceError):
    code = "content_empty"


class ContentTooLongError(PostServiceError):
    code = "content_too_long"


class AuthorNotFoundError(PostServiceError):
    code = "author_not_found"


class PostNotFoundError(PostServiceError):
    code = "post_not_found"

    def __init__(self, post_id: int) -> None:
        super().__init__(f"post {post_id} does not exist", field="post_id")


class AuthorDirectory(Protocol):
    """What the service needs to know about users. Implemented by the DB layer later."""

    def user_exists(self, user_id: int) -> bool: ...


class PostDirectory(Protocol):
    def create_post(self, post: Post, spam_status: SpamStatus) -> Post: ...

    def get_post(self, post_id: int) -> Post | None: ...

    def update_content(
        self, post_id: int, content: str, spam_status: SpamStatus
    ) -> Post | None: ...


class PostService:
    def __init__(self, authors: AuthorDirectory) -> None:
        self._authors = authors

    def prepare_post(self, user_id: int, content: str) -> Post:
        """Validate a post submission and return an unsaved ``Post``.

        Raises:
            ContentEmptyError: content is empty or only whitespace.
            ContentTooLongError: content exceeds MAX_CONTENT_LENGTH characters
                after surrounding whitespace is stripped.
            AuthorNotFoundError: no user with ``user_id`` exists.
        """
        cleaned = content.strip()
        if not cleaned:
            raise ContentEmptyError("content must not be empty", field="content")
        if len(cleaned) > MAX_CONTENT_LENGTH:
            raise ContentTooLongError(
                f"content must be at most {MAX_CONTENT_LENGTH} characters",
                field="content",
            )
        if not self._authors.user_exists(user_id):
            raise AuthorNotFoundError(f"user {user_id} does not exist", field="user_id")
        return Post(user_id=user_id, content=cleaned)


class PostApplicationService:
    def __init__(
        self,
        posts: PostDirectory,
        validator: PostService,
        spam_filter: SpamFilter | None,
    ) -> None:
        self._posts = posts
        self._validator = validator
        self._spam_filter = spam_filter

    def _spam_status(self, text: str) -> SpamStatus:
        if self._spam_filter is None:
            return "unchecked"
        try:
            return "spam" if self._spam_filter.check(text).is_spam else "ok"
        except Exception:
            logger.exception("spam filter failed; storing post as unchecked")
            return "unchecked"

    def create_post(self, user_id: int, content: str) -> Post:
        post = self._validator.prepare_post(user_id, content)
        return self._posts.create_post(post, self._spam_status(post.content))

    def update_content(self, post_id: int, content: str) -> Post:
        existing = self._posts.get_post(post_id)
        if existing is None:
            raise PostNotFoundError(post_id)
        updated = self._validator.prepare_post(existing.user_id, content)
        saved = self._posts.update_content(
            post_id,
            updated.content,
            self._spam_status(updated.content),
        )
        if saved is None:
            raise PostNotFoundError(post_id)
        return saved
