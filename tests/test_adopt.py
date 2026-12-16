"""Check-only mode for an existing YAMS (Path A): checks only read, Fix backs up first, Canopy-only actions are refused."""
import copy
import json

import pytest

import conftest
import server
import yams_profile
import test_http
from test_http import call, sign_in

fresh, port = test_http.fresh, test_http.port  # fixtures


class FakeApps:
    """Sonarr, Radarr and Prowlarr's APIs, enough for the checks, the fixes and their backups."""

    def __init__(self):
        self.calls = []
        self.clients = {"sonarr": [{"implementation": "QBittorrent", "enable": True}], "radarr": []}
        self.folders = {"sonarr": [{"path": "/data/tvshows"}], "radarr": [{"path": "/data/movies"}]}
        self.prowlarr_apps = [{"implementation": "Sonarr", "syncLevel": "fullSync"},
                              {"implementation": "Radarr", "syncLevel": "fullSync"}]
        self.backup_fails = None

    def __call__(self, method, url, body=None, headers=None, timeout=8):
        self.calls.append((method, url))
        kind = next(k for k in ("sonarr", "radarr", "prowlarr", "gluetun", "jellyfin", "bazarr", "flaresolverr", "qbittorrent", "lidarr", "seerr") if k in url)
        if url.endswith("/system/status") or url.endswith("/ping"):
            return 200, {}
        if url.endswith("/command") and method == "POST":
            return (500, None) if kind == self.backup_fails else (201, {"id": 7, "status": "queued"})
        if "/command/" in url:
            return 200, {"id": 7, "status": "completed"}
        if url.endswith("/downloadclient") and method == "GET":
            return 200, self.clients.get(kind, [])
        if url.endswith("/rootfolder") and method == "GET":
            return 200, self.folders.get(kind, [])
        if url.endswith("/applications") and method == "GET":
            return 200, self.prowlarr_apps
        if url.endswith("/downloadclient/schema"):
            return 200, [{"implementation": "QBittorrent", "fields": []}]
        if "/downloadclient" in url and method == "POST":
            self.clients[kind].append({"implementation": "QBittorrent", "enable": True})
            return 201, {}
        return 404, None

    def changes(self):
        return [c for c in self.calls if c[0] != "GET" and not c[1].endswith("/command")]


@pytest.fixture
def adopted(monkeypatch):
    data = copy.deepcopy(conftest.PROFILE)
    data["mode"] = "adopt"
    monkeypatch.setattr(server, "PROFILE", yams_profile.Profile(data))
    apps = FakeApps()
    monkeypatch.setattr(server, "http", apps)
    monkeypatch.setattr(server.time, "sleep", lambda s: None)
    return apps


def test_checks_only_read_and_name_whats_missing(adopted):
    checks = server.connection_checks()
    assert all(method == "GET" for method, _ in adopted.calls)
    bad = [c for c in checks if not c["ok"]]
    assert [c["id"] for c in bad] == ["radarr-client"]
    assert bad[0]["fix"] == "qbittorrent"
    assert server.headline(checks) == "Radarr isn't connected to qBittorrent."


def test_all_good_says_so(adopted):
    adopted.clients["radarr"] = [{"implementation": "QBittorrent", "enable": True}]
    assert server.headline(server.connection_checks()) == "Everything is running and connected."


def test_no_vpn_is_reported_with_what_to_do(adopted, monkeypatch):
    data = copy.deepcopy(server.PROFILE.data)
    data["services"]["qbittorrent"].pop("via")
    monkeypatch.setattr(server, "PROFILE", yams_profile.Profile(data))
    vpn = next(c for c in server.connection_checks() if c["id"] == "vpn-route")
    assert not vpn["ok"] and vpn["fix"] is None and "installer" in vpn["hint"]


def test_fix_backs_up_every_app_before_changing_anything(adopted):
    server.run_fix("all")
    first_change = next(i for i, c in enumerate(adopted.calls) if c[0] in ("POST", "PUT") and not c[1].endswith("/command"))
    backups = [i for i, c in enumerate(adopted.calls) if c == ("POST", c[1]) and c[1].endswith("/command")]
    assert len(backups) == 3 and max(backups) < first_change  # Sonarr, Radarr and Prowlarr, all before the fix
    state = server.fix_state["all"]
    assert state["ok"], state["message"]
    assert "Backed up" in state["message"]
    assert adopted.clients["radarr"]  # the fix added what the check found missing
    assert not [c for c in adopted.changes() if "sonarr" in c[1]]  # Sonarr already worked: left alone


def test_a_failed_backup_stops_the_fix_before_any_change(adopted):
    adopted.backup_fails = "radarr"
    server.run_fix("all")
    assert adopted.changes() == []
    state = server.fix_state["all"]
    assert not state["ok"] and state["message"].startswith("Stopped before changing anything")


def test_an_existing_root_folder_is_kept(adopted):
    adopted.folders["radarr"] = [{"path": "/data/films"}]
    assert server.ensure_root_folder("radarr")
    assert adopted.changes() == []


def test_canopy_only_actions_are_refused(adopted, port):  # noqa: F811
    cookie, csrf = sign_in(port)
    for path in ("/api/vpn", "/api/extras", "/api/backups/create", "/api/updates/apply", "/api/password"):
        status, body, _ = call(port, "POST", path, {}, cookie=cookie, csrf=csrf)
        assert status == 404, path
    assert adopted.changes() == []


def test_custom_containers_get_status_logs_restart_and_open_links(monkeypatch):
    import importlib
    data = copy.deepcopy(conftest.PROFILE)
    data.update(mode="adopt", custom=[{"container": "sabnzbd", "name": "sabnzbd", "published": 8080}])
    path = conftest.TMP + "/profile-custom.json"
    with open(path, "w") as fh:
        json.dump(data, fh)
    monkeypatch.setenv("PROFILE_PATH", path)
    fresh_server = importlib.reload(server)
    try:
        assert "sabnzbd" in fresh_server.RESTARTABLE and "sabnzbd" in fresh_server.LOG_SERVICES
        assert ("sabnzbd" in [s[0] for s in fresh_server.services_now()])
        assert fresh_server.published_link("sabnzbd") == ":8080/"
        assert "flaresolverr" not in [s[0] for s in fresh_server.SERVICES]  # not in this install
    finally:
        monkeypatch.setenv("PROFILE_PATH", conftest.PROFILE_PATH)
        importlib.reload(server)
