"""Opérations FS workspace — list / read / write / patch / search."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

from ide import config
from ide.backend_base import ExecBackend
from ide.paths import PathError, resolve_in_workspace, workspace_dir
from ide.quota import check_write_allowed, quota_snapshot
from ide.types import error_result, make_result


def list_dir(slug: str, rel: str = ".") -> dict[str, Any]:
    t0 = time.monotonic()
    try:
        path = resolve_in_workspace(slug, rel or ".", must_exist=True)
        if not path.is_dir():
            return error_result("pas un répertoire", duration_ms=_ms(t0))
        entries: list[dict[str, Any]] = []
        for child in sorted(path.iterdir()):
            try:
                is_link = child.is_symlink()
                kind = "symlink" if is_link else ("dir" if child.is_dir() else "file")
                size = 0
                if kind == "file" and not is_link:
                    size = child.stat().st_size
                entries.append(
                    {
                        "name": child.name,
                        "type": kind,
                        "size": size,
                    }
                )
            except OSError:
                continue
        ws = workspace_dir(slug)
        return make_result(
            status="ok",
            duration_ms=_ms(t0),
            entries=entries,
            path=rel or ".",
            quota=quota_snapshot(ws),
        )
    except PathError as exc:
        return error_result(str(exc), duration_ms=_ms(t0))
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def read_file(
    slug: str,
    rel: str,
    *,
    max_bytes: int | None = None,
) -> dict[str, Any]:
    t0 = time.monotonic()
    try:
        path = resolve_in_workspace(slug, rel, must_exist=True)
        if path.is_dir():
            return error_result("est un répertoire", duration_ms=_ms(t0))
        limit = int(max_bytes) if max_bytes is not None else int(config.IDE_OUTPUT_MAX_BYTES)
        data = path.read_bytes()
        truncated = len(data) > limit
        chunk = data[:limit]
        try:
            text = chunk.decode("utf-8")
            binary = False
        except UnicodeDecodeError:
            text = chunk.decode("utf-8", errors="replace")
            binary = True
        ws = workspace_dir(slug)
        return make_result(
            status="ok",
            duration_ms=_ms(t0),
            stdout=text,
            content=text,
            binary=binary,
            truncated=truncated,
            size=len(data),
            path=rel,
            quota=quota_snapshot(ws),
        )
    except PathError as exc:
        return error_result(str(exc), duration_ms=_ms(t0))
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def write_file(
    slug: str,
    rel: str,
    content: str | bytes,
    *,
    create_parents: bool = True,
) -> dict[str, Any]:
    t0 = time.monotonic()
    try:
        ws = workspace_dir(slug)
        if isinstance(content, bytes):
            raw = content
        else:
            raw = str(content).encode("utf-8")

        # Estime delta (remplace fichier existant si présent)
        existing = 0
        try:
            existing_path = resolve_in_workspace(slug, rel, must_exist=True)
            if existing_path.is_file() and not existing_path.is_symlink():
                existing = existing_path.stat().st_size
        except PathError:
            existing = 0

        additional = max(0, len(raw) - existing)
        ok, snap, reason = check_write_allowed(ws, additional_bytes=additional)
        if not ok:
            return error_result(
                reason or "quota",
                duration_ms=_ms(t0),
                quota=snap,
            )

        path = resolve_in_workspace(slug, rel, must_exist=False)
        if path.exists() and path.is_symlink():
            return error_result("écriture sur symlink refusée", duration_ms=_ms(t0), quota=snap)
        if create_parents:
            path.parent.mkdir(parents=True, exist_ok=True)
            # Re-valide parent sous ws
            if not _under_ws(path.parent, ws):
                return error_result("parent hors workspace", duration_ms=_ms(t0), quota=snap)

        path.write_bytes(raw)
        return make_result(
            status="ok",
            duration_ms=_ms(t0),
            files_changed=[rel],
            path=rel,
            size=len(raw),
            quota=quota_snapshot(ws),
        )
    except PathError as exc:
        return error_result(str(exc), duration_ms=_ms(t0))
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def apply_patch(slug: str, unified_diff: str) -> dict[str, Any]:
    """Applique un unified diff simple (un fichier, hunks séquentiels)."""
    t0 = time.monotonic()
    try:
        parsed = _parse_simple_unified(unified_diff)
        if parsed.get("error"):
            return error_result(str(parsed["error"]), duration_ms=_ms(t0))
        rel = str(parsed["path"])
        old_text = ""
        try:
            existing = resolve_in_workspace(slug, rel, must_exist=True)
            if existing.is_file():
                old_text = existing.read_text(encoding="utf-8")
        except PathError:
            old_text = ""

        new_text, err = _apply_hunks(old_text, parsed["hunks"])
        if err:
            return error_result(err, duration_ms=_ms(t0))
        return write_file(slug, rel, new_text)
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def search(
    slug: str,
    pattern: str,
    *,
    path: str = ".",
    max_hits: int = 200,
    backend: ExecBackend | None = None,
) -> dict[str, Any]:
    """rg via backend podman si fourni ; sinon parcours Python (fake/bwrap)."""
    t0 = time.monotonic()
    try:
        if backend is not None and getattr(backend, "name", "") == "podman":
            return backend.search(slug, pattern, path=path, max_hits=max_hits)

        root = resolve_in_workspace(slug, path or ".", must_exist=True)
        rx = re.compile(pattern)
        hits: list[dict[str, Any]] = []
        ws = workspace_dir(slug).resolve()

        def _walk(base: Path) -> None:
            if len(hits) >= max_hits:
                return
            if base.is_symlink():
                return
            if base.is_file():
                try:
                    text = base.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError):
                    return
                for i, line in enumerate(text.splitlines(), start=1):
                    if rx.search(line):
                        try:
                            rel = str(base.resolve().relative_to(ws))
                        except ValueError:
                            return
                        hits.append({"path": rel, "line": i, "text": line[:500]})
                        if len(hits) >= max_hits:
                            return
                return
            if base.is_dir():
                try:
                    children = list(base.iterdir())
                except OSError:
                    return
                for child in children:
                    if child.is_symlink():
                        continue
                    _walk(child)

        _walk(root)
        return make_result(
            status="ok",
            duration_ms=_ms(t0),
            hits=hits,
            quota=quota_snapshot(workspace_dir(slug)),
        )
    except re.error as exc:
        return error_result(f"regex invalide: {exc}", duration_ms=_ms(t0))
    except PathError as exc:
        return error_result(str(exc), duration_ms=_ms(t0))
    except Exception as exc:  # noqa: BLE001
        return error_result(str(exc), duration_ms=_ms(t0))


def _under_ws(path: Path, ws: Path) -> bool:
    try:
        path.resolve().relative_to(ws.resolve())
        return True
    except ValueError:
        return path.resolve() == ws.resolve()


def _parse_simple_unified(diff: str) -> dict[str, Any]:
    lines = (diff or "").splitlines()
    path = None
    hunks: list[dict[str, Any]] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("--- "):
            i += 1
            continue
        if line.startswith("+++ "):
            raw = line[4:].strip()
            if raw.startswith("b/"):
                raw = raw[2:]
            path = raw
            i += 1
            continue
        if line.startswith("@@"):
            m = re.match(r"^@@\s+-(\d+)(?:,(\d+))?\s+\+(\d+)(?:,(\d+))?\s+@@", line)
            if not m:
                return {"error": f"hunk invalide: {line}"}
            old_start = int(m.group(1))
            body: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].startswith("@@") and not lines[i].startswith("--- "):
                body.append(lines[i])
                i += 1
            hunks.append({"old_start": old_start, "body": body})
            continue
        i += 1
    if not path:
        return {"error": "fichier cible absent du diff (+++ )"}
    return {"path": path, "hunks": hunks}


def _apply_hunks(text: str, hunks: list[dict[str, Any]]) -> tuple[str, str | None]:
    lines = text.splitlines(keepends=True)
    # Normalise sans keepends pour matching, reconstruit avec \n
    plain = text.splitlines()
    offset = 0
    for hunk in hunks:
        start = int(hunk["old_start"]) - 1 + offset
        body: list[str] = hunk["body"]
        old_chunk: list[str] = []
        new_chunk: list[str] = []
        for raw in body:
            if raw.startswith("\\"):
                continue
            if raw.startswith("-"):
                old_chunk.append(raw[1:])
            elif raw.startswith("+"):
                new_chunk.append(raw[1:])
            elif raw.startswith(" "):
                old_chunk.append(raw[1:])
                new_chunk.append(raw[1:])
            else:
                # contexte sans préfixe
                old_chunk.append(raw)
                new_chunk.append(raw)
        end = start + len(old_chunk)
        if start < 0 or end > len(plain):
            return text, "hunk hors limites"
        if plain[start:end] != old_chunk:
            return text, "contexte hunk ne correspond pas"
        plain[start:end] = new_chunk
        offset += len(new_chunk) - len(old_chunk)
    return "\n".join(plain) + ("\n" if text.endswith("\n") and plain else ""), None


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)
