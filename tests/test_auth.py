import json
import os
import stat
import time

import pytest
from secrets import token_urlsafe

import auth

PASSWORD = token_urlsafe(16)  # made per run so secret scanners never see a literal


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "AUTH_PATH", str(tmp_path / "auth.json"))
    auth._reset_for_tests()
    auth.set_password(PASSWORD)
    yield
    auth._reset_for_tests()


def test_password_is_stored_as_a_salted_scrypt_hash_readable_only_by_owner():
    raw = open(auth.AUTH_PATH).read()
    assert PASSWORD not in raw
    rec = json.loads(raw)
    assert set(rec) >= {"salt", "hash", "n", "r", "p"}
    assert stat.S_IMODE(os.stat(auth.AUTH_PATH).st_mode) == 0o600
    first_salt = rec["salt"]
    auth.set_password(PASSWORD)
    assert json.load(open(auth.AUTH_PATH))["salt"] != first_salt


def test_right_password_gives_a_session_with_its_own_csrf_token():
    token, error = auth.login(PASSWORD)
    assert error is None
    sess = auth.session(token)
    assert sess and len(sess["csrf"]) >= 32
    assert auth.check_csrf(token, sess["csrf"])
    assert not auth.check_csrf(token, "wrong")
    assert not auth.check_csrf(token, None)
    assert not auth.check_csrf("not-a-session", sess["csrf"])
    other, _ = auth.login(PASSWORD)
    assert not auth.check_csrf(other, sess["csrf"])


def test_wrong_password_counts_down_then_locks_for_five_minutes():
    now = 1_000_000.0
    messages = [auth.login("nope", now=now)[1] for _ in range(4)]
    assert messages[0] == "Wrong password. 4 tries left before a 5-minute pause."
    assert messages[2] == "Wrong password. 2 tries left before a 5-minute pause."
    assert messages[3] == "Wrong password. 1 try left before a 5-minute pause."
    token, message = auth.login("nope", now=now)
    assert token is None and "paused for 5 minutes" in message
    # even the right password is refused during the pause
    token, message = auth.login(PASSWORD, now=now + 299)
    assert token is None and "Try again in" in message
    token, message = auth.login(PASSWORD, now=now + 301)
    assert token and message is None


def test_a_success_resets_the_count():
    for _ in range(4):
        auth.login("nope")
    assert auth.login(PASSWORD)[0]
    assert auth.login("nope")[1].startswith("Wrong password. 4 tries left")


@pytest.mark.parametrize("bad", ["", None, 123, [PASSWORD]])
def test_non_string_or_empty_passwords_fail(bad):
    assert auth.login(bad)[0] is None


def test_sessions_expire():
    token, _ = auth.login(PASSWORD)
    assert auth.session(token, now=time.time() + auth.SESSION_TTL - 60)
    assert auth.session(token, now=time.time() + auth.SESSION_TTL + 60) is None
    assert auth.session(token) is None  # gone for good


def test_new_password_signs_everyone_out():
    token, _ = auth.login(PASSWORD)
    auth.set_password("battery staple")
    assert auth.session(token) is None
    assert auth.login(PASSWORD)[0] is None
    assert auth.login("battery staple")[0]


def test_password_changed_by_another_process_signs_everyone_out():
    token, _ = auth.login(PASSWORD)
    time.sleep(0.01)
    sessions = dict(auth._sessions)
    auth.set_password("battery staple")  # what `python3 auth.py` does, but it can't clear our memory
    auth._sessions.update(sessions)
    assert auth.session(token) is None


def test_logout():
    token, _ = auth.login(PASSWORD)
    auth.logout(token)
    assert auth.session(token) is None


def test_no_password_yet_says_what_to_run(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "AUTH_PATH", str(tmp_path / "none.json"))
    token, message = auth.login("anything")
    assert token is None and "auth.py" in message


def test_cookie_is_httponly_and_samesite_strict():
    cookie = auth.set_cookie("abc")
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie and "Path=/" in cookie
    assert auth.cookie_token("other=1; yams_session=abc; x=y") == "abc"
    assert auth.cookie_token(None) is None
