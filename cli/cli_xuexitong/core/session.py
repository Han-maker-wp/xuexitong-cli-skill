"""Authenticated HTTP session for Chaoxing / Xuexitong.

Design notes
------------
* The real backend is ``passport2.chaoxing.com`` + ``mooc1*.chaoxing.com`` — this
  module talks to it directly.  No browser, no screenshot, no clicking.
* Cookies live on disk so an agent can run one command per turn and stay logged in.
* ``mooc1-1.chaoxing.com`` is known to reset the first connection; ``request()``
  retries with backoff instead of surfacing a spurious network error.
* Credentials are never logged.  The phone number is only ever shown as ``****1234``.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import requests

from ..errors import AuthError, ConfigError, NetworkError, NotLoggedIn, UsageError
from ..paths import atomic_write_text, cookies_path, meta_path
from .crypto import aes_encrypt
from .page import is_chaoxing_host, is_passport_url, validate_chaoxing_url

LOGIN_PAGE = "https://passport2.chaoxing.com/login"
LOGIN_API = "https://passport2.chaoxing.com/fanyalogin"
PROBE_URL = "https://i.chaoxing.com/base"
COURSE_LIST_API = "https://mooc1-1.chaoxing.com/visit/courselistdata"
WORK_LIST_API = "https://mooc1.chaoxing.com/mooc2/work/list"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

ACCOUNT_ROW_PHONE = re.compile(r"账号（手机号）[ \t]*[|｜][ \t]*(\d{6,15})")
ACCOUNT_ROW_PHONE_ALT = re.compile(r"(?:手机号|账号|username)[ \t]*[|｜:：][ \t]*(\d{6,15})", re.I)
ACCOUNT_ROW_PWD = re.compile(r"密码[ \t]*[|｜:：][ \t]*([^\s|｜]+)")


def mask_phone(phone: str) -> str:
    if len(phone) <= 4:
        return "*" * len(phone)
    return "*" * (len(phone) - 4) + phone[-4:]


def parse_account_file(path: str | Path) -> tuple[str, str]:
    """Read a markdown account table — ``| 账号（手机号） | 138... |`` / ``| 密码 | ... |``."""
    p = Path(path).expanduser()
    if not p.is_file():
        raise ConfigError(
            f"account file not found: {p}",
            hint="pass --account-file <path>, or set XT_PHONE / XT_PASSWORD",
        )
    text = p.read_text(encoding="utf-8", errors="replace")
    phone = ACCOUNT_ROW_PHONE.search(text) or ACCOUNT_ROW_PHONE_ALT.search(text)
    pwd = ACCOUNT_ROW_PWD.search(text)
    if not phone or not pwd:
        raise ConfigError(
            f"cannot find phone/password rows in {p.name}",
            hint="expected lines like '| 账号（手机号） | 13800000000 |' and '| 密码 | secret |'",
        )
    return phone.group(1), pwd.group(1)


def resolve_credentials(
    phone: str | None = None,
    password: str | None = None,
    account_file: str | None = None,
) -> tuple[str, str]:
    """Precedence: explicit args → explicit --account-file → env vars → XT_ACCOUNT_FILE / 账号信息.md → prompt."""
    phone = (phone or "").strip() or None
    password = password or None
    if phone and password:
        return phone, password

    # An explicit --account-file takes priority over ambient environment variables.
    if account_file:
        fp, fw = parse_account_file(account_file)
        return phone or fp, password or fw

    phone = phone or (os.environ.get("XT_PHONE") or "").strip() or None
    password = password or os.environ.get("XT_PASSWORD") or None
    if phone and password:
        return phone, password

    candidate = os.environ.get("XT_ACCOUNT_FILE")
    if not candidate:
        # original local layout: 账号信息.md sitting next to the repo / project
        for probe in (Path.cwd() / "账号信息.md", Path.cwd().parent / "账号信息.md"):
            if probe.is_file():
                candidate = str(probe)
                break
    if candidate:
        fp, fw = parse_account_file(candidate)
        return phone or fp, password or fw

    import sys

    if not sys.stdin.isatty():
        raise ConfigError(
            "no credentials available in a non-interactive shell",
            hint="set XT_PHONE / XT_PASSWORD, or pass --account-file",
        )

    import getpass

    if not phone:
        phone = input("Chaoxing phone: ").strip()
    if not password:
        password = getpass.getpass("Password: ")
    if not phone or not password:
        raise ConfigError(
            "no credentials supplied",
            hint="use `auth login -u <phone> -p <password>`, or set XT_PHONE/XT_PASSWORD",
        )
    return phone, password


class ChaoxingSession:
    """A cookie-persisting, retrying HTTP session bound to one profile directory."""

    def __init__(
        self,
        root: str | Path,
        profile: str = "default",
        *,
        timeout: float = 30.0,
        retries: int = 4,
        verbose: bool = False,
    ):
        self.root = Path(root)
        self.profile = profile
        self.cookies_file = cookies_path(self.root, profile)
        self.timeout = timeout
        self.retries = retries
        self.verbose = verbose
        self._s = self._build()
        self._logged_in: bool | None = None

    # -- construction ----------------------------------------------------
    def _build(self) -> requests.Session:
        s = requests.Session()
        # A dead local proxy must not break a domestic site; opt back in with XT_TRUST_ENV=1.
        s.trust_env = os.environ.get("XT_TRUST_ENV") == "1"
        s.headers.update({"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"})
        self._load_cookies(s)
        return s

    def _load_cookies(self, s: requests.Session) -> None:
        if not self.cookies_file.is_file():
            return
        try:
            jar = json.loads(self.cookies_file.read_text(encoding="utf-8"))
            if isinstance(jar, dict):
                for domain, cookies in jar.items():
                    if isinstance(cookies, dict):
                        for name, value in cookies.items():
                            s.cookies.set(name, value, domain=domain)
        except Exception:
            pass  # a corrupt jar is not fatal — we just log in again

    def save_cookies(self) -> None:
        jar: dict[str, dict[str, str]] = {}
        for c in self._s.cookies:
            jar.setdefault(c.domain, {})[c.name] = c.value
        atomic_write_text(
            self.cookies_file,
            json.dumps(jar, ensure_ascii=False, indent=1),
            mode=0o600,
        )

    def clear_cookies(self) -> None:
        self._s.cookies.clear()
        if self.cookies_file.exists():
            self.cookies_file.unlink()
        self._logged_in = False

    # -- transport -------------------------------------------------------
    def request(self, method: str, url: str, **kw: Any) -> requests.Response:
        kw.setdefault("timeout", self.timeout)
        last: Exception | None = None
        for attempt in range(self.retries):
            try:
                resp = self._s.request(method, url, **kw)
                if self.verbose:
                    import sys

                    sys.stderr.write(f"  [{resp.status_code}] {method.upper()} {url}\n")
                return resp
            except requests.RequestException as exc:
                last = exc
                if attempt + 1 < self.retries:
                    time.sleep(1.0 * (attempt + 1))
        raise NetworkError(
            f"request failed after {self.retries} attempts: {url}",
            hint="check connectivity; if you are behind a proxy set XT_TRUST_ENV=1",
            cause=str(last),
        )

    def get(self, url: str, **kw: Any) -> requests.Response:
        return self.request("GET", url, **kw)

    def post(self, url: str, **kw: Any) -> requests.Response:
        return self.request("POST", url, **kw)

    def request_chaoxing(
        self, method: str, url: str, *, max_redirects: int = 10, **kw: Any
    ) -> requests.Response:
        """Issue a request restricted to *.chaoxing.com, validating every redirect hop BEFORE following."""
        cur_method = method.upper()
        cur_url = validate_chaoxing_url(url)
        req_kw = dict(kw)
        req_kw["allow_redirects"] = False

        for _ in range(max_redirects + 1):
            resp = self.request(cur_method, cur_url, **req_kw)
            final_host = urlparse(str(getattr(resp, "url", cur_url))).hostname
            if final_host and not is_chaoxing_host(final_host):
                raise UsageError(
                    f"refusing redirect outside *.chaoxing.com: {resp.url}",
                    hint="only *.chaoxing.com URLs are allowed",
                )
            headers = getattr(resp, "headers", None) or {}
            location = headers.get("Location") or headers.get("location")
            if resp.status_code in (301, 302, 303, 307, 308) and location:
                next_url = urljoin(str(getattr(resp, "url", cur_url)), location)
                cur_url = validate_chaoxing_url(next_url)
                req_kw.pop("params", None)
                if resp.status_code in (301, 302, 303) and cur_method == "POST":
                    cur_method = "GET"
                    req_kw.pop("data", None)
                    req_kw.pop("json", None)
                continue
            return resp
        raise NetworkError(
            f"too many redirects (> {max_redirects}): {url}",
            hint="verify the URL or re-authenticate with `auth login --force`",
        )

    def get_chaoxing(self, url: str, **kw: Any) -> requests.Response:
        return self.request_chaoxing("GET", url, **kw)

    def post_chaoxing(self, url: str, **kw: Any) -> requests.Response:
        return self.request_chaoxing("POST", url, **kw)

    # -- auth ------------------------------------------------------------
    def is_logged_in(self) -> bool:
        if self._logged_in is not None:
            return self._logged_in
        if len(self._s.cookies) == 0:
            self._logged_in = False
            return False
        try:
            r = self.get_chaoxing(PROBE_URL)
            self._logged_in = not is_passport_url(str(r.url))
        except Exception:
            self._logged_in = False
        return self._logged_in

    def login(self, phone: str, password: str, *, force: bool = False) -> dict:
        """AES login against passport2. Returns ``{phone, cookies}`` (never the password)."""
        if not force and self.is_logged_in():
            return {"phone": mask_phone(phone), "cookies": len(self._s.cookies), "reused": True}

        self.get_chaoxing(LOGIN_PAGE)
        resp = self.post_chaoxing(
            LOGIN_API,
            data={
                "fid": "-1",
                "uname": aes_encrypt(phone),
                "password": aes_encrypt(password),
                "refer": "http%3A%2F%2Fi.mooc.chaoxing.com",
                "t": "true",
                "forbidotherlogin": "0",
                "validate": "",
                "doubleFactorLogin": "0",
                "independentId": "0",
                "independentNameId": "0",
            },
        )
        try:
            payload = resp.json()
        except ValueError:
            raise AuthError(
                "login endpoint returned non-JSON (likely blocked or rate-limited)",
                hint=f"HTTP {resp.status_code}; retry later or log in via browser and reuse cookies",
                body=resp.text[:200],
            ) from None
        if payload.get("status") is not True:
            msg = payload.get("msg") or payload.get("message") or resp.text[:150]
            raise AuthError(
                f"login rejected: {msg}",
                hint="verify the phone/password; repeated failures may trigger a captcha",
            )

        self.save_cookies()
        self._logged_in = True
        meta = {
            "phone": mask_phone(phone),
            "last_login": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "cookies": len(self._s.cookies),
        }
        self._write_meta(meta)
        return {"phone": mask_phone(phone), "cookies": len(self._s.cookies), "reused": False}

    def _write_meta(self, payload: dict) -> None:
        try:
            atomic_write_text(
                meta_path(self.root, self.profile),
                json.dumps(payload, ensure_ascii=False, indent=1),
            )
        except Exception:
            pass

    def ensure(self, phone: str | None = None, password: str | None = None) -> None:
        """Guarantee an authenticated session, auto-logging-in when the jar is stale."""
        if self.is_logged_in():
            return
        p, w = resolve_credentials(phone, password)
        self.login(p, w, force=True)

    def require_login(self) -> None:
        """Raise a typed error instead of silently doing an unauthenticated request."""
        if not self.is_logged_in():
            raise NotLoggedIn(
                "not logged in (or the saved cookie expired)",
                hint="run `cli-xuexitong auth login`",
            )

    # -- convenience -----------------------------------------------------
    @property
    def raw(self) -> requests.Session:
        return self._s
