"""Fail closed for failed, cancelled, unexplained-skipped, absent or malformed job results.

A required job may be ``skipped`` only when the ``changes`` job itself succeeded and
its output for that job is exactly ``"false"`` (see scripts/ci_changes.py).
"""

import json
import os
import sys

DECIDER = "changes"


def passes(results: object, required: list[str]) -> bool:
    if not required or not isinstance(results, dict) or set(results) != set(required):
        return False
    if not all(isinstance(results[job], dict) for job in required):
        return False
    decider = results.get(DECIDER)
    outputs: object = {}
    if decider is not None:
        if decider.get("result") != "success":
            return False
        outputs = decider.get("outputs") or {}
        if not isinstance(outputs, dict):
            return False
    for job in required:
        result = results[job].get("result")
        if result == "success":
            continue
        if result == "skipped" and job != DECIDER and outputs.get(job) == "false":
            continue
        return False
    return True


def main() -> int:
    try:
        results = json.loads(os.environ.get("CI_NEEDS", ""))
    except (TypeError, ValueError):
        results = None
    accepted = passes(results, sys.argv[1:])
    print("All required jobs passed." if accepted else "Required CI jobs did not all succeed.")
    return 0 if accepted else 1


if __name__ == "__main__":
    raise SystemExit(main())
