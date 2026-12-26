from __future__ import annotations

import sqlglot
from fastmcp.exceptions import ToolError
from sqlglot import exp

from mcp_server.config import settings

ALLOWED_TABLES = {
    "dark_stores",
    "suppliers",
    "products",
    "store_inventory",
    "inventory_batches",
    "orders",
    "order_items",
    "inventory_minute_snapshots",
    "v_live_stock",
    "v_daily_product_sales",
    "v_sales_per_minute",
    "v_expiring_soon",
}

BANNED_SCHEMAS = {"pg_catalog", "information_schema", "pg_toast"}
BANNED_FUNCTIONS = {
    "pg_sleep",
    "pg_read_file",
    "pg_read_binary_file",
    "pg_ls_dir",
    "dblink",
    "dblink_exec",
    "lo_import",
    "lo_export",
    "set_config",  # Critical: prevent SQL from overwriting app.current_store_id!
}


def validate_and_rewrite_readonly_sql(raw_sql: str) -> str:
    """Parse PostgreSQL AST, block writes/injections/set_config, and enforce row LIMIT."""
    sql_clean = raw_sql.strip().rstrip(";")
    if not sql_clean:
        raise ToolError("SQL query cannot be empty.")

    try:
        statements = sqlglot.parse(sql_clean, read="postgres")
    except sqlglot.errors.ParseError as exc:
        raise ToolError(f"SQL syntax error: {exc}") from exc

    if len(statements) != 1 or statements[0] is None:
        raise ToolError("Only a single SELECT statement is allowed.")

    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union)):
        raise ToolError(f"Statement type '{type(tree).__name__}' is blocked. Read-only SELECT only.")

    # Collect CTE names so they aren't flagged as unknown tables
    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}

    for table in tree.find_all(exp.Table):
        schema = (table.db or "").lower()
        name = (table.name or "").lower()
        if schema in BANNED_SCHEMAS:
            raise ToolError(f"Access to system schema '{schema}' is forbidden.")
        if name and name not in ALLOWED_TABLES and name not in cte_names:
            raise ToolError(f"Table or view '{name}' is not permitted.")

    for func in tree.find_all((exp.Anonymous, exp.Func)):
        fname = (func.name or func.sql_name() or "").lower()
        if fname in BANNED_FUNCTIONS:
            raise ToolError(f"Function '{fname}' is blocked for security reasons.")

    # Clamp or inject LIMIT
    max_rows = settings.max_sql_rows
    existing_limit = tree.args.get("limit")
    if existing_limit is None:
        tree = tree.limit(max_rows)
    else:
        try:
            limit_val = int(existing_limit.expression.name)
            if limit_val > max_rows or limit_val <= 0:
                tree = tree.limit(max_rows)
        except Exception:
            tree = tree.limit(max_rows)

    return tree.sql(dialect="postgres")