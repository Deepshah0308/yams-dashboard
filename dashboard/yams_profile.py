"""
Reads profile.json: everything that differs between YAMS installs (docs/BUILD.md section 4).

The installer writes the profile; the dashboard reads nothing else to find the stack.
API keys are not in the profile: it says which file holds each one, and the key is read
from that file when it's needed, so a changed key is picked up without a restart.
"""
import json
import re
import xml.etree.ElementTree as ET

# Used for apps the profile doesn't list (YAMS's own container names and ports).
DEFAULT_PORTS = {
    "sonarr": 8989, "radarr": 7878, "prowlarr": 9696, "bazarr": 6767, "lidarr": 8686,
    "qbittorrent": 8081, "jellyfin": 8096, "emby": 8096, "plex": 32400, "seerr": 5055,
    "gluetun": 8000, "flaresolverr": 8191,
}
MEDIA_SERVERS = ("jellyfin", "emby", "plex")
# adopt: an existing YAMS install (Path A), changed only when the user clicks Fix.
# fresh: a stack this project set up (Path B), wired automatically on first run.
MODES = ("adopt", "fresh")
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")  # Docker container/network names
_BASE = re.compile(r"^(/[A-Za-z0-9._~-]+)*$")  # "" or "/sonarr" style URL bases


class ProfileError(ValueError):
    pass


def _check(cond, message):
    if not cond:
        raise ProfileError(message)


class Profile:
    def __init__(self, data):
        _check(isinstance(data, dict), "The profile must be a JSON object.")
        for field in ("yams_dir", "media_dir"):
            _check(isinstance(data.get(field), str) and data[field].startswith("/"),
                   f"The profile's {field} must be an absolute path.")
        _check(isinstance(data.get("network"), str) and _NAME.match(data["network"]),
               "The profile's network isn't a valid Docker network name.")
        _check(data.get("media_server") in MEDIA_SERVERS,
               f"The profile's media_server must be one of {', '.join(MEDIA_SERVERS)}.")
        _check(data.get("mode", "fresh") in MODES, f"The profile's mode must be one of {', '.join(MODES)}.")
        networks = data.get("networks", [])
        _check(isinstance(networks, list) and all(isinstance(n, str) and _NAME.match(n) for n in networks),
               "The profile's networks must be a list of Docker network names.")
        custom = data.get("custom", [])
        # custom: the user's own containers (docker-compose.custom.yaml and friends): shown, logged and
        # restarted, never rewired. {"container": name, "name": label, "what": text, "published": port}
        _check(isinstance(custom, list) and all(isinstance(c, dict) and isinstance(c.get("container"), str)
                                                 and _NAME.match(c["container"]) for c in custom),
               "The profile's custom containers must each have a valid container name.")
        for c in custom:
            pub = c.get("published")
            _check(pub is None or (isinstance(pub, int) and not isinstance(pub, bool) and 0 < pub < 65536),
                   f"{c['container']}: published must be a port number.")
        services = data.get("services")
        _check(isinstance(services, dict), "The profile has no services.")
        for name, svc in services.items():
            _check(isinstance(svc, dict), f"{name}: must be an object.")
            _check(isinstance(svc.get("container"), str) and _NAME.match(svc["container"]),
                   f"{name}: container isn't a valid Docker container name.")
            port = svc.get("port")
            _check(isinstance(port, int) and not isinstance(port, bool) and 0 < port < 65536,
                   f"{name}: port must be a number from 1 to 65535.")
            _check(isinstance(svc.get("url_base", ""), str) and _BASE.match(svc.get("url_base", "")),
                   f"{name}: url_base must be empty or look like /{name}.")
            key_from = svc.get("api_key_from")
            _check(key_from is None or (isinstance(key_from, str) and key_from.startswith("/")),
                   f"{name}: api_key_from must be an absolute path.")
            via = svc.get("via")
            # via names the service whose network this one shares (qBittorrent behind gluetun).
            _check(via is None or (isinstance(via, str) and _NAME.match(via)), f"{name}: via isn't a valid service name.")
        self.data = data
        self.services = services

    @property
    def media_server(self):
        return self.data["media_server"]

    @property
    def custom(self):
        return self.data.get("custom", [])

    @property
    def mode(self):
        return self.data.get("mode", "fresh")

    @property
    def adopted(self):
        return self.mode == "adopt"

    def container(self, service):
        return self.services.get(service, {}).get("container", service)

    def port(self, service):
        return self.services.get(service, {}).get("port", DEFAULT_PORTS.get(service, 80))

    def address(self, service):
        """The host to reach a service at: qBittorrent behind gluetun answers on gluetun's name."""
        svc = self.services.get(service, {})
        if svc.get("host_network"):
            return "host.docker.internal"  # Plex on the host's network; install.sh maps this name to the host
        return self.container(svc.get("via") or service)

    def url_base(self, service):
        return self.services.get(service, {}).get("url_base", "")

    def url(self, service):
        return f"http://{self.address(service)}:{self.port(service)}{self.url_base(service)}"

    def api_key(self, service):
        """The service's API key, read from its config file now. "" when it can't be read."""
        path = self.services.get(service, {}).get("api_key_from")
        if not path:
            return ""
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            return ""
        return read_api_key(text, path)

    def api_keys(self):
        """{"sonarr_key": "...", ...} for every service with a readable key, the names the rest of the code uses."""
        keys = {}
        for service in self.services:
            key = self.api_key(service)
            if key:
                keys[f"{service}_key"] = key
        return keys


def read_api_key(text, path=""):
    """config.xml (Sonarr, Radarr, Prowlarr, Lidarr) or config.yaml (Bazarr)."""
    if path.endswith((".yaml", ".yml")):
        # Bazarr keeps it as `apikey: ...` in its auth section; a full YAML parser isn't worth a dependency.
        match = re.search(r"^\s+apikey:\s*['\"]?([A-Za-z0-9]+)['\"]?\s*$", text, re.M)
        return match.group(1) if match else ""
    try:
        node = ET.fromstring(text).find("ApiKey")
    except ET.ParseError:
        return ""
    return (node.text or "").strip() if node is not None else ""


def load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        raise ProfileError(f"No profile at {path}. Run install.sh to create one.") from None
    except (OSError, ValueError) as err:
        raise ProfileError(f"Couldn't read the profile at {path}: {err}") from None
    return Profile(data)
