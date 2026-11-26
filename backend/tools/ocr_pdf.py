"""OCR / extraction PDF locale (pas Adobe cloud).

Ordre : texte pypdf → sinon pdftoppm + tesseract si dispo.
``pdf_adobe`` = même implémentation (remplaçant local de la demande explore).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from tools.file_ops import _guard, _resolve

_MAX_CHARS = int(os.getenv("OCR_PDF_MAX_CHARS", "12000"))
_MAX_PAGES = int(os.getenv("OCR_PDF_MAX_PAGES", "8"))


def _pypdf_text(path: Path) -> tuple[str, int]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    parts = [(page.extract_text() or "") for page in reader.pages]
    return "\n".join(parts).strip(), len(reader.pages)


def _tesseract_ocr(path: Path, *, max_pages: int, lang: str) -> tuple[str | None, str | None]:
    if not shutil.which("pdftoppm"):
        return None, "pdftoppm absent (poppler-utils)"
    if not shutil.which("tesseract"):
        return None, "tesseract absent — apt install tesseract-ocr tesseract-ocr-fra"
    with tempfile.TemporaryDirectory(prefix="sindia_ocr_") as tmp:
        prefix = str(Path(tmp) / "page")
        try:
            subprocess.run(
                ["pdftoppm", "-png", "-f", "1", "-l", str(max_pages), str(path), prefix],
                check=True,
                capture_output=True,
                timeout=120,
            )
        except Exception as e:
            return None, f"pdftoppm: {e}"
        texts: list[str] = []
        for img in sorted(Path(tmp).glob("page*.png")):
            try:
                out = subprocess.run(
                    ["tesseract", str(img), "stdout", "-l", lang],
                    check=True,
                    capture_output=True,
                    timeout=120,
                )
                texts.append(out.stdout.decode("utf-8", errors="replace"))
            except Exception as e:
                return None, f"tesseract: {e}"
        return "\n".join(texts).strip(), None


def _run_pdf(
    *,
    user_id: str,
    tool: str,
    path: str | None,
    query: str | None,
    max_chars: int | None,
    lang: str,
) -> dict[str, Any]:
    raw = (path or query or "").strip()
    if not raw:
        return {"ok": False, "error": "path (ou query) vers un .pdf requis"}
    p = _resolve(raw, user_id=user_id)
    err = _guard(p)
    if err:
        return {"ok": False, "error": err, "path": str(p)}
    if not p.is_file() or p.suffix.casefold() != ".pdf":
        return {"ok": False, "error": "fichier .pdf introuvable", "path": str(p)}

    method = "pypdf"
    try:
        text, n_pages = _pypdf_text(p)
    except Exception as e:
        return {"ok": False, "error": f"PDF illisible : {e}", "path": str(p)}

    ocr_note = None
    if len(text.strip()) < 40:
        ocr_text, ocr_err = _tesseract_ocr(
            p, max_pages=min(_MAX_PAGES, max(1, n_pages)), lang=lang or "fra+eng"
        )
        if ocr_text:
            text = ocr_text
            method = "tesseract"
        else:
            ocr_note = ocr_err or "OCR indisponible"
            if not text.strip():
                return {
                    "ok": False,
                    "error": (
                        "PDF sans texte extractible. "
                        + (ocr_note or "Installe tesseract-ocr pour l'OCR.")
                    ),
                    "path": str(p),
                    "pages": n_pages,
                    "method": method,
                }

    cap = max(500, min(int(max_chars or _MAX_CHARS), 50000))
    preview = text if len(text) <= cap else text[:cap] + "\n…"
    out: dict[str, Any] = {
        "ok": True,
        "tool": tool,
        "path": str(p),
        "pages": n_pages,
        "chars": len(text),
        "method": method,
        "summary": f"{p.name} — {len(text)} car. via {method}",
        "data": [{"title": p.name, "path": str(p), "text": preview}],
    }
    if ocr_note and method == "pypdf":
        out["ocr_note"] = ocr_note
    return out


def ocr_pdf(
    user_id: str,
    path: str | None = None,
    query: str | None = None,
    max_chars: int | None = None,
    lang: str = "fra+eng",
) -> dict[str, Any]:
    """Extrait le texte d'un PDF (OCR si scan + tesseract)."""
    return _run_pdf(
        user_id=user_id,
        tool="ocr_pdf",
        path=path,
        query=query,
        max_chars=max_chars,
        lang=lang,
    )


def pdf_adobe(
    user_id: str,
    path: str | None = None,
    query: str | None = None,
    max_chars: int | None = None,
    lang: str = "fra+eng",
) -> dict[str, Any]:
    """Alias local de l'intention « Adobe PDF Services / OCR » (sans cloud Adobe)."""
    out = _run_pdf(
        user_id=user_id,
        tool="pdf_adobe",
        path=path,
        query=query,
        max_chars=max_chars,
        lang=lang,
    )
    if out.get("ok"):
        out["note"] = "implémentation locale (pypdf/tesseract), pas Adobe cloud"
    return out
