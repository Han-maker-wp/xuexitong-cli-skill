import json

import pytest

from cli_xuexitong.core import enc as enc_mod


@pytest.fixture
def root(tmp_path):
    return tmp_path


def test_empty_store(root):
    assert enc_mod.load(root) == {}


def test_seed_and_reload(root):
    enc_mod.seed(root, "default", "123", "s" * 32, "w" * 32, "高等数学")
    data = enc_mod.load(root)
    assert data["123"]["stuenc"] == "s" * 32
    assert data["123"]["work_enc"] == "w" * 32
    assert data["123"]["course_name"] == "高等数学"
    assert data["123"]["added"]


def test_get_for_rejects_incomplete(root):
    enc_mod.seed(root, "default", "123", "s", "w")
    data = enc_mod.load(root)
    data["123"]["work_enc"] = ""
    assert enc_mod.get_for(data, "123") is None


def test_remove(root):
    enc_mod.seed(root, "default", "123", "s", "w")
    assert enc_mod.remove(root, "default", "123") is True
    assert enc_mod.load(root) == {}
    assert enc_mod.remove(root, "default", "123") is False


def test_seed_requires_all_fields(root):
    from cli_xuexitong.errors import ConfigError

    with pytest.raises(ConfigError):
        enc_mod.seed(root, "default", "123", "", "w")


def test_reads_chaoxing_mcp_format(root):
    """An existing chaoxing-mcp enc_map.json must work unchanged."""
    from cli_xuexitong.paths import enc_path

    legacy = {"265868174": {"stuenc": "a" * 32, "work_enc": "b" * 32, "added": "2026-09-14"}}
    enc_path(root).write_text(json.dumps(legacy), encoding="utf-8")
    data = enc_mod.load(root)
    assert enc_mod.get_for(data, "265868174")["stuenc"] == "a" * 32


def test_profiles_are_isolated(root):
    enc_mod.seed(root, "alice", "1", "s1", "w1")
    enc_mod.seed(root, "bob", "2", "s2", "w2")
    assert "1" not in enc_mod.load(root, "bob")
    assert "2" not in enc_mod.load(root, "alice")
