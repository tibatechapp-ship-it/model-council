#!/usr/bin/env python3
"""Verify a real Termux installation, including the MCP stdio subprocess."""

from __future__ import annotations

import asyncio
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_PACKAGES = ("model-council", "fastapi", "mcp", "jsonschema", "pydantic", "pydantic-core", "httpx", "uvicorn")


def package_versions() -> dict[str, str | None]:
    versions: dict[str, str | None] = {}
    for name in REQUIRED_PACKAGES:
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return versions


async def check_stdio_mcp() -> dict[str, Any]:
    from mcp import Client, StdioServerParameters

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "model_council.mcp_server"],
        cwd=str(ROOT),
    )
    async with Client(params) as client:
        listed = await client.list_tools()
        names = sorted(tool.name for tool in listed.tools)
        expected = ["validate_run_pair", "validate_task_pack"]
        if names != expected:
            raise RuntimeError(f"Unexpected MCP tools: {names!r}")
        result = await client.call_tool("validate_task_pack", {"payload_json": "{}"})
        if result.is_error:
            raise RuntimeError("MCP validation call returned an MCP protocol error")
        payload = json.loads(result.content[0].text)
        if payload.get("valid") is not False:
            raise RuntimeError("Invalid JSON fixture was not rejected by the validator")
        return {"transport": "stdio", "tools": names, "invalid_fixture_rejected": True}


def main() -> int:
    prefix = os.environ.get("PREFIX", "")
    termux = sys.platform == "linux" and "/com.termux/" in prefix
    versions = package_versions()
    errors: list[str] = []
    warnings: list[str] = []

    if not termux:
        errors.append("This diagnostic must run inside the Termux Android app.")
    if sys.version_info < (3, 11):  # noqa: UP036 - guard is required for standalone device diagnostics
        errors.append("Python 3.11 or newer is required.")
    if not versions["model-council"]:
        errors.append("Install MODEL-COUNCIL into the active environment first.")
    for name in REQUIRED_PACKAGES[1:]:
        if not versions[name]:
            errors.append(f"Required package is missing: {name}")

    pip_check = subprocess.run([sys.executable, "-m", "pip", "check"], check=False, capture_output=True, text=True)
    if pip_check.returncode:
        errors.append("pip check failed: " + (pip_check.stdout + pip_check.stderr).strip())

    mcp_result: dict[str, Any] | None = None
    if not errors:
        try:
            mcp_result = asyncio.run(check_stdio_mcp())
        except Exception as exc:  # report diagnostics without hiding the failure
            errors.append(f"MCP stdio smoke test failed: {type(exc).__name__}: {exc}")

    for command in ("git", "clang", "rustc", "cargo"):
        if shutil.which(command) is None:
            warnings.append(f"Optional native build tool is not installed: {command}")

    report = {
        "ready": not errors,
        "platform": sys.platform,
        "android_architecture": platform.machine(),
        "python": platform.python_version(),
        "python_platform_tag": sysconfig.get_platform(),
        "termux_prefix_detected": termux,
        "packages": versions,
        "pip_check": "passed" if pip_check.returncode == 0 else "failed",
        "mcp_stdio": mcp_result,
        "errors": errors,
        "warnings": warnings,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
