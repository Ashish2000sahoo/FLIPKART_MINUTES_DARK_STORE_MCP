from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal
from fastmcp import FastMCP
from pydantic import Field

from mcp_server.database import fetch_all


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    async def get_sales_margin_and_assortment(
        mode: Annotated[
            Literal["kpi_summary", "sku_ranking", "category_mix", "abc_pareto", "daily_trend", "hourly_heatmap", "dead_stock"],
            Field(description="Sales/margin view to compute (excludes CANCELLED orders)."),
        ] = "kpi_summary",
        start_date: Annotated[str | None, Field(description="Optional inclusive start date YYYY-MM-DD")] = None,
        end_date: Annotated[str | None, Field(description="Optional inclusive end date YYYY-MM-DD")] = None,
        rank_by: Annotated[Literal["net_revenue", "units_sold", "gross_profit"], Field(description="Sort metric for sku_ranking")] = "net_revenue",
        top_n: Annotated[int, Field(ge=1, le=50)] = 10,
    ) -> dict[str, Any]:
        """Analyze net revenue, COGS, gross profit, margin %, category mix, ABC Pareto classes, trends, and dead stock."""
        if start_date:
            date.fromisoformat(start_date)
        if end_date:
            date.fromisoformat(end_date)

        params = {"s": start_date, "e": end_date, "top_n": top_n}

        if mode == "kpi_summary":
            sql = """
                SELECT COUNT(DISTINCT o.order_id) AS valid_orders,
                       COALESCE(SUM(oi.quantity), 0) AS total_units_sold,
                       ROUND(COALESCE(SUM(oi.quantity * oi.unit_price), 0), 2) AS net_revenue,
                       ROUND(COALESCE(SUM(oi.quantity * p.cost_price), 0), 2) AS total_cogs,
                       ROUND(COALESCE(SUM(oi.quantity * (oi.unit_price - p.cost_price)), 0), 2) AS gross_profit,
                       ROUND(100.0 * SUM(oi.quantity * (oi.unit_price - p.cost_price))
                             / NULLIF(SUM(oi.quantity * oi.unit_price), 0), 2) AS gross_margin_pct
                FROM orders o
                JOIN order_items oi ON oi.order_id = o.order_id
                JOIN products p ON p.product_id = oi.product_id
                WHERE o.status <> 'CANCELLED'
                  AND (%(s)s::DATE IS NULL OR o.order_time::DATE >= %(s)s)
                  AND (%(e)s::DATE IS NULL OR o.order_time::DATE <= %(e)s)
            """
            rows, ctx = await fetch_all(sql, params)
            return {"store": ctx.store_name, "mode": mode, "kpis": rows[0] if rows else {}}

        if mode == "dead_stock":
            sql = """
                SELECT p.sku, p.product_name, p.category, si.qty_available,
                       ROUND(si.qty_available * p.cost_price, 2) AS locked_capital_cost
                FROM store_inventory si
                JOIN products p ON p.product_id = si.product_id
                WHERE si.qty_available > 0
                  AND NOT EXISTS (
                      SELECT 1 FROM orders o JOIN order_items oi ON oi.order_id = o.order_id
                      WHERE o.status <> 'CANCELLED' AND oi.product_id = si.product_id
                        AND (%(s)s::DATE IS NULL OR o.order_time::DATE >= %(s)s)
                        AND (%(e)s::DATE IS NULL OR o.order_time::DATE <= %(e)s)
                  )
                ORDER BY locked_capital_cost DESC
            """
            rows, ctx = await fetch_all(sql, params)
            return {"store": ctx.store_name, "mode": mode, "dead_stock_skus": rows}

        if mode in ("category_mix", "daily_trend", "hourly_heatmap"):
            group_expr = {
                "category_mix": "p.category",
                "daily_trend": "o.order_time::DATE",
                "hourly_heatmap": "EXTRACT(HOUR FROM o.order_time)::INT",
            }[mode]
            order_expr = "net_revenue DESC" if mode == "category_mix" else "bucket ASC"
            sql = f"""
                SELECT {group_expr} AS bucket,
                       COUNT(DISTINCT o.order_id) AS valid_orders,
                       SUM(oi.quantity) AS units_sold,
                       ROUND(SUM(oi.quantity * oi.unit_price), 2) AS net_revenue,
                       ROUND(SUM(oi.quantity * (oi.unit_price - p.cost_price)), 2) AS gross_profit
                FROM orders o
                JOIN order_items oi ON oi.order_id = o.order_id
                JOIN products p ON p.product_id = oi.product_id
                WHERE o.status <> 'CANCELLED'
                  AND (%(s)s::DATE IS NULL OR o.order_time::DATE >= %(s)s)
                  AND (%(e)s::DATE IS NULL OR o.order_time::DATE <= %(e)s)
                GROUP BY {group_expr}
                ORDER BY {order_expr}
            """
            rows, ctx = await fetch_all(sql, params)
            return {"store": ctx.store_name, "mode": mode, "breakdown": rows}

        # sku_ranking or abc_pareto (rank_by is strictly validated by Literal above)
        order_col = rank_by if mode == "sku_ranking" else "net_revenue"
        sql = f"""
            WITH sku_sales AS (
                SELECT p.sku, p.product_name, p.category, p.brand,
                       SUM(oi.quantity) AS units_sold,
                       ROUND(SUM(oi.quantity * oi.unit_price), 2) AS net_revenue,
                       ROUND(SUM(oi.quantity * (oi.unit_price - p.cost_price)), 2) AS gross_profit,
                       ROUND(100.0 * SUM(oi.quantity * (oi.unit_price - p.cost_price))
                             / NULLIF(SUM(oi.quantity * oi.unit_price), 0), 2) AS gross_margin_pct
                FROM orders o
                JOIN order_items oi ON oi.order_id = o.order_id
                JOIN products p ON p.product_id = oi.product_id
                WHERE o.status <> 'CANCELLED'
                  AND (%(s)s::DATE IS NULL OR o.order_time::DATE >= %(s)s)
                  AND (%(e)s::DATE IS NULL OR o.order_time::DATE <= %(e)s)
                GROUP BY p.product_id
            ),
            pareto AS (
                SELECT *,
                       ROUND(100.0 * SUM(net_revenue) OVER (ORDER BY net_revenue DESC)
                             / NULLIF(SUM(net_revenue) OVER (), 0), 2) AS cumulative_rev_pct
                FROM sku_sales
            )
            SELECT *,
                   CASE WHEN cumulative_rev_pct <= 80 THEN 'A'
                        WHEN cumulative_rev_pct <= 95 THEN 'B'
                        ELSE 'C' END AS abc_class
            FROM pareto
            ORDER BY {order_col} DESC
            LIMIT %(top_n)s
        """
        rows, ctx = await fetch_all(sql, params)
        return {"store": ctx.store_name, "mode": mode, "items": rows}