"""The qBittorrent login install.sh saves: mode 600, other secrets kept, nothing saved when refused."""
import io
import json
import os
import stat
from secrets import token_urlsafe

import conftest
import qblogin


def run(monkeypatch, tmp_path, result):
    path = tmp_path / "secrets.json"
    path.write_text(json.dumps({"sonarr_key": "kept"}))
    monkeypatch.setattr(qblogin, "STATE_DIR", str(tmp_path))
    monkeypatch.setenv("PROFILE_PATH", conftest.PROFILE_PATH)
    monkeypatch.setattr(qblogin, "try_login", lambda url, u, p: result)
    password = token_urlsafe(16)
    monkeypatch.setattr("sys.stdin", io.StringIO(f"admin\n{password}\n"))
    return qblogin.main(), json.loads(path.read_text()), stat.S_IMODE(os.stat(path).st_mode), password


def test_accepted_login_is_saved_privately(monkeypatch, tmp_path):
    code, saved, mode, password = run(monkeypatch, tmp_path, "ok")
    assert code == 0 and mode == 0o600
    assert saved == {"sonarr_key": "kept", "username": "admin", "password": password}


def test_refused_login_is_not_saved(monkeypatch, tmp_path):
    code, saved, _, _ = run(monkeypatch, tmp_path, "wrong")
    assert code == 1 and saved == {"sonarr_key": "kept"}


def test_unreachable_qbittorrent_still_saves(monkeypatch, tmp_path):
    code, saved, _, _ = run(monkeypatch, tmp_path, "unreachable")
    assert code == 3 and "password" in saved
