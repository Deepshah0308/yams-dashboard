# Working on YAMS Dashboard

Read `docs/BUILD.md` before starting work, and `docs/UI.md` before any UI change. Work through BUILD.md's phases in order; a phase is done only when its check passes.

## GitHub

- Repository: `Deepshah0308/yams-dashboard` (public).
- Use Composio for GitHub. Two GitHub accounts are connected there; always pass `account="deepshah0308"`.
- If `git push` is refused, push through the GitHub API with Composio: create blobs, a tree and a commit, then move `heads/main`, checking that each SHA matches the local one.

## Rules

- The smallest change that fully works. No dependencies beyond Python's standard library in the dashboard.
- Never print, log, commit or show in full any password, API key, token or WireGuard private key, including in screenshots, issues and commit messages.
- Security requirements in BUILD.md section 7 are not optional.
- Path A never edits the user's `docker-compose.yaml` or `.env`.
- Keep `LICENSE` (GPL-3.0), `DISCLAIMER.md` and the README's "Unofficial" note.

## Before shipping

- `python3 -m pytest -q`
- `bash -n install.sh` and `shellcheck install.sh`
- Build the image for amd64 and arm64
- Screenshots of changed screens at 1440×900 and 390×844, as `docs/UI.md` describes
