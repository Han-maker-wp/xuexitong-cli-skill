from pathlib import Path

import pytest

from cli_xuexitong.core.works import (
    normalize_url,
    parse_work_detail,
    parse_work_list,
)

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def list_html() -> str:
    return (FIXTURES / "worklist.html").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def detail_html() -> str:
    return (FIXTURES / "workdetail.html").read_text(encoding="utf-8")


# ------------------------------------------------------------------ list parsing
def test_list_count_and_dedup(list_html):
    items = parse_work_list(list_html)
    assert len(items) == 3  # the 4th <li> repeats workId 900001
    assert [i["workId"] for i in items] == ["900001", "900002", "900003"]


def test_list_status_and_remaining(list_html):
    first = parse_work_list(list_html)[0]
    assert first["title"] == "第二章习题"
    assert first["status"] == "未交"
    assert "剩余" in first["remaining"]


def test_list_expired(list_html):
    second = parse_work_list(list_html)[1]
    assert second["status"] == "已交"
    assert second["remaining"] == "已过期"


def test_list_deadline(list_html):
    third = parse_work_list(list_html)[2]
    assert third["deadline"] == "2026-11-01 23:59"


def test_relative_url_is_normalised(list_html):
    third = parse_work_list(list_html)[2]
    assert third["url"].startswith("https://mooc1.chaoxing.com/")


def test_normalize_url_cases():
    assert normalize_url("//mooc1.chaoxing.com/x") == "https://mooc1.chaoxing.com/x"
    assert normalize_url("/mooc-ans/x") == "https://mooc1.chaoxing.com/mooc-ans/x"
    assert normalize_url("https://a.com/x") == "https://a.com/x"


def test_empty_list():
    assert parse_work_list("") == []
    assert parse_work_list("<html><body>暂无作业</body></html>") == []


# ---------------------------------------------------------------- detail parsing
def test_detail_title_and_meta(detail_html):
    d = parse_work_detail(detail_html)
    assert d["title"] == "第二章 习题"
    assert d["meta"]["题量"] == "3"
    assert d["meta"]["满分"] == "100"
    assert d["meta"]["作答开始时间"] == "10-18 13:45"


def test_detail_groups(detail_html):
    d = parse_work_detail(detail_html)
    assert d["groups"] == ["一. 单选题（共2题，60分）", "二. 简答题（共1题，40分）"]


def test_detail_questions(detail_html):
    qs = parse_work_detail(detail_html)["questions"]
    assert len(qs) == 3
    assert [q["no"] for q in qs] == ["1", "2", "3"]
    assert [q["type"] for q in qs] == ["单选题", "单选题", "简答题"]
    assert qs[0]["stem"] == "下列哪个是质数？"
    assert "不少于 100 字" in qs[2]["stem"]


def test_detail_answers(detail_html):
    qs = parse_work_detail(detail_html)["questions"]
    assert qs[0]["answer"] == "C"
    # the editor template is JS, not an answer — must not leak into output
    assert qs[1]["answer"] == ""
    assert qs[2]["answer"] == ""


def test_detail_text_skips_modal_noise(detail_html):
    d = parse_work_detail(detail_html)
    assert "知道了" not in d["text"]
    assert "第二章 习题" in d["text"]


def test_detail_fallback_on_unknown_layout():
    d = parse_work_detail("<html><body><p>something else entirely</p></body></html>")
    assert d["title"] == ""
    assert d["questions"] == []
    assert "something else" in d["text"]
