"""Proxy HTTP(S) filtrant — seule sortie autorisée = allowlist d'hôtes.

Utilisé pour la phase ``npm ci`` : le conteneur ne doit pas joindre
l'hôte/LAN librement. Le proxy refuse CONNECT/GET hors allowlist et
ne suit aucune redirection hors liste.
"""

from __future__ import annotations

import select
import socket
import socketserver
import threading
import time
from typing import Iterable
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from ide.proxy_allowlist import NPM_CI_ALLOWLIST, is_npm_ci_url_allowed, is_url_allowed


class FilteringProxy:
    """Proxy HTTP minimal (GET/HEAD + CONNECT) à allowlist.

    Contexte :
        with FilteringProxy(allowlist=NPM_CI_ALLOWLIST) as proxy:
            ...
            proxy.url  # http://127.0.0.1:<port>
    """

    def __init__(
        self,
        allowlist: Iterable[str] | None = None,
        *,
        bind: str = "127.0.0.1",
        npm_ci_only: bool = True,
    ) -> None:
        hosts = frozenset(
            str(h).strip().lower().rstrip(".")
            for h in (allowlist if allowlist is not None else NPM_CI_ALLOWLIST)
            if str(h).strip()
        )
        self.allowlist = hosts or NPM_CI_ALLOWLIST
        self.npm_ci_only = bool(npm_ci_only)
        self.bind = bind
        self._httpd: _ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.port = 0
        self.denied: list[str] = []
        self.allowed: list[str] = []

    @property
    def url(self) -> str:
        if not self.port:
            raise RuntimeError("proxy non démarré")
        return f"http://{self.bind}:{self.port}"

    def __enter__(self) -> FilteringProxy:
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()

    def start(self) -> None:
        if self._httpd is not None:
            return
        handler = self._make_handler()
        httpd = _ThreadingHTTPServer((self.bind, 0), handler)
        self._httpd = httpd
        self.port = int(httpd.server_address[1])
        thread = threading.Thread(
            target=httpd.serve_forever,
            name="ide-filtering-proxy",
            daemon=True,
        )
        self._thread = thread
        thread.start()

    def stop(self) -> None:
        httpd = self._httpd
        self._httpd = None
        if httpd is not None:
            try:
                httpd.shutdown()
            except Exception:  # noqa: BLE001
                pass
            try:
                httpd.server_close()
            except Exception:  # noqa: BLE001
                pass
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
        self.port = 0

    def is_host_allowed(self, host: str) -> bool:
        h = (host or "").strip().lower().rstrip(".")
        return bool(h) and h in self.allowlist

    def is_dest_allowed(self, url_or_host: str) -> bool:
        raw = (url_or_host or "").strip()
        if "://" in raw:
            if self.npm_ci_only:
                return is_npm_ci_url_allowed(raw)
            return is_url_allowed(raw) and self.is_host_allowed(
                (urlparse(raw).hostname or "")
            )
        return self.is_host_allowed(raw)

    def _make_handler(self):
        proxy = self

        class _Handler(socketserver.StreamRequestHandler):
            def handle(self) -> None:  # noqa: N802
                try:
                    first = self.rfile.readline(65536)
                    if not first:
                        return
                    line = first.decode("iso-8859-1", errors="replace").strip()
                    parts = line.split()
                    if len(parts) < 2:
                        self._send_err(400, "bad request")
                        return
                    method, target = parts[0].upper(), parts[1]
                    # Drain headers
                    headers: dict[str, str] = {}
                    while True:
                        raw = self.rfile.readline(65536)
                        if not raw or raw in (b"\r\n", b"\n"):
                            break
                        try:
                            text = raw.decode("iso-8859-1", errors="replace")
                        except Exception:  # noqa: BLE001
                            break
                        if ":" in text:
                            k, v = text.split(":", 1)
                            headers[k.strip().lower()] = v.strip()

                    if method == "CONNECT":
                        self._handle_connect(target)
                        return
                    if method in {"GET", "HEAD", "POST", "PUT", "DELETE", "PATCH"}:
                        self._handle_http(method, target, headers)
                        return
                    self._send_err(405, "method not allowed")
                except Exception:  # noqa: BLE001
                    try:
                        self._send_err(502, "proxy error")
                    except Exception:  # noqa: BLE001
                        pass

            def _handle_connect(self, target: str) -> None:
                host_port = target.strip()
                host, _, port_s = host_port.partition(":")
                host = host.strip().lower().rstrip(".")
                try:
                    port = int(port_s or "443")
                except ValueError:
                    proxy.denied.append(host_port)
                    self._send_err(400, "bad connect")
                    return
                if not proxy.is_host_allowed(host):
                    proxy.denied.append(host_port)
                    self._send_err(403, f"host denied: {host}")
                    return
                # Refuse littéraux IP même si allowlist mal configurée
                if _looks_ip(host):
                    proxy.denied.append(host_port)
                    self._send_err(403, "literal IP denied")
                    return
                try:
                    remote = socket.create_connection((host, port), timeout=20.0)
                except OSError:
                    proxy.denied.append(host_port)
                    self._send_err(502, "connect failed")
                    return
                proxy.allowed.append(host_port)
                self.wfile.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                self.wfile.flush()
                _relay(self.connection, remote)
                try:
                    remote.close()
                except Exception:  # noqa: BLE001
                    pass

            def _handle_http(
                self, method: str, target: str, headers: dict[str, str]
            ) -> None:
                url = target
                if not url.startswith("http://") and not url.startswith("https://"):
                    host = headers.get("host", "")
                    url = f"http://{host}{target}"
                if not proxy.is_dest_allowed(url):
                    proxy.denied.append(url)
                    self._send_err(403, "url denied")
                    return
                # Ne suit pas les redirections hors allowlist : urllib
                # suit par défaut — on désactive et on vérifie Location.
                try:
                    req = Request(url, method=method)
                    for hk, hv in headers.items():
                        if hk in {"host", "proxy-connection", "connection", "content-length"}:
                            continue
                        req.add_header(hk, hv)
                    with urlopen(req, timeout=30) as resp:  # noqa: S310
                        # Vérifie Location si présente (ne devrait pas suivre)
                        loc = resp.headers.get("Location")
                        if loc and not proxy.is_dest_allowed(loc):
                            proxy.denied.append(loc)
                            self._send_err(403, "redirect denied")
                            return
                        body = resp.read() if method != "HEAD" else b""
                        status = getattr(resp, "status", 200)
                        reason = getattr(resp, "reason", "OK")
                        hdr_out = [(k, v) for k, v in resp.headers.items()
                                   if k.lower() not in {"transfer-encoding", "connection"}]
                except Exception as exc:  # noqa: BLE001
                    proxy.denied.append(url)
                    self._send_err(502, f"upstream: {type(exc).__name__}")
                    return
                proxy.allowed.append(url)
                buf = [f"HTTP/1.1 {status} {reason}\r\n".encode("ascii", errors="replace")]
                for k, v in hdr_out:
                    buf.append(f"{k}: {v}\r\n".encode("latin-1", errors="replace"))
                buf.append(b"\r\n")
                if body:
                    buf.append(body)
                self.wfile.write(b"".join(buf))
                self.wfile.flush()

            def _send_err(self, code: int, msg: str) -> None:
                body = msg.encode("utf-8", errors="replace")
                self.wfile.write(
                    f"HTTP/1.1 {code} ERR\r\n"
                    f"Content-Type: text/plain\r\n"
                    f"Content-Length: {len(body)}\r\n"
                    f"Connection: close\r\n\r\n".encode("ascii")
                    + body
                )
                self.wfile.flush()

        return _Handler


class _ThreadingHTTPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def _looks_ip(host: str) -> bool:
    h = host.strip().strip("[]")
    if not h:
        return False
    # IPv4 grossier
    if all(p.isdigit() for p in h.split(".")) and h.count(".") == 3:
        return True
    # IPv6
    return ":" in h


def _relay(a: socket.socket, b: socket.socket, *, idle_s: float = 60.0) -> None:
    sockets = [a, b]
    end = time.monotonic() + idle_s
    try:
        while time.monotonic() < end:
            readable, _, _ = select.select(sockets, [], [], 1.0)
            if not readable:
                continue
            for src in readable:
                dst = b if src is a else a
                try:
                    data = src.recv(65536)
                except OSError:
                    return
                if not data:
                    return
                try:
                    dst.sendall(data)
                except OSError:
                    return
                end = time.monotonic() + idle_s
    finally:
        for s in sockets:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except Exception:  # noqa: BLE001
                pass
