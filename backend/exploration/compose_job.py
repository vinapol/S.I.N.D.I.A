"""Worker isolé — un step compose causal A⊕B⇒C."""

from __future__ import annotations

import json
import sys
from core.identity import DEFAULT_USER_ID


def main() -> int:
    req = json.load(sys.stdin)
    try:
        from dotenv import load_dotenv
        from pathlib import Path

        load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)
    except Exception:
        pass

    from exploration.compose_causal import step

    out = step(user_id=str(req.get("user_id") or DEFAULT_USER_ID))
    sys.stdout.write(json.dumps(out, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
