#!/usr/bin/env python3
"""AV Display settings page: open http://<the Pi's address>/ in a browser on the same network.

Edits /etc/av-display.conf (the same file as `sudo nano /etc/av-display.conf`), adds photos and
videos (to /var/lib/av-display/uploads, shown along with the rest), uploads the Google key, tests the dashboard, shows the log, and restarts the slideshow. Password protected.

  web.py serve [--port 80]     run the settings page (av-display-web.service does this)
  web.py password [PASSWORD]   set the page's password (asks if not given)

Written for Python 3.7+ (the Pi 1's Raspberry Pi OS Buster) and only uses the standard library.
"""
import argparse
import getpass
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

CONF = os.environ.get("AV_CONF", "/etc/av-display.conf")
PASSWORD_FILE = os.environ.get("AV_WEB_PASSWORD_FILE", "/etc/av-display-web.json")
AV_DISPLAY = os.environ.get("AV_DISPLAY", "/usr/local/bin/av-display")
STATE_DIR = os.environ.get("AV_STATE", "/var/lib/av-display")
PREVIEW = os.path.join(STATE_DIR, "dashboard", "dashboard.png")
UPLOAD_DIR = os.path.join(STATE_DIR, "uploads")
IMAGE_EXT = {"jpg", "jpeg", "png", "gif", "bmp"}
VIDEO_EXT = {"mp4", "m4v", "mov", "mkv", "avi", "h264", "mpg", "mpeg", "webm"}
PAGE_EXT = {"url"}
CONVERT_EXT = {"pdf", "heic", "heif", "webp"}   # PDFs (a slide a page) and iPhone photos
MAX_UPLOAD = 8 * 1024 ** 3      # 8 GB per file
KEEP_FREE = 300 * 1024 ** 2     # leave this much space on the SD card
SERVICE = "av-display"
SESSION_HOURS = 12

YESNO = ["yes", "no"]

try:   # the dashboard's colour themes, to show each colour's current value
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from dashboard import THEMES
except Exception:
    THEMES = {}
try:   # the checklist of automatic decorations
    from dashboard import AUTO_CHOICES, parse_theme_dates
except Exception:
    AUTO_CHOICES, parse_theme_dates = [], None
COLOUR_KEYS = {"DASHBOARD_BACKGROUND": "background", "DASHBOARD_HEADER": "header",
               "DASHBOARD_CARDS": "cards", "DASHBOARD_TEXT": "text", "DASHBOARD_HIGHLIGHT": "highlight",
               "DASHBOARD_BETWEEN_COLOUR": "highlight"}

# (section, [(key, label, kind, help)]). kind: text, number, int, yesno, a list of choices,
# lines (one per line, saved separated by spaces), password, zip.
SETTINGS = [
    ("Slideshow", [
        ("MEDIA_DIR", "Folder on the Pi", "text", "Photos and videos on the Pi's SD card (sub-folders too). Shown in name order."),
        ("IMAGE_SECONDS", "Seconds per photo", "int", "Videos always play to the end."),
        ("SHUFFLE", "Random order", "yesno", ""),
        ("USE_USB", "Show a USB stick when plugged in", "yesno", "Takes priority over everything else."),
        ("USB_FOLDER", "Folder on the USB stick", "text", "The whole stick is used if there is no folder with this name."),
        ("USB_DASHBOARD", "Dashboard with a USB stick", "yesno", "No: a plugged-in stick is shown on its own, without the dashboard or the history slide, until it's pulled out. Yes: they still come round."),
    ]),
    ("Network folder", [
        ("NETWORK_SHARE", "Shared folder", "text", "Like //server/share/Lobby TV (\\\\server\\share also works). Empty = off."),
        ("NETWORK_USER", "User name", "text", "Empty for a share anyone can open."),
        ("NETWORK_PASSWORD", "Password", "password", "Leave empty to keep the current password."),
        ("NETWORK_DOMAIN", "Windows domain", "text", "Usually empty."),
        ("NETWORK_SYNC_MINUTES", "Check for changes every (minutes)", "int", ""),
        ("NETWORK_OPTIONS", "Extra mount options", "text", "For an old NAS that won't connect, try vers=2.0"),
    ]),
    ("Google Drive folder", [
        ("DRIVE_FOLDER", "Folder link", "text", "A Google Drive folder shared with the Google key's address (below) as a Viewer. Its Google Slides, Docs, photos, videos and PDFs join the slideshow. Empty = off."),
        ("DRIVE_SYNC_MINUTES", "Check for changes every (minutes)", "int", ""),
    ]),
    ("Dashboard", [
        ("DASHBOARD", "Show the dashboard slide", "yesno", "Pi 3 B+, 4 or 5 on the current OS."),
        ("DASHBOARD_TITLE", "Title", "text", "Shown at the top of the dashboard. The logo is uploaded further down."),
        ("DASHBOARD_DECORATIONS", "Decorations", ["auto", "winter", "valentine", "science", "stpatrick", "piday", "aprilfools", "spring", "fireworks", "history", "autumn", "none", "lights", "snow"],
         "auto = they change by themselves: the ones ticked in Automatic decorations (below), your own dates, "
         "and the days of the events below. Pick one to show it now, whatever the date. "
         "lights / snow = winter lights or snow alone."),
        ("DASHBOARD_AUTO_THEMES", "Automatic decorations", ("checks", AUTO_CHOICES),
         "With auto: tick the ones that should come on by themselves. Fireworks before a break uses "
         "the No school days in the schedule."),
        ("DASHBOARD_THEME_DATES", "Your own dates", "text",
         "With auto: the school's own days, every year, e.g. 12/17=history (History Day), or a range: "
         "10/26-10/30=autumn. Themes: winter, valentine, stpatrick, piday, spring, fireworks, history, "
         "science, autumn, aprilfools, lights, snow, or none (a plain day). Separate them with commas. "
         "They win over the dates above."),
        ("DASHBOARD_EVENT_THEMES", "Themes for events", "text",
         "With auto: an event today whose title has these words brings that theme, e.g. "
         "history day=history, science fair=science, pi day=piday. Separate them with commas. The event must be "
         "in a dashboard sheet or calendar on that day; \"When do the decorations come on?\" (top of this page) "
         "lists the ones it finds."),
        ("DASHBOARD_HOLIDAY_COLOURS", "Theme colours", "yesno",
         "The decorations also change the header and highlight colours. The colour settings below still win."),
        ("DASHBOARD_DUCKS", "April Fools': ducks", "yesno",
         "Ducks fly across the dashboard on 1 April (or whenever Decorations is aprilfools)."),
        ("DASHBOARD_PEEK", "April Fools': pop-in picture", "yesno",
         "Now and then the picture uploaded further down pops up from the bottom corner with a caption."),
        ("DASHBOARD_PEEK_CAPTION", "Pop-in caption", "text", "A word or two, e.g. Woof! or Surprise!"),
        ("DASHBOARD_PEEK_MINUTES", "Pop-in about every (minutes)", "int", ""),
        ("DASHBOARD_SHEETS", "Google Sheets", "lines", "One link per line. Tabs: Bells, Lessons, Clubs, Sports, Events."),
        ("DASHBOARD_CALENDARS", "Google Calendars", "lines", "One Calendar ID per line. Put sports: in front of a calendar of games."),
        ("DASHBOARD_EVERY", "Show it after every (slides)", "int", ""),
        ("DASHBOARD_THEME", "Colours", ["hudson", "navy"], "hudson = red, gold and black; navy = blue. The five colours below change one part each."),
        ("DASHBOARD_BACKGROUND", "Background colour", "colour", ""),
        ("DASHBOARD_HEADER", "Header colour", "colour", "The bar with the school name and clock."),
        ("DASHBOARD_CARDS", "Box colour", "colour", "The boxes for the period, lessons, today and the weather."),
        ("DASHBOARD_TEXT", "Text colour", "colour", ""),
        ("DASHBOARD_HIGHLIGHT", "Highlight colour", "colour", "Headings, times, and the line under the header."),
        ("DASHBOARD_BETWEEN_PERIODS", "Only the dashboard between classes", "yesno", ""),
        ("DASHBOARD_BETWEEN_TITLE", "Heading between classes", "text",
         "Shown between classes, next to a countdown to the next bell. E.g. Head to class, On your way, Next class soon."),
        ("DASHBOARD_BETWEEN_COLOUR", "Colour between classes", "colour",
         "The \u201cHead to class\u201d box and the countdown. Empty (\u201cUse the theme\u2019s\u201d) = match the theme's "
         "highlight colour, so it changes with the holidays. #8EF0B0 = the green it used to be."),
        ("DASHBOARD_COUNTDOWN", "Countdown to the bell", "yesno",
         "Between classes, and in the last 10 minutes before the first bell. no = only \u201c3rd Period starts at 10:45 AM\u201d."),
        ("DASHBOARD_HURRY_SECONDS", "Countdown flashes for the last (seconds)", "int",
         "The countdown turns red and flashes when students are about to be late. 0 = never."),
        ("DASHBOARD_NAMES", "Student names", ["initial", "first", "full"], "initial = Maya R., first = Maya, full = Maya Rodriguez"),
        ("DASHBOARD_FETCH_MINUTES", "Read the sheets and calendars every (minutes)", "int", ""),
        ("DASHBOARD_SCROLL", "Scroll long lists", "yesno", "no = the list stops with \u201c+ 3 more\u201d"),
        ("DASHBOARD_UPCOMING_DAYS", "Events: days ahead", "int", "The events box lists today, then this many days ahead. 0 = today only."),
        ("DASHBOARD_EMPTY_SLIDE", "Photo in an empty box", ["lessons", "events", "both", "no"],
         "When a box has nothing to list, a photo fills it instead. lessons = the lessons and clubs box; "
         "both = also the events box (one photo across the two when both are empty)."),
        ("DASHBOARD_EMPTY_PICK", "Which photo", ["rotate", "fixed"],
         "rotate = the slideshow's photos in name order, a new one every 2 minutes (videos, PDFs and web "
         "pages are skipped). fixed = always the picture chosen under \u201cPicture for an empty box\u201d "
         "further down, so it doesn't change between classes."),
    ]),
    ("This Day in History", [
        ("THISDAY", "Show the \u201cThis Day in History\u201d slide", "yesno",
         "Once each time round the slideshow, in the dashboard's colours and decorations."),
        ("THISDAY_WIKIPEDIA", "Add entries from Wikipedia", "yesno",
         "no = only the school's own list (thisday.csv). Wikipedia's are filtered: nothing sexual, no massacres or the like."),
        ("THISDAY_APRIL_FOOLS", "April Fools' Day entries", "yesno",
         "On 1 April the slide shows made-up, silly entries instead (marked \u201cApril Fools' Day!\u201d, and the footer says none of it happened)."),
    ]),
    ("Clock and weather", [
        ("INFO_BAR", "Date, time and weather strip on photos", "yesno", ""),
        ("INFO_BAR_POSITION", "Strip position", ["bottom", "top"], ""),
        ("CLOCK_24H", "24-hour clock", "yesno", "yes = 14:30, no = 2:30 PM"),
        ("WEATHER_ZIP", "US ZIP code", "zip", "Empty = no weather."),
        ("WEATHER_UNITS", "Units", ["F", "C"], ""),
        ("WEATHER_LAT", "Latitude", "text", "Outside the US: leave the ZIP empty and give latitude and longitude."),
        ("WEATHER_LON", "Longitude", "text", ""),
        ("WEATHER_MINUTES", "Update the weather every (minutes)", "int", ""),
    ]),
    ("Web pages", [
        ("PAGE_MINUTES", "Retake web page pictures every (minutes)", "int", "Web pages are .url files in the slideshow folder."),
        ("PAGE_ZOOM", "Zoom", "number", "1.5 makes small text bigger."),
    ]),
    ("Advanced", [
        ("DASHBOARD_LOGO", "Logo file", "text", "Where the uploaded logo is kept."),
        ("PLAYER", "Player", ["auto", "mpv", "omxplayer"], "auto is right for almost every Pi."),
        ("AUDIO", "Video sound (omxplayer)", ["hdmi", "local", "both"], ""),
        ("MPV_OPTIONS", "Extra mpv options", "text", "e.g. --drm-connector=HDMI-A-2 for the second HDMI port, --video-rotate=90 for a portrait screen."),
        ("GOOGLE_KEY_FILE", "Google key file", "text", ""),
    ]),
]
ALL = {key: (label, kind) for _, items in SETTINGS for key, label, kind, _ in items}


# ---------------------------------------------------------------- the settings file

def read_settings():
    """The values bash sees when av-display reads the file (quotes and all)."""
    keys = " ".join(ALL)
    script = ('set -a; . "$1" >/dev/null 2>&1; for k in ' + keys +
              '; do printf "%s\\0%s\\0" "$k" "${!k}"; done')
    out = subprocess.run(["bash", "-c", script, "bash", CONF], stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, timeout=10).stdout.decode("utf-8", "replace")
    parts = out.split("\0")
    values = {parts[i]: parts[i + 1] for i in range(0, len(parts) - 1, 2)}
    try:   # not in the file yet (an older one): av-display ticks them all
        with open(CONF, encoding="utf-8") as f:
            if not re.search(r"(?m)^DASHBOARD_AUTO_THEMES=", f.read()) and AUTO_CHOICES:
                values["DASHBOARD_AUTO_THEMES"] = ",".join(k for k, _ in AUTO_CHOICES)
    except OSError:
        pass
    return values


def quote(value):
    """A value for the bash settings file: bare if safe, otherwise in single quotes."""
    if re.fullmatch(r"[A-Za-z0-9_./:@,+=%-]*", value):
        return value
    return "'" + value.replace("'", "'\\''") + "'"


VALUE = r"""(?:"(?:[^"\\]|\\.)*"|'[^']*'|[^\s#'"]+)*"""


def write_settings(changes):
    """Change KEY=... lines in place (keeping comments); add missing keys at the end."""
    with open(CONF, encoding="utf-8") as f:
        lines = f.read().split("\n")
    done = set()
    for i, line in enumerate(lines):
        m = re.match(r"^([A-Z_][A-Z0-9_]*)=(" + VALUE + r")(\s+#.*)?\s*$", line)
        if m and m.group(1) in changes and m.group(1) not in done:
            lines[i] = m.group(1) + "=" + quote(changes[m.group(1)]) + (m.group(3) or "")
            done.add(m.group(1))
    extra = [k + "=" + quote(v) for k, v in changes.items() if k not in done]
    if extra:
        while lines and lines[-1] == "":
            lines.pop()
        lines += ["", "# Added by the settings page"] + extra + [""]
    tmp = CONF + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    os.chmod(tmp, 0o600)   # it can hold the network password
    os.replace(tmp, CONF)


def clean(key, raw):
    """-> (value, error) for one form field."""
    label, kind = ALL[key]
    if isinstance(kind, tuple) and kind[0] == "checks":
        allowed = [k for k, _ in kind[1]]
        picked = [k for k in raw.split(",") if k]
        if any(k not in allowed for k in picked):
            return None, label + ": unknown choice"
        return ",".join(k for k in allowed if k in picked), None
    if key == "DASHBOARD_THEME_DATES" and parse_theme_dates and raw.strip():
        parts = [p for p in re.split(r"[,;\n]", raw) if p.strip()]
        if len(parse_theme_dates(raw)) != len(parts):
            return None, label + ": write each one like 12/17=history or 10/26-10/30=autumn"
    if kind == "lines":
        value = " ".join(w for w in raw.split() if w)
    else:
        value = raw.strip()
    if re.search(r"[\x00-\x1f\x7f]", value):
        return None, label + ": unexpected characters"
    if isinstance(kind, list):
        if value not in kind:
            return None, label + ": choose one of " + ", ".join(kind)
    elif kind == "yesno":
        if value not in YESNO:
            return None, label + ": yes or no"
    elif kind == "int":
        if not re.fullmatch(r"\d{1,5}", value):
            return None, label + ": a whole number"
    elif kind == "number":
        if not re.fullmatch(r"\d{1,3}(\.\d{1,3})?", value):
            return None, label + ": a number like 1 or 1.5"
    elif kind == "colour":
        if value and not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            return None, label + ": a colour like #9E1B2C, or empty"
    elif kind == "zip":
        if value and not re.fullmatch(r"\d{5}", value):
            return None, label + ": 5 digits, or empty"
    if len(value) > 2000:
        return None, label + ": too long"
    return value, None


# ---------------------------------------------------------------- password and sessions

def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200000).hex()
    return {"salt": salt, "hash": digest}


def check_password(password):
    try:
        with open(PASSWORD_FILE, encoding="utf-8") as f:
            stored = json.load(f)
    except (OSError, ValueError):
        return False
    return hmac.compare_digest(hash_password(password, stored["salt"])["hash"], stored["hash"])


def set_password(password):
    tmp = PASSWORD_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(hash_password(password), f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, PASSWORD_FILE)


SESSIONS = {}   # token -> (expires, csrf token)
LOCK = threading.Lock()
FAILS = {"count": 0, "until": 0}


def new_session():
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    with LOCK:
        now = time.time()
        for t in [t for t, (exp, _) in SESSIONS.items() if exp < now]:
            del SESSIONS[t]
        SESSIONS[token] = (now + SESSION_HOURS * 3600, csrf)
    return token


# ---------------------------------------------------------------- things the page can do

def run(cmd, timeout=180):
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
        return p.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return "(still running after %d seconds; stopped)" % timeout
    except OSError as e:
        return str(e)


def restart_slideshow():
    run(["systemctl", "--no-block", "restart", SERVICE], timeout=20)


def service_state():
    return run(["systemctl", "is-active", SERVICE], timeout=10).strip() or "unknown"


def recent_log(lines=60):
    return run(["journalctl", "-u", SERVICE, "-n", str(lines), "--no-pager", "-o", "short"], timeout=20)


def key_file(values):
    return values.get("GOOGLE_KEY_FILE") or "/etc/av-display-google.json"


def key_email(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f).get("client_email", "")
    except (OSError, ValueError):
        return ""


def save_key(path, text):
    try:
        data = json.loads(text)
    except ValueError:
        return "That isn't a Google key file (it should be a .json file)."
    if not isinstance(data, dict) or data.get("type") != "service_account" or \
            not data.get("client_email") or not data.get("private_key"):
        return "That .json file isn't a service account key (see the README)."
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return None


LOGO_KINDS = [(b"\x89PNG", "png"), (b"\xff\xd8", "jpeg"), (b"GIF8", "gif")]


PEEK_PICTURE = os.path.join(STATE_DIR, "peek-picture")   # April Fools': the picture that pops in
EMPTY_PICTURE = os.path.join(STATE_DIR, "empty-picture")   # the fixed photo for an empty lessons box


def logo_path(values):
    return values.get("DASHBOARD_LOGO") or os.path.join(STATE_DIR, "logo.png")


def logo_kind(data):
    for magic, kind in LOGO_KINDS:
        if data.startswith(magic):
            return kind
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if b"<svg" in data[:2000]:
        return "svg+xml"
    return None


def addresses():
    try:
        out = run(["hostname", "-I"], timeout=5).split()
        return [a for a in out if ":" not in a] or out
    except Exception:
        return []


def upload_name(name):
    """A safe file name for an upload, or None if it isn't a photo, video, PDF or .url file."""
    name = os.path.basename(name.replace("\\", "/")).strip()
    name = re.sub(r"[^A-Za-z0-9 ._()&,'+-]", "_", name).lstrip(". ")[:150]
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in IMAGE_EXT | VIDEO_EXT | PAGE_EXT | CONVERT_EXT:
        return None
    return name


def uploads():
    try:
        names = sorted(n for n in os.listdir(UPLOAD_DIR) if not n.startswith(".") and upload_name(n) == n)
    except OSError:
        return []
    out = []
    for n in names:
        st = os.stat(os.path.join(UPLOAD_DIR, n))
        out.append((n, st.st_size, st.st_mtime))
    return out


def size_text(n):
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return ("%d %s" % (n, unit)) if unit == "bytes" else ("%.1f %s" % (n, unit))
        n /= 1024.0


# ---------------------------------------------------------------- the page

CSS = """
:root { --bg:#f4f6f9; --card:#fff; --ink:#1b2430; --muted:#5e6b7a; --line:#dde3ea;
        --accent:#1f5fae; --ok:#1f7a45; --bad:#b3261e; }
* { box-sizing:border-box; }
body { margin:0; font:16px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
       background:var(--bg); color:var(--ink); }
header { background:#14213d; color:#fff; padding:14px 20px; display:flex; align-items:center;
         gap:16px; flex-wrap:wrap; }
header h1 { font-size:20px; margin:0; flex:1; }
header a { color:#cfe0ff; text-decoration:none; }
main { max-width:860px; margin:0 auto; padding:20px 16px 60px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:18px 20px;
        margin-bottom:18px; }
.card h2 { font-size:18px; margin:0 0 12px; }
details.fold { padding:0; }
details.fold > summary { list-style:none; cursor:pointer; padding:16px 20px; display:flex; align-items:center;
       gap:10px; border-radius:12px; }
details.fold > summary::-webkit-details-marker { display:none; }
details.fold > summary::before { content:"\\25B8"; color:var(--muted); font-size:15px; transition:transform .15s; }
details.fold[open] > summary::before { transform:rotate(90deg); }
details.fold > summary:hover { background:#f6f8fb; }
details.fold > summary h2 { margin:0; }
details.fold > .inner { padding:0 20px 18px; }
.row { display:grid; grid-template-columns:minmax(0,15em) minmax(0,1fr); gap:6px 16px;
       padding:10px 0; border-top:1px solid var(--line); }
.row:first-of-type { border-top:0; }
.row label { font-weight:600; padding-top:7px; }
.help { color:var(--muted); font-size:14px; margin-top:4px; }
input[type=text], input[type=password], select, textarea { width:100%; font:inherit; padding:7px 10px;
       border:1px solid #b9c3cf; border-radius:8px; background:#fff; color:inherit; }
textarea { min-height:4.5em; font-family:ui-monospace,Menlo,Consolas,monospace; font-size:14px; }
button, .button { font:inherit; font-weight:600; padding:9px 16px; border-radius:8px; border:0;
       background:var(--accent); color:#fff; cursor:pointer; text-decoration:none; display:inline-block; }
button.quiet { background:#e6ebf1; color:var(--ink); }
.actions { display:flex; gap:10px; flex-wrap:wrap; align-items:center; }
.sticky { position:sticky; bottom:0; background:var(--bg); padding:12px 0; border-top:1px solid var(--line); }
.msg { padding:12px 16px; border-radius:10px; margin-bottom:18px; }
.msg.ok { background:#e3f3e9; color:var(--ok); } .msg.bad { background:#fbe5e3; color:var(--bad); }
pre { background:#0f1722; color:#d8e1ea; padding:14px; border-radius:10px; overflow:auto;
      font-size:13px; max-height:32em; white-space:pre-wrap; word-break:break-word; }
.status { display:flex; gap:24px; flex-wrap:wrap; }
.status b { display:block; font-size:13px; color:var(--muted); font-weight:600; }
.files { display:grid; grid-template-columns:repeat(auto-fill,minmax(170px,1fr)); gap:14px; }
.file { border:1px solid var(--line); border-radius:10px; overflow:hidden; background:#fff; }
.file .thumb { height:110px; background:#e9eef4 center/cover no-repeat; display:flex; align-items:center;
               justify-content:center; font-size:34px; color:var(--muted); }
.file .info { padding:8px 10px; font-size:13px; word-break:break-all; }
.file form { padding:0 10px 10px; } .file button { padding:5px 10px; font-size:13px; }
.drop { border:2px dashed #9fb2c8; border-radius:12px; padding:28px; text-align:center; color:var(--muted); }
.drop.over { background:#e7f0fb; border-color:var(--accent); }
.bar { height:8px; background:#e6ebf1; border-radius:4px; overflow:hidden; margin-top:4px; }
.bar div { height:100%; width:0; background:var(--accent); }
.dot { display:inline-block; width:10px; height:10px; border-radius:50%; margin-right:6px; }
img.preview { width:100%; border-radius:8px; border:1px solid var(--line); }
code { background:#eef2f6; padding:1px 5px; border-radius:4px; }
@media (max-width:640px) { .row { grid-template-columns:1fr; } .row label { padding-top:0; } }
"""


def esc(s):
    return html.escape(str(s), quote=True)


def page(title, body, csrf=None):
    nav = ('<a href="/">Settings</a><a href="/media">Photos and videos</a><a href="/log">Log</a>'
           '<form method="post" action="/logout" style="margin:0"><input type="hidden" name="csrf" value="{csrf}">'
           '<button class="quiet" style="padding:5px 12px">Sign out</button></form>').replace("{csrf}", esc(csrf)) if csrf else ""
    return ("<!doctype html><html lang=en><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>" + esc(title) + " – AV Display</title><style>" + CSS + "</style></head><body>"
            "<header><h1>AV Display – " + esc(socket.gethostname()) + "</h1>" + nav + "</header>"
            "<main>" + body + "</main></body></html>")


def field(key, label, kind, help_text, value, theme="hudson"):
    name = esc(key)
    if isinstance(kind, tuple) and kind[0] == "checks":
        ticked = set(value.split(",")) if value else set()
        boxes = "".join(
            '<label style="display:block;font-weight:normal;margin:3px 0"><input type=checkbox name="%s" '
            'value="%s"%s> %s</label>' % (name, esc(k), " checked" if k in ticked else "", esc(text))
            for k, text in kind[1])
        control = '<input type=hidden name="%s" value=""><div>%s</div>' % (name, boxes)
        help_html = '<div class="help">%s</div>' % esc(help_text) if help_text else ""
        return ('<div class="row"><label>%s</label><div>%s%s</div></div>' % (esc(label), control, help_html))
    if kind == "yesno" or isinstance(kind, list):
        choices = YESNO if kind == "yesno" else kind
        if value not in choices:
            choices = [value] + list(choices)
        opts = "".join('<option%s>%s</option>' % (" selected" if c == value else "", esc(c)) for c in choices)
        control = '<select id="%s" name="%s">%s</select>' % (name, name, opts)
    elif kind == "lines":
        control = '<textarea id="%s" name="%s" spellcheck=false>%s</textarea>' % (
            name, name, esc("\n".join(value.split())))
    elif kind == "colour":
        default = THEMES.get(theme, THEMES.get("hudson", {})).get(COLOUR_KEYS.get(key, ""), "#808080")
        picker = value if re.fullmatch(r"#[0-9A-Fa-f]{6}", value) else default
        control = ('<div class="actions"><input type=color value="%s" aria-label="Pick" '
                   'oninput="this.nextElementSibling.value=this.value" style="width:56px;height:38px;padding:2px">'
                   '<input type=text id="%s" name="%s" value="%s" placeholder="%s (the theme\'s)" '
                   'style="width:16em" oninput="if(/^#[0-9a-fA-F]{6}$/.test(this.value))this.previousElementSibling.value=this.value">'
                   '<button type=button class="quiet" onclick="this.previousElementSibling.value=\'\'">Use the theme\'s</button>'
                   '</div>') % (picker, name, name, esc(value), esc(default))
    elif kind == "password":
        hint = "(a password is set)" if value else "(none)"
        control = ('<input type=password id="%s" name="%s" autocomplete=new-password placeholder="%s">'
                   % (name, name, esc(hint)))
    else:
        control = '<input type=text id="%s" name="%s" value="%s" spellcheck=false>' % (name, name, esc(value))
    help_html = '<div class="help">%s</div>' % esc(help_text) if help_text else ""
    return ('<div class="row"><label for="%s">%s</label><div>%s%s</div></div>'
            % (name, esc(label), control, help_html))


def settings_page(values, csrf, message=None, ok=True, output=None, bad_keys=None):
    state = service_state()
    colour = "var(--ok)" if state == "active" else "var(--bad)"
    addr = ", ".join("http://" + a for a in addresses()) or "?"
    body = ""
    if message:
        body += '<div class="msg %s">%s</div>' % ("ok" if ok else "bad", esc(message))
    if output is not None:
        body += '<div class="card"><h2>Result</h2><pre>%s</pre></div>' % esc(output)
    body += ('<div class="card"><h2>Status</h2><div class="status">'
             '<div><b>Slideshow</b><span class="dot" style="background:%s"></span>%s</div>'
             '<div><b>This page</b>%s</div></div>'
             '<div class="actions" style="margin-top:14px">'
             '<form method="post" action="/restart"><input type=hidden name=csrf value="%s">'
             '<button class="quiet">Restart the slideshow</button></form>'
             '<form method="post" action="/sync"><input type=hidden name=csrf value="%s">'
             '<button class="quiet">Copy the network folder now</button></form>'
             '<form method="post" action="/check"><input type=hidden name=csrf value="%s">'
             '<button class="quiet">Test the dashboard sheets and calendars</button></form>'
             '<form method="post" action="/decorations"><input type=hidden name=csrf value="%s">'
             '<button class="quiet">When do the decorations come on?</button></form>'
             '</div></div>') % (colour, esc(state), esc(addr), csrf, csrf, csrf, csrf)
    if os.path.exists(PREVIEW):
        body += ('<div class="card"><h2>Dashboard right now</h2><img class="preview" src="/preview.png?%d" '
                 'alt="The dashboard slide"></div>') % int(os.path.getmtime(PREVIEW))
    body += ('<div class="actions" style="justify-content:flex-end;margin:-6px 0 10px">'
             '<button type=button class="quiet" id=foldall style="padding:5px 12px">Open or close all</button></div>')
    body += '<form method="post" action="/save"><input type=hidden name=csrf value="%s">' % csrf
    bad = set(bad_keys or ())
    for section, items in SETTINGS:
        inner = "".join(field(key, label, kind, help_text, values.get(key, ""), values.get("DASHBOARD_THEME") or "hudson")
                        for key, label, kind, help_text in items)
        body += fold("s-" + section, section, inner, open_=any(k in bad for k, *_ in items))
    body += ('<div class="sticky actions"><button>Save and restart the slideshow</button>'
             '<span class="help">The screen goes dark for a few seconds while it restarts.</span></div></form>')
    logo = logo_path(values)
    has_logo = os.path.isfile(logo)
    body += ('<details class="card fold" data-fold="logo"><summary><h2>Logo (for the dashboard)</h2></summary><div class="inner">%s'
             '<p class="help">A PNG with a see-through background looks best (white or light-coloured, since '
             'the header is dark blue). It appears before the title within a minute.</p>'
             '<div class="actions"><label class="button quiet" style="background:#e6ebf1;color:inherit">'
             'Choose a logo<input type=file id=logofile accept="image/png,image/jpeg,image/gif,image/webp,image/svg+xml" hidden></label>'
             '%s<span class="help" id=logomsg></span></div>'
             '<script>document.getElementById("logofile").onchange=function(e){var f=e.target.files[0];if(!f)return;'
             'var m=document.getElementById("logomsg");m.textContent="Uploading...";var x=new XMLHttpRequest();'
             'x.open("POST","/logo");x.setRequestHeader("X-CSRF",%s);x.onloadend=function(){'
             'if(x.status===200)location.reload();else m.textContent=x.responseText||"Upload failed"};x.send(f)};</script>'
             '</div></details>') % (
        ('<p><img src="/logo.png?%d" alt="Current logo" style="max-height:88px;max-width:260px;'
         'background:#13243A;padding:10px;border-radius:8px"></p>' % int(os.path.getmtime(logo))) if has_logo else
        '<p>No logo yet.</p>',
        ('<form method="post" action="/logo-delete" style="margin:0"><input type=hidden name=csrf value="%s">'
         '<button class="quiet">Remove logo</button></form>' % csrf) if has_logo else "",
        json.dumps(csrf))
    fixed_note = ("" if values.get("DASHBOARD_EMPTY_PICK") == "fixed" else
                  " <b>Which photo</b> (under Dashboard) is set to rotate, so pick fixed there to use it.")
    body += picture_card(
        "empty", "Picture for an empty box", EMPTY_PICTURE, "/empty", "/empty.png", "/empty-delete", csrf,
        "Shown, and kept, in the lessons box when there are no lessons or clubs to list. A poster, "
        "the school crest, a photo from a phone..." + fixed_note,
        "No picture yet (fixed then uses the first photo in the slideshow, by name).")
    body += picture_card(
        "peek", "April Fools' pop-in picture", PEEK_PICTURE, "/peek", "/peek.png", "/peek-delete", csrf,
        "On 1 April (or whenever Decorations is aprilfools), this picture pops up from the bottom right "
        "corner every few minutes with its caption, then drops back. A pet, a mascot, a teacher who "
        "agreed to it... A photo from a phone is fine.", "No picture yet (the ducks still fly).")
    email = key_email(key_file(values))
    body += ('<details class="card fold" data-fold="key"><summary><h2>Google key (for the dashboard and Google Drive)</h2></summary><div class="inner">'
             '<p>%s</p>'
             '<form method="post" action="/key" id="keyform"><input type=hidden name=csrf value="%s">'
             '<input type=file accept=".json,application/json" id="keyfile">'
             '<textarea name="key" id="keytext" hidden></textarea>'
             '<div class="actions" style="margin-top:10px"><button>Upload key</button></div></form>'
             '<script>document.getElementById("keyfile").onchange=function(e){var f=e.target.files[0];'
             'if(!f)return;var r=new FileReader();r.onload=function(){document.getElementById("keytext").value=r.result};'
             'r.readAsText(f)};</script></div></details>') % (
        ("Key installed. Share each sheet, calendar and the Google Drive folder with <code>%s</code>." % esc(email)) if email
        else "No key yet. Create one as described in the README, then choose the .json file here.", csrf)
    body += ('<details class="card fold" data-fold="password"><summary><h2>Password for this page</h2></summary><div class="inner">'
             '<form method="post" action="/password"><input type=hidden name=csrf value="%s">'
             '<div class="row"><label for=p1>New password</label><div><input type=password id=p1 name=p1 autocomplete=new-password></div></div>'
             '<div class="row"><label for=p2>Again</label><div><input type=password id=p2 name=p2 autocomplete=new-password></div></div>'
             '<div class="actions"><button class="quiet">Change password</button></div></form></div></details>') % csrf
    return page("Settings", body + FOLD_JS, csrf)


def picture_card(key, title, path, upload_url, view_url, delete_url, csrf, help_html, none_text):
    """A settings card with one uploaded picture: shows it, and buttons to choose or remove it.
    HELP_HTML is trusted (written here)."""
    has = os.path.isfile(path)
    shown = ('<p><img src="%s?%d" alt="" style="max-height:160px;max-width:260px;border-radius:10px"></p>'
             % (view_url, int(os.path.getmtime(path)))) if has else "<p>%s</p>" % esc(none_text)
    remove = ('<form method="post" action="%s" style="margin:0"><input type=hidden name=csrf value="%s">'
              '<button class="quiet">Remove picture</button></form>' % (delete_url, csrf)) if has else ""
    return fold(key, title,
                '%s<p class="help">%s</p>'
                '<div class="actions"><label class="button quiet" style="background:#e6ebf1;color:inherit">'
                'Choose a picture<input type=file id=%sfile accept="image/png,image/jpeg,image/gif,image/webp" hidden></label>'
                '%s<span class="help" id=%smsg></span></div>'
                '<script>document.getElementById("%sfile").onchange=function(e){var f=e.target.files[0];if(!f)return;'
                'var m=document.getElementById("%smsg");m.textContent="Uploading...";var x=new XMLHttpRequest();'
                'x.open("POST","%s");x.setRequestHeader("X-CSRF",%s);x.onloadend=function(){'
                'if(x.status===200)location.reload();else m.textContent=x.responseText||"Upload failed"};x.send(f)};</script>'
                % (shown, help_html, key, remove, key, key, key, upload_url, json.dumps(csrf)))


def fold(key, title, inner, open_=False):
    """A card that folds up to its title; the page remembers which ones were left open."""
    return ('<details class="card fold" data-fold="%s"%s><summary><h2>%s</h2></summary>'
            '<div class="inner">%s</div></details>' % (esc(key), " open" if open_ else "", esc(title), inner))


FOLD_JS = """<script>
(function () {
  var folds = document.querySelectorAll('details.fold'), open = {};
  try { open = JSON.parse(localStorage.getItem('avd-open') || '{}'); } catch (e) {}
  folds.forEach(function (d) {
    if (open[d.dataset.fold]) d.open = true;
    d.addEventListener('toggle', function () {
      open[d.dataset.fold] = d.open;
      try { localStorage.setItem('avd-open', JSON.stringify(open)); } catch (e) {}
    });
  });
  var all = document.getElementById('foldall');
  if (all) all.onclick = function () {
    var shut = Array.prototype.some.call(folds, function (d) { return !d.open; });
    folds.forEach(function (d) { d.open = shut; });
  };
})();
</script>"""


def media_page(csrf, message=None, ok=True):
    values = read_settings()
    if values.get("NETWORK_SHARE"):
        where = "the network folder (%s)" % values["NETWORK_SHARE"]
    else:
        where = "the folder on the Pi (%s)" % (values.get("MEDIA_DIR") or "?")
    body = ""
    if message:
        body += '<div class="msg %s">%s</div>' % ("ok" if ok else "bad", esc(message))
    try:
        free = shutil.disk_usage(STATE_DIR).free
    except OSError:
        free = 0
    body += ('<div class="card"><h2>Add photos and videos</h2>'
             '<p>Files added here are shown along with %s, mixed in by name, so you can number them '
             '(01-welcome.jpg) to set the order. A plugged-in USB stick still replaces everything. A file '
             'with the same name as one already here replaces it. New files appear within a minute.</p>'
             '<div class="drop" id="drop">Drag photos and videos here, or '
             '<label style="color:var(--accent);cursor:pointer;font-weight:600">choose files'
             '<input type=file id=pick multiple hidden accept="image/*,video/*,.url,.mkv,.h264,.pdf,.heic,.heif,.webp"></label>'
             '<div class="help">Photos (jpg, png, gif, iPhone heic, webp), videos (mp4, mov, mkv, ...), '
             'PDFs (each page a slide, up to 20) and .url web pages. '
             '%s free on the Pi.</div></div><div id="progress"></div></div>') % (esc(where), esc(size_text(free)))
    files = uploads()
    body += '<div class="card"><h2>Added here (%d)</h2>' % len(files)
    if not files:
        body += '<p class="help">Nothing yet.</p>'
    else:
        body += '<div class="files">'
        for name, size, mtime in files:
            ext = name.rsplit(".", 1)[-1].lower()
            if ext in IMAGE_EXT | {"webp"}:
                thumb = '<div class="thumb" style="background-image:url(\'/file/%s?%d\')"></div>' % (
                    esc(quote_url(name)), int(mtime))
            else:
                thumb = '<div class="thumb">%s</div>' % (
                    "&#9654;" if ext in VIDEO_EXT else "&#128196;" if ext == "pdf"
                    else "&#128444;" if ext in CONVERT_EXT else "&#127760;")
            body += ('<div class="file">%s<div class="info"><b>%s</b><br>%s</div>'
                     '<form method="post" action="/delete" onsubmit="return confirm(\'Delete %s?\')">'
                     '<input type=hidden name=csrf value="%s"><input type=hidden name=name value="%s">'
                     '<button class="quiet">Delete</button></form></div>') % (
                thumb, esc(name), esc(size_text(size)), esc(name.replace("'", "")), csrf, esc(name))
        body += "</div>"
    body += "</div>"
    body += """<script>
var csrf = %s, queue = [], busy = false;
function add(list) { for (var i = 0; i < list.length; i++) queue.push(list[i]); next(); }
function next() {
  if (busy) return;
  var f = queue.shift();
  if (!f) { location.reload(); return; }
  busy = true;
  var row = document.createElement('div');
  row.innerHTML = '<div class="help"></div><div class="bar"><div></div></div>';
  row.firstChild.textContent = f.name;
  document.getElementById('progress').appendChild(row);
  var x = new XMLHttpRequest();
  x.open('POST', '/upload?name=' + encodeURIComponent(f.name));
  x.setRequestHeader('X-CSRF', csrf);
  x.upload.onprogress = function (e) {
    if (e.lengthComputable) row.lastChild.firstChild.style.width = (100 * e.loaded / e.total) + '%%';
  };
  x.onloadend = function () {
    busy = false;
    if (x.status !== 200) {
      row.firstChild.textContent = f.name + ': ' + (x.responseText || 'upload failed');
      row.firstChild.style.color = 'var(--bad)';
      queue.length ? next() : null;
    } else { next(); }
  };
  x.send(f);
}
var drop = document.getElementById('drop');
document.getElementById('pick').onchange = function (e) { add(e.target.files); };
drop.ondragover = function (e) { e.preventDefault(); drop.className = 'drop over'; };
drop.ondragleave = function () { drop.className = 'drop'; };
drop.ondrop = function (e) { e.preventDefault(); drop.className = 'drop'; add(e.dataTransfer.files); };
</script>""" % json.dumps(csrf)
    return page("Photos and videos", body, csrf)


def quote_url(name):
    from urllib.parse import quote as q
    return q(name)


def login_page(message=None):
    body = '<div class="card" style="max-width:420px;margin:40px auto"><h2>Sign in</h2>'
    if not os.path.exists(PASSWORD_FILE):
        body += ("<p>No password has been set for this page yet. On the Pi, run "
                 "<code>sudo av-display --web-password</code>.</p></div>")
        return page("Sign in", body)
    if message:
        body += '<div class="msg bad">%s</div>' % esc(message)
    body += ('<form method="post" action="/login"><p><input type=password name=password autofocus '
             'autocomplete=current-password placeholder="Password"></p><button>Sign in</button></form></div>')
    return page("Sign in", body)


# ---------------------------------------------------------------- the web server

class Handler(BaseHTTPRequestHandler):
    server_version = "AVDisplay"

    def log_message(self, fmt, *args):   # quiet: only errors go to the log
        pass

    def session(self):
        cookie = self.headers.get("Cookie", "")
        m = re.search(r"(?:^|;\s*)avd=([A-Za-z0-9_-]+)", cookie)
        if not m:
            return None, None
        with LOCK:
            item = SESSIONS.get(m.group(1))
        if not item or item[0] < time.time():
            return None, None
        return m.group(1), item[1]

    def send(self, body, status=200, ctype="text/html; charset=utf-8", headers=()):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def redirect(self, where, headers=()):
        self.send(b"", 303, headers=[("Location", where)] + list(headers))

    def do_GET(self):
        path = urlparse(self.path).path
        token, csrf = self.session()
        if not token:
            return self.send(login_page())
        if path == "/":
            return self.send(settings_page(read_settings(), csrf))
        if path == "/log":
            body = ('<div class="card"><h2>Slideshow log (newest at the bottom)</h2><pre>%s</pre>'
                    '<a class="button quiet" href="/log" style="background:#e6ebf1;color:inherit">Refresh</a></div>'
                    % esc(recent_log()))
            return self.send(page("Log", body, csrf))
        if path == "/media":
            return self.send(media_page(csrf))
        if path.startswith("/file/"):
            from urllib.parse import unquote
            name = unquote(path[len("/file/"):])
            full = os.path.join(UPLOAD_DIR, name)
            if upload_name(name) == name and name.rsplit(".", 1)[-1].lower() in IMAGE_EXT | {"webp"} and os.path.isfile(full):
                ext = name.rsplit(".", 1)[-1].lower()
                ctype = {"jpg": "image/jpeg", "jpeg": "image/jpeg"}.get(ext, "image/" + ext)
                with open(full, "rb") as f:
                    return self.send(f.read(), ctype=ctype)
        if path == "/logo.png":
            logo = logo_path(read_settings())
            if os.path.isfile(logo):
                with open(logo, "rb") as f:
                    data = f.read()
                kind = logo_kind(data)
                if kind:
                    return self.send(data, ctype="image/" + kind,
                                     headers=[("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")])
        pictures = {"/peek.png": PEEK_PICTURE, "/empty.png": EMPTY_PICTURE}
        if path in pictures and os.path.isfile(pictures[path]):
            with open(pictures[path], "rb") as f:
                data = f.read()
            kind = logo_kind(data)
            if kind and kind != "svg+xml":
                return self.send(data, ctype="image/" + kind)
        if path == "/preview.png" and os.path.exists(PREVIEW):
            with open(PREVIEW, "rb") as f:
                return self.send(f.read(), ctype="image/png")
        self.send(b"Not found", 404, ctype="text/plain")

    def form(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > 200000:
            return None
        data = parse_qs(self.rfile.read(length).decode("utf-8", "replace"), keep_blank_values=True)
        # (a checklist sends its name once per ticked box, after an empty one)
        return {k: v[0] if len(v) == 1 else ",".join(x for x in v if x) for k, v in data.items()}

    def do_POST(self):
        url = urlparse(self.path)
        path = url.path
        if path == "/upload":
            return self.upload(url)
        if path == "/logo":
            return self.upload_logo()
        if path == "/peek":
            return self.upload_peek()
        if path == "/empty-picture":
            return upload_picture(self, EMPTY_PICTURE, "The picture", 15, svg=False)
        form = self.form()
        if form is None:
            return self.send(b"Too large", 413, ctype="text/plain")
        if path == "/login":
            if time.time() < FAILS["until"]:
                return self.send(login_page("Too many tries. Wait a minute and try again."))
            if check_password(form.get("password", "")):
                FAILS["count"] = 0
                cookie = "avd=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=%d" % (new_session(), SESSION_HOURS * 3600)
                return self.redirect("/", [("Set-Cookie", cookie)])
            FAILS["count"] += 1
            if FAILS["count"] >= 5:
                FAILS["count"], FAILS["until"] = 0, time.time() + 60
            time.sleep(1)
            return self.send(login_page("Wrong password."), 401)
        token, csrf = self.session()
        if not token or not hmac.compare_digest(form.get("csrf", ""), csrf):
            return self.redirect("/")
        values = read_settings()
        if path == "/logout":
            with LOCK:
                SESSIONS.pop(token, None)
            return self.redirect("/", [("Set-Cookie", "avd=; Path=/; Max-Age=0")])
        if path == "/save":
            changes, errors, bad = {}, [], []
            for key in ALL:
                if key not in form:
                    continue
                if ALL[key][1] == "password" and form[key] == "":
                    continue   # empty = keep the current password
                value, err = clean(key, form[key])
                if err:
                    errors.append(err)
                    bad.append(key)
                elif value != values.get(key, ""):
                    changes[key] = value
            if errors:
                merged = dict(values)
                merged.update({k: form[k] for k in form if k in ALL and ALL[k][1] != "password"})
                return self.send(settings_page(merged, csrf, "Not saved: " + "; ".join(errors), ok=False,
                                               bad_keys=bad))
            if not changes:
                return self.send(settings_page(values, csrf, "Nothing was changed."))
            write_settings(changes)
            restart_slideshow()
            names = ", ".join(ALL[k][0] for k in changes)
            return self.send(settings_page(read_settings(), csrf, "Saved (%s). The slideshow is restarting." % names))
        if path == "/empty-delete":
            if os.path.isfile(EMPTY_PICTURE):
                os.remove(EMPTY_PICTURE)
            return self.send(settings_page(values, csrf, "Picture removed. The dashboard updates within a minute."))
        if path == "/peek-delete":
            if os.path.isfile(PEEK_PICTURE):
                os.remove(PEEK_PICTURE)
            return self.send(settings_page(values, csrf, "Pop-in picture removed."))
        if path == "/logo-delete":
            logo = logo_path(values)
            if os.path.isfile(logo):
                os.remove(logo)
            return self.send(settings_page(values, csrf, "Logo removed. The dashboard updates within a minute."))
        if path == "/delete":
            name = form.get("name", "")
            full = os.path.join(UPLOAD_DIR, name)
            if upload_name(name) == name and os.path.isfile(full):
                os.remove(full)
                return self.send(media_page(csrf, "Deleted %s." % name))
            return self.send(media_page(csrf, "Couldn't find %s." % name, ok=False))
        if path == "/restart":
            restart_slideshow()
            return self.send(settings_page(values, csrf, "The slideshow is restarting."))
        if path == "/sync":
            out = run([AV_DISPLAY, "--sync"], timeout=600)
            return self.send(settings_page(values, csrf, "Network folder copied.", output=out))
        if path == "/check":
            out = run([AV_DISPLAY, "--dashboard"], timeout=180)
            return self.send(settings_page(values, csrf, output=out))
        if path == "/decorations":
            out = run([AV_DISPLAY, "--decorations"], timeout=180)
            return self.send(settings_page(values, csrf, output=out))
        if path == "/key":
            err = save_key(key_file(values), form.get("key", ""))
            if err:
                return self.send(settings_page(values, csrf, err, ok=False))
            restart_slideshow()
            return self.send(settings_page(values, csrf, "Google key saved. The slideshow is restarting."))
        if path == "/password":
            p1, p2 = form.get("p1", ""), form.get("p2", "")
            if len(p1) < 6:
                return self.send(settings_page(values, csrf, "Use at least 6 characters.", ok=False))
            if p1 != p2:
                return self.send(settings_page(values, csrf, "The two passwords are different.", ok=False))
            set_password(p1)
            return self.send(settings_page(values, csrf, "Password changed."))
        self.send(b"Not found", 404, ctype="text/plain")


def upload(self, url):
    """POST /upload?name=FILE with the file as the body (sent by the page's script)."""
    def fail(status, text):
        self.close_connection = True   # the rest of the body is not read
        return self.send(text, status, ctype="text/plain; charset=utf-8")
    token, csrf = self.session()
    if not token or not hmac.compare_digest(self.headers.get("X-CSRF", ""), csrf):
        return fail(403, "Signed out: reload the page and sign in again.")
    raw = parse_qs(url.query).get("name", [""])[0]
    name = upload_name(raw)
    if not name:
        return fail(400, "Only photos, videos and .url files can be added.")
    try:
        length = int(self.headers.get("Content-Length") or -1)
    except ValueError:
        length = -1
    if length < 0:
        return fail(411, "Missing file size.")
    if length > MAX_UPLOAD:
        return fail(413, "Too big (8 GB at most).")
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    if shutil.disk_usage(UPLOAD_DIR).free - length < KEEP_FREE:
        return fail(507, "Not enough space left on the Pi's SD card.")
    tmp = os.path.join(UPLOAD_DIR, "." + name + ".part")   # hidden: not shown until complete
    left = length
    try:
        with open(tmp, "wb") as f:
            while left > 0:
                chunk = self.rfile.read(min(left, 1024 * 1024))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        if left:
            raise IOError("the upload was cut off")
        os.chmod(tmp, 0o644)
        os.replace(tmp, os.path.join(UPLOAD_DIR, name))
    except (IOError, OSError) as e:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return fail(500, "Upload failed: %s" % e)
    self.send("ok", ctype="text/plain")


Handler.upload = upload


def upload_logo(self):
    """POST /logo with the picture as the body."""
    return upload_picture(self, logo_path(read_settings()), "The logo", 3, svg=True)


def upload_peek(self):
    """POST /peek: the April Fools' pop-in picture (a phone photo is fine)."""
    return upload_picture(self, PEEK_PICTURE, "The picture", 15, svg=False)


def upload_picture(self, path, what, megabytes, svg):
    def fail(status, text):
        self.close_connection = True
        return self.send(text, status, ctype="text/plain; charset=utf-8")
    token, csrf = self.session()
    if not token or not hmac.compare_digest(self.headers.get("X-CSRF", ""), csrf):
        return fail(403, "Signed out: reload the page and sign in again.")
    try:
        length = int(self.headers.get("Content-Length") or -1)
    except ValueError:
        length = -1
    if length < 0 or length > megabytes * 1024 * 1024:
        return fail(413, "%s must be smaller than %d MB." % (what, megabytes))
    data = self.rfile.read(length)
    kind = logo_kind(data) if len(data) == length else None
    if not kind or (kind == "svg+xml" and not svg):
        return fail(400, "That isn't a PNG, JPEG, GIF or WebP picture%s." % (" (or SVG)" if svg else ""))
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)
    self.send("ok", ctype="text/plain")


Handler.upload_logo = upload_logo
Handler.upload_peek = upload_peek


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=80)
    s.add_argument("--bind", default="")
    w = sub.add_parser("password")
    w.add_argument("password", nargs="?")
    args = p.parse_args()
    if args.cmd == "password":
        pw = args.password
        if pw is None:
            pw = getpass.getpass("New password for the settings page: ")
            if pw != getpass.getpass("Again: "):
                sys.exit("The two passwords are different.")
        if len(pw) < 6:
            sys.exit("Use at least 6 characters.")
        set_password(pw)
        print("Password set. Open http://%s/ in a browser." % (addresses() or [socket.gethostname()])[0])
    elif args.cmd == "serve":
        ThreadingHTTPServer.daemon_threads = True
        ThreadingHTTPServer((args.bind, args.port), Handler).serve_forever()
    else:
        p.print_help()


if __name__ == "__main__":
    main()
