import copy
import json

import pytest

import conftest
import yams_profile


def write(tmp_path, data):
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(data))
    return str(path)


def test_reads_names_ports_and_url_bases():
    p = yams_profile.load(conftest.PROFILE_PATH)
    assert p.media_server == "jellyfin"
    assert p.url("sonarr") == "http://sonarr:8989"
    assert p.url("radarr") == "http://radarr:7878/radarr"
    assert p.container("qbittorrent") == "qbittorrent"
    # qBittorrent shares gluetun's network, so it is reached at gluetun's name
    assert p.address("qbittorrent") == "gluetun"
    assert p.url("qbittorrent") == "http://gluetun:8081"


def test_via_a_service_the_profile_does_not_list(tmp_path):
    data = copy.deepcopy(conftest.PROFILE)
    del data["services"]["gluetun"]  # as in the BUILD.md example
    assert yams_profile.load(write(tmp_path, data)).url("qbittorrent") == "http://gluetun:8081"


def test_apps_not_in_the_profile_fall_back_to_yams_defaults():
    p = yams_profile.load(conftest.PROFILE_PATH)
    assert p.url("lidarr") == "http://lidarr:8686"
    assert p.url("flaresolverr") == "http://flaresolverr:8191"


def test_api_keys_are_read_from_the_apps_own_files():
    p = yams_profile.load(conftest.PROFILE_PATH)
    keys = p.api_keys()
    assert keys["sonarr_key"] == "a" * 32
    assert keys["prowlarr_key"] == "c" * 32
    assert keys["bazarr_key"] == "d" * 32
    assert "jellyfin_key" not in keys
    assert "api_key" not in json.dumps(p.data).lower().replace("api_key_from", "")


def test_a_changed_key_is_picked_up_without_reloading(tmp_path):
    xml = tmp_path / "config.xml"
    xml.write_text("<Config><ApiKey>first</ApiKey></Config>")
    data = copy.deepcopy(conftest.PROFILE)
    data["services"]["sonarr"]["api_key_from"] = str(xml)
    p = yams_profile.load(write(tmp_path, data))
    assert p.api_key("sonarr") == "first"
    xml.write_text("<Config><ApiKey>second</ApiKey></Config>")
    assert p.api_key("sonarr") == "second"


def test_unreadable_key_file_gives_an_empty_key(tmp_path):
    data = copy.deepcopy(conftest.PROFILE)
    data["services"]["sonarr"]["api_key_from"] = str(tmp_path / "missing.xml")
    assert yams_profile.load(write(tmp_path, data)).api_key("sonarr") == ""
    assert yams_profile.read_api_key("<not xml") == ""


def test_missing_profile_says_what_to_do(tmp_path):
    with pytest.raises(yams_profile.ProfileError, match="install.sh"):
        yams_profile.load(str(tmp_path / "nope.json"))


def test_broken_json_is_refused(tmp_path):
    path = tmp_path / "profile.json"
    path.write_text("{")
    with pytest.raises(yams_profile.ProfileError):
        yams_profile.load(str(path))


@pytest.mark.parametrize("change", [
    lambda d: d["services"]["sonarr"].update(port=0),
    lambda d: d["services"]["sonarr"].update(port="8989"),
    lambda d: d["services"]["sonarr"].update(port=True),
    lambda d: d["services"]["sonarr"].update(container="sonarr; rm -rf /"),
    lambda d: d["services"]["sonarr"].update(url_base="sonarr"),
    lambda d: d["services"]["sonarr"].update(url_base="/../x?y"),
    lambda d: d["services"]["sonarr"].update(api_key_from="relative/config.xml"),
    lambda d: d["services"]["qbittorrent"].update(via="vpn net"),
    lambda d: d.update(media_server="kodi"),
    lambda d: d.update(network="bad network"),
    lambda d: d.update(yams_dir="opt/yams"),
    lambda d: d.pop("services"),
])
def test_bad_values_are_refused(tmp_path, change):
    data = copy.deepcopy(conftest.PROFILE)
    change(data)
    with pytest.raises(yams_profile.ProfileError):
        yams_profile.load(write(tmp_path, data))


def test_mode_defaults_to_fresh_and_accepts_adopt(tmp_path):
    assert not yams_profile.load(conftest.PROFILE_PATH).adopted
    data = copy.deepcopy(conftest.PROFILE)
    data.update(mode="adopt", networks=["yams_network", "yams_default"])
    assert yams_profile.load(write(tmp_path, data)).adopted


@pytest.mark.parametrize("field,value", [("mode", "takeover"), ("networks", ["bad name"]), ("networks", "yams_network")])
def test_bad_mode_or_networks_are_refused(tmp_path, field, value):
    data = copy.deepcopy(conftest.PROFILE)
    data[field] = value
    with pytest.raises(yams_profile.ProfileError):
        yams_profile.load(write(tmp_path, data))
