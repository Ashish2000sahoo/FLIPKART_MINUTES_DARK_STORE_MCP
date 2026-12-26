from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal
from fastmcp import FastMCP
from pydantic import Field

from mcp_server.database import fetch_all


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    async def get_batch_expiry_and_fefo(
        mode: Annotated[
            Literal["expiring_soon", "expired_writeoff", "fefo_picking", "multi_batch", "stagnant", "inwarding_audit"],
            Field(description="Batch expiry, spoilage risk, FEFO order, or supplier inwarding quality check."),
        ] = "expiring_soon",
        days_ahead: Annotated[int, Field(ge=0, le=365, description="Days window for expiring_soon mode")] = 3,
        category: Annotated[str | None, Field(description="Optional category filter")] = None,
        product_search: Annotated[str | None, Field(description="Optional SKU or product name search")] = None,
        as_of_date: Annotated[str | None, Field(description="Reference date YYYY-MM-DD (defaults to latest store date if omitted)")] = None,
    ) -> dict[str, Any]:
        """Track perishable batches, expiry financial exposure, FEFO picking sequence, and short-shelf-life deliveries."""
        if as_of_date:
            date.fromisoformat(as_of_date)

        sql = """
            WITH ref AS (
                SELECT COALESCE(%(as_of)s::DATE, (SELECT MAX(last_updated)::DATE FROM store_inventory), CURRENT_DATE) AS d
            ),
            bm AS (
                SELECT b.batch_no, p.sku, p.product_name, p.category, s.supplier_name,
                       b.received_qty, b.remaining_qty, b.mfg_date, b.expiry_date, b.received_at, p.shelf_life_days,
                       (b.expiry_date - r.d) AS days_left,
                       ROUND(b.remaining_qty * p.cost_price, 2) AS cost_at_risk,
                       ROUND(b.remaining_qty * p.mrp, 2) AS mrp_at_risk,
                       ROUND(100.0 * (b.received_qty - b.remaining_qty) / NULLIF(b.received_qty, 0), 2) AS sell_through_pct,
                       ROUND(100.0 * (b.expiry_date - b.received_at::DATE) / NULLIF(p.shelf_life_days, 0), 2) AS inward_shelf_life_pct,
                       COUNT(*) OVER (PARTITION BY b.product_id) AS active_batch_count,
                       ROW_NUMBER() OVER (PARTITION BY b.product_id ORDER BY b.expiry_date ASC, b.received_at ASC) AS fefo_pick_rank
                FROM inventory_batches b
                CROSS JOIN ref r
                JOIN products p ON p.product_id = b.product_id
                JOIN suppliers s ON s.supplier_id = p.supplier_id
                WHERE b.remaining_qty > 0
                  AND (%(cat)s::TEXT IS NULL OR LOWER(p.category) = LOWER(%(cat)s))
                  AND (%(q)s::TEXT IS NULL OR p.sku ILIKE '%%' || %(q)s || '%%' OR p.product_name ILIKE '%%' || %(q)s || '%%')
            )
            SELECT * FROM bm
            WHERE (%(mode)s = 'expiring_soon' AND days_left BETWEEN 0 AND %(days)s)
               OR (%(mode)s = 'expired_writeoff' AND days_left < 0)
               OR (%(mode)s = 'fefo_picking')
               OR (%(mode)s = 'multi_batch' AND active_batch_count > 1)
               OR (%(mode)s = 'stagnant' AND remaining_qty = received_qty)
               OR (%(mode)s = 'inwarding_audit' AND inward_shelf_life_pct < 50.0)
            ORDER BY days_left ASC, product_name, fefo_pick_rank
            LIMIT 100
        """
        rows, ctx = await fetch_all(
            sql,
            {"as_of": as_of_date, "cat": category, "q": product_search, "mode": mode, "days": days_ahead},
        )
        total_cost_risk = round(sum(float(r["cost_at_risk"] or 0) for r in rows), 2)
        return {
            "store": ctx.store_name,
            "mode": mode,
            "batch_count": len(rows),
            "total_cost_at_risk_inr": total_cost_risk,
            "batches": rows,
        }