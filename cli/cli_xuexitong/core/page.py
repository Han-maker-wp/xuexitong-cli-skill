"""HTML → readable text.

Used for ``work show`` and the generic ``page`` command.  Chaoxing pages are heavy on
nested divs and inline styles, so the converter keeps block boundaries (headings,
paragraphs, list items, table cells) and drops everything else.
"""

from __future__ import annotations

import html as html_lib
import re

_DROP = re.compile(r"<(script|style|noscript|svg)\b.*?</\1>", re.S | re.I)
_BLOCK = re.compile(
    r"</?(?:p|div|br|li|tr|h[1-6]|section|article|header|footer|table|ul|ol|blockquote)\b[^>]*>",
    re.I,
)
_CELL = re.compile(r"</t[dh]>", re.I)
_TAG = re.compile(r"<[^>]+>")


def html_to_text(html: str, max_chars: int = 8000) -> str:
    if not html:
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


__all__ = ["html_to_text", "extract_title"]
