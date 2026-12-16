from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .core import check_paths


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="skillcheck",
        description="Lint Agent Skills (folders with a SKILL.md) for Claude Code, Codex and other agents.",
    )
    ap.add_argument("paths", nargs="*", default=["."], help="skill folders, SKILL.md files or directories to search (default: .)")
    ap.add_argument("--format", choices=["text", "json", "github"], default=None,
                    help="output format (default: github inside GitHub Actions, else text)")
    ap.add_argument("--strict", action="store_true", help="exit non-zero on warnings too")
    ap.add_argument("--ignore", action="append", default=[], metavar="RULE", help="rule id to skip (repeatable)")
    ap.add_argument("--version", action="version", version=f"skillcheck {__version__}")
    a = ap.parse_args(argv)

    fmt = a.format or ("github" if os.environ.get("GITHUB_ACTIONS") == "true" else "text")
    skills, findings = check_paths([Path(p) for p in a.paths])
    findings = [f for f in findings if f.rule not in set(a.ignore)]
    errors = sum(f.severity == "error" for f in findings)
    warnings = len(findings) - errors

    if fmt == "json":
        print(json.dumps({"skills": [str(s) for s in skills], "errors": errors, "warnings": warnings,
                          "findings": [f.to_dict() for f in findings]}, indent=2))
    else:
        color = fmt == "text" and sys.stdout.isatty()
        for f in findings:
            if fmt == "github":
                print(f"::{f.severity} file={f.path},line={max(f.line, 1)},title={f.rule}::{f.message}")
            else:
                sev = f.severity
                if color:
                    sev = ("\033[31m" if sev == "error" else "\033[33m") + sev + "\033[0m"
                loc = f"{f.path}:{f.line}" if f.line else f.path
                print(f"{loc}: {sev} [{f.rule}] {f.message}")
        if not skills:
            print("skillcheck: no SKILL.md found", file=sys.stderr)
        print(f"\n{len(skills)} skill(s) checked: {errors} error(s), {warnings} warning(s)")

    if not skills:
        return 2
    return 1 if errors or (a.strict and warnings) else 0


if __name__ == "__main__":
    sys.exit(main())
