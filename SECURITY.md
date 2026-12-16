# Security

## Reporting a problem

Please don't open a public issue for a security problem. Use GitHub's private reporting instead: the **Security** tab of this repository → **Report a vulnerability**. You should hear back within 7 days.

## How the dashboard is meant to run

- It has full access to Docker, which equals root on the machine.
- It listens on the home network only. Never forward its port or put it on the internet; use Tailscale or WireGuard for remote access.
- It has its own login. The installer creates a random password, prints it once and stores only a hash. There is no default password.
- API keys, the qBittorrent password and the WireGuard private key stay in files only their owner can read. The dashboard never shows them in full and masks them in logs.
- Docker access goes through a socket proxy that allows only the calls the dashboard needs.
