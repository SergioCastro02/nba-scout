"""A tiny stdio MCP server used to test the MCP tool loader (no network)."""

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("tiny")


@mcp.tool()
def add(a: int, b: int) -> int:
    """Add two integers."""
    return a + b


@mcp.tool()
def shout(text: str) -> str:
    """Upper-case some text."""
    return text.upper()


if __name__ == "__main__":
    mcp.run(transport="stdio")
