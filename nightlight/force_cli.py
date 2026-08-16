from __future__ import annotations

import argparse
import json
import sys

from .force_channel import ForceChannelError, arm_force


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("request_id")
    parser.add_argument("--ttl", type=int, default=300)
    parser.add_argument("--actions", type=int, default=3)
    parser.add_argument("--attempts", type=int, default=8)
    parser.add_argument("--capability", action="append", required=True)
    args = parser.parse_args(argv)
    try:
        grant = arm_force(
            args.request_id,
            ttl_seconds=args.ttl,
            actions_per_form=args.actions,
            max_attempts=args.attempts,
            capabilities=args.capability,
        )
    except ForceChannelError as exc:
        print(f"nightlight-force: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    print(json.dumps({
        "armed": True,
        "request_id": grant["request_id"],
        "expires_at": grant["expires_at"],
        "actions_per_form": grant["actions_per_form"],
        "max_attempts": grant["max_attempts"],
        "capabilities": grant["capabilities"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

