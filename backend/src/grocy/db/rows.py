"""Raw SQL reads that return plain dictionaries.

A mapping (or no parameters) binds `:name` placeholders through SQLAlchemy text().
A tuple or list binds `?` placeholders on the driver connection; the PHP ports
use this form because PDO statements in Grocy bind positionally.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Result
from sqlalchemy.ext.asyncio import AsyncSession

Parameters = Mapping[str, Any] | Sequence[Any] | None


async def _execute(session: AsyncSession, statement: str, parameters: Parameters) -> Result[Any]:
    if parameters is None or isinstance(parameters, Mapping):
        return await session.execute(text(statement), dict(parameters or {}))
    connection = await session.connection()
    return await connection.exec_driver_sql(statement, tuple(parameters))


async def rows(
    session: AsyncSession, statement: str, parameters: Parameters = None
) -> list[dict[str, Any]]:
    result = await _execute(session, statement, parameters)
    return [dict(row) for row in result.mappings()]


async def row(
    session: AsyncSession, statement: str, parameters: Parameters = None
) -> dict[str, Any] | None:
    found = await rows(session, statement, parameters)
    return found[0] if found else None


async def value(session: AsyncSession, statement: str, parameters: Parameters = None) -> Any:
    return (await _execute(session, statement, parameters)).scalar()
