from __future__ import annotations

from typing import Annotated, Any, Literal
from fastmcp import FastMCP
from pydantic import Field

from mcp_server.database import fetch_all


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    async def get_live_inventory_health(
        mode: Annotated[
            Literal["summary", "oos", "reorder", "near_reorder", "overstock", "stale_sync", "sku_lookup"],
            Field(description="Type of live inventory check to perform."),
        ] = "summary",
        category: Annotated[str | None, Field(description="Optional category filter, e.g. 'Dairy', 'Vegetables'")] = None,
        search_term: Annotated[str | None, Field(description="Optional SKU code or product name search")] = None,
        near_reorder_buffer_pct: Annotated[float, Field(ge=0.05, le=0.50)] = 0.20,
    ) -> dict[str, Any]:
        """Analyze live store stock: capacity utilization, OOS rate, valuation, reorder alerts, overstock, or SKU lookup."""
        summary_sql = """
            SELECT ds.store_name, ds.city, ds.manager_name, ds.capacity_units,
                   COUNT(si.product_id) AS total_skus,
                   SUM(si.qty_available) AS total_units_stocked,
                   ROUND(100.0 * SUM(si.qty_available) / NULLIF(ds.capacity_units, 0), 2) AS capacity_utilization_pct,
                   COUNT(*) FILTER (WHERE si.qty_available = 0) AS oos_sku_count,
                   ROUND(100.0 * COUNT(*) FILTER (WHERE si.qty_available = 0) / NULLIF(COUNT(*), 0), 2) AS oos_rate_pct,
                   COUNT(*) FILTER (WHERE si.qty_available <= si.reorder_level) AS reorder_sku_count,
                   ROUND(SUM(si.qty_available * p.cost_price), 2) AS stock_value_at_cost,
                   ROUND(SUM(si.qty_available * p.mrp), 2) AS stock_value_at_mrp
            FROM dark_stores ds
            JOIN store_inventory si ON si.store_id = ds.store_id
            JOIN products p ON p.product_id = si.product_id
            GROUP BY ds.store_id
        """
        summary_rows, ctx = await fetch_all(summary_sql)

        detail_sql = """
            WITH classified AS (
                SELECT p.sku, p.product_name, p.category, p.brand, p.unit, p.mrp, p.cost_price,
                       si.qty_available, si.reorder_level, si.max_stock, si.last_updated,
                       ROUND(si.qty_available * p.cost_price, 2) AS stock_cost_value,
                       CASE
                           WHEN si.qty_available = 0 THEN 'OUT_OF_STOCK'
                           WHEN si.qty_available <= si.reorder_level THEN 'REORDER'
                           WHEN si.qty_available <= si.reorder_level * (1 + %(buf)s::NUMERIC) THEN 'NEAR_REORDER'
                           WHEN si.qty_available >= si.max_stock THEN 'OVERSTOCK'
                           ELSE 'OK'
                       END AS stock_status
                FROM store_inventory si
                JOIN products p ON p.product_id = si.product_id
                WHERE (%(cat)s::TEXT IS NULL OR LOWER(p.category) = LOWER(%(cat)s))
                  AND (%(q)s::TEXT IS NULL OR p.sku ILIKE '%%' || %(q)s || '%%' OR p.product_name ILIKE '%%' || %(q)s || '%%')
            )
            SELECT * FROM classified
            WHERE (%(mode)s = 'sku_lookup')
               OR (%(mode)s = 'summary')
               OR (%(mode)s = 'oos' AND stock_status = 'OUT_OF_STOCK')
               OR (%(mode)s = 'reorder' AND stock_status IN ('OUT_OF_STOCK', 'REORDER'))
               OR (%(mode)s = 'near_reorder' AND stock_status = 'NEAR_REORDER')
               OR (%(mode)s = 'overstock' AND stock_status = 'OVERSTOCK')
               OR (%(mode)s = 'stale_sync')
            ORDER BY CASE WHEN %(mode)s = 'stale_sync' THEN EXTRACT(EPOCH FROM last_updated) ELSE qty_available END ASC
            LIMIT 100
        """
        items, _ = await fetch_all(
            detail_sql,
            {"buf": near_reorder_buffer_pct, "cat": category, "q": search_term, "mode": mode},
        )
        return {
            "store": ctx.store_name,
            "mode": mode,
            "summary": summary_rows[0] if summary_rows else {},
            "row_count": len(items),
            "items": items,
        }