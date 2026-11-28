#!/usr/bin/env python3
"""Point d'entrée seed profil.

1. Si `seed_profile.local.py` existe (gitignoré) → profil perso local
2. Sinon → `seed_example_profile.py` (exemple public / clone)
"""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_LOCAL = _HERE / "seed_profile.local.py"
_EXAMPLE = _HERE / "seed_example_profile.py"


def main() -> int:
    target = _LOCAL if _LOCAL.is_file() else _EXAMPLE
    print(f"→ {target.name}")
    runpy.run_path(str(target), run_name="__main__")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
