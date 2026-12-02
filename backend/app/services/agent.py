"""Conversation orchestration for the security analyst agent."""

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.config import settings as default_settings
from app.db.models import AgentConversation, AgentMessage, User
from app.schemas.agent import (
    AgentAnswer,
    AgentConversationCreate,
    AgentConversationDetail,
    AgentConversationRead,
    AgentMessageRead,
    AgentQueryRequest,
    EvidenceItem,
)
from app.services.agent_runtime import AgentRuntime, run_agent_graph

logger = logging.getLogger(__name__)

MAX_TITLE_LENGTH = 120


class ConversationNotFound(LookupError):
    """Raised when a conversation does not exist for the caller."""


def _ensure_user(db: Session, user_id: uuid.UUID | None) -> None:
    """Reject caller-supplied isolation keys that are not stored users.

    `agent_conversations.user_id` is a foreign key, so an unknown identifier
    would otherwise fail inside PostgreSQL and surface as a 500 instead of a
    clear client error.
    """
    if user_id is not None and db.get(User, user_id) is None:
        raise ConversationNotFound(
            f"User {user_id} is not a stored user; conversations are isolated per user"
        )


def _title_from_question(question: str) -> str:
    title = " ".join(question.split())
    return title[:MAX_TITLE_LENGTH] or "Security query"


def create_conversation(
    db: Session,
    payload: AgentConversationCreate,
    *,
    now: datetime | None = None,
) -> AgentConversation:
    _ensure_user(db, payload.user_id)
    context: dict[str, Any] = {}
    if payload.video_id is not None:
        context["video_id"] = str(payload.video_id)
        context["last_video_id"] = str(payload.video_id)
    conversation = AgentConversation(
        user_id=payload.user_id,
        title=(payload.title or "Security investigation")[:255],
        context=context,
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return conversation


def get_conversation(
    db: Session, conversation_id: uuid.UUID, *, user_id: uuid.UUID | None = None
) -> AgentConversation:
    conversation = db.get(AgentConversation, conversation_id)
    if conversation is None:
        raise ConversationNotFound(f"Conversation {conversation_id} was not found")
    if conversation.user_id is not None and user_id is not None:
        if conversation.user_id != user_id:
            raise ConversationNotFound(f"Conversation {conversation_id} was not found")
    return conversation


def conversation_detail(
    db: Session,
    conversation_id: uuid.UUID,
    *,
    user_id: uuid.UUID | None = None,
    message_limit: int = 50,
) -> AgentConversationDetail:
    conversation = get_conversation(db, conversation_id, user_id=user_id)
    messages = list_messages(
        db, conversation_id, limit=message_limit, ascending=True
    )
    return AgentConversationDetail(
        id=conversation.id,
        user_id=conversation.user_id,
        title=conversation.title,
        context=conversation.context or {},
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        message_count=len(messages),
        messages=messages,
    )


def list_conversations(
    db: Session,
    *,
    user_id: uuid.UUID | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[AgentConversationRead], int]:
    filters = [AgentConversation.user_id == user_id] if user_id is not None else []
    total = int(
        db.execute(select(func.count(AgentConversation.id)).where(*filters)).scalar_one()
    )
    rows = (
        db.execute(
            select(AgentConversation)
            .where(*filters)
            .order_by(AgentConversation.updated_at.desc())
            .offset(offset)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    items = []
    for conversation in rows:
        message_count = int(
            db.execute(
                select(func.count(AgentMessage.id)).where(
                    AgentMessage.conversation_id == conversation.id
                )
            ).scalar_one()
        )
        items.append(
            AgentConversationRead(
                id=conversation.id,
                user_id=conversation.user_id,
                title=conversation.title,
                context=conversation.context or {},
                created_at=conversation.created_at,
                updated_at=conversation.updated_at,
                message_count=message_count,
            )
        )
    return items, total


def list_messages(
    db: Session,
    conversation_id: uuid.UUID,
    *,
    limit: int = 50,
    ascending: bool = False,
) -> list[AgentMessageRead]:
    ordering = (
        AgentMessage.created_at.asc() if ascending else AgentMessage.created_at.desc()
    )
    rows = (
        db.execute(
            select(AgentMessage)
            .where(AgentMessage.conversation_id == conversation_id)
            .order_by(ordering)
            .limit(max(1, min(limit, 200)))
        )
        .scalars()
        .all()
    )
    return [AgentMessageRead.model_validate(row) for row in rows]


def _history(
    db: Session, conversation_id: uuid.UUID, *, limit: int
) -> list[dict[str, str]]:
    rows = (
        db.execute(
            select(AgentMessage)
            .where(AgentMessage.conversation_id == conversation_id)
            .order_by(AgentMessage.created_at.desc())
            .limit(max(1, limit))
        )
        .scalars()
        .all()
    )
    return [
        {"role": row.role, "content": row.content}
        for row in reversed(rows)
        if row.role in {"user", "assistant"}
    ]


def answer_question(
    db: Session,
    request: AgentQueryRequest,
    *,
    cfg: Settings | None = None,
    now: datetime | None = None,
) -> AgentAnswer:
    cfg = cfg or default_settings
    now = (now or datetime.now(UTC)).astimezone(UTC)

    if request.conversation_id is not None:
        conversation = get_conversation(
            db, request.conversation_id, user_id=request.user_id
        )
    else:
        _ensure_user(db, request.user_id)
        conversation = AgentConversation(
            user_id=request.user_id,
            title=_title_from_question(request.question),
            context={},
        )
        db.add(conversation)
        db.flush()

    context = dict(conversation.context or {})
    if request.video_id is not None:
        context["video_id"] = str(request.video_id)
        context["last_video_id"] = str(request.video_id)
    history = _history(db, conversation.id, limit=cfg.agent_context_message_limit)

    user_message = AgentMessage(
        conversation_id=conversation.id,
        role="user",
        content=request.question,
        metadata_json={
            "timestamp": now.isoformat(),
            "video_id": str(request.video_id) if request.video_id else None,
        },
    )
    db.add(user_message)
    db.flush()

    runtime = AgentRuntime(
        db,
        cfg,
        now=now,
        question=request.question,
        context=context,
        history=history,
        llm_mode=request.llm_mode,
    )
    state, graph_used = run_agent_graph(runtime)

    evidence = [EvidenceItem.model_validate(item) for item in state.get("evidence", [])]
    answer_text = state.get("answer") or state.get("draft") or ""
    generation_mode = state.get("generation_mode", "template")
    fallback_reason = state.get("llm_fallback_reason")

    metadata: dict[str, Any] = {
        "intent": state.get("intent", {}).get("intent"),
        "tools_used": state.get("tools_used", []),
        "generation_mode": generation_mode,
        "llm_used": generation_mode == "llm",
        "model": state.get("model"),
        "llm_fallback_reason": fallback_reason,
        "langgraph": graph_used,
        "evidence_ids": [item.id for item in evidence][:25],
    }
    assistant_message = AgentMessage(
        conversation_id=conversation.id,
        role="assistant",
        content=answer_text,
        metadata_json=metadata,
    )
    db.add(assistant_message)

    updated_context = {
        **(conversation.context or {}),
        **{key: value for key, value in state.get("context_update", {}).items() if value},
        "last_intent": state.get("intent", {}).get("intent"),
    }
    conversation.context = updated_context
    if not conversation.title:
        conversation.title = _title_from_question(request.question)
    conversation.updated_at = now
    db.commit()
    db.refresh(assistant_message)

    return AgentAnswer(
        conversation_id=conversation.id,
        message_id=assistant_message.id,
        answer=answer_text,
        generation_mode="llm" if generation_mode == "llm" else "template",
        llm_used=generation_mode == "llm",
        model=state.get("model"),
        llm_fallback_reason=fallback_reason,
        intent=state.get("intent", {}).get("intent", "activity_summary"),
        tools_used=state.get("tools_used", []),
        evidence=evidence,
        assumptions=state.get("assumptions", []),
        missing_information=state.get("missing_information", []),
        needs_clarification=bool(state.get("needs_clarification")),
        context=updated_context,
    )
