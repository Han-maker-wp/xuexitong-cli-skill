"""HTML → readable text.

Used for ``work show`` and the generic ``page`` command.  Chaoxing pages are heavy on
nested divs and inline styles, so the converter keeps block boundaries (headings,
paragraphs, list items, table cells) and drops everything else.
"""

from __future__ import annotations

import html as html_lib
import re
from urllib.parse import urlparse

from ..errors import UsageError

_DROP = re.compile(r"<(script|style|noscript|svg)\b.*?</\1>", re.S | re.I)
_BLOCK = re.compile(
    r"</?(?:p|div|br|li|tr|h[1-6]|section|article|header|footer|table|ul|ol|blockquote)\b[^>]*>",
    re.I,
)
_CELL = re.compile(r"</t[dh]>", re.I)
_TAG = re.compile(r"<!--.*?-->|</?[a-zA-Z][^>]*>", re.S)


def html_to_text(html: str, max_chars: int = 8000) -> str:
    if not html or max_chars <= 0:
        return ""
    text = _DROP.sub(" ", html)
    text = _BLOCK.sub("\n", text)
    text = _CELL.sub("\t", text)
    text = _TAG.sub(" ", text)
    text = html_lib.unescape(text)
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = text.strip()
    return text[:max_chars]


def extract_title(html: str) -> str:
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    if m:
        return re.sub(r"\s+", " ", html_lib.unescape(m.group(1))).strip()
    h = re.search(r"<h[12][^>]*>(.*?)</h[12]>", html, re.S | re.I)
    if h:
        return re.sub(r"\s+", " ", _TAG.sub("", html_lib.unescape(h.group(1)))).strip()
    return ""


def is_chaoxing_host(hostname: str | None) -> bool:
    """Return True only for chaoxing.com and its subdomains."""
    if not hostname:
        return False
    host = hostname.rstrip(".").lower()
    return host == "chaoxing.com" or host.endswith(".chaoxing.com")


def is_passport_url(url: str) -> bool:
    """Return True when *url*'s hostname is passport2.chaoxing.com (ignores query strings)."""
    host = (urlparse(str(url)).hostname or "").rstrip(".").lower()
    return host == "passport2.chaoxing.com" or (
        host.startswith("passport2.") and is_chaoxing_host(host)
    )


def validate_chaoxing_url(url: str) -> str:
    """Normalize *url* and enforce http(s) + *.chaoxing.com host allowlist."""
    from .works import normalize_url

    if any(ch in (url or "") for ch in ("\r", "\n", "\x00")):
        raise UsageError(
            "URL contains forbidden control characters",
            hint="pass a clean https://... URL",
        )
    target = normalize_url(url)
    parsed = urlparse(target)
    if parsed.scheme not in ("http", "https"):
        raise UsageError(
            f"not an absolute URL: {url}",
            hint="pass a full https://... URL",
        )
    if parsed.username or parsed.password or "@" in (parsed.netloc or ""):
        raise UsageError(
            f"refusing URL with embedded credentials: {url}",
            hint="only plain *.chaoxing.com URLs are allowed",
        )
    try:
        _ = parsed.port
    except ValueError as exc:
        raise UsageError(
            f"invalid URL port: {exc}",
            hint="pass a valid https://*.chaoxing.com URL",
        ) from exc
    if not is_chaoxing_host(parsed.hostname):
        raise UsageError(
            f"refusing to send the session cookie to {target}",
            hint="only *.chaoxing.com URLs are allowed",
        )
    return target


__all__ = [
    "html_to_text",
    "extract_title",
    "is_chaoxing_host",
    "is_passport_url",
    "validate_chaoxing_url",
]
