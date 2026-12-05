"""MVP-2 — Vision : observations caméra → media_uri + journal (pas de graphe dur).

2.0 observe(upload) ; 2.1 analyze_image → labels → candidates ;
2.2–2.4 track + priors scéniques (état JSON).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from db import get_connection
from core.identity import DEFAULT_USER_ID

_BACKEND = Path(__file__).resolve().parent.parent
_SAFE = re.compile(r"[^a-zA-Z0-9._\-]+")

MEDIA_ROOT = Path(os.getenv("MEDIA_PATH", str(_BACKEND / "data" / "media")))
if not MEDIA_ROOT.is_absolute():
    MEDIA_ROOT = (_BACKEND / MEDIA_ROOT).resolve()
VISION_ROOT = MEDIA_ROOT / "vision"
STATE_PATH = _BACKEND / "data" / "vision_state.json"

DEFAULT_CONFIANCE = float(os.getenv("VISION_OBS_CONFIANCE", "0.45"))
ANALYZE_CONF_HIGH = float(os.getenv("VISION_CONF_HIGH", "0.75"))
VISION_BACKEND = (os.getenv("VISION_BACKEND") or "auto").strip().casefold()
# Moondream sur CPU est lent — 120s évite le repli stub trop agressif.
VISION_TIMEOUT = float(os.getenv("VISION_TIMEOUT", "120"))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_state() -> dict[str, Any]:
    try:
        raw = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {"observations": [], "tracks": {}, "scenes": {}}


def _save_state(state: dict[str, Any]) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    # Borne historique
    obs = list(state.get("observations") or [])[-200:]
    state["observations"] = obs
    STATE_PATH.write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _safe_name(name: str) -> str:
    base = Path(name or "capture.jpg").name.strip() or "capture.jpg"
    return _SAFE.sub("_", base)[:160]


def media_url_for(rel: str) -> str:
    return f"/media/{rel.lstrip('/')}"


def observe(
    user_id: str,
    data: bytes,
    *,
    filename: str = "capture.jpg",
    mime: str | None = "image/jpeg",
    confiance: float | None = None,
    track_id: str | None = None,
    labels: list[dict] | None = None,
) -> dict[str, Any]:
    """Sauve le crop + événement capteur:camera + entrée d'état."""
    if not data:
        return {"ok": False, "error": "fichier vide"}
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    conf = float(confiance if confiance is not None else DEFAULT_CONFIANCE)
    conf = max(0.0, min(1.0, conf))

    obs_id = str(uuid4())
    safe = _safe_name(filename)
    ext = Path(safe).suffix or ".jpg"
    rel = f"vision/{uid}/{obs_id}{ext}"
    path = MEDIA_ROOT / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()[:16]
    media_uri = media_url_for(rel)

    contenu = (
        f"observation caméra {obs_id[:8]} "
        f"({len(data)} o, sha {digest})"
    )
    tags = ["vision", "camera", f"media:{media_uri}", f"obs:{obs_id}"]
    if track_id:
        tags.append(f"track:{track_id}")

    event_id = None
    try:
        from memory.events import create_event

        ev = create_event(
            contenu=contenu,
            user_id=uid,
            source="capteur:camera",
            tags=tags,
            metrique="vision_obs",
            valeur=conf,
            unite="conf",
        )
        if ev.get("ok"):
            event_id = (ev.get("data") or {}).get("id")
    except Exception as exc:
        event_id = None
        ev_err = str(exc)
    else:
        ev_err = None

    entry = {
        "id": obs_id,
        "user_id": uid,
        "media_uri": media_uri,
        "path": str(path),
        "rel": rel,
        "mime": mime or "image/jpeg",
        "bytes": len(data),
        "sha16": digest,
        "confiance": conf,
        "track_id": track_id,
        "labels": labels or [],
        "event_id": event_id,
        "created_at": _now(),
    }
    st = _load_state()
    obs = list(st.get("observations") or [])
    obs.append(entry)
    st["observations"] = obs
    if track_id:
        tracks = dict(st.get("tracks") or {})
        t = dict(tracks.get(track_id) or {"track_id": track_id, "objet_id": None})
        t["last_obs_id"] = obs_id
        t["last_seen"] = entry["created_at"]
        t["user_id"] = uid
        tracks[track_id] = t
        st["tracks"] = tracks
    _save_state(st)

    out: dict[str, Any] = {
        "ok": True,
        "obs_id": obs_id,
        "media_uri": media_uri,
        "confiance": conf,
        "event_id": event_id,
        "bytes": len(data),
    }
    if ev_err:
        out["event_warning"] = ev_err
    return out


def list_observations(user_id: str, limit: int = 30) -> dict[str, Any]:
    uid = (user_id or DEFAULT_USER_ID).strip()
    st = _load_state()
    rows = [
        o
        for o in (st.get("observations") or [])
        if o.get("user_id") == uid
    ]
    rows = list(reversed(rows))[: max(1, int(limit))]
    return {"ok": True, "observations": rows, "count": len(rows)}


def get_observation(obs_id: str) -> dict[str, Any] | None:
    st = _load_state()
    for o in st.get("observations") or []:
        if o.get("id") == obs_id:
            return o
    return None


# --- MVP-2.1 analyze -------------------------------------------------------

# Mot-clé (FR/EN) → (classe canonique, parent taxonomique)
_LABEL_LEXICON = {
    "tasse": ("tasse", "vaisselle"),
    "cup": ("tasse", "vaisselle"),
    "mug": ("tasse", "vaisselle"),
    "verre": ("verre", "vaisselle"),
    "glass": ("verre", "vaisselle"),
    "goblet": ("verre", "vaisselle"),
    "assiette": ("assiette", "vaisselle"),
    "plate": ("assiette", "vaisselle"),
    "bol": ("bol", "vaisselle"),
    "bowl": ("bol", "vaisselle"),
    "carafe": ("carafe", "vaisselle"),
    "fourchette": ("fourchette", "vaisselle"),
    "fork": ("fourchette", "vaisselle"),
    "couteau": ("couteau", "vaisselle"),
    "knife": ("couteau", "vaisselle"),
    "cuillere": ("cuillere", "vaisselle"),
    "spoon": ("cuillere", "vaisselle"),
    "table": ("table", "meuble"),
    "desk": ("bureau", "meuble"),
    "bureau": ("bureau", "meuble"),
    "chaise": ("chaise", "meuble"),
    "chair": ("chaise", "meuble"),
    "fauteuil": ("fauteuil", "meuble"),
    "armchair": ("fauteuil", "meuble"),
    "canape": ("canape", "meuble"),
    "sofa": ("canape", "meuble"),
    "couch": ("canape", "meuble"),
    "etagere": ("etagere", "meuble"),
    "shelf": ("etagere", "meuble"),
    "livre": ("livre", "fourniture"),
    "book": ("livre", "fourniture"),
    "cahier": ("cahier", "fourniture"),
    "notebook": ("cahier", "fourniture"),
    "stylo": ("stylo", "fourniture"),
    "pen": ("stylo", "fourniture"),
    "lampe": ("lampe", "fourniture"),
    "lamp": ("lampe", "fourniture"),
    "laptop": ("ordinateur", "electronique"),
    "computer": ("ordinateur", "electronique"),
    "ordinateur": ("ordinateur", "electronique"),
    "phone": ("telephone", "electronique"),
    "smartphone": ("telephone", "electronique"),
    "telephone": ("telephone", "electronique"),
    "plante": ("plante", "nature"),
    "plant": ("plante", "nature"),
    "fleur": ("fleur", "nature"),
    "flower": ("fleur", "nature"),
    "bouteille": ("bouteille", "vaisselle"),
    "bottle": ("bouteille", "vaisselle"),
    "clavier": ("clavier", "electronique"),
    "keyboard": ("clavier", "electronique"),
    "ecran": ("ecran", "electronique"),
    "screen": ("ecran", "electronique"),
    "monitor": ("ecran", "electronique"),
    "souris": ("souris", "electronique"),
    "mouse": ("souris", "electronique"),
    "casque": ("casque", "electronique"),
    "headphones": ("casque", "electronique"),
    "tablette": ("tablette", "electronique"),
    "tablet": ("tablette", "electronique"),
    "chargeur": ("chargeur", "electronique"),
    "charger": ("chargeur", "electronique"),
    "sac": ("sac", "objet"),
    "bag": ("sac", "objet"),
    "lunettes": ("lunettes", "objet"),
    "glasses": ("lunettes", "objet"),
    "facture": ("facture", "document_commercial"),
    "invoice": ("facture", "document_commercial"),
    "recu": ("facture", "document_commercial"),
    "receipt": ("facture", "document_commercial"),
    "ticket": ("facture", "document_commercial"),
    "personne": ("personne", "humain"),
    "person": ("personne", "humain"),
    "people": ("personne", "humain"),
    "human": ("personne", "humain"),
    "man": ("personne", "humain"),
    "woman": ("personne", "humain"),
    "mur": ("mur", "piece"),
    "wall": ("mur", "piece"),
    "fenetre": ("fenetre", "piece"),
    "window": ("fenetre", "piece"),
    "porte": ("porte", "piece"),
    "door": ("porte", "piece"),
    "sol": ("sol", "piece"),
    "floor": ("sol", "piece"),
    "plafond": ("plafond", "piece"),
    "ceiling": ("plafond", "piece"),
    "ecritoire": ("bureau", "meuble"),
    "pc": ("ordinateur", "electronique"),
    "macbook": ("ordinateur", "electronique"),
    "imac": ("ordinateur", "electronique"),
    "iphone": ("telephone", "electronique"),
    "android": ("telephone", "electronique"),
    "cellphone": ("telephone", "electronique"),
    "display": ("ecran", "electronique"),
    "tv": ("ecran", "electronique"),
    "television": ("ecran", "electronique"),
    "bus": ("bus", "vehicule"),
    "car": ("voiture", "vehicule"),
    "truck": ("camion", "vehicule"),
    "bicycle": ("velo", "vehicule"),
    "motorcycle": ("moto", "vehicule"),
    "dining table": ("table", "meuble"),
    "potted plant": ("plante", "nature"),
    "cell phone": ("telephone", "electronique"),
    "wine glass": ("verre", "vaisselle"),
    "remote": ("telecommande", "electronique"),
    "teddy bear": ("peluche", "objet"),
    "hair drier": ("seche_cheveux", "electronique"),
    "papier": ("cahier", "fourniture"),
    "paper": ("cahier", "fourniture"),
    "document": ("cahier", "fourniture"),
    "remote": ("telecommande", "electronique"),
    "telecommande": ("telecommande", "electronique"),
}

_CANON_CLASSES = sorted({v[0] for v in _LABEL_LEXICON.values()} | {"objet"})
_CANON_CLASS_SET = frozenset(_CANON_CLASSES)
_SUPPORTS = frozenset({"table", "bureau"})
_ON_SUPPORT = frozenset(
    {
        "tasse",
        "verre",
        "livre",
        "ordinateur",
        "telephone",
        "plante",
        "bouteille",
        "clavier",
        "assiette",
        "bol",
        "lampe",
        "souris",
        "cahier",
        "stylo",
        "casque",
        "chargeur",
    }
)
# Patterns de fichiers live sans mot du lexique → contexte bureau par défaut
# (ne pas matcher le mime `image/jpeg` — uniquement le nom de fichier)
_SCENE_FILE_RE = re.compile(
    r"(?i)(?:^|[^a-z0-9])(?:scene|live|capture|camera|photo|img|snap|frame)(?:[^a-z0-9]|$)"
)


def _parent_for(classe: str) -> str:
    for _k, (c, p) in _LABEL_LEXICON.items():
        if c == classe:
            return p
    return "chose"


_STOP_LABELS = frozenset(
    {
        "a",
        "an",
        "the",
        "and",
        "or",
        "of",
        "in",
        "on",
        "at",
        "to",
        "with",
        "from",
        "le",
        "la",
        "les",
        "un",
        "une",
        "des",
        "du",
        "de",
        "et",
        "ou",
        "sur",
        "dans",
        "image",
        "photo",
        "picture",
        "scene",
        "object",
        "objects",
        "objet",
        "objets",
        "main",
        "there",
        "this",
        "that",
        "these",
        "those",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "i",
        "you",
        "he",
        "she",
        "it",
        "we",
        "they",
        "see",
        "seen",
        "shows",
        "showing",
        "visible",
        "background",
        "foreground",
        "something",
        "thing",
        "things",
        "item",
        "items",
    }
)


def _slug_label(raw: str) -> str:
    token = (raw or "").strip().casefold()
    token = re.sub(r"[^a-z0-9àâäéèêëïîôùûüç_\-\s]+", "", token)
    token = re.sub(r"[\s\-]+", "_", token).strip("_")
    return token[:40]


def _canonicalize_label(raw: str) -> tuple[str, str] | None:
    token = (raw or "").strip().casefold()
    if not token:
        return None
    if token in _LABEL_LEXICON:
        return _LABEL_LEXICON[token]
    for key, pair in _LABEL_LEXICON.items():
        if key in token or token in key:
            return pair
    if token == "objet":
        return ("objet", "chose")
    # Garde les noms libres renvoyés par moondream (évite le silence « objet »)
    slug = _slug_label(token)
    if (
        slug
        and slug not in _STOP_LABELS
        and len(slug) >= 3
        and not slug.isdigit()
        and "_" not in slug[:1]
    ):
        return (slug, "chose")
    return None


def _coerce_box(raw: Any) -> list[float] | None:
    """Normalise une box → [x1, y1, x2, y2] dans [0, 1]."""
    if raw is None:
        return None
    nums: list[float] | None = None
    if isinstance(raw, (list, tuple)) and len(raw) >= 4:
        try:
            nums = [float(raw[0]), float(raw[1]), float(raw[2]), float(raw[3])]
        except (TypeError, ValueError):
            return None
    elif isinstance(raw, dict):
        try:
            if all(k in raw for k in ("x1", "y1", "x2", "y2")):
                nums = [
                    float(raw["x1"]),
                    float(raw["y1"]),
                    float(raw["x2"]),
                    float(raw["y2"]),
                ]
            else:
                x = float(raw.get("x") or 0)
                y = float(raw.get("y") or 0)
                w = float(raw.get("w") or raw.get("width") or 0)
                h = float(raw.get("h") or raw.get("height") or 0)
                if w > 0 and h > 0:
                    nums = [x, y, x + w, y + h]
        except (TypeError, ValueError):
            return None
    if not nums or len(nums) < 4:
        return None
    a, b, c, d = nums[:4]
    # Pixels absolus → ignorer (on attend du 0–1)
    if max(a, b, c, d) > 1.5:
        return None
    x1, x2 = (a, c) if c >= a else (c, a)
    y1, y2 = (b, d) if d >= b else (d, b)
    x1 = max(0.0, min(1.0, x1))
    y1 = max(0.0, min(1.0, y1))
    x2 = max(0.0, min(1.0, x2))
    y2 = max(0.0, min(1.0, y2))
    if x2 - x1 < 0.02 or y2 - y1 < 0.02:
        return None
    return [x1, y1, x2, y2]


def _ensure_overlay_boxes(labels: list[dict]) -> list[dict]:
    """Si le VL ne renvoie pas de box, place un cadre pour l’overlay Live."""
    out: list[dict] = []
    missing = [l for l in labels if not l.get("box")]
    n = len(missing)
    mi = 0
    for lab in labels:
        row = dict(lab)
        if not row.get("box"):
            w, h = 0.26, 0.22
            gap = 0.04
            cols = min(3, max(1, n))
            col = mi % cols
            row_i = mi // cols
            total_w = cols * w + (cols - 1) * gap
            x0 = max(0.04, (1.0 - total_w) / 2.0) + col * (w + gap)
            y0 = max(0.18, 0.28 + row_i * (h + 0.05))
            row["box"] = [
                x0,
                y0,
                min(0.96, x0 + w),
                min(0.92, y0 + h),
            ]
            mi += 1
        out.append(row)
    return out


def _normalize_labels(raw_labels: list[Any], *, default_score: float = 0.55) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    counts: dict[str, int] = {}
    for item in raw_labels or []:
        if isinstance(item, str):
            label, score, box = item, default_score, None
        elif isinstance(item, dict):
            label = str(item.get("label") or item.get("class") or item.get("name") or "")
            score = float(item.get("score") or item.get("confidence") or default_score)
            box = _coerce_box(
                item.get("box")
                or item.get("bbox")
                or item.get("bounding_box")
            )
        else:
            continue
        canon = _canonicalize_label(label)
        if not canon:
            continue
        classe, parent = canon
        # Sans box : une entrée par classe. Avec box (YOLO) : multi-instances OK.
        if not box and classe in seen:
            continue
        seen.add(classe)
        counts[classe] = counts.get(classe, 0) + 1
        out.append(
            {
                "label": classe,
                "parent": parent,
                "score": max(0.0, min(1.0, score)),
                "box": box,
                "instance": counts[classe],
            }
        )
    return out[:12]


def _stub_labels_from_name(
    filename: str,
    mime: str | None,
    *,
    priors: list[str] | None = None,
) -> list[dict]:
    """Repli déterministe : labels depuis le nom de fichier (+ priors scène)."""
    blob = f"{filename} {mime or ''}".casefold()
    found: list[dict] = []
    # Lexique d’abord (mots concrets du nom)
    for key, (classe, parent) in _LABEL_LEXICON.items():
        if key in blob and not any(x["label"] == classe for x in found):
            found.append(
                {"label": classe, "parent": parent, "score": 0.82, "box": None}
            )
    # Priors scène (bureau, etc.) si le nom n’apporte rien
    for p in priors or []:
        canon = _canonicalize_label(str(p))
        if not canon:
            continue
        classe, parent = canon
        if classe in {"objet"} or any(x["label"] == classe for x in found):
            continue
        found.append(
            {"label": classe, "parent": parent, "score": 0.55, "box": None}
        )
        if len(found) >= 4:
            break
    # Capture live sans hint → contexte bureau plutôt qu’un « objet » muet
    if not found and _SCENE_FILE_RE.search(filename or ""):
        found.append(
            {"label": "bureau", "parent": "meuble", "score": 0.5, "box": None}
        )
        found.append(
            {
                "label": "ordinateur",
                "parent": "electronique",
                "score": 0.45,
                "box": None,
            }
        )
    if not found:
        found.append(
            {"label": "objet", "parent": "chose", "score": 0.4, "box": None}
        )
    return found[:6]


def _labels_from_text_blob(text: str, *, score: float = 0.62) -> list[dict]:
    blob = (text or "").casefold()
    found: list[dict] = []
    for key, (classe, parent) in _LABEL_LEXICON.items():
        if key in blob and not any(x["label"] == classe for x in found):
            found.append(
                {"label": classe, "parent": parent, "score": score, "box": None}
            )
    if found:
        return found[:6]
    # Découpe CSV / phrases moondream → tokens libres
    tokens = re.split(r"[,;/\n]+|\band\b|\bet\b", blob)
    for tok in tokens:
        piece = tok.strip(" .:-_")
        if not piece:
            continue
        # Prend le dernier mot utile (« a red cup » → cup)
        words = [w for w in re.split(r"\s+", piece) if w]
        candidates = words[-2:] if len(words) > 1 else words
        for w in reversed(candidates):
            canon = _canonicalize_label(w)
            if not canon:
                continue
            classe, parent = canon
            if classe in {"objet"} or any(x["label"] == classe for x in found):
                continue
            found.append(
                {"label": classe, "parent": parent, "score": score * 0.9, "box": None}
            )
            break
        if len(found) >= 6:
            break
    return found[:6]


def _extract_json_obj(text: str) -> dict[str, Any] | None:
    raw = (text or "").strip()
    if not raw:
        return None
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except Exception:
        pass
    start = raw.find("{")
    end = raw.rfind("}")
    if start >= 0 and end > start:
        try:
            data = json.loads(raw[start : end + 1])
            return data if isinstance(data, dict) else None
        except Exception:
            return None
    return None


def _resolve_image_bytes(
    *,
    obs: dict[str, Any] | None,
    path: str | None,
) -> tuple[bytes | None, str | None]:
    """Retourne (bytes, path_str) pour le crop à analyser."""
    candidates: list[Path] = []
    if obs and obs.get("path"):
        candidates.append(Path(str(obs["path"])))
    if path:
        candidates.append(Path(path))
    if obs and obs.get("rel"):
        candidates.append(MEDIA_ROOT / str(obs["rel"]))
    for p in candidates:
        try:
            if p.is_file():
                return p.read_bytes(), str(p)
        except Exception:
            continue
    return None, None


_yolo_model = None
_yolo_model_name: str | None = None
# Ordre d'insertion = LRU (la plus ancienne en tête). Plafond pour ne pas
# garder un DeepSORT par id client jamais revu.
_DEEPSORT_MAX = 8
_deepsort_trackers: dict[str, Any] = {}


def _bind_deepsort(key: str, tracker: Any) -> Any:
    """Mémorise un tracker et oublie les sessions les plus anciennes."""
    _deepsort_trackers.pop(key, None)
    _deepsort_trackers[key] = tracker
    limit = max(1, int(_DEEPSORT_MAX))
    while len(_deepsort_trackers) > limit:
        oldest = next(iter(_deepsort_trackers))
        _deepsort_trackers.pop(oldest, None)
    return tracker


def _get_yolo_model():
    """Charge YOLO une fois (yolov8n par défaut — rapide pour Live)."""
    global _yolo_model, _yolo_model_name
    name = (os.getenv("VISION_YOLO_MODEL") or "yolov8n.pt").strip() or "yolov8n.pt"
    if _yolo_model is not None and _yolo_model_name == name:
        return _yolo_model
    from ultralytics import YOLO

    _yolo_model = YOLO(name)
    _yolo_model_name = name
    return _yolo_model


def _deepsort_enabled() -> bool:
    return (os.getenv("VISION_DEEPSORT") or "1").strip().casefold() not in {
        "0",
        "false",
        "no",
        "off",
    }


def _get_deepsort(session_key: str):
    """Un tracker DeepSORT par session Live (IDs stables entre frames)."""
    key = (session_key or "default").strip() or "default"
    tr = _deepsort_trackers.pop(key, None)
    if tr is not None:
        _deepsort_trackers[key] = tr
        return tr
    from deep_sort_realtime.deepsort_tracker import DeepSort

    tr = DeepSort(
        max_age=int(os.getenv("VISION_DEEPSORT_MAX_AGE") or "25"),
        n_init=int(os.getenv("VISION_DEEPSORT_N_INIT") or "1"),
        max_cosine_distance=float(os.getenv("VISION_DEEPSORT_COSINE") or "0.35"),
        embedder="mobilenet",
        half=True,
        bgr=False,
        embedder_gpu=False,
    )
    return _bind_deepsort(key, tr)


def _xyxy_to_norm(x1: float, y1: float, x2: float, y2: float, w: int, h: int) -> list[float] | None:
    box = [
        max(0.0, min(1.0, x1 / max(w, 1))),
        max(0.0, min(1.0, y1 / max(h, 1))),
        max(0.0, min(1.0, x2 / max(w, 1))),
        max(0.0, min(1.0, y2 / max(h, 1))),
    ]
    if box[2] - box[0] < 0.02 or box[3] - box[1] < 0.02:
        return None
    return box


def _labels_from_yolo(
    image: bytes,
    *,
    session_key: str | None = None,
    use_deepsort: bool = True,
) -> tuple[list[dict], str | None]:
    """YOLO (+ DeepSORT si activé) → labels FR + boxes 0–1 + deepsort_id."""
    if not image:
        return [], "image vide"
    try:
        import io

        import numpy as np
        from PIL import Image
    except Exception as exc:
        return [], f"deps yolo: {exc}"

    try:
        model = _get_yolo_model()
    except Exception as exc:
        return [], f"yolo load: {exc}"

    conf = float(os.getenv("VISION_YOLO_CONF") or "0.35")
    conf = max(0.05, min(0.95, conf))
    try:
        from PIL import ImageOps

        with Image.open(io.BytesIO(image)) as im:
            # skipProcessing côté mobile laisse souvent l’EXIF orient=6 ;
            # sans transpose YOLO « ne voit rien ».
            im = ImageOps.exif_transpose(im)
            im = im.convert("RGB")
            w, h = im.size
            if max(w, h) > int(os.getenv("VISION_MAX_SIDE") or "640"):
                side = int(os.getenv("VISION_MAX_SIDE") or "640")
                scale = side / float(max(w, h))
                im = im.resize(
                    (max(1, int(w * scale)), max(1, int(h * scale))),
                    Image.Resampling.BILINEAR,
                )
                w, h = im.size
            arr = np.asarray(im)
    except Exception as exc:
        return [], f"yolo decode: {exc}"

    try:
        results = model.predict(
            source=arr,
            conf=conf,
            verbose=False,
            imgsz=min(640, max(w, h, 320)),
        )
    except Exception as exc:
        return [], f"yolo predict: {exc}"

    if not results:
        return [], "yolo sans résultat"

    r0 = results[0]
    names = getattr(r0, "names", None) or getattr(model, "names", {}) or {}
    boxes = getattr(r0, "boxes", None)
    if boxes is None or len(boxes) == 0:
        return [], "yolo aucune détection"

    try:
        xyxy = boxes.xyxy.cpu().numpy()
        confs = boxes.conf.cpu().numpy()
        clss = boxes.cls.cpu().numpy().astype(int)
    except Exception as exc:
        return [], f"yolo boxes: {exc}"

    dets_ds: list[tuple] = []
    raw_fallback: list[dict] = []
    for i in range(len(xyxy)):
        x1, y1, x2, y2 = (float(v) for v in xyxy[i])
        score = float(confs[i])
        cls_id = int(clss[i])
        en = str(names.get(cls_id, cls_id)).strip()
        if not en:
            continue
        box = _xyxy_to_norm(x1, y1, x2, y2, w, h)
        if not box:
            continue
        raw_fallback.append({"label": en, "score": score, "box": box})
        dets_ds.append(([x1, y1, max(1.0, x2 - x1), max(1.0, y2 - y1)], score, en))

    warning: str | None = None
    raw: list[dict] = []

    if use_deepsort and _deepsort_enabled() and dets_ds:
        try:
            tracker = _get_deepsort(session_key or "default")
            tracks = tracker.update_tracks(dets_ds, frame=arr)
            for track in tracks:
                if not track.is_confirmed():
                    continue
                try:
                    l, t, r, b = (float(v) for v in track.to_ltrb())
                except Exception:
                    continue
                box = _xyxy_to_norm(l, t, r, b, w, h)
                if not box:
                    continue
                en = str(
                    getattr(track, "det_class", None)
                    or (track.get_det_class() if hasattr(track, "get_det_class") else None)
                    or "object"
                ).strip()
                try:
                    score = float(
                        track.get_det_conf()
                        if hasattr(track, "get_det_conf")
                        else (getattr(track, "det_conf", None) or 0.6)
                    )
                except Exception:
                    score = 0.6
                raw.append(
                    {
                        "label": en,
                        "score": score,
                        "box": box,
                        "deepsort_id": int(track.track_id),
                    }
                )
            if not raw:
                warning = "deepsort: aucun track confirmé"
                raw = raw_fallback
        except Exception as exc:
            warning = f"deepsort: {exc}"
            raw = raw_fallback
    else:
        raw = raw_fallback

    # Canonise sans perdre deepsort_id
    labels: list[dict] = []
    counts: dict[str, int] = {}
    for item in raw:
        canon = _canonicalize_label(str(item.get("label") or ""))
        if not canon:
            continue
        classe, parent = canon
        counts[classe] = counts.get(classe, 0) + 1
        lab = {
            "label": classe,
            "parent": parent,
            "score": max(0.0, min(1.0, float(item.get("score") or 0.55))),
            "box": item.get("box"),
            "instance": counts[classe],
        }
        if item.get("deepsort_id") is not None:
            lab["deepsort_id"] = int(item["deepsort_id"])
        labels.append(lab)
        if len(labels) >= 12:
            break

    if not labels:
        return [], warning or "yolo labels vides après canonisation"
    return labels, warning


def _labels_from_remote(image: bytes) -> list[dict] | None:
    url = os.getenv("VISION_ANALYZE_URL", "").strip()
    if not url or not image:
        return None
    try:
        import urllib.request

        req = urllib.request.Request(
            url,
            data=image,
            method="POST",
            headers={"Content-Type": "application/octet-stream"},
        )
        with urllib.request.urlopen(req, timeout=min(8.0, VISION_TIMEOUT)) as resp:
            remote = json.loads(resp.read().decode("utf-8"))
        if isinstance(remote.get("labels"), list) and remote["labels"]:
            return _normalize_labels(remote["labels"], default_score=0.7)
    except Exception:
        return None
    return None


def _shrink_vision_jpeg(image: bytes, *, max_side: int = 512) -> bytes:
    """Réduit le JPEG pour moondream (encoder 378px) — accélère /api/generate."""
    if not image or len(image) < 2_000:
        return image
    try:
        import io

        from PIL import Image
    except Exception:
        return image
    try:
        with Image.open(io.BytesIO(image)) as im:
            im = im.convert("RGB")
            w, h = im.size
            longest = max(w, h)
            if longest <= max_side:
                # Re-encode quand même si fichier lourd (qualité caméra)
                if len(image) <= 180_000:
                    return image
                buf = io.BytesIO()
                im.save(buf, format="JPEG", quality=55, optimize=True)
                return buf.getvalue() or image
            scale = max_side / float(longest)
            size = (max(1, int(w * scale)), max(1, int(h * scale)))
            im = im.resize(size, Image.Resampling.BILINEAR)
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=55, optimize=True)
            out = buf.getvalue()
            return out or image
    except Exception:
        return image


def _is_number_seq(data: list) -> bool:
    return all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in data)


def _bare_detection(box: list[float], instance: int) -> dict:
    return {
        "label": "objet",
        "parent": "chose",
        "score": 0.55,
        "box": box,
        "instance": instance,
    }


def _labels_from_bbox_payload(content: str) -> list[dict] | None:
    """Réponses moondream qui sont surtout une ou plusieurs bbox.

    None = ce n'est pas une réponse bbox (laisser le parse JSON objet / texte).
    Liste vide = bbox reconnue mais inutilisable.
    """
    text = (content or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()

    data: Any = None
    try:
        data = json.loads(text)
    except Exception:
        data = None

    if isinstance(data, dict):
        return None

    if isinstance(data, list):
        if _is_number_seq(data) and len(data) >= 4:
            box = _coerce_box(data[:4])
            return [_bare_detection(box, 1)] if box else []
        if data and all(isinstance(x, (list, tuple)) for x in data):
            out: list[dict] = []
            for row in data[:8]:
                box = _coerce_box(row)
                if box:
                    out.append(_bare_detection(box, len(out) + 1))
            return out
        if data and all(isinstance(x, dict) for x in data):
            labels = _normalize_labels(data, default_score=0.66)
            return labels if labels else None
        return None

    if re.fullmatch(r"\[\s*[\d.,\s\-]+\s*\]", text):
        nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", text)]
        if len(nums) < 4:
            return []
        if len(nums) == 4:
            box = _coerce_box(nums)
            return [_bare_detection(box, 1)] if box else []
        out = []
        for i in range(0, len(nums) - 3, 4):
            box = _coerce_box(nums[i : i + 4])
            if box:
                out.append(_bare_detection(box, len(out) + 1))
            if len(out) >= 6:
                break
        return out

    found = list(
        re.finditer(
            r"\[\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\]",
            text,
        )
    )
    if not found:
        return None
    boxes: list[tuple[int, int, list[float]]] = []
    for match in found:
        box = _coerce_box([float(match.group(i)) for i in range(1, 5)])
        if box:
            boxes.append((match.start(), match.end(), box))
    if not boxes:
        return None
    if len(boxes) == 1:
        start, end, box = boxes[0]
        around = f"{text[:start]} {text[end:]}".strip()
        from_text = _labels_from_text_blob(around, score=0.6) if around else []
        if from_text:
            from_text[0]["box"] = box
            return from_text[:1]
        return [_bare_detection(box, 1)]
    return [_bare_detection(box, i + 1) for i, (_s, _e, box) in enumerate(boxes[:6])]


def _labels_from_ollama(
    image: bytes,
    *,
    priors: list[str] | None = None,
) -> tuple[list[dict], list[dict], str | None]:
    """Vision Ollama (moondream…) → labels + spatial.

    Prefère `/api/generate` (template moondream) puis retombe sur `/api/chat`.
    Retourne (labels, spatial_pairs, warning).
    """
    if not image:
        return [], [], "image vide"
    try:
        import base64

        import httpx

        from input.ollama_runtime import ollama_root
    except Exception as exc:
        return [], [], f"deps: {exc}"

    model = (
        os.getenv("LLM_MODEL_VISION") or "moondream:latest"
    ).strip() or "moondream:latest"

    # Prompt JSON + boxes pour overlay Live. Ne PAS injecter les priors
    # (sinon le VL récite la liste au lieu de regarder l'image).
    del priors
    prompt = (
        "Return ONLY JSON with the main visible objects (max 6): "
        '{"labels":[{"label":"noun","box":[x1,y1,x2,y2],"score":0.8}]} '
        "box is normalized 0-1. No prose."
    )

    shrunk = _shrink_vision_jpeg(
        image, max_side=int(os.getenv("VISION_MAX_SIDE") or "384")
    )
    b64 = base64.b64encode(shrunk).decode("ascii")
    keep_alive = os.getenv("VISION_KEEP_ALIVE") or os.getenv("LLM_KEEP_ALIVE") or "10m"
    options = {
        "temperature": 0.0,
        "num_predict": int(os.getenv("VISION_NUM_PREDICT") or "160"),
        "num_ctx": int(os.getenv("VISION_NUM_CTX") or "2048"),
    }
    root = ollama_root()
    content = ""
    last_err: str | None = None

    try:
        with httpx.Client(timeout=VISION_TIMEOUT) as client:
            # 1) generate — fiable avec moondream:latest
            try:
                r = client.post(
                    f"{root}/api/generate",
                    json={
                        "model": model,
                        "prompt": prompt,
                        "images": [b64],
                        "stream": False,
                        "keep_alive": keep_alive,
                        "options": options,
                    },
                )
                r.raise_for_status()
                data = r.json() or {}
                content = str(
                    data.get("response")
                    or ((data.get("message") or {}).get("content") or "")
                ).strip()
            except Exception as exc:
                last_err = f"generate: {exc}"
                content = ""

            # 2) chat si generate vide
            if not content:
                try:
                    r = client.post(
                        f"{root}/api/chat",
                        json={
                            "model": model,
                            "messages": [
                                {
                                    "role": "user",
                                    "content": prompt,
                                    "images": [b64],
                                }
                            ],
                            "stream": False,
                            "keep_alive": keep_alive,
                            "options": options,
                        },
                    )
                    r.raise_for_status()
                    data = r.json() or {}
                    content = str(
                        ((data.get("message") or {}).get("content") or "")
                        or data.get("response")
                        or ""
                    ).strip()
                except Exception as exc:
                    last_err = f"chat: {exc}"
                    content = ""
    except Exception as exc:
        return [], [], f"ollama: {exc}"

    if not content:
        return [], [], last_err or "ollama réponse vide"

    # Moondream renvoie parfois seulement "[x1, y1, x2, y2]" (ou une liste).
    bare = _labels_from_bbox_payload(content)
    if bare is not None:
        if bare:
            return bare, [], None
        return [], [], f"bbox illisible ({content[:160]})"

    spatial: list[dict] = []
    parsed = _extract_json_obj(content)
    labels: list[dict] = []
    if parsed:
        raw_labs = parsed.get("labels")
        if not isinstance(raw_labs, list):
            # parfois {"objects":[...]} ou liste racine
            raw_labs = parsed.get("objects") or (
                parsed if isinstance(parsed, list) else []
            )
        if isinstance(raw_labs, list):
            labels = _normalize_labels(raw_labs, default_score=0.68)
        for sp in parsed.get("spatial") or []:
            if not isinstance(sp, dict):
                continue
            s = _canonicalize_label(str(sp.get("sujet") or ""))
            o = _canonicalize_label(str(sp.get("objet") or ""))
            rel = str(sp.get("relation") or "sur").strip().casefold() or "sur"
            if s and o and rel in {"sur", "dans", "sous", "a_cote"}:
                spatial.append(
                    {"sujet": s[0], "relation": rel, "objet": o[0], "score": 0.6}
                )
    if not labels:
        labels = _labels_from_text_blob(content, score=0.72)
    if not labels:
        return [], spatial, f"parse vide ({content[:160]!r})"
    labels = _ensure_overlay_boxes(labels)
    return labels, spatial, None


def _infer_labels(
    image: bytes | None,
    *,
    filename: str,
    mime: str | None,
    priors: list[str] | None = None,
    session_key: str | None = None,
    use_deepsort: bool = True,
) -> tuple[list[dict], list[dict], str, str | None]:
    """Choisit le backend : yolo → remote → ollama → (stub si auto/stub).

    Retourne (labels, spatial, mode, warning).
    Modes stricts `yolo` / `ollama` : pas de repli stub.
    """
    backend = VISION_BACKEND
    want_yolo = backend in {"auto", "yolo"}
    want_remote = backend in {"auto", "remote"}
    want_ollama = backend in {"auto", "ollama"}
    # Stub autorisé seulement en auto (repli) ou stub explicite.
    want_stub = backend in {"auto", "stub"}

    spatial: list[dict] = []
    warning: str | None = None

    if want_yolo and image:
        labels, err = _labels_from_yolo(
            image, session_key=session_key, use_deepsort=use_deepsort
        )
        if labels:
            mode = "yolo+deepsort" if any(
                l.get("deepsort_id") is not None for l in labels
            ) else "yolo"
            return labels, spatial, mode, err
        warning = err or "yolo sans labels"
        # Soft-fallback : même en mode `yolo`, tenter remote/ollama avant error
        # (scènes vides / conf trop haute / NMS flaky ne doivent pas tuer le flux).
        want_remote = True
        want_ollama = True

    if want_remote and image:
        remote = _labels_from_remote(image)
        if remote:
            return remote, spatial, "remote", warning

    if want_ollama and image:
        labels, spatial_o, err = _labels_from_ollama(image, priors=priors)
        if labels:
            return labels, spatial_o or spatial, "ollama", warning or err
        warning = err or warning or "ollama sans labels"
        if backend == "ollama" and not want_yolo and not want_remote:
            return [], spatial, "error", warning

    if want_stub or backend == "stub":
        stub = _stub_labels_from_name(filename, mime, priors=priors)
        # Si ollama a renvoyé du texte non parsé, tenter d’en extraire encore
        if warning and "parse vide" in warning:
            m = re.search(r"parse vide \((.*)\)\s*$", warning, re.DOTALL)
            if m:
                raw = m.group(1).strip().strip("'\"")
                from_text = _labels_from_text_blob(raw, score=0.58)
                if from_text:
                    return from_text, spatial, "ollama-text", warning
        return stub, spatial, "stub", warning

    return (
        [],
        spatial,
        "error",
        warning or "aucun backend vision",
    )


def _assign_objet_ids(labels: list[dict], *, objet_id: str) -> list[dict]:
    """IDs graphe : DeepSORT prioritaire (stable), sinon classe_obs[_n]."""
    suffix = (objet_id.split("_")[-1] if objet_id else uuid4().hex[:8])
    for lab in labels:
        if lab.get("objet_id"):
            continue
        classe = str(lab.get("label") or "objet").strip().casefold()
        ds = lab.get("deepsort_id")
        if ds is not None:
            lab["objet_id"] = f"{classe}_ds{int(ds)}"
            continue
        inst = int(lab.get("instance") or 1)
        lab["objet_id"] = (
            f"{classe}_{suffix}" if inst <= 1 else f"{classe}_{suffix}_{inst}"
        )
    return labels


def _propose_symbolic(
    uid: str,
    *,
    objet_id: str,
    labels: list[dict],
    spatial: list[dict],
    media_ref: str,
    obs_id: str | None = None,
) -> tuple[list[dict], list[dict]]:
    """Mappe labels → assert_instance / relation_candidates (HITL si conf basse)."""
    candidates: list[dict] = []
    asserts: list[dict] = []
    support_id: str | None = None
    support_classe: str | None = None
    media_tag = f"media:{media_ref}" if media_ref else None
    obs_tag = f"obs:{obs_id}" if obs_id else None
    base_tags = ["vision", "camera", "yolo"]
    if media_tag:
        base_tags.append(media_tag)
    if obs_tag:
        base_tags.append(obs_tag)

    _assign_objet_ids(labels, objet_id=objet_id)

    for lab in labels:
        classe = str(lab.get("label") or "objet").strip().casefold()
        parent = str(lab.get("parent") or _parent_for(classe)).strip().casefold()
        score = float(lab.get("score") or 0.4)
        target_id = str(lab.get("objet_id") or f"{classe}_{objet_id}")
        if classe in _SUPPORTS:
            support_id = target_id
            support_classe = classe

        # Écriture graphe (appelée seulement au « Enregistrer »)
        try:
            from core.relations_store import add_instance, add_subset, bump_instance

            r = add_instance(
                uid,
                target_id,
                classe,
                poids=max(0.1, score),
                media_uri=media_ref or None,
                obs_id=obs_id,
            )
            try:
                bump_instance(uid, target_id, classe, 0.05)
            except Exception:
                pass
            asserts.append(
                {
                    "kind": "instance",
                    "gauche": target_id,
                    "droite": classe,
                    "media_uri": media_ref,
                    "obs_id": obs_id,
                    "box": lab.get("box"),
                    "result": r,
                }
            )
            if parent:
                asserts.append(
                    {
                        "kind": "subset",
                        "gauche": classe,
                        "droite": parent,
                        "result": add_subset(uid, classe, parent),
                    }
                )
        except Exception as exc:
            asserts.append({"error": str(exc), "classe": classe})

        if score < ANALYZE_CONF_HIGH:
            try:
                from memory.create_memory import create_memory

                mem = create_memory(
                    f"{target_id} est un {classe}",
                    tags=[*base_tags, classe, f"element:{target_id}"],
                    user_id=uid,
                    source=f"vision:{classe}",
                    confiance=score,
                )
                if mem.get("ok"):
                    candidates.extend(mem.get("candidats") or [])
            except Exception as exc:
                candidates.append({"error": str(exc)})

    labs = {str(l.get("label")).casefold() for l in labels}
    pairs = list(spatial)
    if not pairs:
        for s_cls in labs & _ON_SUPPORT:
            for o_cls in labs & _SUPPORTS:
                pairs.append(
                    {
                        "sujet": s_cls,
                        "relation": "sur",
                        "objet": o_cls,
                        "score": 0.55,
                    }
                )

    for sp in pairs:
        sujet_cls = str(sp.get("sujet") or "").casefold()
        objet_cls = str(sp.get("objet") or "").casefold()
        rel = str(sp.get("relation") or "sur").casefold()
        score = float(sp.get("score") or 0.55)
        left = objet_id if sujet_cls not in _SUPPORTS else (support_id or objet_id)
        right = (
            support_id
            if objet_cls in _SUPPORTS and support_id
            else (f"{objet_cls}_{(objet_id.split('_')[-1])}" if objet_cls else "lieu")
        )
        try:
            from memory.create_memory import create_memory

            mem = create_memory(
                f"{left} est {rel} {right}",
                tags=[*base_tags, "spatial", rel, sujet_cls, objet_cls],
                user_id=uid,
                source=f"vision:spatial:{media_ref}",
                confiance=score,
            )
            if mem.get("ok"):
                candidates.extend(mem.get("candidats") or [])
                asserts.append(
                    {
                        "kind": "pair_candidate",
                        "gauche": left,
                        "relation": rel,
                        "droite": right,
                        "support_classe": support_classe,
                        "media_uri": media_ref,
                        "obs_id": obs_id,
                    }
                )
        except Exception as exc:
            candidates.append({"error": str(exc)})

    return candidates, asserts


def _stable_objet_id(
    track_id: str | None,
    obs_id: str | None,
    tracks: dict,
) -> str:
    """Même objet d'une photo à l'autre pour un track déjà connu."""
    tid = (track_id or "").strip()
    if tid:
        existing = str((tracks.get(tid) or {}).get("objet_id") or "").strip()
        if existing and existing.lower() != "none":
            return existing
        suffix = re.sub(r"[^a-zA-Z0-9]", "", tid)[:12] or (obs_id or uuid4().hex)[:8]
        return f"objet_{suffix}"
    return f"objet_{(obs_id or uuid4().hex)[:8]}"


def analyze_image(
    user_id: str = DEFAULT_USER_ID,
    *,
    path: str | None = None,
    obs_id: str | None = None,
    media_uri: str | None = None,
    filename: str | None = None,
    propose: bool = True,
    contexte: str | None = None,
    session_key: str | None = None,
    **_extra,
) -> dict[str, Any]:
    """YOLO(+DeepSORT) → labels. Graphe seulement si propose=True (Enregistrer)."""
    del _extra
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    obs = get_observation(obs_id) if obs_id else None
    fname = filename or (obs or {}).get("rel") or path or media_uri or "capture.jpg"
    image, img_path = _resolve_image_bytes(obs=obs, path=path)
    track_id = session_key or (obs or {}).get("track_id")

    priors: list[str] = []
    try:
        priors = list(
            scene_priors(uid, contexte=contexte or "bureau", limit=16).get("priors")
            or []
        )
    except Exception:
        priors = []

    labels, spatial, mode, warning = _infer_labels(
        image,
        filename=str(fname),
        mime=(obs or {}).get("mime"),
        priors=priors,
        session_key=str(track_id) if track_id else None,
    )
    if labels and mode not in {"yolo", "yolo+deepsort"}:
        labels = _ensure_overlay_boxes(labels)

    candidates: list[dict] = []
    asserts: list[dict] = []
    st = _load_state()
    tracks = dict(st.get("tracks") or {})
    objet_id = _stable_objet_id(
        str(track_id) if track_id else None,
        str(obs_id) if obs_id else None,
        tracks,
    )
    media_ref = str((obs or {}).get("media_uri") or media_uri or fname)
    _assign_objet_ids(labels, objet_id=objet_id)
    if propose:
        candidates, asserts = _propose_symbolic(
            uid,
            objet_id=objet_id,
            labels=labels,
            spatial=spatial,
            media_ref=media_ref,
            obs_id=obs_id,
        )

    recognitions: list[dict] = []
    if obs_id and obs:
        for o in st.get("observations") or []:
            if o.get("id") == obs_id:
                o["labels"] = labels
                o["spatial"] = spatial
                o["analyze_mode"] = mode
                o["objet_id"] = objet_id
                o["analyzed_at"] = _now()
                o["committed"] = bool(propose)
                if img_path:
                    o["path"] = img_path
                break

    now = _now()
    for lab in labels:
        elem = str(lab.get("objet_id") or objet_id)
        ds = lab.get("deepsort_id")
        tid = (
            f"{track_id}:ds{ds}"
            if track_id and ds is not None
            else (f"{track_id}:{lab.get('label')}" if track_id else None)
        )
        if tid:
            t = dict(tracks.get(tid) or {"track_id": tid, "user_id": uid})
            t.update(
                {
                    "user_id": uid,
                    "label": lab.get("label"),
                    "score": lab.get("score"),
                    "box": lab.get("box"),
                    "objet_id": elem,
                    "deepsort_id": ds,
                    "last_obs_id": obs_id,
                    "last_seen": now,
                    "active": True,
                    "parent_track": track_id,
                }
            )
            tracks[tid] = t

    if track_id:
        top = labels[0] if labels else None
        parent = dict(tracks.get(track_id) or {"track_id": track_id, "user_id": uid})
        parent.update(
            {
                "user_id": uid,
                "objet_id": objet_id,
                "last_obs_id": obs_id,
                "last_seen": now,
                "active": True,
            }
        )
        if top:
            lab = str(top.get("label") or "").strip()
            prev = str(parent.get("label") or "").strip()
            # Un cadre sans nom (« objet ») ne remplace pas un vrai label.
            if lab and lab != "scene" and (lab != "objet" or not prev or prev == "objet"):
                parent["label"] = lab
                parent["score"] = top.get("score")
                parent["box"] = top.get("box")
        tracks[track_id] = parent

    if propose:
        recs = list(st.get("recognitions") or [])
        for lab in labels:
            elem = str(lab.get("objet_id") or objet_id)
            rec = {
                "id": str(uuid4()),
                "user_id": uid,
                "obs_id": obs_id,
                "media_uri": media_ref,
                "label": lab.get("label"),
                "parent": lab.get("parent"),
                "score": lab.get("score"),
                "box": lab.get("box"),
                "element": elem,
                "deepsort_id": lab.get("deepsort_id"),
                "track_id": track_id,
                "mode": mode,
                "created_at": now,
            }
            recognitions.append(rec)
            recs.append(rec)
        st["recognitions"] = recs[-400:]

    st["tracks"] = tracks
    _save_state(st)

    vision_ok = bool(labels) and mode not in {"error", "empty"}
    out: dict[str, Any] = {
        "ok": vision_ok,
        "obs_id": obs_id,
        "objet_id": objet_id,
        "labels": labels,
        "spatial": spatial,
        "candidates": candidates,
        "asserts": asserts,
        "recognitions": recognitions,
        "committed": bool(propose),
        "mode": mode,
        "model": (
            (os.getenv("VISION_YOLO_MODEL") or "yolov8n.pt")
            if mode in {"yolo", "yolo+deepsort"}
            else (
                (os.getenv("LLM_MODEL_VISION") or "moondream:latest")
                if mode in {"ollama", "ollama-text"}
                else None
            )
        ),
    }
    if warning:
        out["warning"] = warning
    if not vision_ok and not out.get("error"):
        out["error"] = warning or f"vision mode={mode} sans labels"
    return out


def detect_frame(
    user_id: str,
    data: bytes,
    *,
    session_key: str | None = None,
) -> dict[str, Any]:
    """Inférence mémoire pour le flux live. N'écrit ni JPEG ni graphe.

    Le stub « nom de fichier → bureau » est écarté : un suivi live ne doit
    pas inventer des objets quand aucun détecteur n'a répondu.

    DeepSORT n'est pas utilisé ici : le WebSocket garde ses ids par IoU, et
    un tracker par `session` client (jamais réutilisée) fuirait. `session_key`
    est ignoré pour cette raison.
    """
    del user_id, session_key
    if not data:
        return {"ok": False, "labels": [], "mode": "empty", "warning": "frame vide", "spatial": []}
    labels, spatial, mode, warning = _infer_labels(
        data,
        filename="stream.jpg",
        mime="image/jpeg",
        priors=None,
        session_key=None,
        use_deepsort=False,
    )
    if mode == "stub":
        return {
            "ok": False,
            "labels": [],
            "spatial": [],
            "mode": "stub",
            "warning": warning
            or "aucun détecteur — le flux live n'invente pas de labels",
        }
    if labels and mode not in {"yolo", "yolo+deepsort"}:
        labels = _ensure_overlay_boxes(labels)
    return {
        "ok": bool(labels) and mode not in {"error", "empty"},
        "labels": labels,
        "spatial": spatial,
        "mode": mode,
        "warning": warning,
    }


def commit_observation(
    user_id: str = DEFAULT_USER_ID,
    *,
    obs_id: str | None = None,
) -> dict[str, Any]:
    """Enregistre sur le graphe la dernière (ou donnée) observation YOLO.

    Réutilise les labels déjà détectés si présents ; sinon ré-analyse + propose.
    """
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    obs = get_observation(obs_id) if obs_id else None
    if not obs:
        listed = list_observations(uid, limit=1)
        rows = listed.get("observations") or []
        obs = rows[0] if rows else None
        obs_id = (obs or {}).get("id")
    if not obs or not obs_id:
        return {"ok": False, "error": "aucune observation à enregistrer"}

    labels = list(obs.get("labels") or [])
    spatial = list(obs.get("spatial") or [])
    media_ref = str(obs.get("media_uri") or obs.get("rel") or "")
    objet_id = str(obs.get("objet_id") or f"objet_{str(obs_id)[:8]}")

    if not labels:
        return analyze_image(uid, obs_id=obs_id, propose=True)

    _assign_objet_ids(labels, objet_id=objet_id)
    candidates, asserts = _propose_symbolic(
        uid,
        objet_id=objet_id,
        labels=labels,
        spatial=spatial,
        media_ref=media_ref,
        obs_id=obs_id,
    )

    st = _load_state()
    now = _now()
    recs = list(st.get("recognitions") or [])
    recognitions: list[dict] = []
    for lab in labels:
        rec = {
            "id": str(uuid4()),
            "user_id": uid,
            "obs_id": obs_id,
            "media_uri": media_ref,
            "label": lab.get("label"),
            "parent": lab.get("parent"),
            "score": lab.get("score"),
            "box": lab.get("box"),
            "element": lab.get("objet_id"),
            "deepsort_id": lab.get("deepsort_id"),
            "track_id": obs.get("track_id"),
            "mode": obs.get("analyze_mode") or "yolo",
            "created_at": now,
            "committed": True,
        }
        recognitions.append(rec)
        recs.append(rec)
    for o in st.get("observations") or []:
        if o.get("id") == obs_id:
            o["labels"] = labels
            o["committed"] = True
            o["committed_at"] = now
            break
    st["recognitions"] = recs[-400:]
    _save_state(st)

    return {
        "ok": True,
        "committed": True,
        "obs_id": obs_id,
        "objet_id": objet_id,
        "labels": labels,
        "candidates": candidates,
        "asserts": asserts,
        "recognitions": recognitions,
        "mode": obs.get("analyze_mode") or "yolo",
        "count": len(labels),
    }


# --- MVP-2.2 track ---------------------------------------------------------

def upsert_track(
    user_id: str,
    track_id: str,
    *,
    label: str | None = None,
    box: list[float] | None = None,
    score: float | None = None,
    objet_id: str | None = None,
    gone: bool = False,
) -> dict[str, Any]:
    uid = (user_id or DEFAULT_USER_ID).strip()
    tid = (track_id or "").strip()
    if not tid:
        return {"ok": False, "error": "track_id requis"}
    st = _load_state()
    tracks = dict(st.get("tracks") or {})
    t = dict(tracks.get(tid) or {"track_id": tid, "user_id": uid})
    t["user_id"] = uid
    t["last_seen"] = _now()
    if label:
        t["label"] = label
    if box is not None:
        t["box"] = box
    if score is not None:
        t["score"] = float(score)
    if objet_id:
        t["objet_id"] = objet_id
    elif not t.get("objet_id"):
        t["objet_id"] = f"objet_{tid[:8]}"
    if gone:
        t["gone_at"] = _now()
        t["active"] = False
    else:
        t["active"] = True
        t.pop("gone_at", None)
    tracks[tid] = t
    st["tracks"] = tracks
    _save_state(st)
    return {"ok": True, "track": t}


def list_tracks(user_id: str, *, active_only: bool = True) -> dict[str, Any]:
    uid = (user_id or DEFAULT_USER_ID).strip()
    st = _load_state()
    rows = [
        t
        for t in (st.get("tracks") or {}).values()
        if t.get("user_id") == uid and (not active_only or t.get("active", True))
    ]
    return {"ok": True, "tracks": rows}


# --- MVP-2.3 / 2.4 priors --------------------------------------------------

def _asserted_instances(user_id: str, *, limit: int = 24) -> list[dict[str, Any]]:
    """Instances assertées (element ∈ set) + ancrage media/obs si présent."""
    uid = (user_id or DEFAULT_USER_ID).strip()
    lim = max(1, int(limit))
    try:
        from graph.store import vers_neo4j

        if vers_neo4j():
            from graph.neo4j_store import run

            # Prioriser les instances ancrées caméra (media_uri), puis le poids
            rows = run(
                """
                MATCH (e:Symbole {user_id: $u})-[r:INSTANCE]->(s:Symbole)
                WITH e, r, s,
                     coalesce(r.media_uri, e.media_uri) AS media_uri,
                     coalesce(r.obs_id, e.obs_id) AS obs_id,
                     coalesce(r.poids, 1.0) AS poids
                RETURN e.nom AS element, s.nom AS set_name,
                       media_uri, obs_id, poids
                ORDER BY CASE WHEN media_uri IS NULL THEN 1 ELSE 0 END ASC,
                         poids DESC
                LIMIT $lim
                """,
                u=uid,
                lim=lim,
            )
            return [
                {
                    "element": r.get("element"),
                    "set_name": r.get("set_name"),
                    "media_uri": r.get("media_uri"),
                    "obs_id": r.get("obs_id"),
                    "poids": float(r.get("poids") or 1.0),
                }
                for r in (rows or [])
                if r.get("element") and r.get("set_name")
            ]
    except Exception:
        pass

    try:
        conn = get_connection()
        try:
            rows = conn.execute(
                """
                SELECT element, set_name, media_uri, obs_id, poids
                FROM relation_instances
                WHERE user_id = %s
                ORDER BY (media_uri IS NULL) ASC, poids DESC NULLS LAST, element
                LIMIT %s
                """,
                (uid, lim),
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows or []:
                row = dict(r) if not isinstance(r, dict) else r
                out.append(
                    {
                        "element": row.get("element"),
                        "set_name": row.get("set_name"),
                        "media_uri": row.get("media_uri"),
                        "obs_id": row.get("obs_id"),
                        "poids": float(row.get("poids") or 1.0),
                    }
                )
            return out
        finally:
            conn.close()
    except Exception:
        return []


def scene_priors(
    user_id: str,
    *,
    contexte: str | None = None,
    limit: int = 24,
) -> dict[str, Any]:
    """Sous-ensemble de classes / instances pour borner la vision device."""
    uid = (user_id or DEFAULT_USER_ID).strip()
    ctx = (contexte or "bureau").casefold()
    priors: list[str] = []

    bases = {
        "bureau": [
            "ordinateur",
            "clavier",
            "ecran",
            "souris",
            "tasse",
            "verre",
            "livre",
            "telephone",
            "lampe",
            "stylo",
            "cahier",
            "bureau",
            "chargeur",
            "casque",
        ],
        "cuisine": [
            "tasse",
            "verre",
            "table",
            "bouteille",
            "assiette",
            "bol",
            "plante",
            "fourchette",
            "couteau",
        ],
        "salon": [
            "table",
            "chaise",
            "canape",
            "livre",
            "plante",
            "ecran",
            "verre",
            "lampe",
        ],
    }
    priors.extend(bases.get(ctx, bases["bureau"]))

    _NOISE_SETS = frozenset({"promo", "spam", "newsletter", "publicite"})
    instances = _asserted_instances(uid, limit=max(limit, 48))
    for inst in instances:
        sn = str(inst.get("set_name") or "").casefold()
        el = str(inst.get("element") or "")
        if sn in _NOISE_SETS:
            continue
        # Classes scène + emplacements objet_* (pas les expéditeurs mail)
        _SCENE_SETS = _CANON_CLASS_SET | {
            "vaisselle",
            "meuble",
            "electronique",
            "fourniture",
            "nature",
            "objet",
            "support",
            "emplacement_scene",
        }
        if sn and sn not in priors and sn in _SCENE_SETS:
            priors.append(sn)
        if el and el not in priors and (
            el.startswith("objet_")
            or el in _CANON_CLASS_SET
            or inst.get("media_uri")
        ):
            priors.append(el)

    # Classes typiques de la pièce (seed vision : typique_de)
    piece = {
        "bureau": "bureau_piece",
        "cuisine": "cuisine",
        "salon": "salon",
        "chambre": "chambre",
    }.get(ctx, "bureau_piece")
    typiques: list[str] = []
    try:
        from graph.store import vers_neo4j

        if vers_neo4j():
            from graph.neo4j_store import run

            rows = run(
                """
                MATCH (a:Symbole {user_id:$u})-[r:PAIR {rel:'typique_de'}]->(b:Symbole {nom:$piece})
                RETURN a.nom AS classe
                LIMIT $lim
                """,
                u=uid,
                piece=piece,
                lim=max(limit, 24),
            )
            typiques = [str(r["classe"]) for r in (rows or []) if r.get("classe")]
    except Exception:
        typiques = []
    for tcls in typiques:
        if tcls not in priors:
            priors.append(tcls)

    tracks = list_tracks(uid, active_only=True).get("tracks") or []
    for t in tracks:
        lab = str(t.get("label") or "").strip()
        oid = str(t.get("objet_id") or "").strip()
        if lab and lab not in priors:
            priors.append(lab)
        if oid and oid not in priors:
            priors.append(oid)

    return {
        "ok": True,
        "contexte": ctx,
        "piece": piece,
        "priors": priors[:limit],
        "typiques": typiques[:limit],
        "instances": instances[:limit],
        "tracks_actifs": tracks,
        "reject_hints": ["not_instance"],
    }


# --- MVP-2.4 boucle fermée -------------------------------------------------

def track_needs_reanalyze(
    user_id: str,
    track_id: str,
    *,
    max_age_s: float | None = None,
    min_score: float = 0.55,
) -> dict[str, Any]:
    """True si le track est nouveau / instable / trop vieux → reclassif vision."""
    uid = (user_id or DEFAULT_USER_ID).strip()
    tid = (track_id or "").strip()
    age_limit = float(
        max_age_s
        if max_age_s is not None
        else os.getenv("VISION_TRACK_REANALYZE_S", "12")
    )
    if not tid:
        return {"ok": False, "reanalyze": True, "reason": "track_id manquant"}
    st = _load_state()
    t = (st.get("tracks") or {}).get(tid)
    if not t or t.get("user_id") != uid:
        return {"ok": True, "reanalyze": True, "reason": "track_inconnu"}
    if not t.get("active", True) or t.get("gone_at"):
        return {"ok": True, "reanalyze": True, "reason": "track_gone"}
    score = float(t.get("score") or 0.0)
    if score < min_score:
        return {"ok": True, "reanalyze": True, "reason": "score_bas", "track": t}
    try:
        last = datetime.fromisoformat(str(t.get("last_seen") or ""))
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - last).total_seconds()
    except Exception:
        age = age_limit + 1
    if age >= age_limit:
        return {
            "ok": True,
            "reanalyze": True,
            "reason": "tick_lent",
            "age_s": age,
            "track": t,
        }
    return {
        "ok": True,
        "reanalyze": False,
        "reason": "stable",
        "age_s": age,
        "track": t,
        "objet_id": t.get("objet_id"),
        "label": t.get("label"),
    }


def scene_inventory(
    user_id: str,
    *,
    query: str | None = None,
    limit: int = 16,
) -> dict[str, Any]:
    """Répond depuis le graphe + tracks actifs (pas de VLM)."""
    uid = (user_id or DEFAULT_USER_ID).strip()
    q = (query or "").casefold()
    contexte = "bureau"
    if "cuisine" in q:
        contexte = "cuisine"
    elif "salon" in q:
        contexte = "salon"
    elif "table" in q or "bureau" in q:
        contexte = "bureau"

    priors = scene_priors(uid, contexte=contexte, limit=limit)
    tracks = priors.get("tracks_actifs") or []
    instances = priors.get("instances") or []

    objects: list[dict[str, Any]] = []
    seen: set[str] = set()
    for t in tracks:
        if not t.get("active", True):
            continue
        lab = str(t.get("label") or t.get("objet_id") or "").strip()
        if not lab or lab in seen or lab == "scene":
            continue
        seen.add(lab)
        objects.append(
            {
                "symbol": lab,
                "objet_id": t.get("objet_id"),
                "track_id": t.get("track_id"),
                "score": t.get("score"),
                "source": "track",
            }
        )
    for inst in instances:
        el = str(inst.get("element") or "")
        sn = str(inst.get("set_name") or "")
        if not el or el in seen:
            continue
        if not (
            el.startswith("objet_")
            or inst.get("media_uri")
            or sn in _CANON_CLASS_SET
        ):
            continue
        seen.add(el)
        objects.append(
            {
                "symbol": el,
                "set_name": sn,
                "media_uri": inst.get("media_uri"),
                "obs_id": inst.get("obs_id"),
                "source": "instance",
            }
        )

    # Filtre spatial léger si la question cite un support
    support = None
    for cand in ("table", "bureau", "sol", "etagere"):
        if cand in q:
            support = cand
            break
    if support and objects:
        # garder ceux liés au support ou tous les tracks (scène courante)
        filtered = [
            o
            for o in objects
            if o.get("source") == "track"
            or support in str(o.get("set_name") or "").casefold()
            or support in str(o.get("symbol") or "").casefold()
        ]
        if filtered:
            objects = filtered

    names = [str(o.get("symbol")) for o in objects[:limit]]
    if names:
        reply = (
            f"Sur la scène ({contexte}) : "
            + ", ".join(names)
            + " — via graphe/tracks, sans VLM."
        )
    else:
        reply = (
            f"Aucun objet suivi ou asserté pour le contexte « {contexte} ». "
            "Capture une photo (Vision) pour ancrer des symboles."
        )

    return {
        "ok": True,
        "tool": "analyze_image",
        "action": "scene_inventory",
        "contexte": contexte,
        "objects": objects[:limit],
        "count": len(objects),
        "priors": (priors.get("priors") or [])[:limit],
        "reply": reply,
        "data": objects[:limit],
    }
