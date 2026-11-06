from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from core.config import get_settings

# Use postgresql+psycopg://user:password@host:5432/database in DATABASE_URL.

# The engine manages how we connect to the database. It keeps a pool of connections
# so requests can reuse them instead of opening a new connection every time.

# The first call reads DATABASE_URL from our settings and creates the engine.
# lru_cache remembers that engine, so later calls return the same object.
# Each Python process has its own cached engine.

# Keeping creation inside this function means importing this module does not load
# settings or create the engine. Our lifespan makes the first call during startup
# and calls engine.dispose() during shutdown to release the pooled connections.
@lru_cache
def get_engine() -> Engine:
    # Creating an engine does not connect to PostgreSQL yet. A connection is opened
    # when we actually need to run database work, so this is not a database health check.
    # pool_pre_ping checks existing pooled connections before handing them out again,
    # which helps when PostgreSQL has closed a connection while it was sitting idle.
    return create_engine(get_settings().database_url, pool_pre_ping=True)


# SessionLocal is a factory: calling it creates a new Session for tracking database
# work. autoflush=False stops queries from automatically sending pending changes
# to the database first. Services can flush explicitly; commit also flushes changes
# before saving the transaction.
SessionLocal = sessionmaker(autoflush=False)


# Our PDF and scraping models inherit from Base, so SQLAlchemy can collect their
# table definitions in Base.metadata. Alembic uses those definitions for migrations.
class Base(DeclarativeBase):
    """Shared base for database models owned by each feature."""


# FastAPI calls this function when a request needs a database session.
# yield hands the session to the request's dependencies, then pauses this function.
# When the request finishes, FastAPI resumes it so the with block can close the
# session. This cleanup also happens when the request raises an error.

# Generator[Session, None, None] describes that flow: we yield a Session, receive
# no values back through the generator, and have no final return value.
def get_db() -> Generator[Session, None, None]:
    """
    Provide a session per request; services explicitly commit writes.
    Closing the session also rolls back any uncommitted transaction.
    """

    # Each request gets its own session, but all those sessions use the same engine.
    # The session borrows a connection from the pool when it needs to do database work.

    # Closing the session does not save changes automatically. Services must call
    # commit() when their work succeeds. If a transaction is still open when we leave
    # this block, it is rolled back and its connection goes back to the pool for reuse.
    with SessionLocal(bind=get_engine()) as session:
        yield session
