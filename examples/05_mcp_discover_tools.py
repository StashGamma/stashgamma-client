"""05 - MCP discovery: what can an agent do here? Works without a key, even on the live server.

    python examples/05_mcp_discover_tools.py                       # local demo server
    STASHGAMMA_MCP_URL=https://www.stashgamma.com/api/dataapi/mcp python examples/05_mcp_discover_tools.py   # live, keyless

Look at `annotations`: readOnlyHint=false marks tools that CHANGE your StashGamma portfolio. Give an agent
only the tools you want it to have (see mcp/README.md for per-client deny rules).
"""
import os

from stashgamma import McpClient, session


def show(mcp: McpClient) -> None:
    mcp.initialize()
    print(f"server: {mcp.server_info.get('name')} {mcp.server_info.get('version')}\n")
    for t in mcp.list_tools():
        ann = t.get("annotations") or {}
        flag = "read-only " if ann.get("readOnlyHint") else ("DESTRUCTIVE" if ann.get("destructiveHint") else "writes     ")
        first = t.get("description", "").split(". ")[0][:70]
        print(f"{flag}  {t['name']:<26} {first}")


if os.environ.get("STASHGAMMA_MCP_URL"):      # an explicit URL: talk to it directly, no key needed
    print("mode: custom URL", os.environ["STASHGAMMA_MCP_URL"])
    show(McpClient())
else:
    with session() as s:
        print(f"mode: {s.mode}   (set STASHGAMMA_MCP_URL to inspect another server)")
        show(s.mcp)
