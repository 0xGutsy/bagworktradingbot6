"""
database/db.py
---------------
This file opens the "connection" to our spreadsheet-database and
makes sure the tables (from models.py) actually get created the
first time the bot runs.
"""

from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from database.models import Base
from config import DATABASE_URL

engine = create_async_engine(DATABASE_URL, echo=False)
async_session = async_sessionmaker(engine, expire_on_commit=False)


async def init_db():
    """Creates the database file and all tables if they don't exist yet."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_session() -> AsyncSession:
    """Gives any part of the bot a fresh connection to talk to the database."""
    async with async_session() as session:
        yield session
