from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from core.config import get_settings

# Use postgresql+psycopg://user:password@host:5432/database in DATABASE_URL.

# Read the URL from application settings and cache one engine per process.
# Deferring creation until first use keeps imports independent of configuration.
# The application lifespan initializes this engine and disposes its pool at shutdown.
@lru_cache
def get_engine() -> Engine:
    # Check pooled connections before reuse. Engine creation itself does not connect
    # to PostgreSQL or verify availability; that requires executing a query.
    return create_engine(get_settings().database_url, pool_pre_ping=True)


# Disable autoflush before queries; services explicitly flush and commit writes.
SessionLocal = sessionmaker(autoflush=False)


class Base(DeclarativeBase):
    """Shared base for database models owned by each feature."""


# FastAPI injects the yielded session into request dependencies and finalizes this
# generator after the request, so session cleanup runs even when a request fails.
def get_db() -> Generator[Session, None, None]:
    """
    Provide a session per request; services explicitly commit writes.
    Closing the session also rolls back any uncommitted transaction.
    """

    # Bind a separate request session to the shared engine. A database operation
    # borrows a connection from the pool; creating the session does not open one.
    # Exiting the context rolls back any open transaction and returns its connection
    # to the pool. Services must commit successful writes before cleanup.
    with SessionLocal(bind=get_engine()) as session:
        yield session
