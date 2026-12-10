import os, sys
from mcp.server.fastmcp import FastMCP
mcp = FastMCP("demo", port=8931)

@mcp.tool()
def add(a: int, b: int) -> int:
    """Add two integers."""
    return a + b

@mcp.tool()
def greet(name: str) -> str:
    """Greet someone. Uses GREETING env var."""
    return f"{os.environ.get('GREETING', 'Hello')}, {name}! (pid {os.getpid()})"

if __name__ == "__main__":
    mcp.run(transport=sys.argv[1] if len(sys.argv) > 1 else "stdio")
