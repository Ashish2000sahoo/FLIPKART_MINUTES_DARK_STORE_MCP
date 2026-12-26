from __future__ import annotations

from typing import Annotated, Any, Literal
from fastmcp import FastMCP
from pydantic import Field

from mcp_server.database import fetch_all


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    async def get_replenishment_and_supplier_risk(
        mode: Annotated[
            Literal["po_draft", "doi_and_leadtime_risk", "supplier_scorecard", "reorder_calibration"],
            Field(description="Replenishment PO draft, Days-of-Inventory lead-time risk, supplier scorecard, or safety-stock check."),
        ] = "po_draft",
        lookback_days: Annotated[int, Field(ge=1, le=90)] = 7,
        min_reliability: Annotated[float, Field(ge=0.0, le=1.0)] = 0.90,
    ) -> dict[str, Any]:
        """Generate supplier-grouped restock POs, Days of Inventory (DOI), lead-time stockout risks, and supplier reliability exposure."""
        sql = """
            WITH anchor AS (SELECT COALESCE(MAX(order_time)::DATE, CURRENT_DATE) AS max_date FROM orders),
            velocity AS (
                SELECT oi.product_id,
                       SUM(oi.quantity) AS units_sold_period,
                       ROUND(SUM(oi.quantity)::NUMERIC / NULLIF(%(days)s, 0), 3) AS avg_daily_units,
                       ROUND(SUM(oi.quantity * oi.unit_price), 2) AS revenue_period,
                       ROUND(SUM(oi.quantity * (oi.unit_price - p.cost_price)), 2) AS gross_profit_period
                FROM orders o
                CROSS JOIN anchor a
                JOIN order_items oi ON oi.order_id = o.order_id
                JOIN products p ON p.product_id = oi.product_id
                WHERE o.status <> 'CANCELLED' AND o.order_time::DATE > a.max_date - %(days)s
                GROUP BY oi.product_id
            ),
            rep AS (
                SELECT sup.supplier_name, sup.city AS supplier_city, ds.city AS store_city,
                       (sup.city <> ds.city) AS is_outstation_supplier,
                       sup.lead_time_hours, sup.reliability_score,
                       p.sku, p.product_name, p.category, p.cost_price,
                       si.qty_available, si.reorder_level, si.max_stock,
                       GREATEST(0, si.max_stock - si.qty_available) AS suggested_order_qty,
                       ROUND(GREATEST(0, si.max_stock - si.qty_available) * p.cost_price, 2) AS po_cost_inr,
                       COALESCE(v.avg_daily_units, 0) AS avg_daily_units,
                       ROUND(si.qty_available / NULLIF(v.avg_daily_units, 0), 2) AS days_of_inventory,
                       ROUND((si.qty_available / NULLIF(v.avg_daily_units, 0)) * 24.0, 1) AS hours_of_cover,
                       ROUND(COALESCE(v.avg_daily_units, 0) * (sup.lead_time_hours / 24.0), 1) AS lead_time_demand_units,
                       COALESCE(v.revenue_period, 0) AS revenue_period
                FROM store_inventory si
                JOIN dark_stores ds ON ds.store_id = si.store_id
                JOIN products p ON p.product_id = si.product_id
                JOIN suppliers sup ON sup.supplier_id = p.supplier_id
                LEFT JOIN velocity v ON v.product_id = si.product_id
            )
            SELECT *,
                   (hours_of_cover IS NOT NULL AND hours_of_cover < lead_time_hours) AS stockout_before_delivery_risk,
                   (reorder_level < lead_time_demand_units) AS reorder_level_under_calibrated
            FROM rep
            WHERE (%(mode)s = 'po_draft' AND qty_available <= reorder_level)
               OR (%(mode)s = 'doi_and_leadtime_risk' AND (hours_of_cover < lead_time_hours OR reliability_score < %(min_rel)s))
               OR (%(mode)s = 'reorder_calibration' AND reorder_level < lead_time_demand_units)
               OR (%(mode)s = 'supplier_scorecard')
            ORDER BY supplier_name, hours_of_cover ASC NULLS LAST
            LIMIT 100
        """
        rows, ctx = await fetch_all(sql, {"days": lookback_days, "mode": mode, "min_rel": min_reliability})
        total_po_cost = round(sum(float(r["po_cost_inr"] or 0) for r in rows), 2)
        return {
            "store": ctx.store_name,
            "mode": mode,
            "item_count": len(rows),
            "total_po_cost_inr": total_po_cost if mode == "po_draft" else None,
            "records": rows,
        }