#!/usr/bin/env python3
"""Validate MODEL-COUNCIL task packs and blinded run pairs."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from model_council.evaluation.artifact_validation import (
    ArtifactValidationError,
    validate_run_pair_json,
    validate_task_pack_json,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate evaluation artifacts.")
    parser.add_argument("--kind", required=True, choices=("task-pack", "run-pair"))
    parser.add_argument("--path", help="Task-pack JSON file")
    parser.add_argument("--left", help="First run-record JSON file")
    parser.add_argument("--right", help="Second run-record JSON file")
    parser.add_argument("--task-pack", help="Optional task-pack JSON for cross-checking")
    return parser


def _read(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.kind == "task-pack":
            if not args.path or args.left or args.right or args.task_pack:
                raise ArtifactValidationError("--kind task-pack requires only --path")
            result = validate_task_pack_json(_read(args.path))
        else:
            if not args.left or not args.right or args.path:
                raise ArtifactValidationError("--kind run-pair requires --left and --right")
            pack_json = _read(args.task_pack) if args.task_pack else None
            result = validate_run_pair_json(_read(args.left), _read(args.right), pack_json)
    except (ArtifactValidationError, OSError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
