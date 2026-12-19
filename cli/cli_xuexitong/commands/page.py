"""``page`` — fetch any Chaoxing URL as text (the escape hatch)."""

from __future__ import annotations

from urllib.parse import urlparse

import click

from ..core.page import extract_title, html_to_text, is_chaoxing_host, validate_chaoxing_url
from ..errors import NetworkError, NotLoggedIn, UsageError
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
    target = validate_chaoxing_url(url)

    resp = app.session().get(target)
    final_host = urlparse(str(resp.url)).hostname
    if final_host and not is_chaoxing_host(final_host):
        raise UsageError(
            f"refusing redirect outside *.chaoxing.com: {resp.url}",
            hint="only *.chaoxing.com URLs are allowed",
        )
    if "passport2.chaoxing.com" in str(resp.url):
        raise NotLoggedIn(
            "page redirected to the login page",
            hint="run `cli-xuexitong auth login`",
        )
    if resp.status_code != 200:
        raise NetworkError(
            f"page returned HTTP {resp.status_code}",
            hint="verify the URL or re-authenticate with `auth login --force`",
        )
    text = resp.text if keep_html else html_to_text(resp.text, max_chars=max_chars)
    data = {
        "url": str(resp.url),
        "status": resp.status_code,
        "title": extract_title(resp.text),
        "text": text,
    }
    emit(app, data, text)


__all__ = ["page_cmd"]
