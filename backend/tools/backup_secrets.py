"""Checklist secrets + export chiffré des chemins data / factures / .env."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import zipfile
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

_SECRET_KEYS = (
    "SERPER_API_KEY",
    "BRAVE_API_KEY",
    "DATABASE_URL",
    "NEO4J_PASSWORD",
    "LLM_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GOOGLE_CLIENT_SECRET",
    "SMTP_PASSWORD",
    "BACKUP_PASSPHRASE",
)

_PATH_KEYS = (
    "SINDIA_DATA_DIR",
    "MEDIA_PATH",
    "INVOICE_PATH",
    "INVOICES_PATH",
    "SINDIA_WORKSPACES",
    "SINDIA_CODE_PROJECTS_DIR",
)


def _backend_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _env_path() -> Path:
    return _backend_root() / ".env"


def _extract_passphrase(text: str) -> str | None:
    m = re.search(
        r"(?i)\b(?:passphrase|mot\s+de\s+passe\s+backup)\s*[:=]\s*[«\"']?([^\n«\"']+)",
        text or "",
    )
    return m.group(1).strip() if m else None


def secrets_checklist(user_id: str | None = None, **_extra) -> dict:
    """État des secrets / chemins (ok / missing) — pas de valeurs."""
    del user_id, _extra
    secrets = []
    for key in _SECRET_KEYS:
        val = (os.getenv(key) or "").strip()
        secrets.append(
            {
                "key": key,
                "present": bool(val),
                "hint": "set" if val else "missing",
            }
        )
    paths = []
    for key in _PATH_KEYS:
        raw = (os.getenv(key) or "").strip()
        p = Path(raw).expanduser() if raw else None
        exists = bool(p and p.exists())
        paths.append(
            {
                "key": key,
                "configured": bool(raw),
                "path": raw or None,
                "exists": exists,
            }
        )
    env_file = _env_path()
    missing_secrets = [s["key"] for s in secrets if not s["present"]]
    missing_paths = [
        p["key"]
        for p in paths
        if p["key"] in ("MEDIA_PATH", "INVOICE_PATH", "SINDIA_DATA_DIR")
        and not p["configured"]
    ]
    ok = env_file.is_file()
    return {
        "ok": ok,
        "env_file": str(env_file),
        "env_file_exists": env_file.is_file(),
        "secrets": secrets,
        "paths": paths,
        "missing_secrets": missing_secrets,
        "missing_paths": missing_paths,
        "reply": (
            f"Checklist secrets : {len(secrets) - len(missing_secrets)}/{len(secrets)} présents, "
            f"chemins configurés={sum(1 for p in paths if p['configured'])}. "
            + (
                "Prêt pour export chiffré (backup_sindia_data)."
                if ok
                else "Complète le fichier .env."
            )
        ),
    }


def _fernet(passphrase: str):
    try:
        from cryptography.fernet import Fernet
    except ImportError as exc:
        raise ImportError(
            "cryptography requis pour backup chiffré — pip install cryptography"
        ) from exc
    digest = hashlib.sha256(passphrase.encode("utf-8")).digest()
    key = base64.urlsafe_b64encode(digest)
    return Fernet(key)


def _collect_files(
    root: Path, *, max_files: int = 400, max_bytes: int = 40_000_000
) -> list[tuple[str, bytes]]:
    out: list[tuple[str, bytes]] = []
    total = 0
    if not root.exists():
        return out
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() in {".pyc", ".wav", ".mp3", ".lock"}:
            continue
        if any(part in {"__pycache__", ".git", "node_modules"} for part in path.parts):
            continue
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if total + len(data) > max_bytes:
            break
        rel = str(path.relative_to(root))
        out.append((rel, data))
        total += len(data)
        if len(out) >= max_files:
            break
    return out


def backup_sindia_data(
    user_id: str,
    passphrase: str | None = None,
    content: str | None = None,
    include_env: bool | str | None = True,
    **_extra,
) -> dict:
    """Zip chiffré : chemins data/factures (+ .env redacté optionnel)."""
    del _extra
    check = secrets_checklist()
    pwd = (passphrase or os.getenv("BACKUP_PASSPHRASE") or "").strip()
    if not pwd and content:
        pwd = _extract_passphrase(content) or ""
    if not pwd:
        return {
            "ok": False,
            "error": (
                "passphrase requise (arg passphrase ou env BACKUP_PASSPHRASE)."
            ),
            "checklist": check,
            "reply": "Indique une passphrase pour chiffrer le backup.",
        }

    try:
        fernet = _fernet(pwd)
    except ImportError as exc:
        return {"ok": False, "error": str(exc)}

    manifest: dict[str, Any] = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "user_id": user_id,
        "checklist": {
            "secrets_present": [s["key"] for s in check["secrets"] if s["present"]],
            "paths": check["paths"],
        },
    }

    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2)
        )

        if str(include_env).lower() not in ("0", "false", "no", "off"):
            env_p = _env_path()
            if env_p.is_file():
                lines_out = []
                for line in env_p.read_text(
                    encoding="utf-8", errors="replace"
                ).splitlines():
                    if "=" in line and not line.strip().startswith("#"):
                        k, _, v = line.partition("=")
                        key = k.strip()
                        if key in _SECRET_KEYS and v.strip():
                            lines_out.append(f"{key}=***REDACTED***")
                        else:
                            lines_out.append(line)
                    else:
                        lines_out.append(line)
                zf.writestr("env.redacted.env", "\n".join(lines_out) + "\n")

        for key in _PATH_KEYS:
            raw = (os.getenv(key) or "").strip()
            if not raw:
                continue
            root = Path(raw).expanduser()
            if not root.exists():
                continue
            prefix = key.lower()
            for rel, data in _collect_files(root):
                zf.writestr(f"paths/{prefix}/{rel}", data)

    plain = buf.getvalue()
    token = fernet.encrypt(plain)

    out_dir = Path(
        os.getenv("SINDIA_DATA_DIR")
        or os.getenv("MEDIA_PATH")
        or str(_backend_root() / "data")
    ).expanduser()
    if out_dir.name == "media":
        out_dir = out_dir.parent
    backup_dir = out_dir / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = backup_dir / f"sindia-backup-{stamp}.zip.enc"
    out_path.write_bytes(token)

    return {
        "ok": True,
        "path": str(out_path),
        "bytes": len(token),
        "plain_bytes": len(plain),
        "checklist": check,
        "reply": (
            f"Backup chiffré écrit : {out_path} ({len(token)} octets). "
            "Déchiffre avec la même passphrase (Fernet)."
        ),
    }
