"""The real request handler on a local port: login, CSRF, lockout and what's reachable without a session."""
import http.client
import json
import threading
from http.server import ThreadingHTTPServer

import pytest
from secrets import token_urlsafe

import auth
import server

PASSWORD = token_urlsafe(16)  # made per run so secret scanners never see a literal


@pytest.fixture(scope="module")
def port():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd.server_address[1]
    httpd.shutdown()


@pytest.fixture(autouse=True)
def fresh():
    auth._reset_for_tests()
    auth.set_password(PASSWORD)
    yield
    auth._reset_for_tests()


def call(port, method, path, body=None, cookie=None, csrf=None, dashboard=True, extra=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {}
    if dashboard:
        headers["X-Yams-Request"] = "1"
    if cookie:
        headers["Cookie"] = f"yams_session={cookie}"
    if csrf:
        headers["X-CSRF-Token"] = csrf
    headers.update(extra or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    conn.request(method, path, body=data, headers=headers)
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = raw
    return resp.status, parsed, resp


def sign_in(port):
    status, body, resp = call(port, "POST", "/api/login", {"password": PASSWORD})
    assert status == 200
    token = auth.cookie_token(resp.getheader("Set-Cookie"))
    return token, body["csrf"]


def test_page_and_fonts_load_without_signing_in_and_nothing_external(port):
    status, page, resp = call(port, "GET", "/")
    assert status == 200
    html = page.decode()
    assert "fonts.googleapis" not in html and "fonts.gstatic" not in html
    assert "default-src 'self'" in resp.getheader("Content-Security-Policy")
    assert resp.getheader("X-Frame-Options") == "DENY"
    for font in ("atkinson-hyperlegible-400", "atkinson-hyperlegible-700", "bricolage-grotesque"):
        assert f"fonts/{font}.woff2" in html
        status, data, resp = call(port, "GET", f"/fonts/{font}.woff2")
        assert status == 200 and resp.getheader("Content-Type") == "font/woff2" and data[:4] == b"wOF2"


@pytest.mark.parametrize("path", ["/fonts/../server.py", "/fonts/%2e%2e/server.py", "/fonts/OFL-BricolageGrotesque.txt",
                                  "/fonts/missing.woff2"])
def test_fonts_route_serves_only_bundled_fonts(port, path):
    assert call(port, "GET", path)[0] == 404


@pytest.mark.parametrize("path", ["/api/status", "/api/logs?service=sonarr", "/api/updates",
                                  "/api/backups/download?name=x.tar.gz", "/widgets/stats"])
def test_api_needs_a_session(port, path):
    status, body, _ = call(port, "GET", path)
    assert status == 401


def test_session_endpoint_says_whether_a_password_exists(port, tmp_path, monkeypatch):
    status, body, _ = call(port, "GET", "/api/session")
    assert status == 401 and body["has_password"] is True
    monkeypatch.setattr(auth, "AUTH_PATH", str(tmp_path / "none.json"))
    assert call(port, "GET", "/api/session")[1]["has_password"] is False


def test_login_sets_a_strict_httponly_cookie_and_returns_csrf(port):
    status, body, resp = call(port, "POST", "/api/login", {"password": PASSWORD})
    assert status == 200 and body["csrf"]
    cookie = resp.getheader("Set-Cookie")
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    token = auth.cookie_token(cookie)
    status, body, _ = call(port, "GET", "/api/session", cookie=token)
    assert status == 200 and body["csrf"]
    assert PASSWORD not in json.dumps(body)


def test_login_from_another_site_is_refused(port):
    assert call(port, "POST", "/api/login", {"password": PASSWORD}, dashboard=False)[0] == 403
    assert call(port, "POST", "/api/login", {"password": PASSWORD},
                extra={"Sec-Fetch-Site": "cross-site"})[0] == 403


def test_changes_need_a_session_and_the_csrf_token(port):
    token, csrf = sign_in(port)
    # no session
    assert call(port, "POST", "/api/restart", {"service": "nope"}, csrf=csrf)[0] == 401
    # session but no / wrong token
    assert call(port, "POST", "/api/restart", {"service": "nope"}, cookie=token)[0] == 403
    assert call(port, "POST", "/api/restart", {"service": "nope"}, cookie=token, csrf="x" * 43)[0] == 403
    # another session's token doesn't work either
    other_token, other_csrf = sign_in(port)
    assert call(port, "POST", "/api/restart", {"service": "nope"}, cookie=token, csrf=other_csrf)[0] == 403
    # with both, the request reaches the handler (which rejects the unknown app)
    status, body, _ = call(port, "POST", "/api/restart", {"service": "nope"}, cookie=token, csrf=csrf)
    assert status == 400 and "restarted" in body["error"]


def test_signed_in_reads_work(port):
    token, _ = sign_in(port)
    status, body, _ = call(port, "GET", "/api/logs?service=nope", cookie=token)
    assert status == 400 and body["error"] == "Unknown app."


def test_logout_ends_the_session(port):
    token, csrf = sign_in(port)
    status, _, resp = call(port, "POST", "/api/logout", {}, cookie=token, csrf=csrf)
    assert status == 200 and "Max-Age=0" in resp.getheader("Set-Cookie")
    assert call(port, "GET", "/api/session", cookie=token)[0] == 401


def test_five_wrong_passwords_pause_logins(port):
    for left in (4, 3, 2, 1):
        status, body, _ = call(port, "POST", "/api/login", {"password": "nope"})
        assert status == 401 and f"{left} tr" in body["error"]
    status, body, _ = call(port, "POST", "/api/login", {"password": "nope"})
    assert "paused for 5 minutes" in body["error"]
    status, body, _ = call(port, "POST", "/api/login", {"password": PASSWORD})
    assert status == 401 and "Try again in 5 minutes" in body["error"]


def test_malformed_login_body(port):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("POST", "/api/login", body=b"[1,2]", headers={"X-Yams-Request": "1", "Content-Type": "application/json"})
    assert conn.getresponse().status == 400


def test_status_never_returns_the_password(monkeypatch):
    # gather_status talks to every app; only the shape of the login block matters here.
    app_password = token_urlsafe(16)
    monkeypatch.setattr(server, "secrets", lambda: {"username": "yams", "password": app_password})
    monkeypatch.setattr(server, "http", lambda *a, **k: (0, None))
    monkeypatch.setattr(server, "docker_available", lambda: False)
    data = server.gather_status()
    assert app_password not in json.dumps(data)
    assert data["login"] == {"username": "yams"}


def test_secrets_come_from_the_profiles_key_files():
    s = server.secrets()
    assert s["sonarr_key"] == "a" * 32 and s["radarr_key"] == "b" * 32


def test_urls_come_from_the_profile():
    assert server.RADARR == "http://radarr:7878/radarr"
    assert server.QBIT == "http://gluetun:8081"
    assert server.host("sonarr") == "sonarr"
