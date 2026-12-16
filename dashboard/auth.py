"""
The dashboard's own login (docs/BUILD.md section 7).

  * One password, stored only as a salted scrypt hash in a mode-600 file.
  * Sessions live in memory: a restart signs everyone out, which is fine for one household.
  * Every session has its own CSRF token; anything that changes something must send it back.
  * 5 wrong passwords in a row pause logins for 5 minutes.

Set or reset the password from the machine itself:
    python3 auth.py            (prints a new random password once, to your terminal)
"""
import hashlib
import hmac
import json
import os
import secrets
import sys
import threading
import time

STATE_DIR = os.environ.get("STATE_DIR", "/yams/state")
AUTH_PATH = os.environ.get("AUTH_PATH", os.path.join(STATE_DIR, "auth.json"))
COOKIE = "yams_session"
MAX_FAILS = 5
LOCKOUT = 5 * 60
SESSION_TTL = 7 * 24 * 3600
SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}  # ~16 MB and a few tens of ms per try

_lock = threading.Lock()
_sessions = {}  # token -> {"csrf": str, "expires": float}
_fails = {"count": 0, "until": 0.0}


def _hash(password, salt, n, r, p):
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=64 * 1024 * 1024, dklen=32)


def set_password(password, path=None):
    path = path or AUTH_PATH
    salt = secrets.token_bytes(16)
    record = dict(SCRYPT, salt=salt.hex(), hash=_hash(password, salt, **SCRYPT).hex())
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(record, fh)
    os.replace(tmp, path)
    with _lock:
        _sessions.clear()  # a new password signs out every old session


def _stamp(path):
    try:
        st = os.stat(path or AUTH_PATH)
        return (st.st_ino, st.st_mtime_ns)
    except OSError:
        return None


def has_password(path=None):
    return os.path.exists(path or AUTH_PATH)


def _verify(password, path):
    try:
        with open(path) as fh:
            rec = json.load(fh)
        expected = bytes.fromhex(rec["hash"])
        got = _hash(password, bytes.fromhex(rec["salt"]), rec["n"], rec["r"], rec["p"])
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return hmac.compare_digest(got, expected)


def login(password, path=None, now=None):
    """Returns (token, None) on success, or (None, message) saying what to do."""
    now = time.time() if now is None else now
    with _lock:
        if now < _fails["until"]:
            minutes = max(1, round((_fails["until"] - now) / 60))
            return None, f"Too many wrong passwords. Try again in {minutes} minute{'s' if minutes != 1 else ''}."
        if not has_password(path):
            return None, "No password is set yet. On the server, run: docker exec -it yams-dashboard python3 auth.py"
        if isinstance(password, str) and password and _verify(password, path or AUTH_PATH):
            _fails.update(count=0, until=0.0)
            token = secrets.token_urlsafe(32)
            _sessions[token] = {"csrf": secrets.token_urlsafe(32), "expires": now + SESSION_TTL,
                                "pw": _stamp(path)}
            return token, None
        _fails["count"] += 1
        left = MAX_FAILS - _fails["count"]
        if left <= 0:
            _fails.update(count=0, until=now + LOCKOUT)
            return None, "Wrong password. Logins are paused for 5 minutes."
        return None, f"Wrong password. {left} {'try' if left == 1 else 'tries'} left before a 5-minute pause."


def session(token, now=None):
    """The session for this cookie value, or None."""
    now = time.time() if now is None else now
    if not token:
        return None
    with _lock:
        sess = _sessions.get(token)
        # Expired, or the password was changed since (even by `python3 auth.py` in another process).
        if sess and (sess["expires"] < now or sess["pw"] != _stamp(None)):
            _sessions.pop(token, None)
            sess = None
        return sess


def check_csrf(token, csrf):
    sess = session(token)
    return bool(sess and isinstance(csrf, str) and hmac.compare_digest(sess["csrf"], csrf))


def logout(token):
    with _lock:
        _sessions.pop(token, None)


def cookie_token(cookie_header):
    for part in (cookie_header or "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE:
            return value
    return None


def set_cookie(token, max_age=SESSION_TTL):
    return f"{COOKIE}={token}; Path=/; Max-Age={max_age}; HttpOnly; SameSite=Strict"


def _reset_for_tests():
    with _lock:
        _sessions.clear()
        _fails.update(count=0, until=0.0)


if __name__ == "__main__":
    new = secrets.token_urlsafe(12)
    set_password(new)
    # Shown once, to the terminal that asked for it; never logged or stored in plain text.
    sys.stdout.write(f"New dashboard password: {new}\nIt won't be shown again.\n")
