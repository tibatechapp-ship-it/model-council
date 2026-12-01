#!/usr/bin/env python3
"""Audit the local MODEL-COUNCIL development environment."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = ("fastapi", "uvicorn", "pydantic", "httpx", "jsonschema")
DEV_TOOLS = ("pytest", "ruff", "pip-audit", "uv")


def python_version_issues(version: tuple[int, int, int], *, strict_latest: bool = False) -> list[str]:
    issues = []
    if version < (3, 11, 0):
        issues.append("Python 3.11 or newer is required.")
    if strict_latest and version < (3, 15, 2):
        issues.append("Strict latest mode requires Python 3.15.2 or newer.")
    return issues


def inspect_environment(
    *, require_mcp: bool = False, strict_latest: bool = False, full_toolchain: bool = False
) -> dict[str, Any]:
    errors = python_version_issues(sys.version_info[:3], strict_latest=strict_latest)
    warnings: list[str] = []
    packages: dict[str, str | None] = {}
    for name in REQUIRED + DEV_TOOLS + ("mcp",):
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            packages[name] = None
            if name == "mcp" and not require_mcp:
                warnings.append("Optional package is not installed: mcp")
            elif name in DEV_TOOLS and not full_toolchain:
                warnings.append(f"Optional development tool is not installed: {name}")
            else:
                errors.append(f"Required package is missing: {name}")

    commands = {name: shutil.which(name) for name in ("uv", "ruff", "pip-audit")}
    for name in ("uv", "ruff", "pip-audit"):
        if commands[name] is None:
            if full_toolchain:
                errors.append(f"Required command is not on PATH: {name}")
            else:
                warnings.append(f"Optional development command is not on PATH: {name}")

    try:
        from jsonschema import Draft202012Validator

        for filename in ("sealed-task-pack.schema.json", "evaluation-run.schema.json"):
            packaged = ROOT / "src" / "model_council" / "schemas" / filename
            public = ROOT / "schemas" / filename
            if not packaged.is_file() or not public.is_file():
                errors.append(f"Required schema file is missing: {filename}")
                continue
            text = packaged.read_text(encoding="utf-8")
            if text != public.read_text(encoding="utf-8"):
                errors.append(f"Packaged schema differs from public contract: {filename}")
            Draft202012Validator.check_schema(json.loads(text))
    except (ImportError, OSError, json.JSONDecodeError, ValueError) as exc:
        errors.append(f"Schema validation failed: {type(exc).__name__}: {exc}")

    pip_result = subprocess.run(
        [sys.executable, "-m", "pip", "check"], check=False, capture_output=True, text=True
    )
    if pip_result.returncode:
        errors.append("pip check failed: " + (pip_result.stdout + pip_result.stderr).strip())

    return {
        "ok": not errors,
        "python": ".".join(map(str, sys.version_info[:3])),
        "packages": packages,
        "commands": commands,
        "schemas": "checked",
        "pip_check": "passed" if pip_result.returncode == 0 else "failed",
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the local development toolchain.")
    parser.add_argument("--require-mcp", action="store_true")
    parser.add_argument("--full-toolchain", action="store_true")
    parser.add_argument("--strict-latest", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = inspect_environment(
        require_mcp=args.require_mcp,
        strict_latest=args.strict_latest,
        full_toolchain=args.full_toolchain,
    )
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"MODEL-COUNCIL environment: {'READY' if report['ok'] else 'NOT READY'}")
        print(f"Python: {report['python']}")
        for name, version in report["packages"].items():
            print(f"{name}: {version or 'MISSING'}")
        for name, path in report["commands"].items():
            print(f"{name}: {path or 'NOT FOUND'}")
        for warning in report["warnings"]:
            print(f"WARNING: {warning}")
        for error in report["errors"]:
            print(f"ERROR: {error}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
