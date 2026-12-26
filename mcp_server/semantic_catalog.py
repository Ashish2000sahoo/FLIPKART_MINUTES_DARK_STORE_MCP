from __future__ import annotations

import json
from fastmcp import FastMCP

SEMANTIC_CATALOG = {
    "domain": "Flipkart Minutes Dark-Store Inventory & Supply Chain (PostgreSQL)",
    "currency": "INR",
    "tenant_isolation": (
        "All tools and SQL queries are automatically filtered by PostgreSQL Row-Level Security (RLS) "
        "to the authenticated manager's store only. Cross-store comparison is forbidden."
    ),
    "canonical_metrics": {
        "net_revenue": "SUM(order_items.quantity * order_items.unit_price) WHERE orders.status <> 'CANCELLED'",
        "gross_profit": "SUM(order_items.quantity * (order_items.unit_price - products.cost_price)) WHERE orders.status <> 'CANCELLED'",
        "default_sla_minutes": 15,
        "v_sales_per_minute_warning": "v_sales_per_minute includes CANCELLED orders; prefer orders + order_items filtered by status <> 'CANCELLED'.",
    },
    "non_existent_entities_do_not_hallucinate": [
        "customers / customer_id / repeat buyers",
        "delivery riders / pickers / employee performance",
        "returns / refunds / damaged item logs",
        "in-transit purchase orders / pending shipments",
        "coupons / promo codes (only unit_price vs mrp comparison exists)",
    ],
    "tables": [
        "dark_stores", "suppliers", "products", "store_inventory",
        "inventory_batches", "orders", "order_items", "inventory_minute_snapshots",
    ],
    "views": [
        "v_live_stock", "v_daily_product_sales", "v_sales_per_minute", "v_expiring_soon",
    ],
}


def register_resources(mcp: FastMCP) -> None:
    @mcp.resource("schema://semantic_catalog", mime_type="application/json")
    def semantic_catalog() -> str:
        """Canonical KPI definitions, RLS scope rules, and non-existent entity boundaries."""
        return json.dumps(SEMANTIC_CATALOG, indent=2)