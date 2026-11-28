#!/usr/bin/env python3
"""Fulfill les 6 tool_requests web_explore une fois Postgres dispo.

Usage (depuis sindia/backend) :
  ../.venv/bin/python scripts/fulfill_explore_tools.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from core.identity import DEFAULT_USER_ID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from world.tool_request import fulfill, rebuild_inbox  # noqa: E402

JOBS = [
    ("0e768fb9-443d-47e8-a712-8ef480f38796", "ocr_pdf", ["ocr", "pdf", "scan"]),
    ("7638cfd3-7d24-4d06-82c6-103e751c19fe", "github_rest", ["github", "issue", "issues"]),
    ("8112a78b-484a-4e78-8d84-4d192d6479cb", "speech_text", ["speech", "transcription", "audio"]),
    ("b201efce-6dd0-4ecd-8f7f-6ad965653c6a", "whisper_speech", ["whisper", "stt", "transcription"]),
    ("e0166e6f-ee9d-4cf3-95f5-9e546237939d", "weather_free", ["meteo", "weather", "temps"]),
    ("e7120179-da7d-4fa6-adfb-cc75b8bae1c7", "pdf_adobe", ["pdf", "adobe", "ocr"]),
]


def main() -> int:
    ok_n = 0
    for rid, tool, conds in JOBS:
        out = fulfill(DEFAULT_USER_ID, rid, tool_name=tool, conditions=conds)
        print(json.dumps({"tool": tool, **{k: out.get(k) for k in ("ok", "statut", "already", "error")}}, ensure_ascii=False))
        if out.get("ok"):
            ok_n += 1
    inbox = rebuild_inbox(user_id=DEFAULT_USER_ID)
    print(json.dumps({"inbox": inbox, "fulfilled_ok": ok_n, "total": len(JOBS)}, ensure_ascii=False))
    return 0 if ok_n == len(JOBS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
