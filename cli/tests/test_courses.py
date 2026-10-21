from pathlib import Path

import pytest

from cli_xuexitong.core.courses import find_course, parse_courses

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def html() -> str:
    return (FIXTURES / "courselist.html").read_text(encoding="utf-8")


def test_parses_every_course(html):
    courses = parse_courses(html)
    assert len(courses) == 3
    assert [c["courseId"] for c in courses] == ["100001", "100002", "100003"]


def test_names_are_real_not_placeholders(html):
    """Regression: ``<li class="quit-course">`` used to split the card and eat the name."""
    names = [c["name"] for c in parse_courses(html)]
    assert names == ["高等数学 A（上）", "大学英语 3", "无教师课程"]
    assert not any(n.startswith("course-") for n in names)


def test_ids_and_teacher(html):
    first = parse_courses(html)[0]
    assert first["clazzId"] == "200001"
    assert first["cpi"] == "300001"
    assert first["teacher"] == "张老师"
    assert first["school"] == "示例大学"
    assert "courseid=100001" in first["url"]


def test_missing_teacher_is_empty_not_wrong(html):
    third = parse_courses(html)[2]
    assert third["teacher"] == ""
    assert third["school"] == ""


def test_empty_and_garbage_input():
    assert parse_courses("") == []
    assert parse_courses("<html><body>no courses</body></html>") == []


def test_find_course_strategies(html):
    courses = parse_courses(html)
    assert find_course(courses, "100002")["name"] == "大学英语 3"
    assert find_course(courses, "高等数学 A（上）")["courseId"] == "100001"
    assert find_course(courses, "英语")["courseId"] == "100002"
    assert find_course(courses, "不存在的课") is None
    assert find_course(courses, "") is None
