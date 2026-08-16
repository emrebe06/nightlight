from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Callable

from .core import EpistemicError, Nightlight, create_training_mission, load_mission, save_mission


def _write_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))


def _load_engine(path: str) -> Nightlight:
    return Nightlight(load_mission(path))


def _mutate(path: str, operation: Callable[[Nightlight], Any]) -> Any:
    engine = _load_engine(path)
    result = operation(engine)
    save_mission(path, engine.state)
    return result


def _cmd_init(args: argparse.Namespace) -> None:
    path = Path(args.state)
    if path.exists() and not args.force:
        raise EpistemicError(f"state already exists: {path}; use --force to replace it")
    state = create_training_mission(args.goal, args.mission_id)
    save_mission(path, state)
    _write_json({"created": str(path.resolve()), "mission_id": state["mission_id"]})


def _cmd_status(args: argparse.Namespace) -> None:
    guide = _load_engine(args.state).guidance()
    if args.json:
        _write_json(guide)
        return
    print("NIGHTLIGHT")
    print(f"Target : {guide['target']}")
    print(f"Phase  : {guide['phase']}")
    print(f"Seen   : {guide['seen']['last_verified_step'] or 'No verified step yet'}")
    if guide["darkness"]:
        print("Dark   :")
        for item in guide["darkness"]:
            marker = "BLOCKING" if item["blocking"] else "unknown"
            print(f"  - [{marker}] {item['statement']}")
    else:
        print("Dark   : No explicitly recorded unknowns")
    if guide["inferences_not_facts"]:
        print("Infer  :")
        for item in guide["inferences_not_facts"]:
            print(f"  - {item['statement']}")
    step = guide["next_step"]
    if step:
        print(f"Next   : {step['id']} — {step['description']}")
        print(f"Verify : {step['verification']}")
        print(f"Needs  : {', '.join(step['required_evidence_kinds'])}")
    else:
        print("Next   : No safely reachable step")
    print(f"Why    : {guide['guidance_reason']}")


def _cmd_evidence_add(args: argparse.Namespace) -> None:
    evidence_id = _mutate(
        args.state,
        lambda engine: engine.add_evidence(
            args.kind,
            args.summary,
            args.reference,
            actor=args.actor,
            source=args.source,
        ),
    )
    _write_json({"evidence_id": evidence_id, "status": "unverified", "created_by": args.actor})


def _cmd_evidence_set(args: argparse.Namespace) -> None:
    _mutate(
        args.state,
        lambda engine: engine.set_evidence_status(
            args.evidence_id, args.status, args.reason, actor=args.actor
        ),
    )
    _write_json({"evidence_id": args.evidence_id, "status": args.status})


def _cmd_claim(args: argparse.Namespace) -> None:
    claim_id = _mutate(
        args.state,
        lambda engine: engine.add_claim(
            args.statement,
            args.status,
            args.evidence,
            blocking=args.blocking,
        ),
    )
    _write_json({"claim_id": claim_id, "status": args.status})


def _cmd_resolve(args: argparse.Namespace) -> None:
    _mutate(
        args.state,
        lambda engine: engine.resolve_unknown(args.claim_id, args.status, args.evidence),
    )
    _write_json({"claim_id": args.claim_id, "status": args.status})


def _cmd_tool(args: argparse.Namespace) -> None:
    _mutate(
        args.state,
        lambda engine: engine.register_tool(args.name, args.available, args.detail),
    )
    _write_json({"tool": args.name, "available": args.available})


def _cmd_step_start(args: argparse.Namespace) -> None:
    _mutate(args.state, lambda engine: engine.start_step(args.step_id))
    _write_json({"step_id": args.step_id, "state": "active"})


def _cmd_step_verify(args: argparse.Namespace) -> None:
    _mutate(
        args.state,
        lambda engine: engine.verify_step(args.step_id, args.evidence, args.note),
    )
    _write_json({"step_id": args.step_id, "state": "verified"})


def _cmd_step_mark(args: argparse.Namespace) -> None:
    _mutate(
        args.state,
        lambda engine: engine.mark_step(args.step_id, args.result, args.reason),
    )
    _write_json({"step_id": args.step_id, "state": args.result})


def _cmd_audit(args: argparse.Namespace) -> None:
    _write_json(_load_engine(args.state).verify_integrity())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nightlight",
        description="Show an agent what is seen, what is dark, and the next verifiable step.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="create an LLM-training mission state")
    init.add_argument("state", help="path to mission state JSON")
    init.add_argument("--goal", required=True)
    init.add_argument("--mission-id")
    init.add_argument("--force", action="store_true")
    init.set_defaults(handler=_cmd_init)

    status = sub.add_parser("status", help="show the epistemic snapshot and next step")
    status.add_argument("state")
    status.add_argument("--json", action="store_true")
    status.set_defaults(handler=_cmd_status)

    evidence = sub.add_parser("evidence", help="add or review evidence")
    evidence_sub = evidence.add_subparsers(dest="evidence_command", required=True)
    evidence_add = evidence_sub.add_parser("add")
    evidence_add.add_argument("state")
    evidence_add.add_argument("--kind", required=True)
    evidence_add.add_argument("--summary", required=True)
    evidence_add.add_argument("--reference", required=True)
    evidence_add.add_argument("--source", default="local")
    evidence_add.add_argument("--actor", required=True, help="producer identity")
    evidence_add.set_defaults(handler=_cmd_evidence_add)
    evidence_set = evidence_sub.add_parser("set-status")
    evidence_set.add_argument("state")
    evidence_set.add_argument("evidence_id")
    evidence_set.add_argument("status", choices=["unverified", "verified", "rejected"])
    evidence_set.add_argument("--reason", required=True)
    evidence_set.add_argument("--actor", required=True, help="reviewer identity")
    evidence_set.set_defaults(handler=_cmd_evidence_set)

    claim = sub.add_parser("claim", help="record observed, inferred, unknown or refuted state")
    claim.add_argument("state")
    claim.add_argument("status", choices=["observed", "inferred", "unknown", "refuted"])
    claim.add_argument("--statement", required=True)
    claim.add_argument("--evidence", action="append", default=[])
    claim.add_argument("--blocking", action="store_true")
    claim.set_defaults(handler=_cmd_claim)

    resolve = sub.add_parser("resolve", help="resolve a recorded unknown with verified evidence")
    resolve.add_argument("state")
    resolve.add_argument("claim_id")
    resolve.add_argument("status", choices=["observed", "refuted"])
    resolve.add_argument("--evidence", action="append", required=True)
    resolve.set_defaults(handler=_cmd_resolve)

    tool = sub.add_parser("tool", help="record tool availability")
    tool.add_argument("state")
    tool.add_argument("name")
    availability = tool.add_mutually_exclusive_group(required=True)
    availability.add_argument("--available", action="store_true")
    availability.add_argument("--unavailable", dest="available", action="store_false")
    tool.add_argument("--detail", default="")
    tool.set_defaults(handler=_cmd_tool)

    step = sub.add_parser("step", help="start, verify, block or fail a workflow step")
    step_sub = step.add_subparsers(dest="step_command", required=True)
    step_start = step_sub.add_parser("start")
    step_start.add_argument("state")
    step_start.add_argument("step_id")
    step_start.set_defaults(handler=_cmd_step_start)
    step_verify = step_sub.add_parser("verify")
    step_verify.add_argument("state")
    step_verify.add_argument("step_id")
    step_verify.add_argument("--evidence", action="append", required=True)
    step_verify.add_argument("--note", default="")
    step_verify.set_defaults(handler=_cmd_step_verify)
    step_mark = step_sub.add_parser("mark")
    step_mark.add_argument("state")
    step_mark.add_argument("step_id")
    step_mark.add_argument("result", choices=["blocked", "failed"])
    step_mark.add_argument("--reason", required=True)
    step_mark.set_defaults(handler=_cmd_step_mark)

    audit = sub.add_parser("audit", help="verify the immutable event chain")
    audit.add_argument("state")
    audit.set_defaults(handler=_cmd_audit)
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        args.handler(args)
    except (EpistemicError, OSError, json.JSONDecodeError) as exc:
        print(f"nightlight: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
