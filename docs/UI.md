# How the UI should look and behave

The dashboard is something people open when they want to know "is everything OK?", and occasionally to fix something. It should answer that in one glance, then get out of the way.

## Starting point

The Canopy YAMS dashboard already has a look worth keeping: a dark "cinema" palette and two typefaces. Start from it, then improve it.

| Token | Value | Use |
| --- | --- | --- |
| `--night` | `#1b1726` | Page background |
| `--stage` | `#241f33` | Cards and panels |
| `--seam` | `#3a3350` | Borders and dividers |
| `--paper` | `#f3efe6` | Main text |
| `--dust` | `#b3abc4` | Secondary text |
| `--bulb` | `#ffc24b` | Accent, links, focus ring |
| `--go` | `#7ed6a0` | Healthy |
| `--stop` | `#ff8a7a` | Problem |

Type: Bricolage Grotesque for headings, Atkinson Hyperlegible for body text. **Bundle both font files in `dashboard/fonts/`.** The Canopy version loads them from Google Fonts, which leaks visits to Google and breaks on machines without internet access.

## Screens

1. **Login.** One password field, the product name, nothing else. Errors say what to do ("Wrong password. 3 tries left before a 5-minute pause.").
2. **Home.** One sentence at the top answers the question: "Everything is running and connected." or "Radarr can't reach qBittorrent." with a **Fix** button. Below it: active downloads, then a compact list of apps with their status and a link to open each one.
3. **App detail.** Status, last log lines, Restart, Open.
4. **VPN.** Whether downloads leave through the VPN, the public IP they use, and where to paste a WireGuard config.
5. **Backups and updates.** What was backed up and when, what updates are waiting, buttons for each.
6. **First run (Path B).** A short progress list of the wiring steps, each ticking off as it finishes.

## Rules

- **One status sentence beats a grid of badges.** Lead with what matters; details follow.
- **Every problem comes with its fix.** Never show an error without saying what to do or offering a button.
- **Name things the way users do:** "Downloads", "TV shows", "Movies", not "download client" or "root folder".
- **Buttons say what happens:** "Restart Sonarr", "Back up now", "Fix connections". The confirmation uses the same words.
- **Calm motion.** No entrance animations. Motion only when something changes because the user did something.
- **Accessible.** Keyboard reachable, visible focus ring, contrast at least 4.5:1 for text, respects `prefers-reduced-motion`, works with a screen reader.
- **Responsive.** Looks right at 390 px wide (phone) and at 1440 px.
- **Secrets stay hidden.** Keys and passwords are masked, with a Copy button where needed.
- **No external requests** from the page: no CDNs, fonts, analytics or trackers.

## Review

Before a UI change is merged, take screenshots at 1440×900 and 390×844 of every changed screen, in the healthy state and with one problem, and look at them.
