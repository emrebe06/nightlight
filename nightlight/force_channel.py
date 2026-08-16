from __future__ import annotations

import hashlib
import json
import mmap
import subprocess
import secrets
import struct
import sys
import time
from contextlib import contextmanager
from typing import Any, Iterator


MAP_TAG = "Local\\NightlightForceGateV1"
MAP_SIZE = 16 * 1024
HEADER_SIZE = 8
CHANNEL_VERSION = 1


class ForceChannelError(RuntimeError):
    pass


def _empty() -> dict[str, Any]:
    return {"version": CHANNEL_VERSION, "request": None, "grant": None, "active_form": None}


@contextmanager
def _mapping() -> Iterator[mmap.mmap]:
    mapping = mmap.mmap(-1, MAP_SIZE, tagname=MAP_TAG, access=mmap.ACCESS_WRITE)
    try:
        yield mapping
    finally:
        mapping.close()


def _checksum(payload: dict[str, Any]) -> str:
    unsigned = {key: value for key, value in payload.items() if key != "checksum"}
    raw = json.dumps(unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _read(mapping: mmap.mmap) -> dict[str, Any]:
    for _ in range(4):
        mapping.seek(0)
        size = struct.unpack(">Q", mapping.read(HEADER_SIZE))[0]
        if size == 0:
            return _empty()
        if size > MAP_SIZE - HEADER_SIZE:
            raise ForceChannelError("shared-memory payload exceeds channel capacity")
        raw = mapping.read(size)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            time.sleep(0.005)
            continue
        checksum = payload.get("checksum")
        if isinstance(checksum, str) and secrets.compare_digest(checksum, _checksum(payload)):
            return payload
        time.sleep(0.005)
    raise ForceChannelError("shared-memory grant update or integrity failure")


def _write(mapping: mmap.mmap, payload: dict[str, Any]) -> None:
    value = dict(payload)
    value["checksum"] = _checksum(value)
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAP_SIZE - HEADER_SIZE:
        raise ForceChannelError("shared-memory payload exceeds channel capacity")
    mapping.seek(0)
    mapping.write(struct.pack(">Q", 0))
    mapping.flush()
    mapping.seek(HEADER_SIZE)
    mapping.write(raw)
    remaining = MAP_SIZE - HEADER_SIZE - len(raw)
    if remaining:
        mapping.write(b"\0" * remaining)
    mapping.flush()
    mapping.seek(0)
    mapping.write(struct.pack(">Q", len(raw)))
    mapping.flush()


def _start_keeper(mapping: mmap.mmap) -> None:
    """Keep the Windows named mapping alive between MCP and CLI processes."""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    process = subprocess.Popen(
        [sys.executable, "-m", "nightlight.force_keeper"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        creationflags=creationflags,
    )
    assert process.stdout is not None
    ready = process.stdout.readline().strip()
    process.stdout.close()
    if ready != "READY":
        process.terminate()
        raise ForceChannelError("force shared-memory keeper failed to start")


def request_force(goal: str, reason: str) -> dict[str, Any]:
    goal = goal.strip()
    reason = reason.strip()
    if not goal or not reason:
        raise ForceChannelError("goal and reason are required")
    request = {
        "request_id": f"req_{secrets.token_hex(12)}",
        "goal_hash": hashlib.sha256(goal.encode("utf-8")).hexdigest(),
        "reason": reason,
        "created_at": int(time.time()),
    }
    with _mapping() as mapping:
        # The current handle stays open until the keeper confirms that it has
        # opened the same mapping, so authorization state cannot disappear in
        # the handoff. No request or grant material is written to disk.
        _start_keeper(mapping)
        payload = _read(mapping)
        if payload.get("active_form"):
            raise ForceChannelError("a force form is already active")
        payload["request"] = request
        payload["grant"] = None
        _write(mapping, payload)
    return request


def arm_force(
    request_id: str,
    *,
    ttl_seconds: int,
    actions_per_form: int,
    max_attempts: int,
    capabilities: list[str],
) -> dict[str, Any]:
    if not 1 <= ttl_seconds <= 3600:
        raise ForceChannelError("ttl_seconds must be between 1 and 3600")
    if not 1 <= actions_per_form <= 32:
        raise ForceChannelError("actions_per_form must be between 1 and 32")
    if not 1 <= max_attempts <= 64:
        raise ForceChannelError("max_attempts must be between 1 and 64")
    clean_capabilities = sorted({item.strip() for item in capabilities if item.strip()})
    if not clean_capabilities:
        raise ForceChannelError("at least one capability is required")
    with _mapping() as mapping:
        payload = _read(mapping)
        request = payload.get("request")
        if not request or request.get("request_id") != request_id:
            raise ForceChannelError("request_id does not match the pending force request")
        if payload.get("active_form"):
            raise ForceChannelError("a force form is already active")
        now = int(time.time())
        grant = {
            "grant_id": f"grant_{secrets.token_hex(16)}",
            "request_id": request_id,
            "goal_hash": request["goal_hash"],
            "issued_at": now,
            "expires_at": now + ttl_seconds,
            "actions_per_form": actions_per_form,
            "max_attempts": max_attempts,
            "capabilities": clean_capabilities,
            "consumed": False,
        }
        payload["grant"] = grant
        _write(mapping, payload)
    return grant


def consume_force(goal: str) -> dict[str, Any]:
    goal_hash = hashlib.sha256(goal.strip().encode("utf-8")).hexdigest()
    with _mapping() as mapping:
        payload = _read(mapping)
        request = payload.get("request")
        grant = payload.get("grant")
        if not request or not grant:
            raise ForceChannelError("human force grant is absent")
        if grant.get("consumed"):
            raise ForceChannelError("human force grant was already consumed")
        if grant.get("request_id") != request.get("request_id"):
            raise ForceChannelError("grant/request mismatch")
        if grant.get("goal_hash") != goal_hash:
            raise ForceChannelError("goal drift detected")
        if int(time.time()) > int(grant.get("expires_at", 0)):
            payload["grant"] = None
            _write(mapping, payload)
            raise ForceChannelError("human force grant expired")
        form = {
            "form_id": f"form_{secrets.token_hex(12)}",
            "grant_id": grant["grant_id"],
            "request_id": grant["request_id"],
            "goal_hash": goal_hash,
            "opened_at": int(time.time()),
            "expires_at": grant["expires_at"],
            "actions_remaining": grant["actions_per_form"],
            "attempts_remaining": grant["max_attempts"],
            "capabilities": grant["capabilities"],
        }
        grant["consumed"] = True
        payload["grant"] = grant
        payload["active_form"] = form
        _write(mapping, payload)
    return form


def close_force(
    form_id: str,
    *,
    verified_progress: bool,
    next_step_visible: bool,
    evidence_ref: str,
) -> dict[str, Any]:
    evidence_ref = evidence_ref.strip()
    with _mapping() as mapping:
        payload = _read(mapping)
        form = payload.get("active_form")
        if not form or form.get("form_id") != form_id:
            raise ForceChannelError("active form does not match")
        if not verified_progress or not next_step_visible or not evidence_ref:
            raise ForceChannelError("form closes only with evidence-backed visible progress")
        result = {
            "form_id": form_id,
            "closed": True,
            "closed_at": int(time.time()),
            "evidence_ref": evidence_ref,
            "directive": "DOĞRULANMIŞ İLERLEME BULUNDU: FORMU KAPAT",
        }
        payload["active_form"] = None
        payload["grant"] = None
        payload["request"] = None
        _write(mapping, payload)
    return result


def force_status() -> dict[str, Any]:
    with _mapping() as mapping:
        payload = _read(mapping)
    grant = payload.get("grant")
    if grant:
        grant = {key: value for key, value in grant.items() if key != "grant_id"}
    return {"request": payload.get("request"), "grant": grant, "active_form": payload.get("active_form")}
