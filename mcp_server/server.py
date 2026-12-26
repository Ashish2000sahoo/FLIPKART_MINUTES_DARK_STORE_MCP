# mcp_server/server.py
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastmcp import FastMCP

from mcp_server.database import close_pool, init_pool
from mcp_server.semantic_catalog import register_resources
from mcp_server.tools import register_all_tools


@asynccontextmanager
async def lifespan(_: FastMCP) -> AsyncIterator[None]:
    await init_pool()
    try:
        yield
    finally:
        await close_pool()


def create_mcp_server() -> FastMCP:
    mcp = FastMCP("FlipkartMinutesAnalytics", lifespan=lifespan)
    register_resources(mcp)
    register_all_tools(mcp)
    return mcp