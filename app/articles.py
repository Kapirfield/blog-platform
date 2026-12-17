import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from redis.exceptions import RedisError
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import IntegrityError

from .analysis import analyze
from .auth import DB, Member, Reader
from .db import cache
from .models import Article, Category, Comment, Like
from .schemas import Identifier, Post, Topic

router = APIRouter(tags=["Статьи"])


def pagination(
    offset: int = Query(0, ge=0, le=2**63 - 1), limit: int = Query(20, ge=1, le=100)
):
    return offset, limit


Page = Annotated[tuple, Depends(pagination)]


async def listing(db, query, page):
    offset, limit = page
    return (await db.scalars(query.offset(offset).limit(limit))).all()


def owner(item, user):
    if item.author_id != user.id:
        raise HTTPException(403, "Нет прав")


async def find(db, article_id, user=None):
    item = await db.get(Article, article_id)
    if not item or (not item.published and (not user or user.id != item.author_id)):
        raise HTTPException(404, "Статья не найдена")
    return item


@router.post("/categories", status_code=201)
async def category(data: Topic, user: Member, db: DB):
    item = Category(name=data.name.casefold())
    db.add(item)
    try:
        await db.commit()
    except IntegrityError:
        raise HTTPException(409, "Категория уже существует") from None
    return item


@router.get("/categories")
async def categories(db: DB, page: Page):
    return await listing(db, select(Category).order_by(Category.name), page)


async def save(db, item, data):
    if not await db.get(Category, data.category_id):
        raise HTTPException(404, "Нет категории")
    for field, value in data.model_dump().items():
        setattr(item, field, value)
    item.sentiment, item.age = analyze(item.title, item.content)
    db.add(item)
    await db.commit()
    if item.published:
        # A failed notification must not cause a retry of a committed insert.
        try:
            await cache.publish("blog:published", str(item.id))
        except RedisError:
            logging.getLogger(__name__).exception("Ошибка уведомления")
    return item


@router.post("/articles", status_code=201)
async def create(data: Post, user: Member, db: DB):
    return await save(db, Article(author_id=user.id), data)


@router.get("/articles")
async def feed(
    db: DB,
    page: Page,
    category_id: Identifier | None = None,
    author_id: Identifier | None = None,
    q: str | None = Query(None, min_length=1, max_length=100),
):
    query = select(Article).where(Article.published)
    if category_id:
        query = query.where(Article.category_id == category_id)
    if author_id:
        query = query.where(Article.author_id == author_id)
    if q:
        query = query.where(Article.title.contains(q, autoescape=True))
    return await listing(db, query.order_by(Article.id.desc()), page)


@router.get("/me/articles")
async def mine(db: DB, user: Member, page: Page, published: bool | None = None):
    query = select(Article).where(Article.author_id == user.id)
    if published is not None:
        query = query.where(Article.published == published)
    return await listing(db, query.order_by(Article.id.desc()), page)


@router.get("/articles/{aid}")
async def read(aid: Identifier, db: DB, user: Reader):
    item = await find(db, aid, user)
    if item.published:
        await db.execute(
            update(Article).where(Article.id == aid).values(views=Article.views + 1)
        )
        await db.commit()
        await db.refresh(item)
    return item


@router.put("/articles/{aid}")
async def edit(aid: Identifier, data: Post, db: DB, user: Member):
    item = await find(db, aid, user)
    owner(item, user)
    return await save(db, item, data)


@router.delete("/articles/{aid}", status_code=204)
async def remove(aid: Identifier, db: DB, user: Member):
    item = await find(db, aid, user)
    owner(item, user)
    await db.delete(item)
    await db.commit()


@router.put("/articles/{aid}/like", status_code=204)
async def like(aid: Identifier, db: DB, user: Member):
    await find(db, aid)
    await db.execute(
        insert(Like).values(article_id=aid, user_id=user.id).on_conflict_do_nothing()
    )
    await db.commit()


@router.delete("/articles/{aid}/like", status_code=204)
async def unlike(aid: Identifier, db: DB, user: Member):
    await find(db, aid)
    await db.execute(
        delete(Like).where(Like.article_id == aid, Like.user_id == user.id)
    )
    await db.commit()


@router.get("/articles/{aid}/stats")
async def stats(aid: Identifier, db: DB, user: Reader):
    item = await find(db, aid, user)
    likes = await db.scalar(
        select(func.count()).select_from(Like).where(Like.article_id == aid)
    )
    comments = await db.scalar(
        select(func.count(Comment.id)).where(
            Comment.article_id == aid, Comment.approved
        )
    )
    return {"views": item.views, "likes": likes, "comments": comments}
