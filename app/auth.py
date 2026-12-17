import asyncio
import secrets
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .db import cache, session
from .models import User
from .schemas import Change, Login, Refresh, Registration

router = APIRouter(prefix="/auth", tags=["Аккаунт"])
DB = Annotated[AsyncSession, Depends(session)]
hasher = PasswordHasher()
bearer = HTTPBearer(auto_error=False)


def unauthorized():
    raise HTTPException(
        401, "Неверные учётные данные", headers={"WWW-Authenticate": "Bearer"}
    )


async def lookup(db, key, rotate=False):
    # GETDEL makes refresh tokens single-use, even for concurrent requests.
    value = await (cache.getdel(key) if rotate else cache.get(key))
    if not value:
        unauthorized()
    uid, version = map(int, value.split(":"))
    user = await db.get(User, uid)
    if not user or user.version != version:
        unauthorized()
    return user


async def optional(
    db: DB, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)
):
    if credentials:
        return await lookup(db, "access:" + credentials.credentials)


async def required(user=Depends(optional)):
    if not user:
        unauthorized()
    return user


Member = Annotated[User, Depends(required)]
Reader = Annotated[User | None, Depends(optional)]


async def tokens(user):
    result = {}
    for kind, ttl in [("access", 900), ("refresh", 604800)]:
        token = secrets.token_urlsafe(32)
        await cache.set(kind + ":" + token, f"{user.id}:{user.version}", ex=ttl)
        result[kind + "_token"] = token
    return result


async def verify(user, password):
    if not user:
        unauthorized()
    try:
        await asyncio.to_thread(
            hasher.verify, user.password_hash, password.get_secret_value()
        )
    except VerifyMismatchError:
        unauthorized()


@router.post("/register", status_code=201)
async def register(data: Registration, db: DB):
    user = User(
        **data.model_dump(exclude={"password"}),
        password_hash=await asyncio.to_thread(
            hasher.hash, data.password.get_secret_value()
        ),
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        raise HTTPException(409, "Логин занят") from None
    return {"id": user.id}


@router.post("/login")
async def login(data: Login, db: DB):
    user = await db.scalar(select(User).where(User.login == data.login))
    await verify(user, data.password)
    return await tokens(user)


@router.post("/refresh")
async def refresh(data: Refresh, db: DB):
    return await tokens(await lookup(db, "refresh:" + data.refresh_token, True))


@router.put("/password", status_code=204)
async def password(data: Change, user: Member, db: DB):
    await verify(user, data.old_password)
    if data.old_password == data.new_password:
        raise HTTPException(422, "Укажите другой пароль")
    user.password_hash = await asyncio.to_thread(
        hasher.hash, data.new_password.get_secret_value()
    )
    user.version += 1
    await db.commit()
