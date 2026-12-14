import importlib.util
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/ci_gate.py"
spec = importlib.util.spec_from_file_location("ci_gate", SCRIPT)
assert spec and spec.loader
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)
changes_spec = importlib.util.spec_from_file_location("ci_changes", ROOT / "scripts/ci_changes.py")
assert changes_spec and changes_spec.loader
changes = importlib.util.module_from_spec(changes_spec)
changes_spec.loader.exec_module(changes)


class GateTests(unittest.TestCase):
    def test_only_all_success_passes(self):
        for result in ["failure", "cancelled", "skipped", None, "", "success"]:
            with self.subTest(result=result):
                self.assertEqual(
                    gate.passes(
                        {"a": {"result": "success"}, "b": {"result": result}},
                        ["a", "b"],
                    ),
                    result == "success",
                )

    def test_missing_or_malformed_fails(self):
        for value in [
            None,
            [],
            {},
            {"a": {}},
            {"a": "success"},
            {"extra": {"result": "success"}},
        ]:
            with self.subTest(value=value):
                self.assertFalse(gate.passes(value, ["a"]))
        self.assertFalse(gate.passes({}, []))

    def test_cli_exit_codes(self):
        for data, expected in [
            ("broken", 1),
            ("{}", 1),
            (json.dumps({"a": {"result": "success"}}), 0),
        ]:
            with self.subTest(data=data):
                process = subprocess.run(
                    [sys.executable, str(SCRIPT), "a"],
                    env={**os.environ, "CI_NEEDS": data},
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(process.returncode, expected)

    def test_skip_needs_successful_decider_saying_false(self):
        def needs(decider="success", outputs=None, job="skipped"):
            return {
                "changes": {
                    "result": decider,
                    "outputs": {"integration": "false"} if outputs is None else outputs,
                },
                "integration": {"result": job},
            }

        required = ["changes", "integration"]
        self.assertTrue(gate.passes(needs(), required))
        self.assertTrue(
            gate.passes(needs(outputs={"integration": "true"}, job="success"), required)
        )
        for case in [
            needs(outputs={"integration": "true"}),
            needs(outputs={}),
            needs(outputs={"integration": "False"}),
            needs(decider="failure"),
            needs(decider="skipped"),
            needs(job="failure"),
            needs(job="cancelled"),
        ]:
            with self.subTest(case=case):
                self.assertFalse(gate.passes(case, required))
        # Without a decider no skip is acceptable, and the decider itself cannot skip.
        self.assertFalse(gate.passes({"a": {"result": "skipped"}}, ["a"]))
        self.assertFalse(
            gate.passes({"changes": {"result": "skipped", "outputs": {}}}, ["changes"])
        )

    def test_changes_filters_only_pull_requests_and_fails_closed(self):
        everything = dict.fromkeys(changes.JOBS, True)
        for event in ["push", "merge_group", "workflow_dispatch", ""]:
            self.assertEqual(changes.decide(event, ["docs/README.md"]), everything)
        for files in [None, []]:
            self.assertEqual(changes.decide("pull_request", files), everything)
        for path in [
            ".github/workflows/ci.yml",
            "scripts/ci_gate.py",
            "scripts/ci-compose.sh",
            ".node-version",
            "unknown-top-level.txt",
            "knowledge/dify/SOC-groq-import.yml",
        ]:
            with self.subTest(path=path):
                self.assertEqual(changes.decide("pull_request", ["docs/a.md", path]), everything)

    def test_changes_maps_areas_to_jobs(self):
        cases = {
            ("docs/srs.md", ".claude/skills/x/SKILL.md", "AGENTS.md"): {
                "prototype": False,
                "backend": True,
                "frontend": False,
                "integration": False,
            },
            ("prototype/app.js",): {
                "prototype": True,
                "backend": True,
                "frontend": False,
                "integration": False,
            },
            ("backend/app/main.py",): {
                "prototype": False,
                "backend": True,
                "frontend": False,
                "integration": True,
            },
            ("frontend/src/app/page.tsx",): {
                "prototype": False,
                "backend": True,
                "frontend": True,
                "integration": True,
            },
            ("compose.yaml",): {
                "prototype": False,
                "backend": True,
                "frontend": False,
                "integration": True,
            },
            ("scripts/generate-client-types.py",): {
                "prototype": False,
                "backend": True,
                "frontend": False,
                "integration": False,
            },
        }
        for files, expected in cases.items():
            with self.subTest(files=files):
                self.assertEqual(changes.decide("pull_request", files), expected)

    def test_workflow_gate_covers_all_jobs_and_only_verified_skips(self):
        # BaseLoader retains YAML's 'on' key (PyYAML's default YAML 1.1 treats it as boolean).
        workflow = yaml.load(
            (ROOT / ".github/workflows/ci.yml").read_text(), Loader=yaml.BaseLoader
        )
        jobs = workflow["jobs"]
        final = jobs["ci-gate"]
        self.assertEqual(set(final["needs"]), set(jobs) - {"ci-gate"})
        self.assertEqual(final["if"], "${{ always() }}")
        self.assertEqual(final["steps"][-1]["run"].split()[2:], final["needs"])
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        self.assertIn("merge_group", workflow["on"])
        self.assertNotIn("pull_request_target", workflow["on"])
        self.assertEqual(set(jobs["changes"]["outputs"]), set(changes.JOBS))
        self.assertNotIn("if", jobs["changes"])
        self.assertNotIn("if", jobs["backend"])
        for name, job in jobs.items():
            if name not in {"ci-gate", "changes"} and "if" in job:
                # The only allowed job condition is the decider's verified output.
                self.assertEqual(job["if"], f"${{{{ needs.changes.outputs.{name} == 'true' }}}}")
                self.assertIn("changes", job["needs"])
            self.assertNotIn("continue-on-error", job)
            for step in job["steps"]:
                self.assertNotIn("continue-on-error", step)
                if "uses" in step:
                    self.assertRegex(step["uses"], r"@[0-9a-f]{40}$")


if __name__ == "__main__":
    unittest.main()
