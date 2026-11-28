"""API contracts (request/response bodies). Responses never expose password hashes or other users' data."""
import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _email(v: str) -> str:
    v = v.strip().lower()
    if not _EMAIL.match(v) or len(v) > 255:
        raise ValueError("invalid email address")
    return v


Email = Annotated[str, AfterValidator(_email)]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LoginIn(BaseModel):
    email: Email
    password: str = Field(min_length=1, max_length=256)


class UserOut(ORM):
    id: str
    email: str
    role: str
    is_active: bool = True


class UserCreate(BaseModel):
    email: Email
    password: str = Field(min_length=12, max_length=256)
    role: Literal["user", "admin"] = "user"


class DocumentOut(ORM):
    id: str
    filename: str
    size_bytes: int
    status: str
    error: str | None
    pages: int
    chunks: int
    created_at: datetime


class ConversationOut(ORM):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationPatch(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class SourceOut(BaseModel):
    n: int
    doc_id: str
    filename: str
    page: int
    distance: float
    snippet: str


class MessageOut(ORM):
    id: int
    role: str
    content: str
    sources: list[SourceOut]
    refused: bool
    status: str
    feedback: int | None
    created_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class ChatIn(BaseModel):
    question: str = Field(min_length=1)
    conversation_id: str | None = None
    doc_ids: list[str] | None = Field(default=None, max_length=50)   # restrict the search to these documents


class FeedbackIn(BaseModel):
    value: Literal[-1, 0, 1]


class PublicConfig(BaseModel):
    max_upload_mb: int
    max_question_chars: int
    llm_model: str
    embed_model: str
