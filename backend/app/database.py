"""SQLAlchemy engine / session / declarative base."""
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import DATABASE_URL

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
# pool_pre_ping: Neon and most hosted Postgres close idle connections; ping before reuse.
engine = create_engine(DATABASE_URL, connect_args=connect_args, future=True,
                       **({} if DATABASE_URL.startswith("sqlite") else {"pool_pre_ping": True}))
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


class Base(DeclarativeBase):
    pass


def get_db():
    """FastAPI dependency."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
