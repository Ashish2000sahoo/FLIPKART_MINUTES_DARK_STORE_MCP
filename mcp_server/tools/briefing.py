from __future__ import annotations

from typing import Annotated, Any, Literal
from fastmcp import FastMCP
from pydantic import Field

from mcp_server.database import fetch_all


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    async def get_executive_store_briefing(
        briefing_type: Annotated[
            Literal["shift_handover", "eod_pulse", "emergency_radar"],
            Field(description="Type of consolidated store briefing."),
        ] = "shift_handover",
    ) -> dict[str, Any]:
        """Generate a consolidated store briefing covering stockouts, 48h expiry exposure, daily revenue, cancellations, and SLA."""
        sql = """
            WITH ref AS (SELECT COALESCE((SELECT MAX(order_time)::DATE FROM orders), CURRENT_DATE) AS d),
            inv AS (
                SELECT COUNT(*) FILTER (WHERE qty_available = 0) AS oos_skus,
                       COUNT(*) FILTER (WHERE qty_available <= reorder_level) AS reorder_skus,
                       SUM(qty_available) AS total_units
                FROM store_inventory
            ),
            exp AS (
                SELECT COUNT(*) AS expiring_batches_48h,
                       ROUND(COALESCE(SUM(b.remaining_qty * p.cost_price), 0), 2) AS expiry_cost_risk_48h
                FROM inventory_batches b CROSS JOIN ref r
                JOIN products p ON p.product_id = b.product_id
                WHERE b.remaining_qty > 0 AND b.expiry_date <= r.d + 2
            ),
            sls AS (
                SELECT COUNT(*) FILTER (WHERE status <> 'CANCELLED') AS valid_orders,
                       COUNT(*) FILTER (WHERE status = 'CANCELLED') AS cancelled_orders,
                       COUNT(*) FILTER (WHERE status IN ('PACKED', 'OUT_FOR_DELIVERY')) AS active_in_flight,
                       ROUND(COALESCE(SUM(total_amount) FILTER (WHERE status <> 'CANCELLED'), 0), 2) AS net_revenue,
                       ROUND(AVG(delivery_minutes) FILTER (WHERE status = 'DELIVERED'), 2) AS avg_delivery_mins,
                       ROUND(100.0 * COUNT(*) FILTER (WHERE status = 'DELIVERED' AND delivery_minutes <= 15)
                             / NULLIF(COUNT(*) FILTER (WHERE status = 'DELIVERED'), 0), 2) AS sla_15m_pct
                FROM orders o CROSS JOIN ref r
                WHERE o.order_time::DATE = r.d
            )
            SELECT json_build_object(
                'briefing_date', (SELECT d FROM ref),
                'inventory', (SELECT row_to_json(inv) FROM inv),
                'expiry_48h', (SELECT row_to_json(exp) FROM exp),
                'day_sales_sla', (SELECT row_to_json(sls) FROM sls)
            ) AS briefing
        """
        rows, ctx = await fetch_all(sql)
        return {
            "store": ctx.store_name,
            "manager": ctx.manager_name,
            "briefing_type": briefing_type,
            "data": rows[0]["briefing"] if rows else {},
        }