from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class NightlightCliTests(unittest.TestCase):
    def run_cli(self, *args: str, expected: int = 0) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            [sys.executable, "-m", "nightlight", *args],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, expected, result.stderr or result.stdout)
        return result

    def test_end_to_end_first_verified_step(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state = str(Path(directory) / "mission.json")
            self.run_cli("init", state, "--goal", "Improve grounded behavior")

            initial = json.loads(self.run_cli("status", state, "--json").stdout)
            self.assertEqual(initial["next_step"]["id"], "G0_OBJECTIVE")

            added = json.loads(
                self.run_cli(
                    "evidence",
                    "add",
                    state,
                    "--kind",
                    "human_decision",
                    "--summary",
                    "Objective accepted",
                    "--reference",
                    "local://objective",
                    "--actor",
                    "producer-a",
                ).stdout
            )
            evidence_id = added["evidence_id"]

            self.run_cli(
                "evidence",
                "set-status",
                state,
                evidence_id,
                "verified",
                "--reason",
                "self review is forbidden",
                "--actor",
                "producer-a",
                expected=2,
            )
            self.run_cli(
                "evidence",
                "set-status",
                state,
                evidence_id,
                "verified",
                "--reason",
                "independent review passed",
                "--actor",
                "verifier-b",
            )
            self.run_cli(
                "step",
                "verify",
                state,
                "G0_OBJECTIVE",
                "--evidence",
                evidence_id,
            )

            advanced = json.loads(self.run_cli("status", state, "--json").stdout)
            self.assertEqual(advanced["seen"]["last_verified_step"], "G0_OBJECTIVE")
            self.assertEqual(advanced["next_step"]["id"], "G1_MODEL")
            audit = json.loads(self.run_cli("audit", state).stdout)
            self.assertTrue(audit["valid"])


if __name__ == "__main__":
    unittest.main()

