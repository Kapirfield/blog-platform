import os

from redis.asyncio import Redis
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

engine = create_async_engine("sqlite+aiosqlite:///" + os.getenv("BLOG_DB", "blog.db"))
sessions = async_sessionmaker(engine, expire_on_commit=False)
cache = Redis.from_url(
    os.getenv("REDIS_URL", "redis://localhost:6379"), decode_responses=True
)


@event.listens_for(engine.sync_engine, "connect")
def constraints(connection, _):
    # SQLite requires foreign keys to be enabled per connection.
    connection.execute("PRAGMA foreign_keys=ON")


async def session():
    async with sessions() as db:
        yield db
