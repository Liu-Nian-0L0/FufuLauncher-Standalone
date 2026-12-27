"""Docker healthcheck using only the Python standard library."""

from __future__ import annotations

import json
import sys
from urllib.request import ProxyHandler, build_opener


def main() -> int:
    # Bypass any proxy variables for the loopback check.
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open("http://127.0.0.1:8080/healthz", timeout=4) as response:
            if response.status != 200:
                return 1
            payload = json.loads(response.read(65536).decode("utf-8"))
            ok = payload.get("status") == "ok" and payload.get("service") == "fufu-standalone"
            return 0 if ok else 1
    except Exception as exc:  # noqa: BLE001 - healthcheck must only signal failure
        print(f"healthcheck failed: {type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
