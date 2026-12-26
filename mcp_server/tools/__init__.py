from __future__ import annotations

from fastmcp import FastMCP

from mcp_server.tools import (
    adhoc_sql,
    basket,
    briefing,
    expiry,
    fulfillment,
    inventory,
    reconciliation,
    replenishment,
    sales,
    telemetry,
)


def register_all_tools(mcp: FastMCP) -> None:
    for module in (
        inventory,
        expiry,
        telemetry,
        replenishment,
        sales,
        basket,
        fulfillment,
        reconciliation,
        briefing,
        adhoc_sql,
    ):
        module.register(mcp)