"""Câblage des outils issus de tool_explore (weather, github, ocr, stt)."""

from __future__ import annotations

from pathlib import Path

from core import sets
from core.route_task import route_task
from tools import registry
from tools.ocr_pdf import ocr_pdf
from tools.weather import weather_free


def test_registry_has_explore_tools():
    for name in (
        "weather_free",
        "github_rest",
        "ocr_pdf",
        "pdf_adobe",
        "whisper_speech",
        "speech_text",
    ):
        assert name in registry.TOOL_FUNCS
        assert registry.TOOL_META.get(name)
        assert name in sets.TOOLS


def test_routes_explore_tools():
    assert route_task("WEATHER_FREE", {"user_id": "u", "query": "Lyon"})["ok"]
    assert route_task("GITHUB_REST", {"user_id": "u", "repo": "o/r"})["ok"]
    assert route_task("OCR_PDF", {"user_id": "u", "path": "/tmp/x.pdf"})["ok"]


def test_weather_free_mocked(monkeypatch):
    calls = []

    def fake_get(url: str):
        calls.append(url)
        if "geocoding" in url:
            return {
                "ok": True,
                "data": {
                    "results": [
                        {
                            "name": "Lyon",
                            "latitude": 45.75,
                            "longitude": 4.85,
                            "country": "France",
                        }
                    ]
                },
            }
        return {
            "ok": True,
            "data": {
                "current": {
                    "temperature_2m": 18.0,
                    "relative_humidity_2m": 55,
                    "wind_speed_10m": 10,
                },
                "daily": {
                    "time": ["2026-11-26"],
                    "temperature_2m_max": [20],
                    "temperature_2m_min": [12],
                    "precipitation_sum": [0],
                },
            },
        }

    monkeypatch.setattr("tools.weather._get_json", fake_get)
    out = weather_free("moise", query="Lyon")
    assert out["ok"]
    assert "Lyon" in out["summary"]
    assert out["current"]["temperature_2m"] == 18.0
    assert len(calls) == 2


def test_ocr_pdf_text(tmp_path: Path):
    # PDF minimal texte (même technique que test_pdf_invoice)
    stream = "BT /F1 12 Tf 50 720 Td (Hello OCR page) Tj ET"
    objects = [
        "1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj",
        "2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj",
        (
            "3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            "/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>endobj"
        ),
        f"4 0 obj<< /Length {len(stream)} >>stream\n{stream}\nendstream\nendobj",
        "5 0 obj<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>endobj",
    ]
    outb = bytearray(b"%PDF-1.1\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(outb))
        outb.extend(obj.encode("latin-1") + b"\n")
    xref = len(outb)
    outb.extend(f"xref\n0 {len(offsets)}\n".encode())
    outb.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        outb.extend(f"{off:010d} 00000 n \n".encode())
    outb.extend(
        f"trailer<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    pdf = tmp_path / "scan.pdf"
    pdf.write_bytes(bytes(outb))
    res = ocr_pdf("moise", path=str(pdf))
    assert res["ok"]
    assert res["chars"] > 0
