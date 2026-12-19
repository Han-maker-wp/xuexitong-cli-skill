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
from cli_xuexitong.core.courses import fetch_courses, parse_courses
from cli_xuexitong.core.page import is_chaoxing_host, validate_chaoxing_url
from cli_xuexitong.core.session import ChaoxingSession, resolve_credentials
from cli_xuexitong.core.works import (
    fetch_work_list,
    filter_items,
    item_due_minutes,
    parse_remaining_minutes,
    parse_work_detail,
    sort_by_due,
)
from cli_xuexitong.errors import NotLoggedIn, UsageError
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
