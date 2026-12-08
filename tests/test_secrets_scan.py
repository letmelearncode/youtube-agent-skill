"""Fake keys are assembled at run time so this file never contains one the hook would refuse."""
import subprocess

import pytest

from pipeline import secrets_scan as ss

GOOGLE = "AI" + "za" + "S" * 35
ANTHROPIC = "sk-" + "ant-" + "a1" * 15
GITHUB = "gh" + "p_" + "A" * 36
REFRESH = "1//" + "0" + "x" * 40


@pytest.mark.parametrize("line,kind", [
    (f'GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "{GOOGLE}")', "Google API key"),
    (f"key: {ANTHROPIC}", "Anthropic API key"),
    (f"token={GITHUB}", "GitHub token"),
    (f'"refresh_token": "{REFRESH}"', "Google OAuth refresh token"),
    ("-----BEGIN " + "PRIVATE KEY-----", "private key"),
    ('api_key = "' + "q" * 24 + '"', "assigned secret"),
])
def test_scan_line_finds_and_masks(line, kind):
    found = ss.scan_line(line)
    assert kind in [k for k, _ in found]
    for _, masked in found:
        assert len(masked) <= 5          # four characters and an ellipsis at most, never the value


@pytest.mark.parametrize("line", [
    'key = os.environ.get("GEMINI_API_KEY", "").strip()',
    "token_path = cfg.config_dir / 'token.json'",
    'password = "short"',
    'sk-not-a-key',
    f"{GOOGLE}  # secrets-scan: ignore",
])
def test_scan_line_leaves_ordinary_code(line):
    assert ss.scan_line(line) == []


def test_bad_names():
    for p in ("client_secret.json", "cfg/client_secret_123.json", "token.json", ".env", ".env.local", "x/gemini.key"):
        assert ss.bad_name(p), p
    for p in ("pipeline/youtube/token_path.py", "tests/test_upload.py", "keyboard.md"):
        assert not ss.bad_name(p), p


def test_staged_added_lines_tracks_paths_and_numbers():
    diff = ("diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -3,0 +4,2 @@\n+one\n+two\n"
            "diff --git a/b.py b/b.py\n--- /dev/null\n+++ b/b.py\n@@ -0,0 +1 @@\n+three\n")
    assert list(ss.staged_added_lines(diff)) == [("a.py", 4, "one"), ("a.py", 5, "two"), ("b.py", 1, "three")]


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def test_staged_scan_refuses_key_and_credential_file(tmp_path, monkeypatch, capsys):
    _git(tmp_path, "init", "-q")
    (tmp_path / "ok.py").write_text("x = 1\n")
    (tmp_path / "leak.py").write_text(f'KEY = "{GOOGLE}"\n')
    (tmp_path / "token.json").write_text("{}\n")
    _git(tmp_path, "add", ".")
    monkeypatch.chdir(tmp_path)
    assert ss.main(["--staged"]) == 1
    out = capsys.readouterr().out
    assert "leak.py:1: Google API key" in out and "token.json: credential file name" in out
    assert GOOGLE not in out


def test_staged_scan_clean(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q")
    (tmp_path / "ok.py").write_text("x = 1\n")
    _git(tmp_path, "add", ".")
    monkeypatch.chdir(tmp_path)
    assert ss.main(["--staged"]) == 0
