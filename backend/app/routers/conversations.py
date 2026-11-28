from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ..container import Container
from ..deps import container, current_user
from ..errors import ApiError
from ..models import Conversation, Message, User, now
from ..schemas import ConversationDetail, ConversationOut, ConversationPatch, FeedbackIn

router = APIRouter(prefix="/api", tags=["conversations"])


def _owned(db, conv_id: str, user: User, *, with_messages: bool = False) -> Conversation:
    stmt = select(Conversation).where(Conversation.id == conv_id)
    if with_messages:
        stmt = stmt.options(selectinload(Conversation.messages))
    conv = db.scalar(stmt)
    if not conv or conv.owner_id != user.id:
        raise ApiError(404, "not_found", "Conversation not found.")
    return conv


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(limit: int = Query(100, ge=1, le=200), offset: int = Query(0, ge=0),
                       user: User = Depends(current_user), c: Container = Depends(container)):
    with c.session() as db:
        return db.scalars(select(Conversation).where(Conversation.owner_id == user.id)
                          .order_by(Conversation.updated_at.desc()).limit(limit).offset(offset)).all()


@router.get("/conversations/{conv_id}", response_model=ConversationDetail)
def get_conversation(conv_id: str, user: User = Depends(current_user), c: Container = Depends(container)):
    with c.session() as db:
        return _owned(db, conv_id, user, with_messages=True)


@router.patch("/conversations/{conv_id}", response_model=ConversationOut)
def rename(conv_id: str, body: ConversationPatch, user: User = Depends(current_user),
           c: Container = Depends(container)):
    with c.session() as db:
        conv = _owned(db, conv_id, user)
        conv.title = body.title.strip()
        conv.updated_at = now()
        db.commit()
        return conv


@router.delete("/conversations/{conv_id}", status_code=204)
def delete_conversation(conv_id: str, user: User = Depends(current_user), c: Container = Depends(container)):
    with c.session() as db:
        db.delete(_owned(db, conv_id, user))
        db.commit()


@router.post("/messages/{message_id}/feedback", status_code=204)
def feedback(message_id: int, body: FeedbackIn, user: User = Depends(current_user),
             c: Container = Depends(container)):
    """Thumbs up/down on an answer. This is the raw material for improving retrieval later."""
    with c.session() as db:
        msg = db.get(Message, message_id)
        conv = db.get(Conversation, msg.conversation_id) if msg else None
        if not msg or msg.role != "assistant" or not conv or conv.owner_id != user.id:
            raise ApiError(404, "not_found", "Message not found.")
        msg.feedback = body.value or None
        db.commit()
