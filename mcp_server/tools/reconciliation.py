from __future__ import annotations

from typing import Any
from fastmcp import FastMCP

from mcp_server.database import fetch_all


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    async def run_store_data_reconciliation() -> dict[str, Any]:
        """Run 5 data-hygiene audits: batch-vs-live stock, order totals, snapshot drift, delivery status anomalies, and missing catalog SKUs."""
        sql = """
            WITH batch_sums AS (
                SELECT product_id, SUM(remaining_qty) AS batch_total FROM inventory_batches GROUP BY product_id
            ),
            latest_snaps AS (
                SELECT DISTINCT ON (product_id) product_id, qty_available AS snap_qty
                FROM inventory_minute_snapshots ORDER BY product_id, snapshot_time DESC
            ),
            order_line_sums AS (
                SELECT order_id, SUM(quantity * unit_price) AS line_total FROM order_items GROUP BY order_id
            )
            SELECT 'BATCH_VS_LIVE_STOCK' AS check_name, p.sku AS entity_ref,
                   si.qty_available::NUMERIC AS expected_val, COALESCE(bs.batch_total, 0)::NUMERIC AS actual_val,
                   (si.qty_available - COALESCE(bs.batch_total, 0))::NUMERIC AS variance
            FROM store_inventory si
            JOIN products p ON p.product_id = si.product_id
            LEFT JOIN batch_sums bs ON bs.product_id = si.product_id
            WHERE si.qty_available <> COALESCE(bs.batch_total, 0)
            UNION ALL
            SELECT 'ORDER_TOTAL_MISMATCH', 'ORDER#' || o.order_id, o.total_amount, COALESCE(ols.line_total, 0),
                   (o.total_amount - COALESCE(ols.line_total, 0))
            FROM orders o LEFT JOIN order_line_sums ols ON ols.order_id = o.order_id
            WHERE o.total_amount <> COALESCE(ols.line_total, 0)
            UNION ALL
            SELECT 'SNAPSHOT_VS_LIVE_DRIFT', p.sku, si.qty_available::NUMERIC, ls.snap_qty::NUMERIC,
                   (si.qty_available - ls.snap_qty)::NUMERIC
            FROM latest_snaps ls
            JOIN store_inventory si ON si.product_id = ls.product_id
            JOIN products p ON p.product_id = ls.product_id
            WHERE si.qty_available <> ls.snap_qty
            UNION ALL
            SELECT 'STATUS_DELIVERY_ANOMALY', 'ORDER#' || o.order_id || ' (' || o.status || ')', NULL, o.delivery_minutes::NUMERIC, NULL
            FROM orders o
            WHERE (o.status = 'DELIVERED' AND o.delivery_minutes IS NULL)
               OR (o.status = 'CANCELLED' AND o.delivery_minutes IS NOT NULL)
            UNION ALL
            SELECT 'MISSING_CATALOG_SKU', p.sku, 1, 0, -1
            FROM products p WHERE NOT EXISTS (SELECT 1 FROM store_inventory si WHERE si.product_id = p.product_id)
            LIMIT 100
        """
        rows, ctx = await fetch_all(sql)
        return {"store": ctx.store_name, "discrepancy_count": len(rows), "discrepancies": rows}