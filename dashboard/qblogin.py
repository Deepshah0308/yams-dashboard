"""
Checks and saves the qBittorrent login for an existing YAMS (Path A, step 3).

qBittorrent keeps only a hash of its password, so install.sh asks the user once and pipes
the username and password in on two lines (never as arguments, which `ps` would show):

    printf '%s\\n%s\\n' "$user" "$pass" | python3 qblogin.py

Prints one word and saves to STATE_DIR/secrets.json (mode 600) unless the login was refused:
  ok           qBittorrent accepted it (exit 0)
  unreachable  qBittorrent didn't answer, e.g. the VPN is down; saved anyway (exit 3)
  wrong        qBittorrent refused it; nothing saved (exit 1)
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

import yams_profile

STATE_DIR = os.environ.get("STATE_DIR", "/data/state")


def try_login(url, username, password):
    data = urllib.parse.urlencode({"username": username, "password": password}).encode()
    req = urllib.request.Request(f"{url}/api/v2/auth/login", data=data, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded", "Referer": url})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return "ok" if resp.read().decode(errors="replace").strip().lower().startswith("ok") else "wrong"
    except urllib.error.HTTPError as err:
        return "wrong" if err.code in (401, 403) else "unreachable"
    except OSError:
        return "unreachable"


def save(username, password, path=None):
    path = path or os.path.join(STATE_DIR, "secrets.json")
    try:
        with open(path, encoding="utf-8") as fh:
            current = json.load(fh)
    except (OSError, ValueError):
        current = {}
    current.update(username=username, password=password)
    old = os.umask(0o077)
    try:
        with open(path + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(current, fh)
        os.chmod(path + ".tmp", 0o600)
        os.replace(path + ".tmp", path)
    finally:
        os.umask(old)


def main():
    username = sys.stdin.readline().rstrip("\n")
    password = sys.stdin.readline().rstrip("\n")
    profile = yams_profile.load(os.environ.get("PROFILE_PATH", "/data/profile.json"))
    result = try_login(profile.url("qbittorrent"), username, password)
    if result != "wrong":
        save(username, password)
    print(result)
    return {"ok": 0, "unreachable": 3, "wrong": 1}[result]


if __name__ == "__main__":
    sys.exit(main())
