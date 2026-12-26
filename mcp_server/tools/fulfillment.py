from __future__ import annotations

from typing import Annotated, Any, Literal
from fastmcp import FastMCP
from pydantic import Field

from mcp_server.database import fetch_all


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    async def get_fulfillment_sla_and_cancellations(
        mode: Annotated[
            Literal["sla_summary", "hourly_sla", "stuck_orders", "cancellation_oos_audit"],
            Field(description="Delivery SLA summary, hourly latency breakdown, active stuck orders, or OOS cancellation audit."),
        ] = "sla_summary",
        sla_target_mins: Annotated[int, Field(ge=5, le=60)] = 15,
    ) -> dict[str, Any]:
        """Monitor order status funnel, 10m/15m SLA compliance, P50/P90/P95 delivery latency, and OOS-linked cancellations."""
        if mode == "hourly_sla":
            sql = """
                SELECT EXTRACT(HOUR FROM order_time)::INT AS order_hour,
                       COUNT(*) FILTER (WHERE status = 'DELIVERED') AS delivered_orders,
                       COUNT(*) FILTER (WHERE status = 'CANCELLED') AS cancelled_orders,
                       ROUND(AVG(delivery_minutes) FILTER (WHERE status = 'DELIVERED'), 2) AS avg_delivery_mins,
                       ROUND((PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY delivery_minutes)
                              FILTER (WHERE status = 'DELIVERED'))::NUMERIC, 2) AS p90_delivery_mins
                FROM orders
                GROUP BY order_hour
                ORDER BY order_hour
            """
            rows, ctx = await fetch_all(sql)
            return {"store": ctx.store_name, "mode": mode, "hourly": rows}

        if mode == "stuck_orders":
            sql = """
                SELECT order_id, order_time, status, total_amount
                FROM orders
                WHERE status IN ('PACKED', 'OUT_FOR_DELIVERY')
                ORDER BY order_time ASC
            """
            rows, ctx = await fetch_all(sql)
            return {"store": ctx.store_name, "mode": mode, "active_orders": rows}

        if mode == "cancellation_oos_audit":
            sql = """
                SELECT p.sku, p.product_name, p.category,
                       COUNT(DISTINCT o.order_id) AS cancelled_order_hits,
                       SUM(oi.quantity) AS cancelled_units,
                       si.qty_available AS current_live_qty, si.reorder_level
                FROM orders o
                JOIN order_items oi ON oi.order_id = o.order_id
                JOIN products p ON p.product_id = oi.product_id
                JOIN store_inventory si ON si.product_id = oi.product_id AND si.store_id = o.store_id
                WHERE o.status = 'CANCELLED'
                GROUP BY p.sku, p.product_name, p.category, si.qty_available, si.reorder_level
                ORDER BY cancelled_order_hits DESC, si.qty_available ASC
            """
            rows, ctx = await fetch_all(sql)
            return {"store": ctx.store_name, "mode": mode, "cancelled_skus": rows}

        sql = """
            SELECT COUNT(*) AS total_orders,
                   COUNT(*) FILTER (WHERE status = 'DELIVERED') AS delivered_orders,
                   COUNT(*) FILTER (WHERE status = 'CANCELLED') AS cancelled_orders,
                   COUNT(*) FILTER (WHERE status IN ('PACKED', 'OUT_FOR_DELIVERY')) AS in_flight_orders,
                   ROUND(100.0 * COUNT(*) FILTER (WHERE status = 'CANCELLED') / NULLIF(COUNT(*), 0), 2) AS cancellation_rate_pct,
                   ROUND(COALESCE(SUM(total_amount) FILTER (WHERE status = 'CANCELLED'), 0), 2) AS lost_revenue_cancelled,
                   ROUND(AVG(delivery_minutes) FILTER (WHERE status = 'DELIVERED'), 2) AS avg_delivery_mins,
                   ROUND((PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY delivery_minutes) FILTER (WHERE status = 'DELIVERED'))::NUMERIC, 2) AS p50_delivery_mins,
                   ROUND((PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY delivery_minutes) FILTER (WHERE status = 'DELIVERED'))::NUMERIC, 2) AS p90_delivery_mins,
                   ROUND((PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY delivery_minutes) FILTER (WHERE status = 'DELIVERED'))::NUMERIC, 2) AS p95_delivery_mins,
                   ROUND(100.0 * COUNT(*) FILTER (WHERE status = 'DELIVERED' AND delivery_minutes <= 10)
                         / NULLIF(COUNT(*) FILTER (WHERE status = 'DELIVERED'), 0), 2) AS sla_10m_pct,
                   ROUND(100.0 * COUNT(*) FILTER (WHERE status = 'DELIVERED' AND delivery_minutes <= %(target)s)
                         / NULLIF(COUNT(*) FILTER (WHERE status = 'DELIVERED'), 0), 2) AS sla_target_pct
            FROM orders
        """
        rows, ctx = await fetch_all(sql, {"target": sla_target_mins})
        return {"store": ctx.store_name, "sla_target_mins": sla_target_mins, "metrics": rows[0] if rows else {}}