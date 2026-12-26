from __future__ import annotations

from typing import Annotated, Any
from fastmcp import FastMCP
from pydantic import Field

from mcp_server.database import tenant_readonly_cursor
from mcp_server.guardrails import validate_and_rewrite_readonly_sql


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    async def execute_readonly_analytics_sql(
        sql: Annotated[
            str,
            Field(description="Single PostgreSQL SELECT query for novel ad-hoc analytics not covered by specialized tools."),
        ],
    ) -> dict[str, Any]:
        """Fallback sandboxed read-only SQL runner. Protected by AST validation, EXPLAIN dry-run, 5s timeout, LIMIT 500, and PostgreSQL RLS."""
        safe_sql = validate_and_rewrite_readonly_sql(sql)

        async with tenant_readonly_cursor() as (cur, ctx):
            # Dry-run verification before executing
            await cur.execute(f"EXPLAIN (FORMAT JSON) {safe_sql}")
            await cur.fetchall()

            await cur.execute(safe_sql)
            rows = [dict(r) for r in await cur.fetchall()]

        return {
            "store": ctx.store_name,
            "executed_sql": safe_sql,
            "row_count": len(rows),
            "rows": rows,
        }