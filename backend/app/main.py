from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select

from app.config import settings
from app.db import SessionLocal, init_db
from app.mcp_server import MCPAuthMiddleware, build_mcp_starlette_app, mcp_server
from app.models import Restaurant
from app.routes import auth, cart, catalog, chat, group, orders
from app.seed import seed_database
from app.simulator import simulator

logger = logging.getLogger(__name__)
mcp_http_app = build_mcp_starlette_app()


def _bootstrap_db_if_empty() -> None:
    try:
        init_db()
        with SessionLocal() as db:
            count = db.scalar(select(func.count(Restaurant.id))) or 0
        if count == 0:
            logger.info("Empty database detected; seeding dataset automatically.")
            seed_database()
    except Exception as exc:
        logger.warning("Database bootstrap skipped/deferred: %s", exc)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _bootstrap_db_if_empty()
    simulator.bind_loop(asyncio.get_running_loop())
    async with mcp_server.session_manager.run():
        yield
    simulator.shutdown()


fastapi_app = FastAPI(
    title="Twiggy Genie API",
    version="1.0.0",
    description="Twiggy Commerce API + Remote Streamable HTTP MCP Server (/mcp) + Gemini Genie Agent",
    lifespan=lifespan,
)

origins = [o.strip() for o in settings.frontend_origin.split(",") if o.strip()]
fastapi_app.add_middleware(
    CORSMiddleware,
    allow_origins=origins or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

fastapi_app.include_router(auth.router)
fastapi_app.include_router(catalog.router)
fastapi_app.include_router(cart.router)
fastapi_app.include_router(orders.router)
fastapi_app.include_router(chat.router)
fastapi_app.include_router(group.router)


@fastapi_app.get("/api/health")
def health() -> dict:
    return {
        "ok": True,
        "service": "twiggy-genie",
        "mcp_endpoint": "/mcp",
        "llm_configured": bool(settings.gemini_api_key),
        "model": settings.gemini_model,
    }


@fastapi_app.get("/")
def root() -> dict:
    return {
        "service": "Twiggy Genie API",
        "docs": "/docs",
        "health": "/api/health",
        "mcp": "/mcp",
        "eval_token": "POST /api/eval/token",
    }


# Wrap FastAPI app so /mcp and /mcp/ bypass FastAPI's trailing-slash 307 redirect and enforce Bearer auth
@fastapi_app.exception_handler(ValueError)
async def _bad_value(_request, exc: ValueError):
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=422, content={"detail": str(exc)})


app = MCPAuthMiddleware(fastapi_app, mcp_http_app)

