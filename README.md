# YAMS Dashboard

A web dashboard for [YAMS](https://yams.media), the self-hosted media server stack for Linux. It shows whether everything is running and connected, and fixes what isn't, without touching a config file.

> **Unofficial.** YAMS Dashboard is a community project. It is not made, endorsed or supported by the YAMS project or its author. See [DISCLAIMER.md](DISCLAIMER.md).

> **Status: in development.** Nothing here is ready to install yet. The plan is in [docs/BUILD.md](docs/BUILD.md).

## What it will do

- **Works with the YAMS you already have.** It finds an existing install (usually `/opt/yams`), reads its settings and adds the dashboard next to it. Your compose file and media folders stay as they are. It only checks until you press **Fix**, and Fix asks Sonarr, Radarr and Prowlarr to back up first.
- **Fits advanced setups too.** Renamed containers, custom ports and URL bases, Plex on the host network, no VPN, or extra containers of your own (a second Sonarr, SABnzbd behind gluetun, anything in `docker-compose.custom.yaml`): the dashboard finds them, shows their status and logs and restarts them, and never rewires what already works.
- **Or sets YAMS up for you.** On a fresh Debian, Ubuntu or Raspberry Pi OS machine, it installs the stack in YAMS's own layout and connects every app to the others, so the `yams` command and the YAMS guides still work.
- **Connects the apps for you.** Sonarr, Radarr and Lidarr get qBittorrent as their download client and their media folders; Prowlarr gets connected to all of them; Jellyfin gets its libraries. A **Fix** button checks and repairs this at any time.
- **Keeps downloads behind the VPN.** Paste your WireGuard config, check that downloads really leave through the VPN, and stop qBittorrent if the VPN drops.
- **Everyday care.** Live downloads, status and logs for each app, one-click restart, updates with a backup first, scheduled backups and restore.

## Install

Not released yet. Adding the dashboard to an existing YAMS (run it on the YAMS machine; you can read the script first):

```bash
curl -fsSL https://raw.githubusercontent.com/Deepshah0308/yams-dashboard/main/install.sh -o install.sh
less install.sh
sudo bash install.sh
```

It asks once for your qBittorrent login, prints the dashboard address and a first password, and confirms your `docker-compose.yaml` and `.env` are unchanged. **Never forward the dashboard's port on your router.** Setting up YAMS from scratch comes later. Once released, installing will be:

```bash
curl -fsSL https://github.com/Deepshah0308/yams-dashboard/releases/latest/download/install.sh -o install.sh
less install.sh
bash install.sh
```

Supported: Debian 12, Ubuntu 22.04 and 24.04, and Raspberry Pi OS (64-bit), on amd64 and arm64.

## Security

The dashboard controls Docker, which is the same as root access to the machine. It has its own login, listens on your home network only, and must never be exposed to the internet. To reach it away from home, use a VPN such as Tailscale or WireGuard. Report security problems as described in [SECURITY.md](SECURITY.md).

## Building it

- [docs/BUILD.md](docs/BUILD.md): what to build, in what order, and how each phase is checked
- [docs/UI.md](docs/UI.md): how the interface should look and behave
- [CLAUDE.md](CLAUDE.md): working rules for this repository

## Credits

- [YAMS](https://yams.media) by Roger Gonzalez, which this dashboard is built around
- The dashboard started as the YAMS app in [Canopy](https://github.com/Deepshah0308/canopy-umbrel-store), an app store for umbrelOS

## License

[GPL-3.0](LICENSE), the same license as YAMS. You can use, change and share this code; if you share a changed version, it must stay under GPL-3.0 with its source available.
