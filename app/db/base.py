"""SQLAlchemy declarative base.

All ORM models (added from Phase 1 onward) inherit from `Base`, and Alembic
reads `Base.metadata` to autogenerate migrations. Kept in its own module so
models and the engine can both import it without a circular dependency.
"""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base class for all ORM models."""
