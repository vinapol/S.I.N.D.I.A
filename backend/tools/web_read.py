"""Lecture de page web — tool `read_page`.

Complète `web_search` : télécharge la page et extrait le texte lisible.
trafilatura est l'extracteur principal (corps de l'article). Le chemin lxml
historique sert de repli quand trafilatura est vide ou trop court
(observé sur Météo-France). Les PDF passent par pypdf, avec une taille max.

SPA (React/Vite) : si le body est quasi vide, lit les bundles JS liés et
extrait les chaînes lisibles (ex. GitHub Pages).
"""

from __future__ import annotations

import ipaddress
import logging
import os
import random
import re
import socket
import threading
from contextlib import contextmanager
from io import BytesIO
from typing import Any, Iterator
from urllib.parse import urljoin, urlparse

import httpx
from lxml import html as lhtml

log = logging.getLogger("sindia.web_read")

# Pin DNS thread-local : une résolution validée, puis getaddrinfo forcé.
_ORIG_GETADDRINFO = socket.getaddrinfo
_PIN_LOCAL = threading.local()
_PATCH_LOCK = threading.Lock()
_PATCH_DEPTH = 0

_BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata.google.internal",
        "metadata",
        "host.containers.internal",
        "host.docker.internal",
    }
)

# Navigateur courant, sans jeton « SINDIA/1.0 » (certains sites répondent 403).
_DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_MAX_TEXT = int(os.getenv("READ_PAGE_MAX_TEXT", "9000"))
_MIN_TEXT = int(os.getenv("READ_PAGE_MIN_TEXT", "40"))
_MAX_JS_BYTES = int(os.getenv("READ_PAGE_MAX_JS_BYTES", str(800_000)))
_MAX_JS_FILES = int(os.getenv("READ_PAGE_MAX_JS_FILES", "2"))

# PDF exclus : read_page les extrait. Le reste reste non lu.
_BINARY_RE = re.compile(
    r"\.(jpe?g|png|gif|svg|webp|zip|gz|mp[34]|webm|docx?|xlsx?)(\?|$)", re.I
)

_DROP_XPATH = (
    "//script|//style|//noscript|//nav|//footer|//aside|//form|//iframe|"
    "//button|//input|//svg|//template"
)

_JS_STR_RE = re.compile(r'["`]([^"`\n]{24,240})["`]')
_NOISE_RE = re.compile(
    r"(?i)(function\s*\(|=>|https?://|data:|application/|text/css|"
    r"node_modules|webpack|vite/|chrome-extension|@font-face|"
    r"rgba?\(|#[0-9a-f]{3,8}\b|\\u[0-9a-f]{4}|"
    r"===|!==|\.relList|querySelector|addedNodes|childList|"
    r"integrity|referrerPolicy|crossOrigin|"
    r"\bReact\b|javascript:|forceFrameRate|composition(end|start|update)|"
    r"focusout|keydown|keyup|mousedown|mouseup|selectionchange|"
    r"children|createElement|useState|useEffect|window\.)"
)
_HUMAN_HINT_RE = re.compile(
    r"(?i)(€|moïse|wordpress|site|devis|offre|intégr|prix|page|"
    r"je |des |les |une |pour |avec |quand |entre |"
    r"custom|deliver|business|priced)"
)


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _user_agent() -> str:
    return (os.getenv("READ_PAGE_USER_AGENT") or _DEFAULT_UA).strip() or _DEFAULT_UA


def _extract_min() -> int:
    return max(_MIN_TEXT, _env_int("READ_PAGE_EXTRACT_MIN", 80))


def _pdf_max_bytes() -> int:
    return max(1024, _env_int("READ_PAGE_MAX_PDF_BYTES", 8_000_000))


def _read_retries() -> int:
    return max(0, _env_int("READ_PAGE_RETRIES", 1))


def _sleep(seconds: float) -> None:
    if seconds and seconds > 0:
        import time

        time.sleep(seconds)


def _read_backoff(attempt: int) -> float:
    base = max(0.0, _env_float("READ_PAGE_RETRY_BASE_S", 0.25))
    cap = max(base, _env_float("READ_PAGE_RETRY_MAX_S", 2.0))
    if base <= 0:
        return 0.0
    delay = min(cap, base * (2 ** max(0, attempt)))
    return delay + delay * random.uniform(0.0, 0.25)


def _meta_bits(doc) -> tuple[str, str]:
    title_el = doc.find(".//title")
    title = (title_el.text or "").strip() if title_el is not None else ""
    desc = ""
    for sel in (
        '//meta[@name="description"]/@content',
        '//meta[@property="og:description"]/@content',
        '//meta[@name="og:description"]/@content',
    ):
        vals = doc.xpath(sel)
        if vals:
            desc = str(vals[0]).strip()
            break
    if not title:
        og = doc.xpath('//meta[@property="og:title"]/@content')
        if og:
            title = str(og[0]).strip()
    return title, desc


def _node_text(node) -> str:
    chunks = [
        re.sub(r"\s+", " ", t).strip()
        for t in node.text_content().splitlines()
        if t.strip()
    ]
    return " \n".join(chunks)


def _extract_lxml(text: str) -> tuple[str, str, str]:
    """(titre, description, corps). Préfère article/main au début de page."""
    doc = lhtml.fromstring(text)
    title, desc = _meta_bits(doc)
    for bad in doc.xpath(_DROP_XPATH):
        parent = bad.getparent()
        if parent is not None:
            parent.remove(bad)
    node = None
    for xp in ("//article", "//main", '//*[@role="main"]'):
        found = doc.xpath(xp)
        if found:
            node = found[0]
            break
    if node is None:
        bodies = doc.xpath("//body")
        node = bodies[0] if bodies else doc
    return title, desc, _node_text(node)


def _compose(title: str, desc: str, body: str, cap: int) -> str:
    """Tronque en gardant le corps. L'en-tête n'est ajouté que s'il tient."""
    main = (body or "").strip()
    header_bits: list[str] = []
    if title and title not in main:
        header_bits.append(title)
    if desc and desc not in main and desc not in title:
        header_bits.append(desc)
    header = "\n".join(header_bits).strip()
    if not main:
        return header[:cap]
    if header and len(main) + len(header) + 1 <= cap:
        return f"{header}\n{main}"[:cap]
    return main[:cap]


def _trafilatura_text(html_text: str, url: str) -> str:
    try:
        import trafilatura
    except ImportError:
        log.info("trafilatura indisponible, repli lxml")
        return ""
    try:
        # Le repli lxml ne s'active que si ce texte est vide ou trop court
        # (cas observé sur Météo-France).
        extracted = trafilatura.extract(
            html_text,
            url=url or None,
            include_comments=False,
            include_tables=False,
            favor_precision=True,
        )
    except Exception as exc:
        log.info("trafilatura en erreur (%s), repli lxml", exc)
        return ""
    return (extracted or "").strip()


def _script_srcs(html_text: str, base_url: str) -> list[str]:
    doc = lhtml.fromstring(html_text)
    out: list[str] = []
    for el in doc.xpath("//script[@src]"):
        src = (el.get("src") or "").strip()
        if not src:
            continue
        out.append(urljoin(base_url, src))

    def score(u: str) -> int:
        low = u.lower()
        if "index" in low or "main" in low or "app." in low or "bundle" in low:
            return 0
        return 1

    seen: set[str] = set()
    ranked = sorted(out, key=score)
    clean: list[str] = []
    for u in ranked:
        if u in seen:
            continue
        seen.add(u)
        clean.append(u)
    return clean[:_MAX_JS_FILES]


def _strings_from_js(js: str, max_chars: int) -> str:
    seen: set[str] = set()
    kept: list[str] = []
    total = 0
    for m in _JS_STR_RE.finditer(js):
        s = m.group(1).strip()
        if len(s) < 24 or s in seen:
            continue
        if _NOISE_RE.search(s):
            continue
        letters = sum(c.isalpha() for c in s)
        if letters < 12 or letters / max(len(s), 1) < 0.55:
            continue
        codeish = sum(s.count(c) for c in "{}();=<>")
        if codeish >= 3:
            continue
        spaces = s.count(" ")
        if spaces < 3 and "€" not in s:
            continue
        if not _HUMAN_HINT_RE.search(s):
            continue
        seen.add(s)
        kept.append(s)
        total += len(s) + 1
        if total >= max_chars:
            break
    return "\n".join(kept)[:max_chars]


def _spa_fallback(
    client: httpx.Client,
    html_text: str,
    page_url: str,
    max_chars: int,
) -> str:
    chunks: list[str] = []
    for src in _script_srcs(html_text, page_url):
        try:
            r = client.get(src)
            r.raise_for_status()
            raw = r.content[:_MAX_JS_BYTES]
            text = raw.decode(r.encoding or "utf-8", errors="ignore")
        except Exception:
            continue
        extracted = _strings_from_js(text, max_chars)
        if extracted:
            chunks.append(extracted)
        if sum(len(c) for c in chunks) >= max_chars:
            break
    return "\n".join(chunks)[:max_chars]


def _transient_status(code: int) -> bool:
    return code == 429 or code >= 500


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Refuse loopback, privé, link-local, metadata et plages non routables."""
    if (
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_unspecified
        or ip.is_multicast
        or ip.is_reserved
    ):
        return True
    # CGNAT (RFC 6598) — pas toujours couvert par is_private selon la version.
    if isinstance(ip, ipaddress.IPv4Address) and ip in ipaddress.ip_network(
        "100.64.0.0/10"
    ):
        return True
    return False


def _pin_map() -> dict[str, tuple[str, ...]]:
    pins = getattr(_PIN_LOCAL, "pins", None)
    if pins is None:
        pins = {}
        _PIN_LOCAL.pins = pins
    return pins


def _normalize_host(host: str) -> str:
    return (host or "").strip().lower().rstrip(".")


def _pin_host(host: str, ips: list[str]) -> None:
    key = _normalize_host(host)
    if key and ips:
        _pin_map()[key] = tuple(ips)


def _patched_getaddrinfo(
    host: str | bytes | None,
    port: Any,
    family: int = 0,
    type: int = 0,
    proto: int = 0,
    flags: int = 0,
):
    """Si l'hôte est pinné pour ce thread, ne renvoie que l'IP validée."""
    host_s = host.decode("utf-8", "ignore") if isinstance(host, bytes) else (host or "")
    key = _normalize_host(str(host_s))
    pinned = _pin_map().get(key)
    if pinned:
        results: list[tuple] = []
        port_i = int(port) if port is not None and str(port).isdigit() else 0
        for ip_s in pinned:
            try:
                addr = ipaddress.ip_address(ip_s)
            except ValueError:
                continue
            fam = socket.AF_INET6 if addr.version == 6 else socket.AF_INET
            if family not in (0, fam):
                continue
            socktype = type or socket.SOCK_STREAM
            if addr.version == 6:
                sockaddr: tuple = (ip_s, port_i, 0, 0)
            else:
                sockaddr = (ip_s, port_i)
            results.append((fam, socktype, proto, "", sockaddr))
        if results:
            return results
        raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")
    return _ORIG_GETADDRINFO(host, port, family, type, proto, flags)


@contextmanager
def _dns_pin_scope() -> Iterator[None]:
    """Installe le patch getaddrinfo pour ce thread (ref-count process-wide)."""
    global _PATCH_DEPTH
    with _PATCH_LOCK:
        if _PATCH_DEPTH == 0:
            socket.getaddrinfo = _patched_getaddrinfo
        _PATCH_DEPTH += 1
    try:
        yield
    finally:
        _pin_map().clear()
        with _PATCH_LOCK:
            _PATCH_DEPTH -= 1
            if _PATCH_DEPTH == 0:
                socket.getaddrinfo = _ORIG_GETADDRINFO


def _resolve_public_ips(host: str, port: int) -> tuple[str | None, list[str]]:
    """Résout une fois. Refuse si UNE IP est bloquée. Sinon pinne la 1re publique."""
    key = _normalize_host(host)
    existing = _pin_map().get(key)
    if existing:
        return None, list(existing)
    try:
        infos = _ORIG_GETADDRINFO(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return "hôte introuvable", []
    if not infos:
        return "hôte introuvable", []
    public: list[str] = []
    seen: set[str] = set()
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            continue
        if _is_blocked_ip(ip):
            return "hôte non autorisé", []
        ip_s = str(ip)
        if ip_s not in seen:
            seen.add(ip_s)
            public.append(ip_s)
    if not public:
        return "hôte introuvable", []
    # Première IP publique uniquement (connexion pinnée).
    return None, [public[0]]


def _validate_url_target(url: str, *, resolve_dns: bool = True) -> str | None:
    """None si l'URL est acceptable, sinon message d'erreur générique.

    Avec ``resolve_dns=True``, résout, refuse toute IP bloquée, et pinne
    la première IP publique pour l'hôte (anti DNS rebinding / TOCTOU).
    """
    raw = (url or "").strip()
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        return "URL invalide (http/https requis)"
    host = _normalize_host(parsed.hostname or "")
    if not host:
        return "hôte manquant"
    if host in _BLOCKED_HOSTNAMES or host.endswith(".localhost"):
        return "hôte non autorisé"
    # IP littérale
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if _is_blocked_ip(literal):
            return "hôte non autorisé"
        return None
    if not resolve_dns:
        return None
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    err, ips = _resolve_public_ips(host, port)
    if err:
        return err
    _pin_host(host, ips)
    return None


def _ssrf_request_hook(resolve_dns: bool):
    def _hook(request: httpx.Request) -> None:
        # Chaque hop (redirect inclus) : valider + pin avant connect.
        err = _validate_url_target(str(request.url), resolve_dns=resolve_dns)
        if err:
            raise httpx.RequestError(err, request=request)

    return _hook


def _fetch(client: httpx.Client, url: str) -> httpx.Response:
    """GET avec nouvelles tentatives sur 429 / 5xx et erreurs réseau."""
    retries = _read_retries()
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = client.get(url)
        except httpx.TransportError as exc:
            last_error = exc
            if attempt >= retries:
                raise
            delay = _read_backoff(attempt)
            log.info("lecture %s erreur réseau, nouvel essai dans %.2f s", url, delay)
            _sleep(delay)
            continue
        if _transient_status(resp.status_code):
            if attempt >= retries:
                resp.raise_for_status()
            delay = _read_backoff(attempt)
            log.info(
                "lecture %s HTTP %s, nouvel essai dans %.2f s",
                url,
                resp.status_code,
                delay,
            )
            _sleep(delay)
            continue
        resp.raise_for_status()
        return resp
    if last_error is not None:
        raise last_error
    raise httpx.HTTPError("téléchargement échoué")


def _is_pdf(url: str, content_type: str, data: bytes) -> bool:
    ctype = (content_type or "").lower()
    if "pdf" in ctype:
        return True
    path = url.split("?", 1)[0].lower()
    if path.endswith(".pdf"):
        return True
    return data[:5] == b"%PDF-"


def _pdf_title(reader, url: str, text: str) -> str:
    meta = getattr(reader, "metadata", None)
    title = ""
    if meta is not None:
        raw = getattr(meta, "title", None)
        if raw:
            title = str(raw).strip()
    if title:
        return title
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line[:180]
    name = url.split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1]
    return name or url


def _extract_pdf(data: bytes, url: str, cap: int) -> tuple[str, str]:
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(data))
    if getattr(reader, "is_encrypted", False):
        try:
            reader.decrypt("")
        except Exception as exc:
            raise ValueError(f"PDF chiffré : {exc}") from exc
    max_pages = max(1, _env_int("READ_PAGE_MAX_PDF_PAGES", 20))
    parts: list[str] = []
    total = 0
    for page in reader.pages[:max_pages]:
        chunk = page.extract_text() or ""
        if not chunk.strip():
            continue
        parts.append(chunk.strip())
        total += len(chunk)
        if total >= cap:
            break
    text = "\n".join(parts).strip()
    return _pdf_title(reader, url, text), text[:cap]


def _read_pdf_response(url: str, data: bytes, cap: int, user_id: str) -> dict[str, Any]:
    limit = _pdf_max_bytes()
    if len(data) > limit:
        return {
            "ok": False,
            "url": url,
            "error": "PDF trop volumineux",
        }
    try:
        title, text = _extract_pdf(data, url, cap)
    except Exception as exc:
        return {"ok": False, "url": url, "error": f"PDF illisible : {exc}"}
    if len(text) < _MIN_TEXT:
        return {"ok": False, "url": url, "error": "PDF sans texte extractible"}
    return {
        "ok": True,
        "user_id": user_id,
        "url": url,
        "title": title,
        "chars": len(text),
        "spa": False,
        "extractor": "pdf",
        "data": [{"title": title, "url": url, "text": text}],
    }


def read_page(
    user_id: str,
    url: str,
    max_chars: int = 0,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """URL → { ok, url, title, chars, data: [{title, url, text}] }."""
    url = (url or "").strip()
    if not url.startswith(("http://", "https://")):
        return {"ok": False, "error": "URL invalide (http/https requis)", "url": url}
    if _BINARY_RE.search(url):
        return {"ok": False, "error": "document binaire non lu", "url": url}
    # Transport mock (tests) : pas de DNS réel ; toujours refuser IP/host privés.
    resolve_dns = transport is None
    cap = max_chars or _MAX_TEXT

    def _do_fetch() -> dict[str, Any]:
        blocked = _validate_url_target(url, resolve_dns=resolve_dns)
        if blocked:
            return {"ok": False, "error": blocked, "url": url}
        try:
            with httpx.Client(
                transport=transport,
                follow_redirects=True,
                timeout=15.0,
                headers={"User-Agent": _user_agent()},
                event_hooks={"request": [_ssrf_request_hook(resolve_dns)]},
            ) as client:
                resp = _fetch(client, url)
                ctype = resp.headers.get("content-type", "")
                data = resp.content or b""
                final_url = str(resp.url)
                if _is_pdf(final_url or url, ctype, data):
                    return _read_pdf_response(final_url or url, data, cap, user_id)
                if "html" not in ctype and "xml" not in ctype and data[:5] != b"%PDF-":
                    return {
                        "ok": False,
                        "url": url,
                        "error": f"type non lu : {ctype or 'inconnu'}",
                    }
                html_text = resp.text
                title, desc, lxml_body = _extract_lxml(html_text)
                traf = _trafilatura_text(html_text, final_url)
                if len(traf) >= _extract_min():
                    body = traf
                    extractor = "trafilatura"
                else:
                    if traf:
                        log.info(
                            "extraction trafilatura trop courte (%s car.), repli lxml",
                            len(traf),
                        )
                    else:
                        log.info("extraction trafilatura vide, repli lxml")
                    body = lxml_body
                    extractor = "lxml"
                page_text = _compose(title, desc, body, cap)
                spa = False
                if len(page_text) < _MIN_TEXT or (
                    len(page_text) < 200 and 'id="root"' in html_text
                ):
                    spa_text = _spa_fallback(client, html_text, final_url, cap)
                    if spa_text:
                        merged = (
                            (page_text + "\n" + spa_text).strip() if page_text else spa_text
                        )
                        page_text = merged[:cap]
                        spa = True
        except httpx.HTTPError as e:
            err = f"téléchargement échoué : {e}"
            if "linkedin.com" in (url or "").lower():
                err = (
                    "LinkedIn bloque la lecture automatique (anti-bot). "
                    "Colle le texte du profil (À propos / expériences) ou exporte "
                    "le PDF LinkedIn, et je l'analyse. "
                    f"Détail : {e}"
                )
            return {"ok": False, "url": url, "error": err}

        if len(page_text) < _MIN_TEXT:
            return {"ok": False, "url": url, "error": "page quasi vide après extraction"}

        return {
            "ok": True,
            "user_id": user_id,
            "url": final_url,
            "title": title,
            "chars": len(page_text),
            "spa": spa,
            "extractor": extractor,
            "data": [{"title": title, "url": final_url, "text": page_text}],
        }

    if resolve_dns:
        with _dns_pin_scope():
            return _do_fetch()
    return _do_fetch()


# —— Crawl site (same-origin) ————————————————————————————————

_SITE_MAX_PAGES = int(os.getenv("READ_SITE_MAX_PAGES", "6"))
_SITE_MAX_CHARS = int(os.getenv("READ_SITE_MAX_CHARS", "28000"))
_SITE_PER_PAGE = int(os.getenv("READ_SITE_PER_PAGE_CHARS", "7000"))

_PRIORITY_PATH_RE = re.compile(
    r"(?i)/(about|company|equipe|team|product|products|produit|solution|solutions|"
    r"platform|plateforme|features|fonctionnalit|pricing|tarifs|use[-_]?cases?|"
    r"customers?|clients?|cas[-_]?d[-_]?usage|how[-_]?it[-_]?works|technology|"
    r"tech|ai|health|medtech|security|docs?|fr/about|en/about)(/|$|\?)"
)
_SKIP_PATH_RE = re.compile(
    r"(?i)/(login|signin|signup|register|cart|checkout|account|auth|cdn-cgi|"
    r"privacy|cookies?|legal|terms|mentions[-_]?legales|careers?|jobs?|blog/"
    r"|news/|press/|wp-admin|wp-json|tag/|author/|#)"
)
_ASSET_RE = re.compile(
    r"(?i)\.(css|js|mjs|map|jpe?g|png|gif|svg|webp|ico|woff2?|ttf|eot|mp4|webm|"
    r"zip|gz|xml|json)(\?|$)"
)


def _host_key(url: str) -> str:
    try:
        host = (urlparse(url).hostname or "").casefold()
    except Exception:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def _normalize_site_url(url: str) -> str:
    try:
        p = urlparse((url or "").strip())
        if p.scheme not in {"http", "https"} or not p.netloc:
            return ""
        path = p.path or "/"
        if path != "/" and path.endswith("/"):
            path = path[:-1]
        return f"{p.scheme}://{p.netloc.casefold()}{path}"
    except Exception:
        return ""


def _path_priority(url: str) -> int:
    """0 = home, 1 = page produit/about, 2 = autre, 9 = skip."""
    try:
        path = urlparse(url).path or "/"
    except Exception:
        return 9
    if _SKIP_PATH_RE.search(path) or _ASSET_RE.search(url):
        return 9
    if path in {"", "/"}:
        return 0
    if _PRIORITY_PATH_RE.search(path):
        return 1
    # chemins courts = souvent pages clés
    depth = len([x for x in path.split("/") if x])
    if depth <= 2 and not re.search(r"\d{3,}", path):
        return 2
    return 3


def _extract_same_origin_links(html_text: str, base_url: str) -> list[str]:
    """Liens same-host depuis le HTML (absolu)."""
    base_host = _host_key(base_url)
    if not base_host or not html_text:
        return []
    try:
        doc = lhtml.fromstring(html_text)
    except Exception:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for href in doc.xpath("//a[@href]/@href"):
        href = (href or "").strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        abs_u = urljoin(base_url, href)
        norm = _normalize_site_url(abs_u)
        if not norm or norm in seen:
            continue
        if _host_key(norm) != base_host:
            continue
        pr = _path_priority(norm)
        if pr >= 9:
            continue
        seen.add(norm)
        found.append(norm)
    found.sort(key=lambda u: (_path_priority(u), len(u)))
    return found


def _fetch_html(
    url: str,
    *,
    transport: httpx.BaseTransport | None = None,
    resolve_dns: bool = True,
) -> tuple[str, str, str] | dict[str, Any]:
    """Retourne (final_url, content_type, html) ou dict erreur."""
    blocked = _validate_url_target(url, resolve_dns=resolve_dns)
    if blocked:
        return {"ok": False, "error": blocked, "url": url}
    try:
        with httpx.Client(
            transport=transport,
            follow_redirects=True,
            timeout=15.0,
            headers={"User-Agent": _user_agent()},
            event_hooks={"request": [_ssrf_request_hook(resolve_dns)]},
        ) as client:
            resp = _fetch(client, url)
            ctype = resp.headers.get("content-type", "")
            final_url = str(resp.url)
            if "html" not in ctype and "xml" not in ctype:
                return {
                    "ok": False,
                    "url": url,
                    "error": f"type non lu : {ctype or 'inconnu'}",
                }
            return final_url, ctype, resp.text
    except httpx.HTTPError as e:
        return {"ok": False, "url": url, "error": f"téléchargement échoué : {e}"}


def read_site(
    user_id: str,
    url: str,
    max_pages: int = 0,
    max_chars: int = 0,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Crawl léger same-origin : home + pages about/product prioritaires.

    Pas un scrape exhaustif — plafond ``max_pages`` (défaut 6) pour rester
    déterministe et utile aux résumés produit startups.
    """
    url = (url or "").strip()
    if not url.startswith(("http://", "https://")):
        return {"ok": False, "error": "URL invalide (http/https requis)", "url": url}
    if _BINARY_RE.search(url):
        return {"ok": False, "error": "document binaire non lu", "url": url}

    n_pages = max(1, min(int(max_pages or _SITE_MAX_PAGES), 12))
    total_cap = max(2000, int(max_chars or _SITE_MAX_CHARS))
    per_cap = min(_SITE_PER_PAGE, max(800, total_cap // max(2, n_pages)))
    resolve_dns = transport is None

    def _run() -> dict[str, Any]:
        root = _normalize_site_url(url) or url
        # 1) page d'entrée via read_page (extraction texte + SPA)
        home = read_page(
            user_id, root, max_chars=per_cap, transport=transport
        )
        if not home.get("ok"):
            return home

        pages_out: list[dict[str, Any]] = []
        home_row = (home.get("data") or [{}])[0]
        pages_out.append(
            {
                "title": str(home.get("title") or home_row.get("title") or ""),
                "url": str(home.get("url") or root),
                "text": str(home_row.get("text") or ""),
                "role": "home",
            }
        )
        seen_urls = {_normalize_site_url(pages_out[0]["url"]) or pages_out[0]["url"]}

        # 2) HTML pour découvrir les liens (2e fetch léger, ou échec → stop)
        html_pack = _fetch_html(root, transport=transport, resolve_dns=resolve_dns)
        links: list[str] = []
        if isinstance(html_pack, tuple):
            final_u, _ctype, html_text = html_pack
            links = _extract_same_origin_links(html_text, final_u or root)

        # Toujours tenter des racines classiques même sans liens nav
        try:
            p = urlparse(root)
            base = f"{p.scheme}://{p.netloc}"
        except Exception:
            base = root.rstrip("/")
        for suffix in (
            "/about",
            "/about-us",
            "/company",
            "/product",
            "/products",
            "/platform",
            "/solutions",
            "/pricing",
            "/fr/about",
            "/en/about",
        ):
            cand = _normalize_site_url(base + suffix)
            if cand and cand not in links:
                links.append(cand)
        links.sort(key=lambda u: (_path_priority(u), len(u)))

        for link in links:
            if len(pages_out) >= n_pages:
                break
            if link in seen_urls:
                continue
            if _path_priority(link) >= 9:
                continue
            page = read_page(
                user_id, link, max_chars=per_cap, transport=transport
            )
            if not page.get("ok"):
                continue
            row = (page.get("data") or [{}])[0]
            text = str(row.get("text") or "").strip()
            if len(text) < _MIN_TEXT:
                continue
            final = str(page.get("url") or link)
            norm = _normalize_site_url(final) or final
            if norm in seen_urls:
                continue
            seen_urls.add(norm)
            pages_out.append(
                {
                    "title": str(page.get("title") or row.get("title") or ""),
                    "url": final,
                    "text": text,
                    "role": "section",
                }
            )

        # 3) fusion texte plafonnée
        chunks: list[str] = []
        used = 0
        for i, pg in enumerate(pages_out):
            head = f"## {pg.get('title') or 'Page'} — {pg.get('url')}"
            body = str(pg.get("text") or "").strip()
            room = total_cap - used - len(head) - 2
            if room < 200:
                break
            piece = f"{head}\n{body[:room]}"
            chunks.append(piece)
            used += len(piece) + 1
            pages_out[i]["text"] = body[: min(len(body), per_cap)]

        merged = "\n\n".join(chunks)[:total_cap]
        root_title = pages_out[0].get("title") or ""
        return {
            "ok": True,
            "user_id": user_id,
            "url": pages_out[0].get("url") or root,
            "title": root_title,
            "chars": len(merged),
            "pages_read": len(pages_out),
            "site": True,
            "extractor": "read_site",
            "data": pages_out
            if len(pages_out) > 1
            else [{"title": root_title, "url": pages_out[0].get("url"), "text": merged}],
            # texte fusionné aussi en tête pour les consommateurs single-page
            "text": merged,
        }

    if resolve_dns:
        with _dns_pin_scope():
            return _run()
    return _run()
