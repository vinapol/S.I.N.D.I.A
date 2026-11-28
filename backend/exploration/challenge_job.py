"""Worker isolé pour un challenge L2 — un segfault ne tue pas uvicorn."""

from __future__ import annotations

import json
import os
import sys
from core.identity import DEFAULT_USER_ID


def main() -> int:
    req = json.load(sys.stdin)
    # charge .env backend si lancé hors uvicorn
    try:
        from dotenv import load_dotenv
        from pathlib import Path

        load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)
    except Exception:
        pass

    os.environ.setdefault("LEVEL2_ENABLED", "1")
    from exploration.engine import step_challenge

    out = step_challenge(
        user_id=str(req.get("user_id") or DEFAULT_USER_ID),
        challenge_id=req.get("challenge_id"),
    )
    sys.stdout.write(json.dumps(out, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
