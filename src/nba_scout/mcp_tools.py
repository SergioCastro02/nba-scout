"""Load the stats tools from a running MCP server (e.g. nba-mcp-server).

When `NBA_SCOUT_MCP_SERVER_URL` is set, the stats agent uses the tools that server
exposes instead of the local `nba_api` wrappers. The MCP adapters return async-only
tools, but the graph runs synchronously, so each tool is wrapped with a sync `func`.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from langchain_core.tools import BaseTool, StructuredTool

log = logging.getLogger(__name__)

_SERVER_NAME = "nba"


def _content_to_text(result: Any) -> str:
    """MCP tools return a list of content blocks; collapse them to plain text."""
    if isinstance(result, str):
        return result
    if isinstance(result, list):
        parts = [
            block.get("text", "") if isinstance(block, dict) else str(block) for block in result
        ]
        return "\n".join(p for p in parts if p)
    return str(result)


def _to_sync_tool(tool: BaseTool) -> StructuredTool:
    def run(**kwargs: Any) -> str:
        return _content_to_text(asyncio.run(tool.ainvoke(kwargs)))

    return StructuredTool(
        name=tool.name,
        description=tool.description,
        args_schema=tool.args_schema,
        func=run,
    )


async def _fetch_tools(connection: dict[str, Any]) -> list[BaseTool]:
    from langchain_mcp_adapters.client import MultiServerMCPClient

    client = MultiServerMCPClient({_SERVER_NAME: connection})
    return await client.get_tools()


def load_tools_from_connection(connection: dict[str, Any]) -> list[BaseTool]:
    """Return an MCP server's tools as sync LangChain tools (any adapter transport)."""
    return [_to_sync_tool(t) for t in asyncio.run(_fetch_tools(connection))]


def load_mcp_tools(url: str, transport: str = "streamable_http") -> list[BaseTool]:
    """Connect to a remote MCP server by URL."""
    return load_tools_from_connection({"url": url, "transport": transport})
