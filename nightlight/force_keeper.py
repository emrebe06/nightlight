from __future__ import annotations

import time

from .force_channel import _mapping, _read


def main() -> None:
    """Hold only the shared-memory handle; never persist authorization data."""
    with _mapping() as mapping:
        print("READY", flush=True)
        saw_activity = False
        deadline = time.monotonic() + 2 * 60 * 60
        while time.monotonic() < deadline:
            payload = _read(mapping)
            active = any(payload.get(key) for key in ("request", "grant", "active_form"))
            saw_activity = saw_activity or active
            if saw_activity and not active:
                return
            time.sleep(0.25)


if __name__ == "__main__":
    main()
