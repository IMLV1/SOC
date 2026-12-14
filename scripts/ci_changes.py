"""Decide which CI jobs a pull request needs. Anything unexpected runs everything.

Only ``pull_request`` events are filtered; push to main, merge queue and manual runs
always run every job. ``ci_gate.py`` accepts a skipped job only when this script's
output for that job is exactly ``false``.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterable

JOBS = ("prototype", "backend", "frontend", "integration")

# Changing CI itself or runtime pins must exercise every job.
RUN_ALL = (".github/", "scripts/ci", ".node-version", ".python-version")

# Paths that only need the always-on backend job (docs links, contract, script tests).
DOCS_ONLY = (
    "docs/",
    ".claude/",
    "README.md",
    "AGENTS.md",
    ".gitignore",
)

AREAS = {
    "prototype": ("prototype/",),
    "frontend": ("frontend/",),
    "integration": (
        "backend/",
        "frontend/",
        "infra/",
        "compose.yaml",
        "compose.dify.yaml",
        "compose.supabase.yaml",
        "scripts/init-local.py",
    ),
}


def decide(event: str, files: Iterable[str] | None) -> dict[str, bool]:
    everything = dict.fromkeys(JOBS, True)
    changed = sorted(set(files or ()))
    if event != "pull_request" or not changed:
        return everything
    known = DOCS_ONLY + RUN_ALL + tuple(p for prefixes in AREAS.values() for p in prefixes)
    known += ("backend/", "scripts/")
    if any(path.startswith(RUN_ALL) or not path.startswith(known) for path in changed):
        return everything
    result = {"backend": True}
    for job, prefixes in AREAS.items():
        result[job] = any(path.startswith(prefixes) for path in changed)
    return result


def changed_files(base: str, head: str) -> list[str] | None:
    if not base or not head:
        return None
    try:
        output = subprocess.run(
            ["git", "diff", "--name-only", "--no-renames", f"{base}...{head}"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    return [line for line in output.splitlines() if line]


def main() -> int:
    event = os.environ.get("EVENT_NAME", "")
    files = (
        changed_files(os.environ.get("BASE_SHA", ""), os.environ.get("HEAD_SHA", ""))
        if event == "pull_request"
        else None
    )
    result = decide(event, files)
    lines = [f"{job}={'true' if result[job] else 'false'}" for job in JOBS]
    print("\n".join(lines))
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
