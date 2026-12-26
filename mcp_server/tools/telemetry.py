from __future__ import annotations

from typing import Annotated, Any, Literal
from fastmcp import FastMCP
from pydantic import Field

from mcp_server.database import fetch_all


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    async def get_realtime_burn_rate_forecast(
        mode: Annotated[
            Literal["mts_forecast", "depletion_curve", "peak_order_minutes"],
            Field(description="mts_forecast = burn rate & minutes-to-stockout; depletion_curve = per-minute trend; peak_order_minutes = busiest 1-min order bursts."),
        ] = "mts_forecast",
        window_minutes: Annotated[int, Field(ge=5, le=120)] = 15,
        product_search: Annotated[str | None, Field(description="Optional product name or SKU")] = None,
        top_n: Annotated[int, Field(ge=1, le=50)] = 10,
    ) -> dict[str, Any]:
        """Compute per-minute sales velocity, minutes-to-stockout forecasts, depletion curves, and peak 1-minute store bursts."""
        if mode == "peak_order_minutes":
            sql = """
                SELECT date_trunc('minute', o.order_time) AS minute_bucket,
                       COUNT(DISTINCT o.order_id) AS order_count,
                       SUM(oi.quantity) AS total_units_sold,
                       ROUND(SUM(oi.quantity * oi.unit_price), 2) AS minute_revenue
                FROM orders o
                JOIN order_items oi ON oi.order_id = o.order_id
                WHERE o.status <> 'CANCELLED'
                GROUP BY date_trunc('minute', o.order_time)
                ORDER BY order_count DESC, total_units_sold DESC
                LIMIT %(top_n)s
            """
            rows, ctx = await fetch_all(sql, {"top_n": top_n})
            return {"store": ctx.store_name, "mode": mode, "peaks": rows}

        if mode == "depletion_curve":
            sql = """
                SELECT p.sku, p.product_name, ims.snapshot_time, ims.qty_available, ims.units_sold_last_minute
                FROM inventory_minute_snapshots ims
                JOIN products p ON p.product_id = ims.product_id
                WHERE (%(q)s::TEXT IS NULL OR p.sku ILIKE '%%' || %(q)s || '%%' OR p.product_name ILIKE '%%' || %(q)s || '%%')
                ORDER BY p.product_name, ims.snapshot_time ASC
                LIMIT 200
            """
            rows, ctx = await fetch_all(sql, {"q": product_search})
            return {"store": ctx.store_name, "mode": mode, "points": rows}

        sql = """
            WITH anchor AS (SELECT MAX(snapshot_time) AS latest_ts FROM inventory_minute_snapshots),
            windowed AS (
                SELECT ims.product_id, ims.snapshot_time, ims.qty_available, ims.units_sold_last_minute,
                       ROW_NUMBER() OVER (PARTITION BY ims.product_id ORDER BY ims.snapshot_time DESC) AS rn
                FROM inventory_minute_snapshots ims
                CROSS JOIN anchor a
                WHERE ims.snapshot_time > a.latest_ts - make_interval(mins => %(win)s)
            ),
            stats AS (
                SELECT product_id,
                       MAX(qty_available) FILTER (WHERE rn = 1) AS latest_snapshot_qty,
                       MAX(snapshot_time) AS latest_snapshot_time,
                       SUM(units_sold_last_minute) AS total_units_sold_window,
                       ROUND(AVG(units_sold_last_minute), 3) AS avg_burn_per_min,
                       MAX(units_sold_last_minute) AS peak_units_in_1min,
                       COUNT(*) FILTER (WHERE units_sold_last_minute = 0) AS zero_sale_minutes
                FROM windowed
                GROUP BY product_id
            )
            SELECT p.sku, p.product_name, p.category, s.latest_snapshot_time, s.latest_snapshot_qty,
                   si.reorder_level, s.total_units_sold_window, s.avg_burn_per_min,
                   s.peak_units_in_1min, s.zero_sale_minutes,
                   ROUND(s.latest_snapshot_qty / NULLIF(s.avg_burn_per_min, 0), 1) AS est_minutes_to_stockout,
                   GREATEST(0, ROUND((s.latest_snapshot_qty - si.reorder_level) / NULLIF(s.avg_burn_per_min, 0), 1)) AS est_minutes_to_reorder
            FROM stats s
            JOIN products p ON p.product_id = s.product_id
            JOIN store_inventory si ON si.product_id = s.product_id
            WHERE (%(q)s::TEXT IS NULL OR p.sku ILIKE '%%' || %(q)s || '%%' OR p.product_name ILIKE '%%' || %(q)s || '%%')
            ORDER BY est_minutes_to_stockout ASC NULLS LAST
        """
        rows, ctx = await fetch_all(sql, {"win": window_minutes, "q": product_search})
        return {"store": ctx.store_name, "window_minutes": window_minutes, "tracked_skus": rows}