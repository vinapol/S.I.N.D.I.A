"""Diagnostics tsc/eslint structurés + détection Vitest sur mini projet Vite."""

from __future__ import annotations

from ide import config
from ide.backend_fake import FakeBackend
from ide.diagnostics import run_diagnostics
from ide.service import IdeService, reset_ide_service_for_tests

UID = "moise"

VITE_PKG = """{
  "name": "mini-vite",
  "private": true,
  "scripts": { "test": "vitest run" },
  "devDependencies": { "vitest": "3.2.4", "typescript": "5.8.3" }
}
"""


class _FrontBackend:
    name = "fake"  # bac à sable de test (F3)

    def exec(self, slug, argv, **kwargs):
        args = [str(a) for a in argv]
        if args[:2] == ["sh", "-c"] and "npx" in args[-1]:
            return {"status": "ok", "exit_code": 0, "stdout": "/usr/bin/npx", "stderr": ""}
        if "tsc" in args:
            assert "--noEmit" in args
            assert "--yes" not in args
            return {
                "status": "error",
                "exit_code": 2,
                "stdout": "src/App.tsx(4,7): error TS2304: Cannot find name 'missing'.\n",
                "stderr": "",
            }
        if "eslint" in args:
            assert "--yes" not in args
            return {
                "status": "error",
                "exit_code": 1,
                "stdout": "src/App.tsx:4:7: 'missing' is not defined\n",
                "stderr": "",
            }
        return {"status": "ok", "exit_code": 0, "stdout": "", "stderr": ""}


def test_vitest_and_structured_diagnostics(tmp_path, monkeypatch):
    root = tmp_path / "sindia-ide"
    root.mkdir()
    monkeypatch.setenv("SINDIA_IDE_ROOT", str(root))
    monkeypatch.setenv("IDE_ENABLED", "1")
    monkeypatch.setenv("IDE_BACKEND", "fake")
    monkeypatch.setenv("IDE_DISK_MB", "64")
    monkeypatch.setenv("IDE_HOST_FREE_MIN_MB", "1")
    config.reload_from_env()
    reset_ide_service_for_tests()
    svc = IdeService(backend=FakeBackend(root=root), force_enabled=True)
    svc.create_workspace("vitefix", user_id=UID)
    svc.write_file("vitefix", "package.json", VITE_PKG, user_id=UID)
    svc.write_file(
        "vitefix",
        "tsconfig.json",
        '{"compilerOptions":{"strict":true,"jsx":"react-jsx"},"include":["src"]}\n',
        user_id=UID,
    )
    svc.write_file(
        "vitefix",
        "src/App.tsx",
        "export function App(){ return <div>{missing}</div> }\n",
        user_id=UID,
    )
    svc.write_file(
        "vitefix",
        "eslint.config.js",
        "export default [];\n",
        user_id=UID,
    )

    det = svc.detect_test_runner("vitefix", user_id=UID)
    assert det["detected"] is True
    assert det["runner"] == "vitest"
    assert det["argv"][:3] == ["npx", "--no-install", "vitest"] or det["argv"][0].endswith(
        "/node_modules/.bin/vitest"
    )

    out = run_diagnostics(_FrontBackend(), "vitefix")
    # run_diagnostics lit le workspace via l'user actif — le service l'a posé
    # seulement pendant detect. On relance sous le même user.
    from ide.paths import set_active_user_id, reset_active_user_id

    token = set_active_user_id(UID)
    try:
        out = run_diagnostics(_FrontBackend(), "vitefix")
    finally:
        reset_active_user_id(token)
    assert out["status"] == "ok", out
    items = out["diagnostics"]
    files = {i["file"] for i in items}
    assert "src/App.tsx" in files
    assert any(i["line"] == 4 and "TS2304" in i["message"] for i in items)
    assert any(i["tool"] == "eslint" and i["line"] == 4 for i in items)
    reset_ide_service_for_tests()
    config.reload_from_env()
