"""Every test runs against a throwaway install: a profile, config files and state in a temp folder."""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "dashboard"))

TMP = tempfile.mkdtemp(prefix="yams-test-")
CONFIG = os.path.join(TMP, "config")
for app in ("sonarr", "radarr", "prowlarr", "bazarr"):
    os.makedirs(os.path.join(CONFIG, app, "config") if app == "bazarr" else os.path.join(CONFIG, app))
for app, key in (("sonarr", "a" * 32), ("radarr", "b" * 32), ("prowlarr", "c" * 32)):
    with open(os.path.join(CONFIG, app, "config.xml"), "w") as fh:
        fh.write(f"<Config>\n  <Port>1</Port>\n  <ApiKey>{key}</ApiKey>\n</Config>\n")
with open(os.path.join(CONFIG, "bazarr", "config", "config.yaml"), "w") as fh:
    fh.write("general:\n  port: 6767\nauth:\n  apikey: " + "d" * 32 + "\n  type: null\n")

PROFILE = {
    "yams_dir": TMP,
    "media_dir": "/srv/media",
    "network": "yams_default",
    "media_server": "jellyfin",
    "services": {
        "sonarr": {"container": "sonarr", "port": 8989, "url_base": "",
                   "api_key_from": os.path.join(CONFIG, "sonarr", "config.xml")},
        "radarr": {"container": "radarr", "port": 7878, "url_base": "/radarr",
                   "api_key_from": os.path.join(CONFIG, "radarr", "config.xml")},
        "prowlarr": {"container": "prowlarr", "port": 9696, "url_base": "",
                     "api_key_from": os.path.join(CONFIG, "prowlarr", "config.xml")},
        "bazarr": {"container": "bazarr", "port": 6767,
                   "api_key_from": os.path.join(CONFIG, "bazarr", "config", "config.yaml")},
        "gluetun": {"container": "gluetun", "port": 8000},
        "qbittorrent": {"container": "qbittorrent", "port": 8081, "via": "gluetun"},
        "jellyfin": {"container": "jellyfin", "port": 8096},
    },
}
PROFILE_PATH = os.path.join(TMP, "profile.json")
with open(PROFILE_PATH, "w") as fh:
    json.dump(PROFILE, fh)

os.environ.update(
    PROFILE_PATH=PROFILE_PATH,
    DATA_DIR=TMP,
    STATE_DIR=os.path.join(TMP, "state"),
    AUTH_PATH=os.path.join(TMP, "state", "auth.json"),
    BACKUP_DIR=os.path.join(TMP, "backups"),
    DOCKER_SOCK=os.path.join(TMP, "no-docker.sock"),
)
os.makedirs(os.path.join(TMP, "state"), exist_ok=True)
