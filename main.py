# main.py — FastMCP Server Entrypoint
from __future__ import annotations

import asyncio
import logging
import sys

from mcp_server.config import settings
from mcp_server.server import create_mcp_server

logging.basicConfig(
    stream=sys.stderr,
    level=settings.log_level.upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

mcp = create_mcp_server()

if __name__ == "__main__":
    # psycopg async requires SelectorEventLoop on Windows.
    # loop_factory replaces deprecated asyncio.set_event_loop_policy() (Python 3.14+).
    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    asyncio.run(
        mcp.run_async(
            transport=settings.mcp_transport,  # "http" (Streamable HTTP) at /mcp
            host=settings.mcp_host,
            port=settings.mcp_port,
        ),
        loop_factory=loop_factory,
    )