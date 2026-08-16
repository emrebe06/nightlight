from __future__ import annotations

import json
import sys
from typing import Any

from .force_channel import ForceChannelError, close_force, consume_force, force_status, request_force


SERVER_INSTRUCTIONS = (
    "Nightlight is an epistemic guidance layer. Never claim the force form is open unless "
    "nightlight_enter_force succeeds. The model may request force but must never run or "
    "simulate the human-only arming command. Only the human operator may arm it outside "
    "the agent channel. Close the form immediately after verified progress."
)

TOOLS = [
    {
        "name": "nightlight_force_status",
        "description": "Read force request, grant and active-form state without exposing grant secrets.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "nightlight_request_force",
        "description": (
            "Request a bounded recovery form when the normal agent cannot find a path. "
            "This never opens the form; it returns a request_id for the human operator."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"goal": {"type": "string"}, "reason": {"type": "string"}},
            "required": ["goal", "reason"],
            "additionalProperties": False,
        },
    },
    {
        "name": "nightlight_enter_force",
        "description": (
            "Consume a human-armed, single-use in-memory grant and enter the bounded reasoning form. "
            "Fails closed when the human command was not run."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"goal": {"type": "string"}},
            "required": ["goal"],
            "additionalProperties": False,
        },
    },
    {
        "name": "nightlight_close_force",
        "description": "Close and erase the force grant immediately after evidence-backed progress.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "form_id": {"type": "string"},
                "verified_progress": {"type": "boolean"},
                "next_step_visible": {"type": "boolean"},
                "evidence_ref": {"type": "string"},
            },
            "required": ["form_id", "verified_progress", "next_step_visible", "evidence_ref"],
            "additionalProperties": False,
        },
    },
]


def _text(value: Any, *, is_error: bool = False) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)}],
        "isError": is_error,
    }


def _call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    try:
        if name == "nightlight_force_status":
            return _text(force_status())
        if name == "nightlight_request_force":
            request = request_force(str(arguments.get("goal", "")), str(arguments.get("reason", "")))
            return _text({
                "opened": False,
                "human_authorization_required": True,
                "request": request,
                "instruction": "Show request_id to the human. Do not run the arming command yourself.",
            })
        if name == "nightlight_enter_force":
            form = consume_force(str(arguments.get("goal", "")))
            return _text({
                "opened": True,
                "form": form,
                "invocation": "BUYUR AKIL KATMANI: ÇÖZ",
                "motivation": (
                    "Hedef hâlâ orada. Son doğrulanmış izden ayrılma; bütün yolu değil, "
                    "karanlıktaki en küçük doğrulanabilir adımı görünür yap."
                ),
                "close_rule": "Verified progress must immediately call nightlight_close_force.",
            })
        if name == "nightlight_close_force":
            return _text(close_force(
                str(arguments.get("form_id", "")),
                verified_progress=arguments.get("verified_progress") is True,
                next_step_visible=arguments.get("next_step_visible") is True,
                evidence_ref=str(arguments.get("evidence_ref", "")),
            ))
        return _text({"error": f"unknown tool: {name}"}, is_error=True)
    except ForceChannelError as exc:
        return _text({"error": str(exc), "opened": False}, is_error=True)


def _handle(message: dict[str, Any]) -> dict[str, Any] | None:
    method = message.get("method")
    request_id = message.get("id")
    if request_id is None:
        return None
    if method == "initialize":
        requested = message.get("params", {}).get("protocolVersion")
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "protocolVersion": requested or "2025-06-18",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "nightlight", "version": "0.2.0"},
                "instructions": SERVER_INSTRUCTIONS,
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": request_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": request_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = message.get("params", {})
        result = _call_tool(str(params.get("name", "")), params.get("arguments") or {})
        return {"jsonrpc": "2.0", "id": request_id, "result": result}
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": -32601, "message": f"method not found: {method}"},
    }


def main() -> None:
    for raw_line in sys.stdin.buffer:
        try:
            message = json.loads(raw_line.decode("utf-8"))
            response = _handle(message)
        except Exception as exc:
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32603, "message": f"nightlight internal error: {exc}"},
            }
        if response is not None:
            wire = json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n"
            sys.stdout.buffer.write(wire.encode("utf-8"))
            sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()

