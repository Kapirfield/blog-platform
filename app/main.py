import asyncio
from contextlib import asynccontextmanager

from alembic import command
from alembic.config import Config
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError

from . import articles, auth, comments
from .db import cache, engine


@asynccontextmanager
async def lifespan(app):
    await asyncio.to_thread(command.upgrade, Config("alembic.ini"), "head")
    try:
        yield
    finally:
        await cache.aclose()
        await engine.dispose()


app = FastAPI(title="Блог", lifespan=lifespan)
for module in (auth, articles, comments):
    app.include_router(module.router)


@app.exception_handler(RedisError)
async def unavailable(request: Request, error: RedisError):
    return JSONResponse({"detail": "Сервис сессий недоступен"}, 503)


@app.exception_handler(RequestValidationError)
async def validation(request: Request, error: RequestValidationError):
    # Avoid echoing raw credentials in invalid request responses.
    return JSONResponse(
        {"detail": [{k: e[k] for k in ("loc", "msg", "type")} for e in error.errors()]},
        422,
    )
