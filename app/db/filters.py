"""Query filters shared across modules."""

from collections.abc import Collection
from typing import Any

from sqlalchemy import ColumnElement, any_, literal
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import InstrumentedAttribute


def equals_any(column: InstrumentedAttribute[Any], values: Collection[Any]) -> ColumnElement[bool]:
    """``column = ANY(values)``: like ``IN``, but the whole list is ONE parameter.

    ``column.in_(values)`` sends one parameter per value, and asyncpg refuses more
    than 32767 in a query, so use this whenever the list grows with traffic.
    """
    return column == any_(literal(list(values), ARRAY(column.type)))
