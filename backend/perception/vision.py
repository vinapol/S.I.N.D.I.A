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
VISION_TIMEOUT = float(os.getenv("VISION_TIMEOUT", "60"))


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


def _parent_for(classe: str) -> str:
    for _k, (c, p) in _LABEL_LEXICON.items():
        if c == classe:
            return p
    return "chose"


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
    return None


def _normalize_labels(raw_labels: list[Any], *, default_score: float = 0.55) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    for item in raw_labels or []:
        if isinstance(item, str):
            label, score, box = item, default_score, None
        elif isinstance(item, dict):
            label = str(item.get("label") or item.get("class") or item.get("name") or "")
            score = float(item.get("score") or item.get("confidence") or default_score)
            box = item.get("box")
        else:
            continue
        canon = _canonicalize_label(label)
        if not canon:
            continue
        classe, parent = canon
        if classe in seen:
            continue
        seen.add(classe)
        out.append(
            {
                "label": classe,
                "parent": parent,
                "score": max(0.0, min(1.0, score)),
                "box": box,
            }
        )
    return out[:8]


def _stub_labels_from_name(filename: str, mime: str | None) -> list[dict]:
    """Repli déterministe : labels depuis le nom de fichier (tests / offline)."""
    blob = f"{filename} {mime or ''}".casefold()
    found: list[dict] = []
    for key, (classe, parent) in _LABEL_LEXICON.items():
        if key in blob and not any(x["label"] == classe for x in found):
            found.append(
                {"label": classe, "parent": parent, "score": 0.82, "box": None}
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


def _labels_from_ollama(
    image: bytes,
    *,
    priors: list[str] | None = None,
) -> tuple[list[dict], list[dict], str | None]:
    """Vision légère Ollama (moondream…) → labels + spatial bornés.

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

    model = (os.getenv("LLM_MODEL_VISION") or "moondream").strip() or "moondream"

    allowed = list(dict.fromkeys([*(priors or []), *_CANON_CLASSES]))
    # moondream suit mal le JSON — liste de noms marche mieux
    prompt = (
        "List the main objects in the image as a short comma-separated list "
        "of English or French nouns only (no sentences). "
        f"Prefer words from: {', '.join(allowed)}."
    )
    b64 = base64.b64encode(image).decode("ascii")
    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": prompt,
                "images": [b64],
            }
        ],
        "stream": False,
        "keep_alive": os.getenv("VISION_KEEP_ALIVE") or "2m",
        "options": {
            "temperature": 0.0,
            "num_ctx": int(os.getenv("VISION_NUM_CTX") or "2048"),
        },
    }
    try:
        with httpx.Client(timeout=VISION_TIMEOUT) as client:
            r = client.post(f"{ollama_root()}/api/chat", json=payload)
            r.raise_for_status()
            data = r.json()
        content = ((data.get("message") or {}).get("content") or "").strip()
    except Exception as exc:
        return [], [], f"ollama: {exc}"

    # Ignorer les réponses bbox pures du type "[0.39, 0.3, 0.64, 0.6]"
    if re.fullmatch(r"\[\s*[\d.,\s]+\s*\]", content or ""):
        return [], [], f"bbox seule ({content})"

    spatial: list[dict] = []
    parsed = _extract_json_obj(content)
    labels: list[dict] = []
    if parsed:
        labels = _normalize_labels(parsed.get("labels") or [], default_score=0.68)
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
        return [], spatial, f"parse vide ({content[:120]!r})"
    return labels, spatial, None


def _infer_labels(
    image: bytes | None,
    *,
    filename: str,
    mime: str | None,
    priors: list[str] | None = None,
) -> tuple[list[dict], list[dict], str, str | None]:
    """Choisit le backend : remote → ollama → stub.

    Retourne (labels, spatial, mode, warning).
    """
    backend = VISION_BACKEND
    want_remote = backend in {"auto", "remote"}
    want_ollama = backend in {"auto", "ollama"}
    want_stub = backend in {"auto", "stub"}

    spatial: list[dict] = []
    warning: str | None = None

    if want_remote and image:
        remote = _labels_from_remote(image)
        if remote:
            return remote, spatial, "remote", None

    if want_ollama and image:
        labels, spatial, err = _labels_from_ollama(image, priors=priors)
        if labels:
            return labels, spatial, "ollama", err
        warning = err or "ollama sans labels"

    if want_stub or backend == "stub":
        return _stub_labels_from_name(filename, mime), spatial, "stub", warning

    return (
        [{"label": "objet", "parent": "chose", "score": 0.35, "box": None}],
        spatial,
        "empty",
        warning or "aucun backend vision",
    )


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
    base_tags = ["vision", "camera"]
    if media_tag:
        base_tags.append(media_tag)
    if obs_tag:
        base_tags.append(obs_tag)

    for lab in labels:
        classe = str(lab.get("label") or "objet").strip().casefold()
        parent = str(lab.get("parent") or _parent_for(classe)).strip().casefold()
        score = float(lab.get("score") or 0.4)
        target_id = objet_id
        if classe in _SUPPORTS:
            target_id = f"{classe}_{(objet_id.split('_')[-1])}"
            support_id = target_id
            support_classe = classe

        if score >= ANALYZE_CONF_HIGH:
            try:
                from core.relations_store import add_instance, add_subset

                r = add_instance(
                    uid,
                    target_id,
                    classe,
                    media_uri=media_ref or None,
                    obs_id=obs_id,
                )
                asserts.append(
                    {
                        "kind": "instance",
                        "gauche": target_id,
                        "droite": classe,
                        "media_uri": media_ref,
                        "obs_id": obs_id,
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
        else:
            try:
                from memory.create_memory import create_memory

                mem = create_memory(
                    f"{target_id} est un {classe}",
                    tags=[*base_tags, classe],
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


def analyze_image(
    user_id: str = DEFAULT_USER_ID,
    *,
    path: str | None = None,
    obs_id: str | None = None,
    media_uri: str | None = None,
    filename: str | None = None,
    propose: bool = True,
    contexte: str | None = None,
    **_extra,
) -> dict[str, Any]:
    """Vision légère → labels → relation_candidates (HITL si conf basse)."""
    del _extra
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    obs = get_observation(obs_id) if obs_id else None
    fname = filename or (obs or {}).get("rel") or path or media_uri or "capture.jpg"
    image, img_path = _resolve_image_bytes(obs=obs, path=path)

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
    )

    candidates: list[dict] = []
    asserts: list[dict] = []
    objet_id = f"objet_{(obs_id or uuid4().hex)[:8]}"
    media_ref = str((obs or {}).get("media_uri") or media_uri or fname)
    if propose:
        candidates, asserts = _propose_symbolic(
            uid,
            objet_id=objet_id,
            labels=labels,
            spatial=spatial,
            media_ref=media_ref,
            obs_id=obs_id,
        )

    if obs_id and obs:
        st = _load_state()
        for o in st.get("observations") or []:
            if o.get("id") == obs_id:
                o["labels"] = labels
                o["spatial"] = spatial
                o["analyze_mode"] = mode
                o["objet_id"] = objet_id
                o["analyzed_at"] = _now()
                if img_path:
                    o["path"] = img_path
                break
        _save_state(st)

    out: dict[str, Any] = {
        "ok": True,
        "obs_id": obs_id,
        "objet_id": objet_id,
        "labels": labels,
        "spatial": spatial,
        "candidates": candidates,
        "asserts": asserts,
        "mode": mode,
        "model": (os.getenv("LLM_MODEL_VISION") or "moondream") if mode == "ollama" else None,
    }
    if warning:
        out["warning"] = warning
    return out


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
