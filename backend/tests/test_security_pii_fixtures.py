"""#31 — pas d'adresses email personnelles dans les fixtures de tests."""

from __future__ import annotations

import re
from pathlib import Path

_TESTS = Path(__file__).resolve().parent
_REAL_MAIL = re.compile(
    r"(?i)[a-z0-9._%+-]+@(?:gmail|yahoo|hotmail|outlook|live)\.com\b"
)


def test_no_personal_webmail_in_test_fixtures():
    hits: list[str] = []
    for path in sorted(_TESTS.glob("test_*.py")):
        text = path.read_text(encoding="utf-8")
        for match in _REAL_MAIL.finditer(text):
            hits.append(f"{path.name}:{match.group(0)}")
    assert hits == [], f"emails personnels dans fixtures : {hits}"
