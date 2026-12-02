"""Security analyst agent conversation and query endpoints."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.agent import (
    AgentAnswer,
    AgentConversationCreate,
    AgentConversationDetail,
    AgentConversationRead,
    AgentMessageRead,
    AgentQueryRequest,
)
from app.schemas.common import Page, Pagination, build_page, pagination_params
from app.services.agent import (
    ConversationNotFound,
    answer_question,
    conversation_detail,
    create_conversation,
    get_conversation,
    list_conversations,
    list_messages,
)

router = APIRouter(prefix="/api/v1/agent", tags=["agent"])

DbSession = Annotated[Session, Depends(get_db)]
PaginationDep = Annotated[Pagination, Depends(pagination_params)]
UserIdQuery = Annotated[
    uuid.UUID | None,
    Query(description="Caller-supplied isolation key (no authentication in this phase)"),
]


@router.post(
    "/query",
    response_model=AgentAnswer,
    summary="Ask the security analyst a question",
    description=(
        "Answers natural-language questions over stored videos, frames, security events, "
        "alerts and telemetry. The agent selects controlled read-only tools; it cannot "
        "run arbitrary SQL, Python or shell commands. Every answer lists the records "
        "that support it, reports replaced template answers when the local model is "
        "unavailable, and never invents observations."
    ),
    responses={
        404: {"description": "Conversation not found or not visible to this caller"},
        422: {"description": "Invalid question or empty time range"},
    },
)
def query(request: AgentQueryRequest, db: DbSession) -> AgentAnswer:
    try:
        return answer_question(db, request)
    except ConversationNotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/conversations",
    response_model=AgentConversationRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a conversation",
    description="Creates a conversation shell that later questions can continue.",
    responses={404: {"description": "Caller-supplied user_id is not a stored user"}},
)
def create(body: AgentConversationCreate, db: DbSession) -> AgentConversationRead:
    try:
        conversation = create_conversation(db, body)
    except ConversationNotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return AgentConversationRead(
        id=conversation.id,
        user_id=conversation.user_id,
        title=conversation.title,
        context=conversation.context or {},
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        message_count=0,
    )


@router.get(
    "/conversations",
    response_model=Page[AgentConversationRead],
    summary="List conversations",
    description=(
        "Conversations newest first. When `user_id` is given only that caller's "
        "conversations are returned, which keeps users isolated."
    ),
)
def list_conversation_page(
    db: DbSession,
    pagination: PaginationDep,
    user_id: UserIdQuery = None,
) -> Page[AgentConversationRead]:
    items, total = list_conversations(
        db, user_id=user_id, limit=pagination.page_size, offset=pagination.offset
    )
    return build_page(items, total, pagination)


@router.get(
    "/conversations/{conversation_id}",
    response_model=AgentConversationDetail,
    summary="Get a conversation with messages",
    responses={404: {"description": "Conversation not found"}},
)
def get_conversation_detail(
    conversation_id: uuid.UUID,
    db: DbSession,
    user_id: UserIdQuery = None,
    message_limit: Annotated[
        int, Query(ge=1, le=200, description="Most recent messages to include")
    ] = 50,
) -> AgentConversationDetail:
    try:
        return conversation_detail(
            db, conversation_id, user_id=user_id, message_limit=message_limit
        )
    except ConversationNotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=list[AgentMessageRead],
    summary="List messages in a conversation",
    responses={404: {"description": "Conversation not found"}},
)
def get_conversation_messages(
    conversation_id: uuid.UUID,
    db: DbSession,
    user_id: UserIdQuery = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[AgentMessageRead]:
    try:
        get_conversation(db, conversation_id, user_id=user_id)
    except ConversationNotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return list_messages(db, conversation_id, limit=limit, ascending=True)
