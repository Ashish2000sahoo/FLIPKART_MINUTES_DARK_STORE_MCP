from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator

import psycopg
from fastmcp.exceptions import ToolError
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from mcp_server.auth import StoreContext, require_store_context
from mcp_server.config import settings

log = logging.getLogger("fk-minutes-mcp.db")

_pool: AsyncConnectionPool | None = None


async def init_pool() -> None:
    global _pool
    _pool = AsyncConnectionPool(
        conninfo=settings.database_url,
        min_size=settings.db_pool_min_size,
        max_size=settings.db_pool_max_size,
        open=False,
        kwargs={"row_factory": dict_row},
    )
    await _pool.open(wait=True)
    log.info("PostgreSQL async pool opened (max_size=%s)", settings.db_pool_max_size)


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None
        log.info("PostgreSQL async pool closed")


@asynccontextmanager
async def tenant_readonly_cursor() -> AsyncGenerator[tuple[psycopg.AsyncCursor[dict[str, Any]], StoreContext], None]:
    """Open a strictly READ ONLY, RLS-scoped transaction bound to the authenticated store."""
    if _pool is None:
        raise ToolError("Database pool is not initialized.")

    ctx = require_store_context()
    try:
        async with _pool.connection() as conn:
            async with conn.transaction():
                async with conn.cursor() as cur:
                    await cur.execute("SET TRANSACTION READ ONLY")
                    await cur.execute(
                        "SELECT set_config('statement_timeout', %(ms)s, true)",
                        {"ms": str(settings.db_statement_timeout_ms)},
                    )
                    await cur.execute(
                        "SELECT set_config('app.current_store_id', %(sid)s, true)",
                        {"sid": str(ctx.store_id)},
                    )
                    yield cur, ctx
    except ToolError:
        raise
    except psycopg.errors.QueryCanceled as exc:
        raise ToolError("Query exceeded execution timeout (5s). Narrow your date range or filters.") from exc
    except psycopg.Error as exc:
        log.exception("PostgreSQL error for store_id=%s", ctx.store_id)
        raise ToolError(f"Database query failed: {exc.diag.message_primary or str(exc)}") from exc


async def fetch_all(sql: str, params: dict[str, Any] | None = None) -> tuple[list[dict[str, Any]], StoreContext]:
    async with tenant_readonly_cursor() as (cur, ctx):
        await cur.execute(sql, params or {})
        rows = await cur.fetchall()
        return [dict(r) for r in rows], ctx