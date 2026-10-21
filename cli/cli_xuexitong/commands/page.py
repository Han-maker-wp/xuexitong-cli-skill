"""``page`` — fetch any Chaoxing URL as text (the escape hatch)."""

from __future__ import annotations

import click

from ..core.page import extract_title, html_to_text
from ..core.works import normalize_url
from ..errors import UsageError
from ._common import app_of, emit, handle_errors


@click.command("page")
@click.argument("url")
@click.option("--max-chars", default=8000, show_default=True, help="Truncate output.")
@click.option("--html", "keep_html", is_flag=True, help="Return raw HTML instead of text.")
@click.pass_context
@handle_errors
def page_cmd(ctx, url, max_chars, keep_html):
    """Fetch URL with the logged-in session and print readable text.

    \b
    Example:
      cli-xuexitong page "https://mooc1.chaoxing.com/mooc2/work/task?workId=..."
    """
    app = app_of(ctx)
    target = normalize_url(url)
    if not target.startswith("http"):
        raise UsageError(f"not an absolute URL: {url}", hint="pass a full https://... URL")
    if "chaoxing.com" not in target:
        raise UsageError(
            f"refusing to send the session cookie to {target}",
            hint="only *.chaoxing.com URLs are allowed",
        )

    resp = app.session().get(target)
    text = resp.text if keep_html else html_to_text(resp.text, max_chars=max_chars)
    data = {
        "url": str(resp.url),
        "status": resp.status_code,
        "title": extract_title(resp.text),
        "text": text,
    }
    emit(app, data, text)


__all__ = ["page_cmd"]
