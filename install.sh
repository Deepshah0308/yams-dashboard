#!/usr/bin/env bash
# YAMS Dashboard installer. Unofficial: not made or endorsed by the YAMS project.
# https://github.com/Deepshah0308/yams-dashboard  (GPL-3.0)
#
# Path A (this version): YAMS is already installed. Adds the dashboard next to it and
# changes nothing else: your docker-compose.yaml and .env are never edited.
# Path B (a fresh install) comes in a later version.
set -euo pipefail

IMAGE="${YAMS_DASHBOARD_IMAGE:-ghcr.io/deepshah0308/yams-dashboard:main}"
PROXY_IMAGE="tecnativa/docker-socket-proxy:3.4@sha256:0467aabfeed03217eda01a041ac7b207d764370658c6f3e1d48a08cbe2d8204d"
NAME="yams-dashboard"
PROXY="yams-dashboard-docker"
INTERNAL_NET="yams-dashboard-internal"
DATA_DIR="/opt/yams-dashboard"
YAMS_DIR=""
PORT="8790"
BIND=""

say()  { printf '%s\n' "$*"; }
step() { printf '\n==> %s\n' "$*"; }
die()  { printf 'Error: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<EOF
Usage: sudo bash install.sh [options]

Adds YAMS Dashboard to an existing YAMS install, without changing YAMS.

Options:
  --yams-dir DIR   where YAMS is installed (default: found automatically, usually /opt/yams)
  --data-dir DIR   where the dashboard keeps its own files (default: $DATA_DIR)
  --port PORT      port for the dashboard on your home network (default: $PORT)
  --bind ADDRESS   home-network address to listen on (default: found automatically)
  -h, --help       show this help
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --yams-dir) YAMS_DIR="${2:?--yams-dir needs a folder}"; shift 2 ;;
    --data-dir) DATA_DIR="${2:?--data-dir needs a folder}"; shift 2 ;;
    --port)     PORT="${2:?--port needs a number}"; shift 2 ;;
    --bind)     BIND="${2:?--bind needs an address}"; shift 2 ;;
    -h|--help)  usage; exit 0 ;;
    *)          usage >&2; die "unknown option: $1" ;;
  esac
done

case "$PORT" in ''|*[!0-9]*) die "--port must be a number" ;; esac
[ "$PORT" -ge 1 ] && [ "$PORT" -le 65535 ] || die "--port must be between 1 and 65535"
[ "$(id -u)" -eq 0 ] || die "run this with sudo: sudo bash install.sh"
command -v docker >/dev/null 2>&1 || die "Docker isn't installed. Install YAMS first: https://yams.media"
docker info >/dev/null 2>&1 || die "Docker isn't running. Start it with: sudo systemctl start docker"

# --------------------------------------------------------------------------- 1. find YAMS
step "Looking for YAMS"
candidates=()
add_candidate() {
  local dir="${1%/}" c
  [ -n "$dir" ] || return 0
  for c in "${candidates[@]+"${candidates[@]}"}"; do [ "$c" = "$dir" ] && return 0; done
  candidates+=("$dir")
}
if [ -n "$YAMS_DIR" ]; then
  [ -f "$YAMS_DIR/docker-compose.yaml" ] || die "no docker-compose.yaml in $YAMS_DIR"
  add_candidate "$YAMS_DIR"
else
  [ -f /opt/yams/docker-compose.yaml ] && add_candidate /opt/yams
  # YAMS is also installed when its core containers are running; compose says from which folder.
  running=1
  for c in sonarr radarr qbittorrent gluetun; do
    [ "$(docker inspect -f '{{.State.Running}}' "$c" 2>/dev/null)" = "true" ] || running=0
  done
  if [ "$running" = 1 ]; then
    add_candidate "$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' sonarr)"
  fi
fi

if [ "${#candidates[@]}" -eq 0 ]; then
  say "No YAMS install found (looked for /opt/yams/docker-compose.yaml and running"
  say "sonarr, radarr, qbittorrent and gluetun containers)."
  say "Install YAMS first (https://yams.media), or point to it with --yams-dir."
  say "Setting up YAMS from scratch with this installer comes in a later version."
  exit 1
elif [ "${#candidates[@]}" -eq 1 ]; then
  YAMS_DIR="${candidates[0]}"
else
  say "Found more than one YAMS install:"
  i=1
  for c in "${candidates[@]}"; do say "  $i) $c"; i=$((i + 1)); done
  read -r -p "Which one should the dashboard use? [1]: " pick
  pick="${pick:-1}"
  case "$pick" in ''|*[!0-9]*) die "please answer with a number" ;; esac
  [ "$pick" -ge 1 ] && [ "$pick" -le "${#candidates[@]}" ] || die "no install number $pick"
  YAMS_DIR="${candidates[$((pick - 1))]}"
fi
[ -f "$YAMS_DIR/docker-compose.yaml" ] || die "no docker-compose.yaml in $YAMS_DIR"
say "Using YAMS in $YAMS_DIR"

# Proof at the end that YAMS's own files were left alone.
fingerprint() { cat "$YAMS_DIR/docker-compose.yaml" "$YAMS_DIR/.env" 2>/dev/null | sha256sum | cut -d' ' -f1; }
BEFORE="$(fingerprint)"

# --------------------------------------------------------------------------- 2. read settings
# Only these keys are read from .env. It also holds your VPN password, which is never read.
env_get() {
  [ -f "$YAMS_DIR/.env" ] || return 0
  sed -n "s/^$1=//p" "$YAMS_DIR/.env" | tail -n 1 | sed -e 's/^["'\'']//' -e 's/["'\'']$//'
}
PUID="$(env_get PUID)"; PGID="$(env_get PGID)"
MEDIA_DIR="$(env_get MEDIA_DIRECTORY)"; MEDIA_SERVER="$(env_get MEDIA_SERVICE)"
case "$PUID" in ''|*[!0-9]*) PUID=1000 ;; esac
case "$PGID" in ''|*[!0-9]*) PGID=1000 ;; esac

step "Downloading the dashboard"
docker pull -q "$IMAGE" >/dev/null || die "couldn't download $IMAGE"
docker pull -q "$PROXY_IMAGE" >/dev/null || die "couldn't download the Docker socket proxy"

mkdir -p "$DATA_DIR/state" "$DATA_DIR/backups"
chown -R "$PUID:$PGID" "$DATA_DIR"
chmod 700 "$DATA_DIR"

step "Reading your apps' settings"
in_image() { docker run --rm -i --user "$PUID:$PGID" -v "$DATA_DIR:/data" -e STATE_DIR=/data/state "$@"; }
config_mount=()
[ -d "$YAMS_DIR/config" ] && config_mount=(-v "$YAMS_DIR/config:$YAMS_DIR/config:ro")
# shellcheck disable=SC2046  # one argument per container id
detected="$(docker inspect $(docker ps -aq) | in_image "${config_mount[@]+"${config_mount[@]}"}" "$IMAGE" \
  python3 detect.py --yams-dir "$YAMS_DIR" ${MEDIA_DIR:+--media-dir "$MEDIA_DIR"} \
  ${MEDIA_SERVER:+--media-server "$MEDIA_SERVER"} --out /data/profile.json)" || true
case "$detected" in
  error\ *) die "${detected#error }" ;;
  "") die "couldn't read YAMS's settings" ;;
esac
networks=(); mounts=()
while read -r kind value; do
  case "$kind" in
    network) networks+=("$value") ;;
    mount)   mounts+=("$value") ;;
  esac
done <<<"$detected"
say "Found YAMS's apps on ${#networks[@]} Docker network(s)."

# --------------------------------------------------------------------------- 3. start the dashboard
step "Starting the dashboard"
if [ -z "$BIND" ]; then
  BIND="$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "src") print $(i + 1)}')"
  [ -n "$BIND" ] || die "couldn't find this machine's home-network address; pass one with --bind"
  case "$BIND" in
    10.*|192.168.*|172.1[6-9].*|172.2[0-9].*|172.3[01].*|100.6[4-9].*|100.[7-9][0-9].*|100.1[01][0-9].*|100.12[0-7].*) ;;
    *) die "this machine's address ($BIND) looks public. The dashboard must stay on your home network: pass a private address with --bind." ;;
  esac
fi
if docker inspect "$NAME" >/dev/null 2>&1; then
  say "Replacing the dashboard container from an earlier install (your settings stay)."
  docker rm -f "$NAME" >/dev/null
fi
if command -v ss >/dev/null 2>&1 && [ -n "$(ss -ltnH "sport = :$PORT")" ]; then
  die "port $PORT is already in use; pick another with --port"
fi

docker network inspect "$INTERNAL_NET" >/dev/null 2>&1 || docker network create --internal "$INTERNAL_NET" >/dev/null
docker rm -f "$PROXY" >/dev/null 2>&1 || true
# The dashboard gets Docker only through this proxy: list, inspect, logs, start, stop and restart
# containers, and inspect networks. Running commands inside containers stays blocked (EXEC=0).
docker run -d --name "$PROXY" --restart unless-stopped --network "$INTERNAL_NET" \
  -v /var/run/docker.sock:/var/run/docker.sock:ro \
  -e CONTAINERS=1 -e NETWORKS=1 -e POST=1 -e ALLOW_START=1 -e ALLOW_STOP=1 -e ALLOW_RESTARTS=1 \
  "$PROXY_IMAGE" >/dev/null

mount_args=()
for m in "${mounts[@]+"${mounts[@]}"}"; do mount_args+=(-v "$m:$m:ro"); done
docker run -d --name "$NAME" --restart unless-stopped \
  --user "$PUID:$PGID" --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges \
  --network "${networks[0]}" -p "$BIND:$PORT:8000" --add-host host.docker.internal:host-gateway \
  -e PROFILE_PATH=/data/profile.json -e DOCKER_HOST="tcp://$PROXY:2375" \
  -v "$DATA_DIR:/data" "${mount_args[@]+"${mount_args[@]}"}" \
  "$IMAGE" >/dev/null
for net in "${networks[@]:1}" "$INTERNAL_NET"; do
  docker network connect "$net" "$NAME"
done

ready=0
for _ in $(seq 1 30); do
  if [ "$(docker inspect -f '{{.State.Running}}' "$NAME" 2>/dev/null)" = "true" ] \
     && docker exec "$NAME" wget -qO /dev/null http://127.0.0.1:8000/ 2>/dev/null; then
    ready=1; break
  fi
  sleep 1
done
[ "$ready" = 1 ] || die "the dashboard didn't start. See why with: docker logs $NAME"

# --------------------------------------------------------------------------- 4. qBittorrent login
step "qBittorrent login"
say "qBittorrent keeps only a scrambled copy of its password, so the dashboard needs it once."
say "It's saved in $DATA_DIR/state, readable only by the dashboard."
keep=n
if [ -s "$DATA_DIR/state/secrets.json" ]; then
  read -r -p "Keep the qBittorrent login you saved last time? (Y/n): " keep
  case "${keep:-y}" in [Nn]*) keep=n ;; *) keep=y ;; esac
fi
if [ "$keep" = n ]; then
  for attempt in 1 2 3; do
    read -r -p "qBittorrent username [admin]: " qb_user
    read -r -s -p "qBittorrent password: " qb_pass; echo
    result="$(printf '%s\n%s\n' "${qb_user:-admin}" "$qb_pass" | docker exec -i "$NAME" python3 qblogin.py || true)"
    unset qb_pass
    case "$result" in
      ok) say "qBittorrent accepted it."; break ;;
      unreachable) say "qBittorrent didn't answer (is the VPN connected?). Saved it; the dashboard will try again."; break ;;
      *) say "qBittorrent refused that login."
         [ "$attempt" = 3 ] && die "three wrong tries; qBittorrent blocks addresses after too many. Run this again later." ;;
    esac
  done
fi

# --------------------------------------------------------------------------- 5. finish
AFTER="$(fingerprint)"
[ "$BEFORE" = "$AFTER" ] || die "YAMS's docker-compose.yaml or .env changed while installing. That should never happen; please report it."

step "Done"
say "Open http://$BIND:$PORT on a phone or computer on your home network."
if [ "$(docker exec "$NAME" python3 -c 'import auth; print(auth.has_password())')" != "True" ]; then
  say ""
  say "Your dashboard password, shown only this once. Store it in your password manager:"
  docker exec "$NAME" python3 auth.py
else
  say "Sign in with the password you already have. Forgot it? Make a new one with:"
  say "  sudo docker exec -it $NAME python3 auth.py"
fi
say ""
say "The dashboard only checks YAMS. Nothing changes until you press Fix, and Fix backs up first."
say "Your docker-compose.yaml and .env were not changed."
say "Never forward port $PORT on your router. To reach it away from home, use Tailscale or WireGuard."
