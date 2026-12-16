# How YAMS Dashboard is built

This is the build plan. Work through the phases in order; a phase is done only when its check passes.

## 1. What we are building

One installer, `install.sh`, and one container image, `ghcr.io/deepshah0308/yams-dashboard`, for amd64 and arm64.

The installer has two paths:

- **Path A, adopt.** YAMS is already installed. Add the dashboard and change nothing else.
- **Path B, fresh.** No YAMS yet. Set up the stack in YAMS's own layout, then let the dashboard connect everything.

Both paths end with the dashboard running on the home network, behind its own login.

```
install.sh
  ├─ detect YAMS ──► found ──► Path A: read settings ─► write profile ─► start dashboard (check-only)
  └─────────────────► none ──► Path B: ask 4 questions ─► write compose ─► start stack ─► start dashboard ─► first-run wiring
```

## 2. Where the code comes from

The dashboard already exists as the YAMS app in Canopy, an umbrelOS app store by the same author:
`https://github.com/Deepshah0308/canopy-umbrel-store/tree/main/canopy-yams/hooks/yams`

| Canopy file | Lines | What it does | Changes needed here |
| --- | --- | --- | --- |
| `dashboard/server.py` | ~2,000 | HTTP API, wiring, VPN, downloads, restarts | Load names, ports, URL bases and keys from a profile; add login |
| `dashboard/index.html` | ~1,150 | The whole UI | Login screen, check-only view, Emby/Plex status; bundle fonts locally |
| `dashboard/updater.py` | ~370 | Pull images, recreate containers | Stand down when Watchtower is running |
| `dashboard/backups.py` | ~440 | Backups, scheduled backups, restore | User-chosen backup folder; rename archives to `yams-backup-…` |
| `dashboard/extras.py` | ~380 | Lidarr, Seerr, Recyclarr, Unpackerr, Decluttarr | Container names from the profile |
| `setup/seed.py` | ~290 | First-run config files | Path B only |
| `vpn/`, `qbittorrent/` | small | VPN routing and kill switch | Check against YAMS's Gluetun setup before reusing |

Canopy is MIT-licensed and written by the same author, so this code can be brought in under GPL-3.0. Copy it in with a first commit that says where it came from, then change it.

The code uses only Python's standard library. Keep it that way: no pip dependencies.

## 3. Repository layout

```
install.sh                 the installer (bash, POSIX tools only)
dashboard/                 the app: server.py, index.html, updater.py, backups.py, extras.py
dashboard/fonts/           bundled web fonts (no Google Fonts requests)
templates/                 Path B compose file and .env template, YAMS layout, pinned images
Dockerfile                 python:3.12-alpine + dashboard/, runs as a non-root user where possible
tests/                     pytest: profile parsing, detection, login, wiring against fake APIs
.github/workflows/         build and push the multi-arch image; run tests on every push
docs/                      BUILD.md, UI.md
```

## 4. The profile

Everything that differs between installs lives in one file, `profile.json`, written by the installer and readable only by its owner (mode 600). The dashboard reads nothing else to find the stack.

```json
{
  "yams_dir": "/opt/yams",
  "media_dir": "/srv/media",
  "network": "yams_default",
  "media_server": "jellyfin",
  "services": {
    "sonarr":      {"container": "sonarr",      "port": 8989, "url_base": "", "api_key_from": "/opt/yams/config/sonarr/config.xml"},
    "radarr":      {"container": "radarr",      "port": 7878, "url_base": "", "api_key_from": "/opt/yams/config/radarr/config.xml"},
    "prowlarr":    {"container": "prowlarr",    "port": 9696, "url_base": "", "api_key_from": "/opt/yams/config/prowlarr/config.xml"},
    "qbittorrent": {"container": "qbittorrent", "port": 8081, "via": "gluetun"},
    "jellyfin":    {"container": "jellyfin",    "port": 8096}
  }
}
```

The values above are examples. The installer must read real ones from the running containers and config files, never assume them. API keys are read from their files at runtime and are not copied into the profile.

## 5. Path A: adopt an existing install

1. **Detect.** YAMS counts as installed when `/opt/yams/docker-compose.yaml` exists (or the folder given with `--yams-dir`), or when containers named `sonarr`, `radarr`, `qbittorrent` and `gluetun` are running. If several installs are found, list them and ask.
2. **Read.** For each service: container name, port and network from `docker inspect`; URL base and API key from `config.xml` (Bazarr: `config.yaml`); media folder and user IDs from YAMS's `.env`.
3. **Ask once** for the qBittorrent username and password (qBittorrent stores only a hash). Store them in a mode-600 file.
4. **Write** `profile.json`, then start the dashboard container on the YAMS Docker network, with the config folders mounted read-only and the Docker socket proxy.
5. **Check-only mode.** The dashboard opens showing what is connected and what is missing. Nothing is changed until the user clicks **Fix**, and Fix takes a backup first.

Path A must never edit the user's `docker-compose.yaml` or `.env`.

## 6. Path B: set up from scratch

1. **Check the machine:** Debian 12, Ubuntu 22.04/24.04 or Raspberry Pi OS 64-bit; amd64 or arm64; Docker present (offer to install it with Docker's official script); at least 10 GB free.
2. **Ask 4 questions:** media folder (default `/srv/media`), media server (Jellyfin, default), VPN (paste a WireGuard config now, or later in the dashboard), extras on or off.
3. **Write** `/opt/yams/docker-compose.yaml` and `.env` from `templates/`, matching YAMS's layout: the same container names, `/opt/yams/config/<app>` and `/srv/media/{tvshows,movies,music,books,downloads,blackhole}`. Images are pinned to tested versions with digests, not `latest`.
4. **Install the `yams` command** so YAMS's guides work. If it is copied from YAMS, it stays GPL-3.0 with its copyright notice.
5. **Start the stack and the dashboard.** The dashboard runs its first-run wiring: root folders, download clients, Prowlarr apps, Jellyfin libraries.
6. **Finish:** print the dashboard address and a one-time password. The password is printed once, never logged and never written in plain text.

Re-running `install.sh` on a machine where Path B already ran must be safe: it detects the install and switches to Path A.

## 7. Security requirements

These are not optional.

- **Login.** A random password from the installer, stored as a salted hash (`hashlib.scrypt`). Session cookie: `HttpOnly`, `SameSite=Strict`. Every request that changes something needs a valid session and a CSRF token. Lock out for 5 minutes after 5 failed logins.
- **Network.** Bind to the LAN address, never `0.0.0.0` on a machine with a public IP. Document that the port must never be forwarded.
- **Docker.** Use `tecnativa/docker-socket-proxy` and allow only containers (list, inspect, logs, restart, create, start, stop), images (pull) and networks (inspect). No `exec` unless a feature truly needs it.
- **Secrets.** Never print, log, commit or return in full: API keys, passwords, the WireGuard private key. The API returns them masked.
- **Backups before changes.** Fix, updates and restore take a backup first.

## 8. Phases

| Phase | Work | Check before moving on |
| --- | --- | --- |
| 1. Shared core | Port the Canopy code; add the profile loader, login and Dockerfile; build the multi-arch image | `pytest` passes; image runs on amd64 and arm64; login, CSRF and lockout have tests |
| 2. Path A | `install.sh` detection, reading settings, profile, check-only view, Fix with backup | On a stock YAMS install (Debian 12 VM and a Raspberry Pi), the dashboard shows the correct status and `git diff` of `/opt/yams` is empty afterwards |
| 3. Path B | Templates, questions, `yams` command, first-run wiring | A fresh Debian 12, Ubuntu 24.04 and Raspberry Pi OS install each come up with every app connected and the VPN check passing |
| 4. Release | Signed release with `install.sh` attached; docs; show the YAMS author | The install command in README works on a clean machine, copy-pasted exactly |

## 9. Testing

- **Unit tests** (pytest) for the profile, detection, login and wiring, with the *arr APIs faked.
- **Real installs** in throwaway virtual machines. For Path A, install YAMS with its own `install.sh` first.
- **arm64** on a Raspberry Pi, or with QEMU (`docker run --privileged --rm tonistiigi/binfmt --install arm64`).
- **Screenshots** of every screen at 1440×900 and 390×844 for review.

## 10. Releases

- Tag `vX.Y.Z`; the workflow builds and pushes the image with that tag and attaches `install.sh` to the GitHub release.
- `install.sh` pins the dashboard image by digest, so a release always installs what was tested.
- Keep a `CHANGELOG.md`, newest first, written for users.
