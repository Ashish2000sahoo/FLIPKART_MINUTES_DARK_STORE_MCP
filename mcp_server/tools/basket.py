from __future__ import annotations

from typing import Annotated, Any, Literal
from fastmcp import FastMCP
from pydantic import Field

from mcp_server.database import fetch_all


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    async def get_basket_and_affinity_metrics(
        mode: Annotated[
            Literal["basket_economics", "bought_together", "anchor_penetration"],
            Field(description="AOV & value tiers, co-purchased product pairs, or top anchor SKUs by order penetration."),
        ] = "basket_economics",
        min_pair_count: Annotated[int, Field(ge=1, le=50)] = 2,
        top_n: Annotated[int, Field(ge=1, le=30)] = 15,
    ) -> dict[str, Any]:
        """Analyze AOV, median basket size, order value tiers, shelf-slotting product pairs, and basket penetration."""
        if mode == "bought_together":
            sql = """
                SELECT p1.product_name AS product_a, p2.product_name AS product_b, COUNT(*) AS co_occurrence_orders
                FROM orders o
                JOIN order_items a ON a.order_id = o.order_id
                JOIN order_items b ON b.order_id = o.order_id AND a.product_id < b.product_id
                JOIN products p1 ON p1.product_id = a.product_id
                JOIN products p2 ON p2.product_id = b.product_id
                WHERE o.status <> 'CANCELLED'
                GROUP BY p1.product_name, p2.product_name
                HAVING COUNT(*) >= %(min_cnt)s
                ORDER BY co_occurrence_orders DESC
                LIMIT %(top_n)s
            """
            rows, ctx = await fetch_all(sql, {"min_cnt": min_pair_count, "top_n": top_n})
            return {"store": ctx.store_name, "mode": mode, "pairs": rows}

        if mode == "anchor_penetration":
            sql = """
                WITH tot AS (SELECT COUNT(*) AS n FROM orders WHERE status <> 'CANCELLED')
                SELECT p.sku, p.product_name, p.category,
                       COUNT(DISTINCT o.order_id) AS orders_containing_sku,
                       ROUND(100.0 * COUNT(DISTINCT o.order_id) / NULLIF((SELECT n FROM tot), 0), 2) AS basket_penetration_pct
                FROM orders o
                JOIN order_items oi ON oi.order_id = o.order_id
                JOIN products p ON p.product_id = oi.product_id
                WHERE o.status <> 'CANCELLED'
                GROUP BY p.product_id
                ORDER BY orders_containing_sku DESC
                LIMIT %(top_n)s
            """
            rows, ctx = await fetch_all(sql, {"top_n": top_n})
            return {"store": ctx.store_name, "mode": mode, "anchors": rows}

        sql = """
            WITH baskets AS (
                SELECT o.order_id, o.total_amount, SUM(oi.quantity) AS total_units, COUNT(DISTINCT oi.product_id) AS distinct_skus
                FROM orders o
                JOIN order_items oi ON oi.order_id = o.order_id
                WHERE o.status <> 'CANCELLED'
                GROUP BY o.order_id
            )
            SELECT COUNT(*) AS valid_orders,
                   ROUND(AVG(total_amount), 2) AS avg_order_value,
                   ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY total_amount)::NUMERIC, 2) AS median_order_value,
                   ROUND(AVG(total_units), 2) AS avg_units_per_basket,
                   ROUND(AVG(distinct_skus), 2) AS avg_distinct_skus,
                   ROUND(100.0 * COUNT(*) FILTER (WHERE distinct_skus = 1) / NULLIF(COUNT(*), 0), 2) AS single_sku_order_pct,
                   COUNT(*) FILTER (WHERE total_amount < 100) AS tier_under_100,
                   COUNT(*) FILTER (WHERE total_amount >= 100 AND total_amount < 300) AS tier_100_to_299,
                   COUNT(*) FILTER (WHERE total_amount >= 300 AND total_amount < 500) AS tier_300_to_499,
                   COUNT(*) FILTER (WHERE total_amount >= 500) AS tier_500_plus
            FROM baskets
        """
        rows, ctx = await fetch_all(sql)
        return {"store": ctx.store_name, "mode": mode, "economics": rows[0] if rows else {}}