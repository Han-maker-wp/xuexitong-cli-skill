from cli_xuexitong.core.crypto import aes_decrypt, aes_encrypt
from cli_xuexitong.core.page import extract_title, html_to_text
from cli_xuexitong.core.session import mask_phone, parse_account_file
from cli_xuexitong.output import display_width, table


# ------------------------------------------------------------------------ crypto
def test_aes_roundtrip():
    token = aes_encrypt("13800000000")
    assert aes_decrypt(token) == "13800000000"


def test_aes_is_deterministic_and_padded():
    a = aes_encrypt("secret")
    b = aes_encrypt("secret")
    assert a == b
    # 6 bytes + PKCS7 -> 16 byte block -> 24 base64 chars
    assert len(a) == 24


def test_aes_handles_cjk():
    assert aes_decrypt(aes_encrypt("密码123")) == "密码123"


# -------------------------------------------------------------------------- page
def test_html_to_text_keeps_blocks():
    html = "<div><p>第一段</p><p>第二段</p></div>"
    out = html_to_text(html)
    assert "第一段" in out and "第二段" in out
    assert out.index("第一段") < out.index("第二段")
    assert "\n" in out


def test_html_to_text_drops_scripts_and_styles():
    html = "<style>.a{}</style><script>var x=1</script><p>正文</p>"
    out = html_to_text(html)
    assert out == "正文"
    assert "var x" not in out


def test_html_to_text_unescapes():
    assert html_to_text("<p>a &amp; b &lt;c&gt;</p>") == "a & b <c>"


def test_html_to_text_truncates():
    assert len(html_to_text("<p>" + "x" * 500 + "</p>", max_chars=100)) == 100


def test_extract_title():
    assert extract_title("<html><head><title>作业 - 学习通</title></head></html>") == "作业 - 学习通"
    assert extract_title("<h1>标题一</h1>") == "标题一"
    assert extract_title("<p>no title</p>") == ""


# ----------------------------------------------------------------------- session
def test_mask_phone():
    assert mask_phone("13800008977") == "*******8977"
    assert mask_phone("123") == "***"


def test_parse_account_file(tmp_path):
    p = tmp_path / "账号信息.md"
    p.write_text(
        "| 项目 | 值 |\n|---|---|\n| 账号（手机号） | 13800008977 |\n| 密码 | hunter2 |\n",
        encoding="utf-8",
    )
    phone, pwd = parse_account_file(p)
    assert phone == "13800008977"
    assert pwd == "hunter2"


def test_parse_account_file_alt_labels(tmp_path):
    p = tmp_path / "acc.md"
    p.write_text("手机号：13900001234\n密码：pass123\n", encoding="utf-8")
    assert parse_account_file(p) == ("13900001234", "pass123")


def test_parse_account_file_missing_rows(tmp_path):
    from cli_xuexitong.errors import ConfigError

    p = tmp_path / "bad.md"
    p.write_text("nothing useful", encoding="utf-8")
    try:
        parse_account_file(p)
    except ConfigError as exc:
        assert "cannot find" in str(exc)
    else:
        raise AssertionError("expected ConfigError")


# ------------------------------------------------------------------------ output
def test_display_width_counts_cjk_as_two():
    assert display_width("abc") == 3
    assert display_width("学习通") == 6
    assert display_width("a学") == 3


def test_table_aligns_and_handles_empty():
    out = table(["名称", "id"], [["数学", "1"]])
    assert "名称" in out and "数学" in out
    assert table(["a"], []) .strip().endswith("(empty)")
