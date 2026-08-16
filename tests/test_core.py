from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from nightlight.core import (
    EpistemicError,
    Nightlight,
    StateIntegrityError,
    create_training_mission,
    load_mission,
    save_mission,
)


class NightlightTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = Nightlight(create_training_mission("Improve grounded diagnostic behavior"))

    def verified_evidence(self, kind: str, summary: str = "checked") -> str:
        evidence_id = self.engine.add_evidence(
            kind, summary, f"local://{kind}", actor="producer-a"
        )
        self.engine.set_evidence_status(
            evidence_id, "verified", "independent check passed", actor="verifier-b"
        )
        return evidence_id

    def test_empty_goal_is_rejected(self) -> None:
        with self.assertRaises(EpistemicError):
            create_training_mission("   ")

    def test_first_guidance_is_smallest_reachable_gate(self) -> None:
        guide = self.engine.guidance()
        self.assertIn("en küçük doğrulanabilir adım", guide["principle"])
        self.assertEqual(guide["next_step"]["id"], "G0_OBJECTIVE")
        self.assertIsNone(guide["seen"]["last_verified_step"])

    def test_observation_cannot_exist_without_verified_evidence(self) -> None:
        evidence_id = self.engine.add_evidence(
            "test_result", "a result", "local://result", actor="producer-a"
        )
        with self.assertRaises(EpistemicError):
            self.engine.add_claim("The test passed", "observed", [evidence_id])

    def test_inference_is_explicitly_separate_from_observation(self) -> None:
        evidence_id = self.verified_evidence("test_result")
        self.engine.add_claim("The failure probably comes from formatting", "inferred", [evidence_id])
        guide = self.engine.guidance()
        self.assertEqual(len(guide["inferences_not_facts"]), 1)
        self.assertEqual(len(guide["seen"]["observations"]), 0)

    def test_unknown_appears_as_darkness(self) -> None:
        claim_id = self.engine.add_claim("Tokenizer revision is unknown", "unknown", blocking=True)
        guide = self.engine.guidance()
        self.assertEqual(guide["darkness"][0]["id"], claim_id)
        self.assertTrue(guide["darkness"][0]["blocking"])

    def test_unknown_requires_evidence_to_resolve(self) -> None:
        claim_id = self.engine.add_claim("License is unknown", "unknown", blocking=True)
        evidence_id = self.engine.add_evidence(
            "license", "license file", "local://license", actor="producer-a"
        )
        with self.assertRaises(EpistemicError):
            self.engine.resolve_unknown(claim_id, "observed", [evidence_id])
        self.engine.set_evidence_status(
            evidence_id, "verified", "inspected exact license", actor="verifier-b"
        )
        self.engine.resolve_unknown(claim_id, "observed", [evidence_id])
        self.assertEqual(self.engine.state["claims"][claim_id]["status"], "observed")

    def test_step_cannot_skip_prerequisite(self) -> None:
        evidence_id = self.verified_evidence("artifact_identity")
        with self.assertRaises(EpistemicError):
            self.engine.verify_step("G1_MODEL", [evidence_id])

    def test_evidence_producer_cannot_self_verify(self) -> None:
        evidence_id = self.engine.add_evidence(
            "test_result", "result", "local://result", actor="same-agent"
        )
        with self.assertRaises(EpistemicError):
            self.engine.set_evidence_status(
                evidence_id, "verified", "looks good", actor="same-agent"
            )

    def test_step_requires_declared_evidence_kind(self) -> None:
        wrong = self.verified_evidence("test_result")
        with self.assertRaises(EpistemicError):
            self.engine.verify_step("G0_OBJECTIVE", [wrong])

    def test_verified_step_advances_guidance(self) -> None:
        decision = self.verified_evidence("human_decision")
        self.engine.verify_step("G0_OBJECTIVE", [decision])
        guide = self.engine.guidance()
        self.assertEqual(guide["seen"]["last_verified_step"], "G0_OBJECTIVE")
        self.assertEqual(guide["next_step"]["id"], "G1_MODEL")

    def test_atomic_round_trip_and_chain_audit(self) -> None:
        self.engine.register_tool("local-python", True, "3.x")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mission.json"
            save_mission(path, self.engine.state)
            loaded = load_mission(path)
            audited = Nightlight(loaded).verify_integrity()
            self.assertTrue(audited["valid"])
            self.assertGreaterEqual(audited["events"], 2)

    def test_tampered_event_is_detected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mission.json"
            save_mission(path, self.engine.state)
            state = json.loads(path.read_text(encoding="utf-8"))
            state["events"][0]["payload"]["goal"] = "silently changed"
            path.write_text(json.dumps(state), encoding="utf-8")
            with self.assertRaises(StateIntegrityError):
                load_mission(path)

    def test_goal_tampering_is_detected_even_if_events_are_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mission.json"
            save_mission(path, self.engine.state)
            state = json.loads(path.read_text(encoding="utf-8"))
            state["goal"] = "a different destination"
            path.write_text(json.dumps(state), encoding="utf-8")
            with self.assertRaises(StateIntegrityError):
                load_mission(path)

    def test_current_state_tampering_is_detected(self) -> None:
        evidence_id = self.verified_evidence("human_decision")
        self.engine.verify_step("G0_OBJECTIVE", [evidence_id])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mission.json"
            save_mission(path, self.engine.state)
            state = json.loads(path.read_text(encoding="utf-8"))
            state["steps"][0]["state"] = "pending"
            path.write_text(json.dumps(state), encoding="utf-8")
            with self.assertRaises(StateIntegrityError):
                load_mission(path)


if __name__ == "__main__":
    unittest.main()
