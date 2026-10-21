import json

import pytest
from click.testing import CliRunner

from cli_xuexitong.cli import cli


@pytest.fixture
def run(tmp_path, monkeypatch):
    """Invoke the CLI against an isolated store, no network."""
    monkeypatch.setenv("XT_CLI_HOME", str(tmp_path / "store"))
    monkeypatch.delenv("XT_PHONE", raising=False)
    monkeypatch.delenv("XT_PASSWORD", raising=False)
    monkeypatch.delenv("XT_ACCOUNT_FILE", raising=False)
    runner = CliRunner()

    def _run(*args):
        return runner.invoke(cli, list(args), catch_exceptions=False)

    return _run


def _json(result):
    return json.loads(result.output.strip().splitlines()[-1])


# ------------------------------------------------------------------------- meta
def test_help_lists_every_group(run):
    out = run("--help").output
    for group in ("auth", "course", "work", "enc", "page", "session"):
        assert group in out


def test_version(run):
    out = run("--version").output
    assert "1.0.0" in out


def test_every_command_has_help(run):
    for group in ("auth", "course", "work", "enc", "page", "session"):
        assert run(group, "--help").exit_code == 0


# ------------------------------------------------------------------- json contract
def test_json_success_envelope(run):
    result = run("--json", "auth", "status")
    assert result.exit_code == 0
    payload = _json(result)
    assert payload["ok"] is True
    assert payload["data"]["logged_in"] is False


def test_json_error_envelope(run):
    result = run("--json", "work", "list")  # no --course / --all
    assert result.exit_code == 1
    payload = _json(result)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "not_found"
    assert "hint" in payload["error"]


def test_human_error_goes_to_stderr(run):
    result = run("work", "list")
    assert result.exit_code == 1
    assert "nothing to scan" in result.output


# --------------------------------------------------------------------------- enc
def test_enc_seed_list_remove(run):
    assert run("enc", "seed", "--course", "123", "--stuenc", "s" * 32, "--enc", "w" * 32).exit_code == 0

    listed = _json(run("--json", "enc", "list"))
    assert listed["data"]["count"] == 1
    assert "123" in listed["data"]["entries"]

    assert run("enc", "rm", "123").exit_code == 0
    assert _json(run("--json", "enc", "list"))["data"]["count"] == 0


def test_enc_rm_missing_is_error(run):
    result = run("--json", "enc", "rm", "999")
    assert result.exit_code == 1
    assert _json(result)["error"]["code"] == "not_found"


def test_enc_seed_requires_values(run):
    result = run("enc", "seed", "--course", "1", "--stuenc", "", "--enc", "w")
    assert result.exit_code != 0


# ----------------------------------------------------------------------- session
def test_session_list_shows_active_profile(run):
    payload = _json(run("--json", "session", "list"))
    assert payload["data"]["profiles"][0]["profile"] == "default"
    assert payload["data"]["profiles"][0]["active"] is True


def test_profile_flag_is_isolated(run):
    run("enc", "seed", "--course", "1", "--stuenc", "s", "--enc", "w")
    other = _json(run("--json", "--profile", "other", "enc", "list"))
    assert other["data"]["count"] == 0


# -------------------------------------------------------------------------- page
def test_page_refuses_foreign_hosts(run):
    result = run("--json", "page", "https://example.com/steal")
    assert result.exit_code == 2
    err = _json(result)["error"]
    assert err["code"] == "usage_error"
    assert "refusing" in err["message"]


def test_page_rejects_relative(run):
    assert run("page", "not-a-url").exit_code == 2


# -------------------------------------------------------------------------- auth
def test_auth_logout_is_idempotent(run):
    assert run("auth", "logout").exit_code == 0
    assert run("auth", "logout").exit_code == 0


def test_auth_status_reports_store(run):
    data = _json(run("--json", "auth", "status"))["data"]
    assert data["profile"] == "default"
    assert data["store"]
