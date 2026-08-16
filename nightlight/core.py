from __future__ import annotations

import hashlib
import json
import os
import tempfile
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


SCHEMA_VERSION = 1
CLAIM_STATES = {"observed", "inferred", "unknown", "refuted"}
STEP_STATES = {"pending", "active", "blocked", "failed", "verified"}
EVIDENCE_STATES = {"unverified", "verified", "rejected"}
EFFORT_RANK = {"tiny": 0, "small": 1, "medium": 2, "large": 3}
NIGHTLIGHT_PRINCIPLE = (
    "Nightlight; karanlığı tamamen kaldırmayan, karanlıkta bulunduğunu "
    "unutturmayarak yönünü koruyan epistemik bir görüş sistemidir. Haritayı "
    "arazi, tahmini kanıt, yalnızca hareket ediyor olmayı da doğru yönde "
    "ilerlemek sanmana engel olur ve her adımda şunu söyler: Buraya kadarını "
    "gerçekten gördün. Şurası hâlâ karanlık. Hedef orada; şimdi ona doğru "
    "atabileceğin en küçük doğrulanabilir adım bu."
)


class EpistemicError(ValueError):
    """Raised when an operation would blur knowledge, inference, or uncertainty."""


class StateIntegrityError(EpistemicError):
    """Raised when the append-only event chain no longer matches the state."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _require_text(value: str, field: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise EpistemicError(f"{field} cannot be empty")
    return cleaned


def _event_hash_material(event: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in event.items() if key != "hash"}


def _state_projection(state: dict[str, Any]) -> dict[str, Any]:
    """Return mutable mission truth without its transport/history envelope."""
    return {
        key: deepcopy(value)
        for key, value in state.items()
        if key not in {"events", "chain_head", "updated_at"}
    }


def verify_event_chain(state: dict[str, Any]) -> None:
    previous = "GENESIS"
    for expected_sequence, event in enumerate(state.get("events", []), 1):
        if event.get("sequence") != expected_sequence:
            raise StateIntegrityError(f"event sequence mismatch at {expected_sequence}")
        if event.get("previous_hash") != previous:
            raise StateIntegrityError(f"event previous_hash mismatch at {expected_sequence}")
        expected_hash = _digest(_event_hash_material(event))
        if event.get("hash") != expected_hash:
            raise StateIntegrityError(f"event hash mismatch at {expected_sequence}")
        previous = expected_hash
    if state.get("chain_head", "GENESIS") != previous:
        raise StateIntegrityError("chain_head does not match the event chain")
    events = state.get("events", [])
    if events and events[-1].get("state_hash") != _digest(_state_projection(state)):
        raise StateIntegrityError("current mission state differs from the last event commitment")


def _append_event(state: dict[str, Any], event_type: str, payload: dict[str, Any]) -> None:
    event = {
        "sequence": len(state["events"]) + 1,
        "timestamp": _now(),
        "type": event_type,
        "payload": deepcopy(payload),
        "previous_hash": state.get("chain_head", "GENESIS"),
        "state_hash": _digest(_state_projection(state)),
    }
    event["hash"] = _digest(event)
    state["events"].append(event)
    state["chain_head"] = event["hash"]
    state["updated_at"] = event["timestamp"]


def _training_steps() -> list[dict[str, Any]]:
    definitions = [
        (
            "G0_OBJECTIVE",
            "Lock improve, preserve, non-goal, success metrics and stop conditions",
            "Show an approved objective contract with measurable acceptance criteria",
            [],
            ["human_decision"],
            "small",
        ),
        (
            "G1_MODEL",
            "Verify the exact model revision, tokenizer, template, architecture and license",
            "Record immutable model and tokenizer identities from inspected artifacts",
            ["G0_OBJECTIVE"],
            ["artifact_identity"],
            "small",
        ),
        (
            "G2_BASELINE",
            "Freeze the base-model target, retention, safety and evidence-behavior baseline",
            "Run the declared evaluation suite and preserve raw results",
            ["G1_MODEL"],
            ["eval_result"],
            "medium",
        ),
        (
            "G3_SOURCES",
            "Approve data sources, provenance, licenses, privacy and quarantine decisions",
            "Produce a reviewed source manifest and rejection record",
            ["G2_BASELINE"],
            ["source_manifest", "review_record"],
            "medium",
        ),
        (
            "G4_DATA",
            "Build and audit immutable raw data, transforms, dedup, contamination and sealed splits",
            "Provide counts, hashes and leakage-safe split evidence",
            ["G3_SOURCES"],
            ["data_audit", "split_manifest"],
            "large",
        ),
        (
            "G5_FORMAT",
            "Verify schema, tokenizer round-trip, chat template, loss mask and truncation",
            "Execute format tests against the exact training stack",
            ["G4_DATA"],
            ["test_result"],
            "small",
        ),
        (
            "G6_DRY_RUN",
            "Run a bounded dry-run, inspect decoded samples and restore a checkpoint",
            "Preserve logs, decoded samples and checkpoint restore result",
            ["G5_FORMAT"],
            ["dry_run_result", "checkpoint_result"],
            "medium",
        ),
        (
            "G7_TRAIN_EVAL",
            "Train only with authorization, then compare tuned and base models",
            "Show authorization, pinned inputs, training logs and independent eval results",
            ["G6_DRY_RUN"],
            ["authorization", "training_log", "eval_result"],
            "large",
        ),
        (
            "G8_RELEASE",
            "Verify export in the real inference path and issue release or no-release decision",
            "Provide smoke-test evidence, artifact identity, risks and independent approval",
            ["G7_TRAIN_EVAL"],
            ["inference_test", "artifact_identity", "release_decision"],
            "medium",
        ),
    ]
    return [
        {
            "id": step_id,
            "description": description,
            "verification": verification,
            "prerequisites": prerequisites,
            "required_evidence_kinds": required_kinds,
            "effort": effort,
            "order": order,
            "state": "pending",
            "evidence_refs": [],
            "note": None,
        }
        for order, (
            step_id,
            description,
            verification,
            prerequisites,
            required_kinds,
            effort,
        ) in enumerate(definitions)
    ]


def create_training_mission(goal: str, mission_id: str | None = None) -> dict[str, Any]:
    goal = _require_text(goal, "goal")
    created = _now()
    state: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "mission_id": mission_id or _new_id("mission"),
        "goal": goal,
        "goal_hash": hashlib.sha256(goal.encode("utf-8")).hexdigest(),
        "phase": "DESIGN_AND_CORPUS",
        "created_at": created,
        "updated_at": created,
        "last_successful_step_id": None,
        "last_error": None,
        "tools": {},
        "evidence": {},
        "claims": {},
        "steps": _training_steps(),
        "events": [],
        "chain_head": "GENESIS",
    }
    _append_event(
        state,
        "mission_created",
        {"mission_id": state["mission_id"], "goal": goal, "template": "llm_training"},
    )
    return state


def save_mission(path: str | Path, state: dict[str, Any]) -> None:
    verify_event_chain(state)
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    handle, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, destination)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


def load_mission(path: str | Path) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as stream:
        state = json.load(stream)
    if state.get("schema_version") != SCHEMA_VERSION:
        raise StateIntegrityError(f"unsupported schema_version: {state.get('schema_version')}")
    verify_event_chain(state)
    expected_goal_hash = hashlib.sha256(state.get("goal", "").encode("utf-8")).hexdigest()
    if state.get("goal_hash") != expected_goal_hash:
        raise StateIntegrityError("goal changed outside the event protocol")
    return state


class Nightlight:
    """Maintains an explicit boundary between what is seen, inferred, and dark."""

    def __init__(self, state: dict[str, Any]):
        verify_event_chain(state)
        self.state = deepcopy(state)

    def _step(self, step_id: str) -> dict[str, Any]:
        for step in self.state["steps"]:
            if step["id"] == step_id:
                return step
        raise EpistemicError(f"unknown step: {step_id}")

    def _evidence_items(self, evidence_refs: Iterable[str]) -> list[dict[str, Any]]:
        refs = list(dict.fromkeys(evidence_refs))
        missing = [ref for ref in refs if ref not in self.state["evidence"]]
        if missing:
            raise EpistemicError(f"unknown evidence refs: {', '.join(missing)}")
        return [self.state["evidence"][ref] for ref in refs]

    def register_tool(self, name: str, available: bool, detail: str = "") -> None:
        name = _require_text(name, "tool name")
        record = {"available": bool(available), "detail": detail.strip(), "checked_at": _now()}
        self.state["tools"][name] = record
        _append_event(self.state, "tool_checked", {"name": name, **record})

    def add_evidence(
        self,
        kind: str,
        summary: str,
        reference: str,
        *,
        actor: str,
        source: str = "local",
    ) -> str:
        kind = _require_text(kind, "evidence kind")
        summary = _require_text(summary, "evidence summary")
        reference = _require_text(reference, "evidence reference")
        actor = _require_text(actor, "evidence actor")
        evidence_id = _new_id("ev")
        item = {
            "id": evidence_id,
            "kind": kind,
            "summary": summary,
            "reference": reference,
            "source": _require_text(source, "evidence source"),
            "status": "unverified",
            "created_by": actor,
            "created_at": _now(),
            "review_history": [],
        }
        self.state["evidence"][evidence_id] = item
        _append_event(self.state, "evidence_added", item)
        return evidence_id

    def set_evidence_status(self, evidence_id: str, status: str, reason: str, *, actor: str) -> None:
        if evidence_id not in self.state["evidence"]:
            raise EpistemicError(f"unknown evidence: {evidence_id}")
        if status not in EVIDENCE_STATES:
            raise EpistemicError(f"invalid evidence status: {status}")
        reason = _require_text(reason, "status reason")
        actor = _require_text(actor, "review actor")
        evidence = self.state["evidence"][evidence_id]
        if status == "verified" and evidence["created_by"] == actor:
            raise EpistemicError("an evidence producer cannot verify the same evidence")
        old_status = evidence["status"]
        evidence["status"] = status
        review = {
            "from": old_status,
            "to": status,
            "reason": reason,
            "reviewed_by": actor,
            "reviewed_at": _now(),
        }
        evidence["review_history"].append(review)
        _append_event(
            self.state,
            "evidence_status_changed",
            {"evidence_id": evidence_id, **review},
        )

    def add_claim(
        self,
        statement: str,
        status: str,
        evidence_refs: Iterable[str] = (),
        *,
        blocking: bool = False,
    ) -> str:
        statement = _require_text(statement, "claim statement")
        if status not in CLAIM_STATES:
            raise EpistemicError(f"invalid claim status: {status}")
        evidence = self._evidence_items(evidence_refs)
        if status in {"observed", "inferred", "refuted"}:
            if not evidence:
                raise EpistemicError(f"{status} claim requires evidence")
            if any(item["status"] != "verified" for item in evidence):
                raise EpistemicError(f"{status} claim requires verified evidence")
        if status == "unknown" and evidence:
            raise EpistemicError("unknown claim must not pretend to have supporting evidence")
        claim_id = _new_id("claim")
        claim = {
            "id": claim_id,
            "statement": statement,
            "status": status,
            "evidence_refs": [item["id"] for item in evidence],
            "blocking": bool(blocking),
            "created_at": _now(),
            "resolved_at": None,
        }
        self.state["claims"][claim_id] = claim
        _append_event(self.state, "claim_added", claim)
        return claim_id

    def resolve_unknown(
        self, claim_id: str, status: str, evidence_refs: Iterable[str]
    ) -> None:
        claim = self.state["claims"].get(claim_id)
        if not claim:
            raise EpistemicError(f"unknown claim: {claim_id}")
        if claim["status"] != "unknown" or claim["resolved_at"] is not None:
            raise EpistemicError("only an unresolved unknown can be resolved")
        if status not in {"observed", "refuted"}:
            raise EpistemicError("an unknown resolves only to observed or refuted")
        evidence = self._evidence_items(evidence_refs)
        if not evidence or any(item["status"] != "verified" for item in evidence):
            raise EpistemicError("resolving an unknown requires verified evidence")
        claim["status"] = status
        claim["evidence_refs"] = [item["id"] for item in evidence]
        claim["resolved_at"] = _now()
        _append_event(
            self.state,
            "unknown_resolved",
            {"claim_id": claim_id, "status": status, "evidence_refs": claim["evidence_refs"]},
        )

    def start_step(self, step_id: str) -> None:
        step = self._step(step_id)
        if step["state"] != "pending":
            raise EpistemicError(f"step {step_id} is {step['state']}, not pending")
        unmet = [sid for sid in step["prerequisites"] if self._step(sid)["state"] != "verified"]
        if unmet:
            raise EpistemicError(f"step {step_id} has unmet prerequisites: {', '.join(unmet)}")
        step["state"] = "active"
        _append_event(self.state, "step_started", {"step_id": step_id})

    def verify_step(self, step_id: str, evidence_refs: Iterable[str], note: str = "") -> None:
        step = self._step(step_id)
        if step["state"] not in {"pending", "active", "failed", "blocked"}:
            raise EpistemicError(f"step {step_id} cannot be verified from {step['state']}")
        unmet = [sid for sid in step["prerequisites"] if self._step(sid)["state"] != "verified"]
        if unmet:
            raise EpistemicError(f"step {step_id} has unmet prerequisites: {', '.join(unmet)}")
        evidence = self._evidence_items(evidence_refs)
        if any(item["status"] != "verified" for item in evidence):
            raise EpistemicError("a verified step can reference only verified evidence")
        actual_kinds = {item["kind"] for item in evidence}
        required_kinds = set(step["required_evidence_kinds"])
        missing_kinds = sorted(required_kinds - actual_kinds)
        if missing_kinds:
            raise EpistemicError(f"step {step_id} lacks evidence kinds: {', '.join(missing_kinds)}")
        step["state"] = "verified"
        step["evidence_refs"] = [item["id"] for item in evidence]
        step["note"] = note.strip() or None
        self.state["last_successful_step_id"] = step_id
        self.state["last_error"] = None
        if step_id == "G6_DRY_RUN":
            self.state["phase"] = "TRAIN_EVAL_RELEASE"
        _append_event(
            self.state,
            "step_verified",
            {"step_id": step_id, "evidence_refs": step["evidence_refs"], "note": step["note"]},
        )

    def mark_step(self, step_id: str, state: str, reason: str) -> None:
        if state not in {"blocked", "failed"}:
            raise EpistemicError("mark_step state must be blocked or failed")
        step = self._step(step_id)
        if step["state"] == "verified":
            raise EpistemicError("a verified step cannot be rewritten; create corrective evidence")
        reason = _require_text(reason, "step reason")
        step["state"] = state
        step["note"] = reason
        self.state["last_error"] = {"step_id": step_id, "message": reason, "recorded_at": _now()}
        _append_event(self.state, f"step_{state}", {"step_id": step_id, "reason": reason})

    def _eligible_steps(self) -> list[dict[str, Any]]:
        eligible = []
        for step in self.state["steps"]:
            if step["state"] not in {"pending", "active", "failed", "blocked"}:
                continue
            if all(self._step(sid)["state"] == "verified" for sid in step["prerequisites"]):
                eligible.append(step)
        return eligible

    def guidance(self) -> dict[str, Any]:
        verify_event_chain(self.state)
        observed = [
            {"id": claim["id"], "statement": claim["statement"], "evidence_refs": claim["evidence_refs"]}
            for claim in self.state["claims"].values()
            if claim["status"] == "observed"
        ]
        inferences = [
            {"id": claim["id"], "statement": claim["statement"], "evidence_refs": claim["evidence_refs"]}
            for claim in self.state["claims"].values()
            if claim["status"] == "inferred"
        ]
        darkness = [
            {"id": claim["id"], "statement": claim["statement"], "blocking": claim["blocking"]}
            for claim in self.state["claims"].values()
            if claim["status"] == "unknown" and claim["resolved_at"] is None
        ]
        for step in self.state["steps"]:
            if step["state"] in {"blocked", "failed"}:
                darkness.append(
                    {"id": step["id"], "statement": step["note"], "blocking": True}
                )

        eligible = self._eligible_steps()
        active = [step for step in eligible if step["state"] == "active"]
        candidates = active or [step for step in eligible if step["state"] == "pending"]
        candidates.sort(key=lambda step: (EFFORT_RANK[step["effort"]], step["order"]))
        next_step = deepcopy(candidates[0]) if candidates else None

        remaining = [step for step in self.state["steps"] if step["state"] != "verified"]
        if next_step:
            reason = "Smallest currently reachable step with satisfied prerequisites."
        elif remaining:
            reason = "No step is safely reachable; resolve the recorded darkness or failed prerequisite."
        else:
            reason = "All declared steps are verified. Release still depends on recorded authority and risk acceptance."

        return {
            "principle": NIGHTLIGHT_PRINCIPLE,
            "mission_id": self.state["mission_id"],
            "target": self.state["goal"],
            "phase": self.state["phase"],
            "seen": {
                "last_verified_step": self.state["last_successful_step_id"],
                "observations": observed,
            },
            "inferences_not_facts": inferences,
            "darkness": darkness,
            "last_error": deepcopy(self.state["last_error"]),
            "available_tools": {
                name: item for name, item in self.state["tools"].items() if item["available"]
            },
            "next_step": next_step,
            "guidance_reason": reason,
            "event_chain_head": self.state["chain_head"],
        }

    def verify_integrity(self) -> dict[str, Any]:
        verify_event_chain(self.state)
        return {
            "valid": True,
            "events": len(self.state["events"]),
            "chain_head": self.state["chain_head"],
            "goal_hash": self.state["goal_hash"],
        }
