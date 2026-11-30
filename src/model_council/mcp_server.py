"""Narrow, read-only MCP tools for validating supplied evaluation JSON."""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from mcp.server import MCPServer

from model_council.evaluation.artifact_validation import (
    ArtifactValidationError,
    validate_run_pair_json,
    validate_task_pack_json,
)


def _json_result(operation: Callable[[], dict[str, Any]]) -> str:
    try:
        result = operation()
    except ArtifactValidationError as exc:
        result = {"valid": False, "error": str(exc)}
    return json.dumps(result, ensure_ascii=False, sort_keys=True)


def build_server() -> MCPServer:
    server = MCPServer("MODEL-COUNCIL")

    @server.tool()
    def validate_task_pack(payload_json: str) -> str:
        """Validate a task-pack JSON document supplied in this call."""
        return _json_result(lambda: validate_task_pack_json(payload_json))

    @server.tool()
    def validate_run_pair(
        left_run_json: str, right_run_json: str, task_pack_json: str = ""
    ) -> str:
        """Validate a blinded A/B run pair and optional task-pack linkage."""
        pack = task_pack_json if task_pack_json else None
        return _json_result(lambda: validate_run_pair_json(left_run_json, right_run_json, pack))

    return server


def main() -> None:
    """Run the MCP server over stdio."""
    build_server().run()


if __name__ == "__main__":
    main()
