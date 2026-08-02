# cdr_mtn_tv

Dual-TV display system for Cedar Mountain Canteen — draft/food menu on TV1 (landscape) and events poster on TV2 (portrait).

<<<SECTION:OVERVIEW>>>

## Overview

Runs on a Raspberry Pi 4 with two 1080p HDMI outputs:

| TV | Resolution | Content | Update method |
|----|------------|---------|---------------|
| TV1 | 1920×1080 landscape | Draft & food menu table | Web editor → Generate button |
| TV2 | 1920×1080 (rendered portrait, rotated −90°) | This Week + Upcoming events poster | Daily 1/2/3 PM cron + startup refresh; portrait also published to Proton Drive Wed 3:30 PM |

**Pi production:** TVs use `feh` to display JPG files directly (lightweight, no browser on TVs).

**Debug mode (Windows/local):** Three Flask subprocesses on ports 9000/9001/9002 serve the editor and auto-refreshing image viewer pages.

<<<END_SECTION>>>

<<<SECTION:QUICKSTART_DEBUG>>>

## Quick Start — Debug Mode

```bash
cd cdr_mtn_tv
python -m venv venv
source venv/Scripts/activate   # Windows Git Bash
pip install -r requirements.txt

# Generate initial images
python -m menu_display.render
python scripts/refresh_events.py

# Start 3 Flask subprocesses (no threads)
python scripts/debug_launcher.py
```

Open in browser:

| URL | Purpose |
|-----|---------|
| http://127.0.0.1:9000/ | Menu editor |
| http://127.0.0.1:9000/events | Streamed events (stub) |
| http://127.0.0.1:9001/tv1 | TV1 display preview |
| http://127.0.0.1:9002/tv2 | TV2 display preview |

Edit menu values, click **Save**, then **Generate TV1 Image**. Display pages auto-refresh every 30 seconds.

<<<END_SECTION>>>

<<<SECTION:PI_INSTALL>>>

## Raspberry Pi Installation

Run as **root** on the Pi (idempotent — safe to re-run):

```bash
sudo bash /home/cdr_mtn_tv/canteen_calendar/cdr_mtn_tv/scripts/install_pi.sh
```

**Permission model:** root only touches system config (`/etc`, systemd, apt). All git, venv, and app files under `~cdr_mtn_tv` are managed by `app_user_setup.sh` running as `cdr_mtn_tv`. Do not run `git pull` as root in that home directory.

If you only have a root checkout (`/root/WORK/...`), the install script bootstraps the user clone and re-execs from the canonical path above.

To remove systemd units and autologin config (keeps user + repo):

```bash
sudo bash scripts/cleanup.sh
```

The script can be run from any copy of the repo; it installs to `/home/cdr_mtn_tv/canteen_calendar/cdr_mtn_tv` by cloning [canteen_calendar](https://github.com/todschmidt/canteen_calendar.git) as the `cdr_mtn_tv` user.

This script:

1. Creates user `cdr_mtn_tv` and installs apt packages (X11, lightdm, feh, git, python venv)
2. Clones or `git pull`s the repo as `cdr_mtn_tv`
3. Creates/updates Python venv and installs dependencies
4. Installs systemd services (run as `cdr_mtn_tv`):
   - `cdr-mtn-tv-startup` — on boot: refresh events + render menu JPGs
   - `cdr-mtn-tv-web` — Flask editor on port 9000 (starts after startup)
5. Configures lightdm autologin → extended dual-HDMI xrandr → `feh` on `:0` (TV1 + TV2)
6. Adds cron (as `cdr_mtn_tv`):
   - `0 13,14,15 * * *` — daily 1/2/3 PM TV2 events refresh
   - `30 15 * * 3` — Wednesday 3:30 PM monthly poster → Proton Drive

**Boot order:** `network` → startup (images + ready marker) → lightdm autologin → wait HDMI → feh displays

Access editor from LAN: `http://<pi-ip>:9000/`

### Manual service commands

```bash
sudo systemctl status cdr-mtn-tv-startup
sudo systemctl status cdr-mtn-tv-web
sudo systemctl restart cdr-mtn-tv-startup
sudo systemctl restart lightdm    # restart X + feh displays
```

### Chromium fallback (optional)

If `feh` cannot target the second HDMI, use Chromium kiosk on a minimal auto-refresh page:

```bash
chromium-browser --kiosk --app=http://localhost:9001/tv1
```

Requires running debug-style display ports or adding display routes to the editor service. Not the default.

<<<END_SECTION>>>

<<<SECTION:CONFIG>>>

## Configuration

All settings in [`config.json`](config.json):

| Key | Purpose |
|-----|---------|
| `events_api_url` | WordPress events REST endpoint |
| `tv1` / `tv2` | Output image dimensions (`tv2` renders 1080×1920 canvas, saves rotated per `rotate_degrees`) |
| `assets.events_header` | Events poster header image (`header.png`) |
| `menu_groups` | Draft/Food group labels and `width_percent` (must sum to 100) |
| `menu_columns` | Column keys, labels, group, `width_percent` within group |
| `fonts` | TTF paths for header, body, fallback |
| `placeholders` | Default header/footer text |
| `display_refresh_seconds` | Image poll interval (debug pages + feh `--reload`) |
| `ports` | Debug mode ports: editor 9000, tv1 9001, tv2 9002 |
| `cron_schedules` | Documented daily TV2 refresh cron (`0 13 * * *`, `0 14 * * *`, `0 15 * * *`) |
| `proton_drive_cron` | Weekly Proton publish (`30 15 * * 3` = Wed 3:30 PM) |
| `output.monthly_poster` | Portrait JPG path (`output/canteenmonthlyposter.jpg`) |
| `proton_drive` | rclone remote + `My files/Calendar` upload settings |

Editable menu content is stored in [`data/menu.json`](data/menu.json) (gitignored on the Pi — live data is never overwritten by `git pull`). Each save keeps the three previous versions as `menu.json.bak1` … `menu.json.bak3`.

<<<END_SECTION>>>

<<<SECTION:PROTON_DRIVE>>>

## Proton Drive (monthly poster)

Once a week (Wednesday 3:30 PM), the Pi regenerates the **portrait** poster and uploads it via rclone to `My files/Calendar/canteenmonthlyposter.jpg`.

TV2 still uses the rotated landscape file; only the portrait monthly poster is uploaded.

Upload failures are **non-fatal** (logged to `output/publish.log`). Missing rclone or a bad remote will not break cron or TV refresh.

### One-time setup on the Pi

```bash
# Install latest rclone (apt packages are often too old for Proton Drive)
curl https://rclone.org/install.sh | sudo bash

# As cdr_mtn_tv — interactive config helper
sudo -u cdr_mtn_tv -H bash /home/cdr_mtn_tv/canteen_calendar/cdr_mtn_tv/scripts/setup_proton_drive.sh
```

**Auth notes (Proton Drive is not OAuth):** do **not** use `rclone authorize protondrive` — that only works for OAuth backends and fails with `can't authorize fs "protondrive"`. Configure with username + password (and 2FA if enabled):

```bash
# On the Pi as cdr_mtn_tv (or copy rclone.conf after creating on a laptop)
rclone config
# n → name: protondrive → type: protondrive → username / password → 2FA if asked
```

Or non-interactive:

```bash
rclone config create protondrive protondrive \
  username 'you@example.com' \
  password "$(rclone obscure 'YOUR_PASSWORD')"
# If 2FA: add  --protondrive-2fa=123456  on first connect, or set otp_secret_key
```

Log into Proton Drive in a browser at least once first so encryption keys exist. Prefer the same recent rclone version on the Pi and any laptop used for testing.

Config keys in `config.json`:

| Key | Default |
|-----|---------|
| `proton_drive.enabled` | `true` |
| `proton_drive.rclone_remote` | `protondrive` |
| `proton_drive.remote_dir` | `My files/Calendar` |
| `proton_drive.remote_filename` | `canteenmonthlyposter.jpg` |

Manual test:

```bash
cd /home/cdr_mtn_tv/canteen_calendar/cdr_mtn_tv
./venv/bin/python scripts/publish_monthly_poster.py
```

After pulling this feature, re-run `sudo bash scripts/install_pi.sh` so the Wednesday cron is installed.

<<<SECTION:FONTS>>>

## Fonts

Bundled in `assets/fonts/` (Google Fonts, OFL license):

| Font | Role |
|------|------|
| **Merriweather** | Header/footer — warm serif |
| **Oswald** | Table body — condensed pub-menu style |
| **arialbd.ttf** | Fallback if variable fonts fail |

Other fonts to consider: **Lora** (food descriptions), **Bebas Neue** (large titles), **Patrick Hand** (bakery chalkboard accents).

<<<END_SECTION>>>

<<<SECTION:TROUBLESHOOTING>>>

## Troubleshooting

### Displays work after `restart lightdm` but not after reboot

Cold boot often brings up HDMI **after** X starts. `xsession.sh` now waits for the startup ready marker, then `configure_displays.sh` retries up to 90s for both outputs. lightdm also waits for `cdr-mtn-tv-startup.service` before starting.

After pulling updates, re-run install (installs the lightdm systemd drop-in) and reboot:

```bash
cd /home/cdr_mtn_tv/canteen_calendar && git pull
sudo bash cdr_mtn_tv/scripts/install_pi.sh
sudo reboot
```

### X11 / lightdm did not start at boot

Run the diagnostic script on the Pi:

```bash
sudo bash scripts/get_logs.sh
sudo bash scripts/get_logs.sh -f    # follow live logs
```

Checklist (most common first):

1. **Boot target** — must be `graphical.target`: `sudo systemctl set-default graphical.target && sudo reboot`
2. **lightdm running** — `sudo systemctl enable --now lightdm`
3. **X session desktop missing** — install writes `/usr/share/xsessions/cdr-mtn-tv.desktop`; `user-session=cdr-mtn-tv` in lightdm drop-in must match. Re-run `install_pi.sh` if missing.
4. **Wayland vs X11** — feh needs Xorg; Pi OS may default to Wayland on newer images
5. **Session errors** — `~cdr_mtn_tv/.xsession-errors` and `/var/log/Xorg.0.log`
6. **Manual test** — `sudo -u cdr_mtn_tv DISPLAY=:0 /home/cdr_mtn_tv/canteen_calendar/cdr_mtn_tv/scripts/xsession.sh`

### feh not showing on second HDMI

Pi OS often **mirrors** both HDMI outputs at boot. There is one X screen (`:0`), not separate `:0.0` / `:0.1`.

- `configure_displays.sh` runs xrandr extended mode before feh starts
- Both feh windows use `DISPLAY=:0` at `1920x1080+0+0` (TV1) and `1920x1080+1920+0` (TV2)
- Check layout: `DISPLAY=:0 xrandr` (as `cdr_mtn_tv`)
- Check geometry: `cat /run/cdr-mtn-tv/display.env`
- Restart displays: `sudo systemctl restart lightdm`

### Screen blanking / TVs going black

Layered disable is applied by install + xsession:

- `/etc/X11/xorg.conf.d/99-cdr-mtn-tv-no-blank.conf` (ServerFlags only)
- `disable_blanking.sh` — `xset -dpms`, per-output xrandr DPMS off, keepalive loop
- Pi firmware: `hdmi_blanking=0` and `consoleblank=0` (install_pi.sh)

Check: `DISPLAY=:0 xset q` — DPMS should be Disabled, timeout 0.

**Do not use `xset dpms force off`** — that turns monitors off (blank until keypress). Use `xset -dpms` and `xset dpms force on` to wake.

### Mouse cursor visible on TVs

`hide_cursor.sh` runs `unclutter -idle 0 -root` at X session start (installed via `install_pi.sh`). Check: `pgrep -a unclutter`.

### TV2 events not updating

- Check cron: `crontab -l`
- Manual refresh: `python scripts/refresh_events.py`
- Check log: `output/refresh.log`

### Proton Drive poster not updating

- Check Wednesday cron: `crontab -l` should include `publish_monthly_poster.py`
- Manual publish: `python scripts/publish_monthly_poster.py`
- Check log: `output/publish.log` (rclone warnings are expected if Drive is offline)
- Confirm remote: `rclone lsd protondrive:'My files'`
- Re-run `scripts/setup_proton_drive.sh` if the remote is missing

### Proton Drive: “Item cannot be decrypted”

rclone’s Proton Drive backend is third-party and can upload files the **official web/app clients cannot decrypt** (encryption / revision mismatch). Shared links and the Drive UI will show “Item cannot be decrypted” even though rclone listed the upload as OK.

**Recover the bad file**

1. Delete it in the Proton Drive web UI if possible, or via rclone:
   ```bash
   rclone deletefile protondrive:'My files/Calendar/canteenmonthlyposter.jpg'
   ```
2. Re-upload as a **new** file (do not overwrite an old broken revision in place):
   ```bash
   rclone copyto output/canteenmonthlyposter.jpg \
     protondrive:'My files/Calendar/canteenmonthlyposter.jpg'
   ```
3. Or upload once through the Proton Drive website / desktop app to confirm the destination folder is healthy.

`publish_monthly_poster.py` deletes the remote file before `copyto` so each weekly publish creates a fresh object instead of stacking a bad revision.

If decrypt errors keep returning after a fresh upload on current rclone, treat Proton Drive sync as best-effort — Proton’s own SDK is the supported path long-term.

### TV1 not updating after Generate

- Confirm `output/tv1_menu.jpg` mtime changed
- feh `--reload 30` picks up file changes automatically

### Flask editor not reachable

- `sudo systemctl status cdr-mtn-tv-web`
- Check port: `ss -tlnp | grep 9000`

<<<END_SECTION>>>
