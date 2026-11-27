"""Fast-path README routes + extracteurs Flask/FastAPI."""

from __future__ import annotations

from session.code_chat import (
    _build_readme_with_routes,
    _friendly_timeout_error,
    extract_http_routes,
)


def test_extract_flask_routes():
    src = '''
@app.route('/')
def home():
    return "ok"

@app.route('/api/data', methods=['GET'])
def get_data():
    return {}

@app.route('/anniversaire', methods=['GET'])
def anniversaire():
    return "Joyeux"
'''
    routes = extract_http_routes(src)
    paths = {r["path"] for r in routes}
    assert "/" in paths
    assert "/api/data" in paths
    assert "/anniversaire" in paths


def test_extract_fastapi_routes():
    src = '''
@app.get("/health")
def health():
    return {"ok": True}

@app.post("/chat")
def chat():
    return {}
'''
    routes = extract_http_routes(src)
    assert {"methods": "GET", "path": "/health"} in routes
    assert {"methods": "POST", "path": "/chat"} in routes


def test_build_readme_with_routes():
    md = _build_readme_with_routes(
        "# test\n\nIntro.\n",
        [{"methods": "GET", "path": "/"}, {"methods": "GET", "path": "/api"}],
    )
    assert "## Routes" in md
    assert "`/`" in md
    assert "`/api`" in md


def test_friendly_timeout_mentions_cpu():
    msg = _friendly_timeout_error(TimeoutError("timed out"))
    assert "Délai dépassé" in msg
    assert "CPU" in msg or "coder" in msg
