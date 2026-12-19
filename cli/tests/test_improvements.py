"""Regression & edge-case tests for security, parsing, CLI UX, and storage fixes."""

from __future__ import annotations

import datetime as dt
import json
import os
import stat
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from cli_xuexitong.cli import cli
from cli_xuexitong.core import enc as enc_mod
from cli_xuexitong.core.courses import describe as describe_courses, fetch_courses, parse_courses
from cli_xuexitong.core.page import is_chaoxing_host, is_passport_url, validate_chaoxing_url
from cli_xuexitong.core.session import ChaoxingSession, parse_account_file, resolve_credentials
from cli_xuexitong.core.works import (
    fetch_work_list,
    filter_items,
    item_due_minutes,
    normalize_url,
    parse_remaining_minutes,
    parse_work_detail,
    parse_work_list,
    sort_by_due,
)
from cli_xuexitong.errors import ConfigError, NotLoggedIn, UsageError
from cli_xuexitong.paths import resolve_root


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setenv("XT_CLI_HOME", str(tmp_path / "store"))
    monkeypatch.delenv("XT_PHONE", raising=False)
    monkeypatch.delenv("XT_PASSWORD", raising=False)
    monkeypatch.delenv("XT_ACCOUNT_FILE", raising=False)
    runner = CliRunner()

    def _run(*args, **kw):
        return runner.invoke(cli, list(args), catch_exceptions=False, **kw)

    return _run


def _json(result):
    return json.loads(result.output.strip().splitlines()[-1])


# --------------------------------------------------------------- paths & isolation
def test_xt_cli_home_overrides_parent_project_dir(tmp_path, monkeypatch):
    proj = tmp_path / "workspace"
    (proj / ".xuexitong" / "profiles" / "default").mkdir(parents=True)
    sub = proj / "sub"
    sub.mkdir()
    monkeypatch.chdir(sub)

    # Without XT_CLI_HOME, auto-discovers parent .xuexitong
    monkeypatch.delenv("XT_CLI_HOME", raising=False)
    assert resolve_root() == (proj / ".xuexitong").resolve()

    # With XT_CLI_HOME set, explicit env var wins over parent .xuexitong
    isolated = tmp_path / "isolated_home"
    monkeypatch.setenv("XT_CLI_HOME", str(isolated))
    assert resolve_root() == isolated.resolve()


# --------------------------------------------------------------- session & creds
def test_is_logged_in_short_circuits_without_cookies(tmp_path, monkeypatch):
    s = ChaoxingSession(tmp_path)

    def boom(*a, **kw):
        raise AssertionError("network must not be touched when cookie jar is empty")

    monkeypatch.setattr(s, "get", boom)
    assert s.is_logged_in() is False


def test_save_cookies_sets_owner_only_permissions(tmp_path):
    s = ChaoxingSession(tmp_path)
    s.raw.cookies.set("UID", "999", domain=".chaoxing.com")
    s.save_cookies()
    assert s.cookies_file.is_file()
    if os.name == "posix":
        assert stat.S_IMODE(os.stat(s.cookies_file).st_mode) == 0o600


def test_resolve_credentials_explicit_account_file_beats_env(tmp_path, monkeypatch):
    acc = tmp_path / "other.md"
    acc.write_text("| 账号（手机号） | 13911112222 |\n| 密码 | filepwd |\n", encoding="utf-8")
    monkeypatch.setenv("XT_PHONE", "13800000000")
    monkeypatch.setenv("XT_PASSWORD", "envpwd")

    assert resolve_credentials(account_file=str(acc)) == ("13911112222", "filepwd")
    # Partial explicit arg merges cleanly with env
    assert resolve_credentials(phone="13700001111") == ("13700001111", "envpwd")


def test_passport_redirect_raises_not_logged_in():
    class FakeSession:
        def post(self, *a, **kw):
            return SimpleNamespace(status_code=200, text="", url="https://passport2.chaoxing.com/login")

        def get(self, *a, **kw):
            return SimpleNamespace(status_code=200, text="", url="https://passport2.chaoxing.com/login")

    with pytest.raises(NotLoggedIn):
        fetch_courses(FakeSession())

    with pytest.raises(NotLoggedIn):
        fetch_work_list(
            FakeSession(),
            {"courseId": "1", "clazzId": "2", "cpi": "3", "name": "高数"},
            {"stuenc": "s", "work_enc": "w"},
        )


# --------------------------------------------------------------- security / page
@pytest.mark.parametrize(
    "bad_url",
    [
        "https://evil.com/chaoxing.com",
        "https://evil-chaoxing.com/mooc2/work/task",
        "https://chaoxing.com.evil.com/path",
        "https://user:pass@mooc1.chaoxing.com/",
        "file:///etc/passwd",
        "javascript:alert(1)",
    ],
)
def test_page_host_validation_blocks_bypass_urls(run, bad_url):
    result = run("--json", "page", bad_url)
    assert result.exit_code == 2
    assert _json(result)["error"]["code"] == "usage_error"


def test_validate_chaoxing_url_allows_subdomains():
    assert is_chaoxing_host("mooc1.chaoxing.com") is True
    assert is_chaoxing_host("chaoxing.com") is True
    assert is_chaoxing_host("evil-chaoxing.com") is False
    assert validate_chaoxing_url("/mooc-ans/x") == "https://mooc1.chaoxing.com/mooc-ans/x"
    with pytest.raises(UsageError):
        validate_chaoxing_url("https://evil.com/?q=chaoxing.com")


# --------------------------------------------------------------- session rm bug
def test_session_rm_nonexistent_returns_not_found_and_does_not_create(run, tmp_path):
    res = run("--json", "session", "rm", "ghost", "--yes")
    assert res.exit_code == 1
    assert _json(res)["error"]["code"] == "not_found"
    assert not (tmp_path / "store" / "profiles" / "ghost").exists()


def test_session_rm_rejects_traversal_and_preserves_default(run, tmp_path):
    run("enc", "seed", "--course", "1", "--stuenc", "s", "--enc", "w")
    for bad in ("../../etc", "!!!", "a/b"):
        res = run("--json", "session", "rm", bad, "--yes")
        assert res.exit_code == 2
        assert _json(res)["error"]["code"] == "usage_error"
    # Default profile must still exist with its seeded enc
    assert _json(run("--json", "enc", "list"))["data"]["count"] == 1


# --------------------------------------------------------------- enc url & import
def test_enc_seed_from_url_and_import(run, tmp_path):
    url = (
        "https://mooc1.chaoxing.com/mooc2/work/list?"
        "courseId=265868174&amp;classId=999&amp;stuenc=stu_abc&amp;enc=enc_xyz"
    )
    res = run("--json", "enc", "seed", "--url", url)
    assert res.exit_code == 0
    data = _json(res)["data"]
    assert data["courseId"] == "265868174"
    assert data["stuenc"] == "stu_abc"
    assert data["work_enc"] == "enc_xyz"

    # Import a chaoxing-mcp style enc_map.json
    src = tmp_path / "mcp_enc.json"
    src.write_text(
        json.dumps(
            {
                "111": {"stuenc": "s1", "work_enc": "w1", "added": "2026-09-01"},
                "222": {"stuenc": "", "work_enc": "w2"},  # incomplete -> skipped
            }
        ),
        encoding="utf-8",
    )
    imp = run("--json", "enc", "import", str(src))
    assert imp.exit_code == 0
    imp_data = _json(imp)["data"]
    assert imp_data["imported"] == 1
    assert imp_data["skipped"] == 1
    assert imp_data["total"] == 2
    assert enc_mod.parse_enc_url("?courseid=7&stuenc=a&enc=b") == ("7", "a", "b")


# --------------------------------------------------------------- due sorting & --days
def test_remaining_minutes_and_due_sorting():
    assert parse_remaining_minutes("剩余5小时30分钟") == 330
    assert parse_remaining_minutes("剩余 2 天 3 小时") == 3060
    assert parse_remaining_minutes("剩余120小时") == 7200
    assert parse_remaining_minutes("已过期") == -1
    assert parse_remaining_minutes("") is None

    now = dt.datetime(2026, 10, 20, 12, 0)
    items = [
        {"title": "A_120h", "status": "未交", "remaining": "剩余120小时", "deadline": ""},
        {"title": "B_2h", "status": "未交", "remaining": "剩余2小时", "deadline": ""},
        {"title": "C_date_far", "status": "未交", "remaining": "", "deadline": "2026-11-10 23:59"},
        {"title": "D_date_near", "status": "未交", "remaining": "", "deadline": "2026-10-21 12:00"},
        {"title": "E_unknown", "status": "未交", "remaining": "", "deadline": ""},
        {"title": "F_expired", "status": "未交", "remaining": "已过期", "deadline": ""},
    ]
    ordered = sort_by_due(items, now=now)
    assert [i["title"] for i in ordered] == [
        "B_2h",
        "D_date_near",
        "A_120h",
        "C_date_far",
        "F_expired",
        "E_unknown",
    ]
    assert item_due_minutes(items[3], now=now) == 1440

    within_2d = filter_items(items, status="未交", due_days=2, now=now)
    assert [i["title"] for i in within_2d] == ["B_2h", "D_date_near"]


# --------------------------------------------------------------- detail & course parsing
def test_course_title_before_class_attribute():
    html = (
        '<li class="course clearfix" courseId="55" clazzId="66" personId="77">'
        '<span title="线性代数" class="course-name">线性代数</span></li>'
    )
    courses = parse_courses(html)
    assert len(courses) == 1
    assert courses[0]["name"] == "线性代数"


def test_parse_work_detail_options_and_unanswered_eidtdiv_not_answer():
    html = """
    <div class="detailsHead"><h2 class="mark_title">测验一</h2></div>
    <div class="mark_table"><form>
      <div class="questionLi" data="10" aria-label="题目 1. ">
        <h3 class="mark_name">1. <span class="colorShallow">(单选题)</span><p>2+2=?</p></h3>
        <div class="stem_answer">
          <div class="clearfix"><span class="num_option">A</span><div class="answer_p"><p>3</p></div></div>
          <div class="clearfix"><span class="num_option check_answ">B</span><div class="answer_p"><p>4</p></div></div>
        </div>
      </div>
      <div class="questionLi" data="11" aria-label="题目 2. ">
        <h3 class="mark_name">2. <span class="colorShallow">(单选题)</span><p>未答的题</p></h3>
        <div class="stem_answer">
          <div class="eidtDiv">A. 一　B. 二　C. 三</div>
          <textarea></textarea>
        </div>
      </div>
      <div class="singleQuesId" data="12" aria-label="题目 3. ">
        <span class="newZy_TItle">【简答题】</span>
        <h3 class="mark_name">3. <p>简述原理</p></h3>
        <div class="stem_answer"><div class="eidtDiv">我的回答</div></div>
      </div>
    </form></div>
    """
    d = parse_work_detail(html)
    assert len(d["questions"]) == 3
    q1, q2, q3 = d["questions"]
    assert q1["answer"] == "B"
    assert [(o["choice"], o["text"], o["selected"]) for o in q1["options"]] == [
        ("A", "3", False),
        ("B", "4", True),
    ]
    # Unanswered objective question: options extracted, eidtDiv NOT treated as student answer!
    assert q2["answer"] == ""
    assert [o["choice"] for o in q2["options"]] == ["A", "B", "C"]
    # singleQuesId + newZy_TItle + subjective answer
    assert q3["type"] == "简答题"
    assert q3["answer"] == "我的回答"


# --------------------------------------------------------------- work export & due CLI
def test_work_export_escapes_pipes_and_keeps_all_statuses(run, tmp_path, monkeypatch):
    from cli_xuexitong.commands import work as work_cmd

    fake_items = [
        {
            "title": "实验 | 第一讲",
            "status": "未交",
            "remaining": "剩余3小时",
            "deadline": "",
            "workId": "1",
            "answerId": "0",
            "url": "https://mooc1.chaoxing.com/x",
            "course": "数学 | A",
            "courseId": "10",
            "clazzId": "20",
        },
        {
            "title": "预习任务",
            "status": "已完成",
            "remaining": "",
            "deadline": "",
            "workId": "2",
            "answerId": "1",
            "url": "https://mooc1.chaoxing.com/y",
            "course": "数学 | A",
            "courseId": "10",
            "clazzId": "20",
        },
        {
            "title": "下周作业",
            "status": "未开始",
            "remaining": "",
            "deadline": "",
            "workId": "3",
            "answerId": "0",
            "url": "https://mooc1.chaoxing.com/z",
            "course": "数学 | A",
            "courseId": "10",
            "clazzId": "20",
        },
    ]
    fake_skipped = [
        {"courseId": "99", "course": "缺enc课"},
        {"courseId": "98", "course": "超时课", "error": "timeout"},
    ]
    monkeypatch.setattr(work_cmd, "_collect", lambda app, q, scan_all: (fake_items, fake_skipped))

    out_md = tmp_path / "todo.md"
    res = run("--json", "work", "export", "--all", "--out", str(out_md))
    assert res.exit_code == 0
    payload = _json(res)["data"]
    assert payload["unsubmitted"] == 1
    assert payload["submitted"] == 1
    assert payload["other"] == 1
    md = out_md.read_text(encoding="utf-8")
    assert r"数学 \| A" in md
    assert r"实验 \| 第一讲" in md
    assert "预习任务" in md
    assert "下周作业" in md
    assert "## 扫描失败" in md
    assert "## 未扫描（缺 enc）" in md

    # work due --days 1 filters cleanly
    due = run("--json", "work", "due", "--days", "1")
    assert due.exit_code == 0
    due_data = _json(due)["data"]
    assert due_data["count"] == 1
    assert due_data["urgent"] == 1


# --------------------------------------------------------------- REPL smoke
def test_repl_hoists_json_and_exits_cleanly(run):
    res = run(input="auth status --json\nexit\n")
    assert res.exit_code == 0
    json_lines = [line for line in res.output.splitlines() if line.strip().startswith("{")]
    assert len(json_lines) == 1
    assert json.loads(json_lines[0])["ok"] is True


# --------------------------------------------------------------- round-2 regressions
def test_request_chaoxing_blocks_ssrf_redirect_before_following_hop(tmp_path, monkeypatch):
    s = ChaoxingSession(tmp_path)
    visited = []

    def fake_request(method, url, **kw):
        assert kw.get("allow_redirects") is False
        visited.append((method, url))
        return SimpleNamespace(
            status_code=302,
            url=url,
            headers={"Location": "http://127.0.0.1:8080/internal"},
            text="",
        )

    monkeypatch.setattr(s, "request", fake_request)
    with pytest.raises(UsageError, match="refusing"):
        s.get_chaoxing("https://mooc1.chaoxing.com/open-redirect")
    assert visited == [("GET", "https://mooc1.chaoxing.com/open-redirect")]


def test_request_chaoxing_follows_valid_redirect_and_downgrades_post(tmp_path, monkeypatch):
    s = ChaoxingSession(tmp_path)
    seen = []

    def fake_request(method, url, **kw):
        seen.append((method, url, "data" in kw))
        if len(seen) == 1:
            return SimpleNamespace(
                status_code=302,
                url=url,
                headers={"Location": "/mooc2/work/list?ok=1"},
                text="",
            )
        return SimpleNamespace(status_code=200, url=url, headers={}, text="ok")

    monkeypatch.setattr(s, "request", fake_request)
    resp = s.post_chaoxing("https://mooc1.chaoxing.com/start", data={"k": "v"})
    assert resp.text == "ok"
    assert seen == [
        ("POST", "https://mooc1.chaoxing.com/start", True),
        ("GET", "https://mooc1.chaoxing.com/mooc2/work/list?ok=1", False),
    ]


def test_is_passport_url_ignores_query_string_and_control_chars_blocked():
    assert is_passport_url("https://passport2.chaoxing.com/login") is True
    assert (
        is_passport_url(
            "https://mooc1.chaoxing.com/mooc2/work/list?refer=https://passport2.chaoxing.com/login"
        )
        is False
    )
    with pytest.raises(UsageError):
        validate_chaoxing_url("https://mooc1.chaoxing.com/a\r\nb")
    with pytest.raises(UsageError):
        validate_chaoxing_url("https://@mooc1.chaoxing.com/a")


def test_work_show_rejects_foreign_url_and_invalid_max_chars(run, monkeypatch):
    from cli_xuexitong.commands import work as work_cmd

    fake_items = [
        {
            "title": "恶意链接测试",
            "status": "未交",
            "remaining": "",
            "deadline": "",
            "workId": "777",
            "answerId": "0",
            "url": "https://evil.com/work/task?workId=777",
            "course": "高数",
            "courseId": "10",
            "clazzId": "20",
        }
    ]
    monkeypatch.setattr(work_cmd, "_collect", lambda app, q, scan_all: (fake_items, []))
    res = run("--json", "work", "show", "777", "--course", "高数")
    assert res.exit_code == 2
    assert _json(res)["error"]["code"] == "usage_error"

    bad_max = run("--json", "work", "show", "777", "--max-chars", "0")
    assert bad_max.exit_code == 2
    assert _json(bad_max)["error"]["code"] == "usage_error"

    bad_page_max = run("--json", "page", "https://mooc1.chaoxing.com/x", "--max-chars", "-1")
    assert bad_page_max.exit_code == 2
    assert _json(bad_page_max)["error"]["code"] == "usage_error"


def test_parse_work_detail_nested_preview_numeric_stem_judge_img_and_cy_ul():
    html = """
    <div class="mark_book">
      <div class="questionLi" data="10">
        <h3 class="mark_name">2024年公式 <img src="//p.ananas.chaoxing.com/eq1.png" alt="E=mc2"></h3>
        <div class="singleQuesId">
          <div class="stem_answer clearfix">
            <div class="clearfix"><span class="num_option check_answ">对</span><div class="answer_p"><p>主干</p><div class="clearfix">补充尾巴</div></div></div>
            <div class="clearfix"><span class="num_option">错</span><div class="answer_p"><img src="https://p.ananas.chaoxing.com/no.png"></div></div>
          </div>
        </div>
      </div>
      <div class="singleQuesId" data="11">
        <span class="newZy_TItle"><span>【单选题】</span></span>
        <div class="Zy_TItle clearfix"><p>1.5倍速播放是否计入进度？</p></div>
        <ul class="Cy_ul">
          <li class="cur">A. 是的</li>
          <li>B. 不是</li>
        </ul>
      </div>
      <div class="questionLi" data="12">
        <h3 class="mark_name">3. 简答</h3>
        <div class="eidtDiv"><div>第一段</div><div>第二段</div></div>
      </div>
    </div>
    """
    qs = parse_work_detail(html)["questions"]
    assert len(qs) == 3
    assert qs[0]["stem"].startswith("2024年公式")
    assert "https://p.ananas.chaoxing.com/eq1.png" in qs[0]["stem"]
    assert qs[0]["answer"] == "对"
    assert "补充尾巴" in qs[0]["options"][0]["text"]
    assert "https://p.ananas.chaoxing.com/no.png" in qs[0]["options"][1]["text"]

    assert qs[1]["type"] == "单选题"
    assert qs[1]["stem"] == "1.5倍速播放是否计入进度？"
    assert qs[1]["answer"] == "A"
    assert [(o["choice"], o["text"], o["selected"]) for o in qs[1]["options"]] == [
        ("A", "是的", True),
        ("B", "不是", False),
    ]
    assert "第一段" in qs[2]["answer"] and "第二段" in qs[2]["answer"]
    assert parse_remaining_minutes("剩余5小时30分") == 330
    assert parse_remaining_minutes("剩余45分") == 45


def test_repl_flag_only_input_does_not_recurse(run):
    res = run(input="--json\nexit\n")
    assert res.exit_code == 0
    assert res.output.count("cli-xuexitong") == 1


def test_invalid_profile_flag_rejected_consistently(run):
    res = run("--json", "--profile", "../../evil", "session", "list")
    assert res.exit_code == 2
    assert _json(res)["error"]["code"] == "usage_error"


def test_enc_seed_offline_rejects_unresolved_name_and_preserves_name_for_numeric_id(run, tmp_path):
    # Offline non-numeric course name must fail instead of writing a bogus non-numeric key
    bad = run("--json", "enc", "seed", "--course", "高等数学", "--stuenc", "s1", "--enc", "w1")
    assert bad.exit_code != 0
    assert _json(bad)["ok"] is False
    assert _json(run("--json", "enc", "list"))["data"]["count"] == 0

    # Numeric courseId works offline and preserves existing course_name on re-seed
    enc_mod.seed(tmp_path / "store", "default", "265868174", "old_s", "old_w", "高等数学")
    ok = run("--json", "enc", "seed", "--course", "265868174", "--stuenc", "new_s", "--enc", "new_w")
    assert ok.exit_code == 0
    assert _json(ok)["data"]["course_name"] == "高等数学"


def test_work_due_surfaces_skipped_and_rejects_negative_days(run, monkeypatch):
    from cli_xuexitong.commands import work as work_cmd

    bad = run("--json", "work", "due", "--days", "-1")
    assert bad.exit_code == 2
    assert _json(bad)["error"]["code"] == "usage_error"

    monkeypatch.setattr(
        work_cmd,
        "_collect",
        lambda app, q, scan_all: (
            [],
            [{"courseId": "1", "course": "高数"}, {"courseId": "2", "course": "英语", "error": "timeout"}],
        ),
    )
    res = run("work", "due")
    assert res.exit_code == 0
    assert "clean slate" not in res.output
    assert "not scanned" in res.output
    assert "scan errors" in res.output
    assert "no enc cached" in res.output


def test_incomplete_enc_not_reported_as_cached_in_courses(tmp_path):
    store = tmp_path / "store"
    p = store / "profiles" / "default" / "enc_map.json"
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps({"100": {"stuenc": "", "work_enc": "w"}}), encoding="utf-8")
    out = describe_courses([{"courseId": "100", "clazzId": "200", "name": "高数"}], enc_mod.load(store))
    assert "yes" not in out


# --------------------------------------------------------------- round-3 regressions
def test_urls_preserve_html5_entity_like_query_params():
    raw = "https://mooc1.chaoxing.com/mooc2/work/dowork?courseId=1&times=2&para=3&reg=4&not=5&copy=6"
    assert normalize_url(raw) == raw
    assert validate_chaoxing_url(raw) == raw

    enc_raw = (
        "https://mooc1.chaoxing.com/mooc2/work/list?"
        "courseId=100&times=2&para=3&reg=4&not=5&copy=6&stuenc=s111&enc=w222"
    )
    assert enc_mod.parse_enc_url(enc_raw) == ("100", "s111", "w222")
    enc_amp = (
        "https://mooc1.chaoxing.com/mooc2/work/list?"
        "courseId=100&amp;times=2&amp;stuenc=s111&amp;enc=w222"
    )
    assert enc_mod.parse_enc_url(enc_amp) == ("100", "s111", "w222")

    html = """
    <ul>
      <li aria-label="作业A;未交" data="https://mooc1.chaoxing.com/mooc2/work/dowork?courseId=1&amp;workId=11&amp;times=2&amp;reg=4"></li>
      <li aria-label="作业B;未交" data="https://mooc1.chaoxing.com/mooc2/work/dowork?courseId=1&workId=12&times=2&para=3&reg=4&not=5&copy=6"></li>
    </ul>
    """
    items = parse_work_list(html)
    assert len(items) == 2
    assert items[0]["url"] == "https://mooc1.chaoxing.com/mooc2/work/dowork?courseId=1&workId=11&times=2&reg=4"
    assert items[1]["url"] == "https://mooc1.chaoxing.com/mooc2/work/dowork?courseId=1&workId=12&times=2&para=3&reg=4&not=5&copy=6"

    detail = parse_work_detail(
        '<div class="questionLi" data="1"><h3 class="mark_name">1. '
        '<img src="https://p.ananas.chaoxing.com/img?a=1&times=2&amp;b=3" alt="a &lt; b"></h3></div>'
    )
    assert "a < b (https://p.ananas.chaoxing.com/img?a=1&times=2&b=3)" in detail["questions"][0]["stem"]


def test_parse_account_file_compact_markdown_pipe_and_empty_cell(tmp_path):
    compact = tmp_path / "compact.md"
    compact.write_text("|账号（手机号）|13900005678|\n|密码|secret123|\n", encoding="utf-8")
    assert parse_account_file(compact) == ("13900005678", "secret123")

    fullwidth = tmp_path / "fw.md"
    fullwidth.write_text("｜手机号｜13900005678｜\n｜密码｜fwPass!｜\n", encoding="utf-8")
    assert parse_account_file(fullwidth) == ("13900005678", "fwPass!")

    empty_pwd = tmp_path / "empty.md"
    empty_pwd.write_text("| 账号（手机号） | 13900005678 |\n| 密码 | |\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        parse_account_file(empty_pwd)


def test_parse_work_detail_multi_blank_textareas():
    html = """
    <div class="mark_table"><form>
      <div class="questionLi" data="701" aria-label="题目 1. ">
        <h3 class="mark_name">1. <span class="colorShallow">(填空题)</span><p>三空题</p></h3>
        <div class="stem_answer">
          <textarea id="a1">第一空</textarea>
          <textarea id="a2">第二空</textarea>
          <textarea id="a3">第三空</textarea>
        </div>
      </div>
      <div class="questionLi" data="702" aria-label="题目 2. ">
        <h3 class="mark_name">2. <span class="colorShallow">(填空题)</span><p>首空噪声与重复值</p></h3>
        <div class="stem_answer">
          <textarea id="b1">var wordNum = "";</textarea>
          <textarea id="b2">0</textarea>
          <textarea id="b3">0</textarea>
        </div>
      </div>
      <div class="questionLi" data="703" aria-label="题目 3. ">
        <h3 class="mark_name">3. <span class="colorShallow">(填空题)</span><p>单空保持原样</p></h3>
        <div class="stem_answer">
          <textarea id="c1">唯一答案</textarea>
        </div>
      </div>
    </form></div>
    """
    qs = parse_work_detail(html)["questions"]
    assert len(qs) == 3
    assert qs[0]["answer"] == "第一空 | 第二空 | 第三空"
    assert qs[1]["answer"] == "0 | 0"
    assert qs[2]["answer"] == "唯一答案"


def test_session_login_uses_chaoxing_redirect_guard(tmp_path, monkeypatch):
    s = ChaoxingSession(tmp_path)
    visited = []

    def fake_request(method, url, **kw):
        assert kw.get("allow_redirects") is False
        visited.append((method, url))
        return SimpleNamespace(
            status_code=302,
            url=url,
            headers={"Location": "http://127.0.0.1:9999/steal"},
            text="",
        )

    monkeypatch.setattr(s, "request", fake_request)
    with pytest.raises(UsageError, match="refusing"):
        s.login("13800001234", "secret", force=True)
    assert visited == [("GET", "https://passport2.chaoxing.com/login")]

    # Also verify POST LOGIN_API blocks external redirect before following
    visited.clear()

    def fake_request_post_redirect(method, url, **kw):
        assert kw.get("allow_redirects") is False
        visited.append((method, url))
        if method == "GET":
            return SimpleNamespace(status_code=200, url=url, headers={}, text="ok")
        return SimpleNamespace(
            status_code=302,
            url=url,
            headers={"Location": "https://evil.example/capture"},
            text="",
        )

    monkeypatch.setattr(s, "request", fake_request_post_redirect)
    with pytest.raises(UsageError, match="refusing"):
        s.login("13800001234", "secret", force=True)
    assert visited == [
        ("GET", "https://passport2.chaoxing.com/login"),
        ("POST", "https://passport2.chaoxing.com/fanyalogin"),
    ]


def test_enc_seed_rejects_whitespace_and_guards_corrupt_entries(run, tmp_path):
    store = tmp_path / "store"
    for bad in (("   ", "s", "w"), ("123", "   ", "w"), ("123", "s", "   ")):
        with pytest.raises(ConfigError):
            enc_mod.seed(store, "default", *bad)
    assert enc_mod.load(store) == {}

    res = run("--json", "enc", "seed", "--course", "123", "--stuenc", "   ", "--enc", "w")
    assert res.exit_code != 0
    assert _json(res)["ok"] is False
    assert enc_mod.load(store) == {}

    corrupt = {
        "1": "not-a-dict",
        "2": {"stuenc": "   ", "work_enc": "w2"},
        "3": {"stuenc": " s3 ", "work_enc": " w3 ", "added": "2026-12-19"},
    }
    assert enc_mod.get_for(corrupt, "1") is None
    assert enc_mod.get_for(corrupt, "2") is None
    entry3 = enc_mod.get_for(corrupt, "3")
    assert entry3 is not None and entry3["stuenc"] == "s3" and entry3["work_enc"] == "w3"

    rendered = enc_mod.describe(corrupt)
    assert "corrupt" in rendered
    assert "incomplete" in rendered
    assert "ok" in rendered


@pytest.mark.parametrize("bad_timeout", ["0", "-5", "nan", "inf"])
def test_invalid_timeout_rejected_with_usage_error(run, bad_timeout):
    res = run("--json", "--timeout", bad_timeout, "auth", "status")
    assert res.exit_code == 2
    payload = _json(res)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "usage_error"


# --------------------------------------------------------------- round-4 review regressions
def test_entities_uppercase_hex_and_numeric_amp_in_urls():
    html = (
        '<li aria-label="作业X;未交" '
        'data="https://mooc1.chaoxing.com/mooc2/work/dowork?courseId=1&#X26;workId=88&#X26;times=2"></li>'
    )
    items = parse_work_list(html)
    assert len(items) == 1
    assert items[0]["workId"] == "88"
    assert items[0]["url"] == "https://mooc1.chaoxing.com/mooc2/work/dowork?courseId=1&workId=88&times=2"

    assert enc_mod.parse_enc_url(
        "https://mooc1.chaoxing.com/mooc2/work/list?courseId=100&#38;times=2&#x26;stuenc=s1&#X26;enc=w1"
    ) == ("100", "s1", "w1")


def test_parse_account_file_blocks_multiline_capture(tmp_path):
    multiline = tmp_path / "multiline.md"
    multiline.write_text("账号: 13900005678\n密码:\n备注：不要泄露\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        parse_account_file(multiline)


def test_parse_work_detail_textarea_rcdata_math_img_and_cy_ul_word_boundary():
    html = """
    <div class="mark_table"><form>
      <div class="questionLi" data="801">
        <h3 class="mark_name">1. <span class="colorShallow">(简答题)</span><p>空UEditor</p></h3>
        <textarea id="t1">&lt;p&gt;&lt;br/&gt;&lt;/p&gt;</textarea>
      </div>
      <div class="questionLi" data="802">
        <h3 class="mark_name">2. <span class="colorShallow">(简答题)</span><p>富文本与公式图</p></h3>
        <textarea id="t2">&lt;p&gt;第一行&lt;/p&gt;&lt;p&gt;第二行 &lt;img alt="a &amp;gt; b" src="https://p.ananas.chaoxing.com/eq.png?a=1&amp;times=2"&gt;&lt;/p&gt;</textarea>
      </div>
      <div class="questionLi" data="803">
        <h3 class="mark_name">3. <span class="colorShallow">(填空题)</span><p>不等式与泛型</p></h3>
        <textarea id="t3">a &lt; b and c &gt; d</textarea>
        <textarea id="t4">vector&lt;int&gt;</textarea>
      </div>
      <div class="questionLi" data="804">
        <h3 class="mark_name">4. <span class="colorShallow">(单选题)</span><p>词边界防误判</p></h3>
        <ul class="Cy_ul">
          <li class="inactive cursor">A. 未选</li>
          <li class="cur">B. 已选</li>
        </ul>
      </div>
    </form></div>
    """
    qs = parse_work_detail(html)["questions"]
    assert len(qs) == 4
    assert qs[0]["answer"] == ""
    assert "第一行" in qs[1]["answer"] and "第二行" in qs[1]["answer"]
    assert "<p>" not in qs[1]["answer"]
    assert "https://p.ananas.chaoxing.com/eq.png?a=1&times=2" in qs[1]["answer"]
    assert qs[2]["answer"] == "a < b and c > d | vector<int>"
    assert qs[3]["options"][0]["selected"] is False
    assert qs[3]["options"][1]["selected"] is True
    assert qs[3]["answer"] == "B"


def test_enc_seed_validates_before_login_import_skips_blank_keys_and_corrupt_cookies_partial_load(run, tmp_path):
    # Missing --stuenc/--enc must fail offline with ConfigError("seed needs..."), not trigger login
    res = run("--json", "enc", "seed", "--course", "高等数学")
    assert res.exit_code == 1
    payload = _json(res)
    assert payload["error"]["code"] == "config_error"
    assert "seed needs" in payload["error"]["message"]

    # import_file must skip whitespace keys, strip valid keys, and drop whitespace course_name
    store = tmp_path / "store"
    src = tmp_path / "enc_src.json"
    src.write_text(
        json.dumps(
            {
                "   ": {"stuenc": "s0", "work_enc": "w0"},
                " 100001 ": {"stuenc": " s1 ", "work_enc": " w1 ", "course_name": "   "},
            }
        ),
        encoding="utf-8",
    )
    imp = enc_mod.import_file(store, "default", src)
    assert imp == {"imported": 1, "skipped": 1, "total": 1}
    loaded = enc_mod.load(store, "default")
    assert list(loaded.keys()) == ["100001"]
    assert "course_name" not in loaded["100001"]

    # Corrupt non-dict entry in cookies.json must not abort loading valid domains
    s = ChaoxingSession(tmp_path / "cookie_store")
    s.cookies_file.parent.mkdir(parents=True, exist_ok=True)
    s.cookies_file.write_text(
        json.dumps({"bad": "not-a-dict", ".chaoxing.com": {"UID": "42"}}),
        encoding="utf-8",
    )
    s2 = ChaoxingSession(tmp_path / "cookie_store")
    assert s2.raw.cookies.get("UID") == "42"
