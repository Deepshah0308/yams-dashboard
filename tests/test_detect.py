"""detect.py against `docker inspect` output shaped like a stock YAMS install (its docker-compose.example.yaml)."""
import io
import json
import os
import stat

import pytest

import detect
import yams_profile


def container(name, cid, networks, port=None, host_port=None, config=None, env=(), mode="", service=None, yams_dir="/opt/yams"):
    mounts = [{"Source": "/srv/media", "Destination": "/data"}]
    if config:
        mounts.append({"Source": config, "Destination": "/config"})
    return {
        "Id": cid, "Name": "/" + name,
        "Config": {"Env": list(env), "Labels": {"com.docker.compose.service": service or name,
                                                "com.docker.compose.project.working_dir": yams_dir}},
        "HostConfig": {"NetworkMode": mode},
        "Mounts": mounts,
        "NetworkSettings": {"Networks": {n: {} for n in networks},
                            "Ports": {f"{port}/tcp": [{"HostIp": "0.0.0.0", "HostPort": str(host_port)}]} if host_port else {}},
    }


@pytest.fixture
def yams(tmp_path):
    def cfg(app, port, base=""):
        d = tmp_path / "config" / app
        d.mkdir(parents=True)
        (d / "config.xml").write_text(f"<Config><Port>{port}</Port><UrlBase>{base}</UrlBase><ApiKey>{'k' * 32}</ApiKey></Config>")
        return str(d)
    bazarr = tmp_path / "config" / "bazarr" / "config"
    bazarr.mkdir(parents=True)
    (bazarr / "config.yaml").write_text("general:\n  base_url: '/subs'\n  port: 6767\nauth:\n  apikey: " + "z" * 32 + "\n")
    return [
        container("jellyfin", "j1", ["yams_default"], 8096, 8096),
        container("gluetun", "g1", ["yams_network"], 8081, 8081, env=["VPN_SERVICE_PROVIDER=protonvpn"]),
        container("qbittorrent", "q1", [], env=["WEBUI_PORT=8081", "PUID=1000"], mode="container:g1"),
        container("sonarr", "s1", ["yams_network"], 8989, 8989, config=cfg("sonarr", 8989)),
        container("radarr", "r1", ["yams_network"], 7878, 7878, config=cfg("radarr", 7878, "radarr")),
        container("prowlarr", "p1", ["yams_network"], 9696, 9696, config=cfg("prowlarr", 9696)),
        container("bazarr", "b1", ["yams_network"], 6767, 6767, config=str(tmp_path / "config" / "bazarr")),
        container("portainer", "x1", ["yams_network"]),
        container("unrelated-sonarr", "u1", ["other"], service="sonarr", yams_dir="/somewhere/else"),
    ]


def test_reads_a_stock_yams_install(yams, tmp_path):
    profile, networks, mounts = detect.build(yams, "/opt/yams", "/srv/media", "jellyfin")
    p = yams_profile.Profile(profile)
    assert p.adopted and p.media_server == "jellyfin"
    assert profile["network"] == "yams_network" and profile["networks"] == ["yams_default"]
    assert set(networks) == {"yams_network", "yams_default"}
    s = profile["services"]
    assert s["qbittorrent"] == {"container": "qbittorrent", "port": 8081, "via": "gluetun", "published": 8081}
    assert p.url("qbittorrent") == "http://gluetun:8081"
    assert p.url("radarr") == "http://radarr:7878/radarr"  # UrlBase from config.xml, slash added
    assert p.url("bazarr") == "http://bazarr:6767/subs"
    assert s["sonarr"]["published"] == 8989
    assert p.api_key("sonarr") == "k" * 32 and p.api_key("bazarr") == "z" * 32
    assert str(tmp_path / "config" / "sonarr") in mounts
    assert str(tmp_path / "config" / "bazarr" / "config") in mounts
    assert "portainer" not in s  # only the apps the dashboard uses


def test_ports_come_from_the_apps_not_defaults(yams, tmp_path):
    (tmp_path / "config" / "sonarr" / "config.xml").write_text("<Config><Port>9999</Port><ApiKey>x</ApiKey></Config>")
    profile, _, _ = detect.build(yams, "/opt/yams")
    assert profile["services"]["sonarr"]["port"] == 9999


def test_renamed_containers_are_found_by_their_compose_service(yams):
    for c in yams:
        if c["Name"] == "/sonarr":
            c["Name"] = "/tv"
    profile, _, _ = detect.build(yams, "/opt/yams")
    assert profile["services"]["sonarr"]["container"] == "tv"


def test_without_a_vpn_qbittorrent_is_reached_directly(yams):
    qb = next(c for c in yams if c["Name"] == "/qbittorrent")
    qb["HostConfig"]["NetworkMode"] = "yams_default"
    qb["NetworkSettings"]["Networks"] = {"yams_default": {}}
    profile, _, _ = detect.build(yams, "/opt/yams")
    assert "via" not in profile["services"]["qbittorrent"]


def test_plex_on_the_host_network_is_reached_through_the_host(yams):
    yams[0] = container("plex", "pl1", [], mode="host")
    profile, _, _ = detect.build(yams, "/opt/yams", media_server="plex")
    p = yams_profile.Profile(profile)
    assert p.media_server == "plex" and p.url("plex") == "http://host.docker.internal:32400"


def test_a_missing_core_app_is_an_error(yams):
    yams = [c for c in yams if c["Name"] != "/radarr"]
    with pytest.raises(detect.DetectError, match="radarr"):
        detect.build(yams, "/opt/yams")


def test_main_writes_a_private_profile_and_prints_networks_and_mounts(yams, tmp_path, monkeypatch, capsys):
    out = tmp_path / "profile.json"
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(yams)))
    assert detect.main(["--yams-dir", "/opt/yams", "--out", str(out)]) == 0
    assert stat.S_IMODE(os.stat(out).st_mode) == 0o600
    lines = capsys.readouterr().out.splitlines()
    assert "network yams_network" in lines and any(line.startswith("mount ") for line in lines)
    assert "k" * 32 not in out.read_text()  # keys stay in the apps' files


def test_main_reports_problems_without_writing(tmp_path, monkeypatch, capsys):
    out = tmp_path / "profile.json"
    monkeypatch.setattr("sys.stdin", io.StringIO("[]"))
    assert detect.main(["--yams-dir", "/opt/yams", "--out", str(out)]) == 2
    assert capsys.readouterr().out.startswith("error ")
    assert not out.exists()


def test_custom_containers_are_listed_for_advanced_setups(yams):
    yams.append(container("sabnzbd", "sab1", [], mode="container:g1", service="sabnzbd"))  # behind the VPN
    yams.append(container("sonarr-anime", "sa1", ["yams_network"], 8989, 8990, service="sonarr-anime"))
    yams.append(container("tdarr", "t1", ["media"], 8265, 8265, yams_dir="/elsewhere"))  # another project, own network
    yams.append(container("yams-dashboard", "d1", ["yams_network"], 8000, 8790))
    profile, _, _ = detect.build(yams, "/opt/yams")
    custom = {c["container"]: c for c in profile["custom"]}
    assert set(custom) == {"sabnzbd", "sonarr-anime", "portainer"}  # tdarr isn't part of YAMS; the dashboard isn't custom
    assert custom["sonarr-anime"]["published"] == 8990
    assert "sonarr-anime" not in profile["services"] and profile["services"]["sonarr"]["container"] == "sonarr"
    p = yams_profile.Profile(profile)
    assert [c["container"] for c in p.custom] == ["portainer", "sabnzbd", "sonarr-anime"]
