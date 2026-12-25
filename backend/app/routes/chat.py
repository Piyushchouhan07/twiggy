from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.agent import run_genie_turn
from app.auth import get_current_user
from app.config import settings
from app.db import SessionLocal, get_db
from app.models import ChatMessage, ChatSession, User, new_uuid, utcnow
from app.schemas import ChatRequest
from app.simulator import format_sse

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.get("/status")
def chat_status() -> dict:
    return {
        "llm_configured": bool(settings.gemini_api_key),
        "provider": "gemini",
        "model": settings.gemini_model,
    }


@router.get("/sessions")
def list_sessions(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    sessions = list(
        db.scalars(
            select(ChatSession)
            .where(ChatSession.user_id == user.id)
            .order_by(ChatSession.updated_at.desc())
            .limit(30)
        ).all()
    )
    return [
        {
            "id": s.id,
            "title": s.title,
            "updated_at": s.updated_at.isoformat(),
        }
        for s in sessions
    ]


@router.get("/sessions/{session_id}")
def get_session(
    session_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    session = db.scalar(
        select(ChatSession)
        .where(ChatSession.id == session_id, ChatSession.user_id == user.id)
        .options(selectinload(ChatSession.messages))
    )
    if session is None:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    return {
        "id": session.id,
        "title": session.title,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "tool_calls": m.tool_calls or [],
                "meta": m.meta or {},
                "created_at": m.created_at.isoformat(),
            }
            for m in session.messages
        ],
    }


@router.post("/stream")
async def stream_chat(
    payload: ChatRequest,
    request: Request,
    user: User = Depends(get_current_user),
) -> StreamingResponse:
    auth_header = request.headers.get("authorization", "")
    bearer_token = auth_header.split(" ", 1)[1].strip() if auth_header.lower().startswith("bearer ") else ""
    if not bearer_token:
        raise HTTPException(status_code=401, detail="Missing bearer token.")

    mcp_url = settings.mcp_internal_url or f"http://127.0.0.1:{request.url.port or 8000}/mcp"

    with SessionLocal() as db:
        if payload.session_id:
            session = db.scalar(
                select(ChatSession)
                .where(ChatSession.id == payload.session_id, ChatSession.user_id == user.id)
                .options(selectinload(ChatSession.messages))
            )
            if session is None:
                raise HTTPException(status_code=404, detail="Chat session not found.")
        else:
            title = payload.message.strip()[:48]
            session = ChatSession(id=new_uuid("chat_"), user_id=user.id, title=title)
            db.add(session)
            db.flush()

        history = [{"role": m.role, "content": m.content} for m in session.messages]
        # Only a preview from the immediately preceding reply can be confirmed.
        last = session.messages[-1] if payload.session_id and session.messages else None
        pending = (last.meta or {}).get("pending") if last and last.role == "assistant" else None
        db.add(ChatMessage(session_id=session.id, role="user", content=payload.message.strip()))
        session.updated_at = utcnow()
        db.commit()
        session_id = session.id
        session_title = session.title

    async def sse_generator():
        yield format_sse("session", {"session_id": session_id, "title": session_title})
        assistant_text = ""
        tool_calls: list[dict] = []
        meta: dict = {}
        preview_payload = None
        order_payload = None

        async for evt in run_genie_turn(
            user=user,
            bearer_token=bearer_token,
            mcp_url=mcp_url,
            history=history,
            user_message=payload.message.strip(),
            pending=pending,
        ):
            name = evt["event"]
            data = evt["data"]
            if name == "preview":
                preview_payload = data.get("preview")
            elif name == "order":
                order_payload = data.get("order")
            elif name == "error":
                assistant_text = data.get("message", "Error")
                meta = {"error_code": data.get("error_code")}
            elif name == "done":
                assistant_text = data.get("text", "")
                tool_calls = data.get("tool_calls", [])
                meta = {
                    "usage": data.get("usage"),
                    "cost_usd": data.get("cost_usd"),
                    "latency_ms": data.get("latency_ms"),
                }
                if preview_payload:
                    meta["preview"] = preview_payload
                nxt = data.get("pending")
                if preview_payload:
                    nxt = {"confirmation_id": preview_payload["confirmation_id"]}
                if nxt:
                    meta["pending"] = nxt
                if order_payload:
                    meta["order"] = order_payload
            yield format_sse(name, data)

        with SessionLocal() as db:
            db.add(
                ChatMessage(
                    session_id=session_id,
                    role="assistant",
                    content=assistant_text,
                    tool_calls=tool_calls,
                    meta=meta,
                )
            )
            sess = db.get(ChatSession, session_id)
            if sess:
                sess.updated_at = utcnow()
            db.commit()

    return StreamingResponse(
        sse_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
