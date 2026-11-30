from __future__ import annotations

import asyncio
import json

from mcp import Client

from model_council.mcp_server import build_server


def test_mcp_server_tools_over_in_memory_transport():
    async def exercise() -> None:
        async with Client(build_server()) as client:
            listed = await client.list_tools()
            assert {tool.name for tool in listed.tools} == {
                "validate_task_pack", "validate_run_pair"
            }
            task = {
                "task_id": "mc-math-0001", "domain": "mathematics",
                "task_version": "1.0.0", "prompt": "Compute 2 + 2.",
                "expected_artifact": {"answer": "4"},
                "oracle": {"kind": "exact_reference", "review_status": "human_verified",
                           "description": "Exact reference.", "evidence_ref": None},
                "grading_method": {"type": "exact_match", "grader_ref": None,
                                   "parameters": {}},
                "difficulty": "introductory",
                "source_provenance": {"kind": "original", "description": "Original task.",
                                      "source_uri": None, "permission_reference": None},
                "created_at": "2026-11-30T00:00:00Z", "sealed_at": None,
                "split": "public_dev",
                "leakage_policy": {"classification": "public",
                                   "allowed_roles": ["evaluation_operator"],
                                   "must_not_enter_public_repo": False,
                                   "access_log_required": False, "rotation_on_leak": False},
            }
            pack = {"pack_id": "mc-math-core", "pack_version": "1.0.0",
                    "created_at": "2026-11-30T00:00:00Z", "split": "public_dev",
                    "tasks": [task]}
            result = await client.call_tool(
                "validate_task_pack", {"payload_json": json.dumps(pack)}
            )
            assert result.is_error is False
            assert json.loads(result.content[0].text)["valid"] is True

    asyncio.run(exercise())
