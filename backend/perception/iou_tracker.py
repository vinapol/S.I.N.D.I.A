"""Suivi d’identifiants par IoU, sans modèle.

Une détection qui recouvre assez la boîte précédente garde le même
`track_id` / `objet_id`. Les pistes trop longtemps absentes tombent.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


def iou(a: list[float], b: list[float]) -> float:
    if len(a) < 4 or len(b) < 4:
        return 0.0
    ax1, ay1, ax2, ay2 = (float(a[0]), float(a[1]), float(a[2]), float(a[3]))
    bx1, by1, bx2, by2 = (float(b[0]), float(b[1]), float(b[2]), float(b[3]))
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    if union <= 0:
        return 0.0
    return inter / union


def _box_of(det: dict[str, Any]) -> list[float] | None:
    raw = det.get("box")
    if isinstance(raw, (list, tuple)) and len(raw) >= 4:
        try:
            return [float(raw[0]), float(raw[1]), float(raw[2]), float(raw[3])]
        except (TypeError, ValueError):
            return None
    return None


@dataclass
class _Track:
    track_id: str
    objet_id: str
    label: str
    box: list[float]
    score: float
    missed: int = 0
    hits: int = 1


@dataclass
class IouTracker:
    """Greedy IoU. Même label si IoU ≥ iou_same, sinon IoU ≥ iou_any."""

    iou_same: float = 0.3
    iou_any: float = 0.5
    max_missed: int = 4
    _n: int = 0
    _tracks: list[_Track] = field(default_factory=list)

    def update(self, dets: list[dict[str, Any]]) -> list[dict[str, Any]]:
        fresh: list[tuple[str, list[float], float]] = []
        for det in dets or []:
            label = str(det.get("label") or "").strip() or "objet"
            box = _box_of(det)
            if box is None:
                continue
            try:
                score = float(det.get("score") or 0.0)
            except (TypeError, ValueError):
                score = 0.0
            fresh.append((label, box, score))

        used_tracks: set[int] = set()
        used_dets: set[int] = set()
        pairs: list[tuple[float, int, int]] = []
        for ti, tr in enumerate(self._tracks):
            for di, (label, box, _score) in enumerate(fresh):
                overlap = iou(tr.box, box)
                thresh = self.iou_same if label == tr.label else self.iou_any
                if overlap >= thresh:
                    pairs.append((overlap, ti, di))
        pairs.sort(key=lambda item: item[0], reverse=True)
        for _overlap, ti, di in pairs:
            if ti in used_tracks or di in used_dets:
                continue
            label, box, score = fresh[di]
            tr = self._tracks[ti]
            tr.label = label
            tr.box = box
            tr.score = score
            tr.missed = 0
            tr.hits += 1
            used_tracks.add(ti)
            used_dets.add(di)

        for ti, tr in enumerate(self._tracks):
            if ti not in used_tracks:
                tr.missed += 1
        self._tracks = [tr for tr in self._tracks if tr.missed <= self.max_missed]

        for di, (label, box, score) in enumerate(fresh):
            if di in used_dets:
                continue
            self._n += 1
            tid = f"live_{self._n}"
            self._tracks.append(
                _Track(
                    track_id=tid,
                    objet_id=f"objet_{tid}",
                    label=label,
                    box=box,
                    score=score,
                )
            )

        visible = [tr for tr in self._tracks if tr.missed == 0]
        return [
            {
                "track_id": tr.track_id,
                "objet_id": tr.objet_id,
                "label": tr.label,
                "score": tr.score,
                "box": tr.box,
                "hits": tr.hits,
            }
            for tr in visible
        ]
