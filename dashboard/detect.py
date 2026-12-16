"""
Builds profile.json for an existing YAMS install (Path A, docs/BUILD.md section 5).

install.sh pipes `docker inspect` of every container into this, inside the dashboard image,
with YAMS's config folders mounted read-only at their real paths:

    docker inspect $(docker ps -aq) | python3 detect.py --yams-dir /opt/yams --out /data/profile.json

Names, ports, URL bases and networks come from the running containers and the apps' own
config files, never from YAMS's defaults. API keys stay in their files: the profile only
says where each one is. Prints what the dashboard container needs, one per line:
"network <name>" to join and "mount <dir>" to mount read-only.
"""
import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

import yams_profile

ARRS = ("sonarr", "radarr", "prowlarr", "lidarr")
WANTED = ARRS + ("bazarr", "qbittorrent", "gluetun", "flaresolverr") + yams_profile.MEDIA_SERVERS
REQUIRED = ("sonarr", "radarr", "qbittorrent")
FIXED_PORTS = {"jellyfin": 8096, "emby": 8096, "plex": 32400, "gluetun": 8000, "flaresolverr": 8191, "bazarr": 6767}
SKIP_NETWORKS = {"bridge", "host", "none"}


class DetectError(Exception):
    pass


def _name(info):
    return (info.get("Name") or "").lstrip("/")


def find_services(containers, yams_dir):
    """{service: inspect data}: compose's service label within this install first, then container names."""
    found = {}
    for info in containers:
        labels = (info.get("Config") or {}).get("Labels") or {}
        service = labels.get("com.docker.compose.service")
        if service in WANTED and labels.get("com.docker.compose.project.working_dir", "").rstrip("/") == yams_dir.rstrip("/"):
            found[service] = info
    for info in containers:
        if _name(info) in WANTED and _name(info) not in found:
            found[_name(info)] = info
    return found


def find_custom(containers, yams_dir, found, networks):
    """The user's own containers: the rest of the YAMS compose project (docker-compose.custom.yaml),
    plus anything on YAMS's networks or inside another YAMS container's network (a second
    Sonarr for anime, SABnzbd behind gluetun). The dashboard shows them; it never rewires them."""
    core_ids = {info.get("Id") for info in found.values()}
    core_names = {_name(info) for info in found.values()}
    custom = []
    for info in containers:
        name = _name(info)
        if info.get("Id") in core_ids or name.startswith("yams-dashboard") or not yams_profile._NAME.match(name):
            continue
        labels = (info.get("Config") or {}).get("Labels") or {}
        in_project = labels.get("com.docker.compose.project.working_dir", "").rstrip("/") == yams_dir.rstrip("/") or any(
            f.startswith(yams_dir.rstrip("/") + "/") for f in labels.get("com.docker.compose.project.config_files", "").split(","))
        nets = (info.get("NetworkSettings") or {}).get("Networks") or {}
        mode = (info.get("HostConfig") or {}).get("NetworkMode") or ""
        shares = mode.split(":", 1)[1] if mode.startswith("container:") else None
        if not (in_project or any(n in networks for n in nets) or shares in core_ids or shares in core_names):
            continue
        image = ((info.get("Config") or {}).get("Image") or "").split("@")[0]
        entry = {"container": name, "name": labels.get("com.docker.compose.service") or name,
                 "what": f"Your own container, running {image.rsplit('/', 1)[-1]}" if image else "Your own container"}
        for bindings in ((info.get("NetworkSettings") or {}).get("Ports") or {}).values():
            ports = [b.get("HostPort") for b in bindings or [] if (b.get("HostPort") or "").isdigit()]
            if ports:
                entry["published"] = int(ports[0])
                break
        custom.append(entry)
    return sorted(custom, key=lambda c: c["name"])


def config_dir(info):
    for m in info.get("Mounts") or []:
        if m.get("Destination") == "/config":
            return m.get("Source")
    return None


def _read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return None


def arr_settings(path):
    """(port, url_base) from an *arr's config.xml, or (None, "") when it can't be read."""
    text = _read(path)
    if text is None:
        return None, ""
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return None, ""
    port = (root.findtext("Port") or "").strip()
    base = (root.findtext("UrlBase") or "").strip().rstrip("/")
    if base and not base.startswith("/"):
        base = "/" + base
    return (int(port) if port.isdigit() else None), base


def bazarr_base(path):
    text = _read(path) or ""
    match = re.search(r"^\s+base_url:\s*['\"]?(/[A-Za-z0-9._~/-]*)?['\"]?\s*$", text, re.M)
    return ((match.group(1) or "") if match else "").rstrip("/")


def env_value(info, key):
    for item in (info.get("Config") or {}).get("Env") or []:
        if item.startswith(key + "="):
            return item.split("=", 1)[1]
    return None


def build(containers, yams_dir, media_dir=None, media_server=None):
    """Returns (profile dict, networks to join, folders to mount)."""
    found = find_services(containers, yams_dir)
    missing = [s for s in REQUIRED if s not in found]
    if missing:
        raise DetectError(f"Couldn't find {', '.join(missing)} among the running containers. Start YAMS with `yams start`, then run this again.")
    by_id = {info.get("Id"): service for service, info in found.items()}
    by_name = {_name(info): service for service, info in found.items()}

    services, networks, mounts = {}, [], []
    for service, info in sorted(found.items()):
        entry = {"container": _name(info)}
        cfg = config_dir(info)
        port, base = None, ""
        if service in ARRS and cfg:
            entry["api_key_from"] = os.path.join(cfg, "config.xml")
            port, base = arr_settings(entry["api_key_from"])
        elif service == "bazarr" and cfg:
            entry["api_key_from"] = os.path.join(cfg, "config", "config.yaml")
            base = bazarr_base(entry["api_key_from"])
        elif service == "qbittorrent":
            webui = env_value(info, "WEBUI_PORT")
            port = int(webui) if webui and webui.isdigit() else 8080  # linuxserver's default
        entry["port"] = port or FIXED_PORTS.get(service) or yams_profile.DEFAULT_PORTS.get(service, 80)
        if base:
            entry["url_base"] = base
        if "api_key_from" in entry:
            mounts.append(os.path.dirname(entry["api_key_from"]))

        mode = (info.get("HostConfig") or {}).get("NetworkMode") or ""
        if mode.startswith("container:"):
            target = mode.split(":", 1)[1]
            via = by_id.get(target) or by_name.get(target)
            if via:
                entry["via"] = via
        elif mode == "host":
            entry["host_network"] = True
        for net in ((info.get("NetworkSettings") or {}).get("Networks") or {}):
            if net not in SKIP_NETWORKS and net not in networks:
                networks.append(net)
        services[service] = entry

    for service, entry in services.items():
        # The host port its web page is published on, for the dashboard's Open links.
        owner = found[entry.get("via", service)]
        bindings = ((owner.get("NetworkSettings") or {}).get("Ports") or {}).get(f"{entry['port']}/tcp") or []
        host_ports = [b.get("HostPort") for b in bindings if (b.get("HostPort") or "").isdigit()]
        if host_ports:
            entry["published"] = int(host_ports[0])
        elif entry.get("host_network"):
            entry["published"] = entry["port"]

    custom = find_custom(containers, yams_dir, found, networks)
    if not networks:
        raise DetectError("YAMS's containers aren't on a Docker network the dashboard can join.")
    if not media_dir:
        data = [m.get("Source") for m in found["sonarr"].get("Mounts") or [] if m.get("Destination") == "/data"]
        media_dir = data[0] if data else "/srv/media"
    present = [s for s in yams_profile.MEDIA_SERVERS if s in found]
    if media_server not in present:
        media_server = present[0] if present else "jellyfin"
    sonarr_nets = [n for n in ((found["sonarr"].get("NetworkSettings") or {}).get("Networks") or {}) if n in networks]
    primary = sonarr_nets[0] if sonarr_nets else networks[0]
    profile = {
        "mode": "adopt",
        "yams_dir": yams_dir.rstrip("/") or "/",
        "media_dir": media_dir.rstrip("/") or "/",
        "network": primary,
        "networks": [n for n in networks if n != primary],
        "media_server": media_server,
        "services": services,
        "custom": custom,
    }
    yams_profile.Profile(profile)  # refuse to write anything the dashboard would reject
    return profile, networks, sorted(set(mounts))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("--yams-dir", required=True)
    ap.add_argument("--media-dir")
    ap.add_argument("--media-server")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        containers = json.load(sys.stdin)
        profile, networks, mounts = build(containers, args.yams_dir, args.media_dir, args.media_server)
    except (ValueError, DetectError, yams_profile.ProfileError) as err:
        print(f"error {err}", flush=True)
        return 2
    old = os.umask(0o077)
    try:
        tmp = args.out + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(profile, fh, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, args.out)
    finally:
        os.umask(old)
    for net in networks:
        print(f"network {net}")
    for path in mounts:
        print(f"mount {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
