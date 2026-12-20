"""
app/api/chatbot.py
/api/chatbot/*  answers come only from documents the signed-in user may see; history and the answering engine are stored.
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.models import User
from app.database.schemas import AssistantStatusOut, ChatHistoryOut, ChatIn, ChatOut
from app.repositories.activity import ChatRepository
from app.services import chatbot_service

router = APIRouter(prefix="/api/chatbot", tags=["chatbot"])


@router.post("/message", response_model=ChatOut)
def message(body: ChatIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return chatbot_service.chat(db, user, body.message, body.lang)


@router.get("/engine", response_model=AssistantStatusOut)
def engine(_: User = Depends(get_current_user)):
    """Which engine is answering: the local language model, or the rule-based fallback."""
    from app.services.assistant import llm
    return llm.status()


@router.get("/history", response_model=list[ChatHistoryOut])
def history(limit: int = Query(30, ge=1, le=100), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return ChatRepository(db).history(user.id, limit)
