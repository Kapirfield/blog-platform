from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from .articles import Page, find, listing, owner
from .auth import DB, Member, Reader
from .models import Comment
from .schemas import Identifier, Message, Review

router = APIRouter(tags=["Комментарии"])


async def fetch(db, cid, user):
    item = await db.get(Comment, cid)
    if not item:
        raise HTTPException(404, "Нет комментария")
    article = await find(db, item.article_id, user)
    if not item.approved and (
        not user or user.id not in (article.author_id, item.author_id)
    ):
        raise HTTPException(404, "Нет комментария")
    return item, article


@router.post("/articles/{aid}/comments", status_code=201)
async def create(aid: Identifier, data: Message, db: DB, user: Member):
    await find(db, aid)
    item = Comment(article_id=aid, author_id=user.id, text=data.text)
    db.add(item)
    await db.commit()
    return item


@router.get("/articles/{aid}/comments")
async def comments(
    aid: Identifier,
    db: DB,
    user: Reader,
    page: Page,
    approved: bool = True,
    author_id: Identifier | None = None,
):
    article = await find(db, aid, user)
    query = select(Comment).where(
        Comment.article_id == aid, Comment.approved == approved
    )
    if not approved and (not user or user.id != article.author_id):
        if not user:
            raise HTTPException(403, "Нет прав")
        query = query.where(Comment.author_id == user.id)
    if author_id:
        query = query.where(Comment.author_id == author_id)
    return await listing(db, query.order_by(Comment.id), page)


@router.get("/comments/{cid}")
async def read(cid: Identifier, db: DB, user: Reader):
    item, _ = await fetch(db, cid, user)
    return item


@router.put("/comments/{cid}")
async def edit(cid: Identifier, data: Message, db: DB, user: Member):
    item, _ = await fetch(db, cid, user)
    owner(item, user)
    item.text = data.text
    # Editing invalidates the previous moderation decision.
    item.approved = False
    await db.commit()
    return item


@router.patch("/comments/{cid}/moderation")
async def moderate(cid: Identifier, data: Review, db: DB, user: Member):
    item, article = await fetch(db, cid, user)
    owner(article, user)
    item.approved = data.approved
    await db.commit()
    return item


@router.delete("/comments/{cid}", status_code=204)
async def remove(cid: Identifier, db: DB, user: Member):
    item, article = await fetch(db, cid, user)
    if user.id != article.author_id:
        owner(item, user)
    await db.delete(item)
    await db.commit()
