"""Newline-delimited JSON-RPC stdio MCP server for local integration demos."""
import json
import sys

from ..config import get_settings
from ..database import Database
from ..services import seed_demo_data
from .tools import TOOL_DEFINITIONS, call_tool


def response(identifier, result=None, error=None):
    payload = {"jsonrpc": "2.0", "id": identifier}
    if error:
        payload["error"] = {"code": -32602, "message": error}
    else:
        payload["result"] = result
    print(json.dumps(payload), flush=True)


def main() -> None:
    database = Database(get_settings().database_path)
    database.initialize()
    seed_demo_data(database)
    for line in sys.stdin:
        try:
            request = json.loads(line)
            method = request.get("method")
            identifier = request.get("id")
            if method == "initialize":
                response(identifier, {"protocolVersion": "2024-11-05",
                                      "serverInfo": {"name": "svara-tools", "version": "0.1.0"},
                                      "capabilities": {"tools": {}}})
            elif method == "tools/list":
                response(identifier, {"tools": TOOL_DEFINITIONS})
            elif method == "tools/call":
                params = request.get("params", {})
                result = call_tool(database, params.get("name", ""), params.get("arguments", {}))
                response(identifier, {"content": [{"type": "text", "text": json.dumps(result)}],
                                      "isError": "error" in result})
            elif identifier is not None:
                response(identifier, error="Unsupported method")
        except (json.JSONDecodeError, TypeError) as error:
            response(None, error=f"Invalid request: {error}")


if __name__ == "__main__":
    main()
