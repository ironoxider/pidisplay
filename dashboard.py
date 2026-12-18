#!/usr/bin/env python3
"""AV Display "Today" dashboard: what is happening now, from Google Sheets and Google Calendar,
plus the weather.

Reads tabs from one or more Google Sheets (or, for testing, folders of .csv files). A tab is
recognised by its name, so any sheet can hold any of them:

  Bells    Period | Start | End                       the daily bell schedule
  Lessons  Day | Period (or Time) | Student | Instrument | Teacher | Room
           (after-school lessons: leave Period empty and put the time, e.g. 3:15 PM - 3:45 PM)
  Clubs    Day | Period (or Time) | Club | Room | Advisor
  Sports   Date | Time | Team | Opponent | Location
  Events   Date | Start | End | Event | Location     assemblies, picture day, "No school", ...

A Google Calendar can be a source too ("calendar:ID", or "calendar:sports:ID" to say what it
holds). Its events become Events rows (or Sports rows, if its name says sports/athletics),
for the next two weeks; an all-day event over several days counts on each of them.

Day/Date can be a date (12/9/2026, 2026-12-09, Dec 9) or weekdays (Mon, Tue/Thu, MWF,
Daily). Times like 10:05, 10:05 AM, 3pm, 3:00-4:30 are fine; a time from 1:00 to 6:59 with
no AM/PM is taken as afternoon.

  dashboard.py build ...   write the dashboard page; prints "changed" when it is different
  dashboard.py check ...   fetch now and print what was found (for testing)

The page is turned into a picture by av-display (Chromium) and shown as a slide. It also writes
"exclusive" or "rotate" to --mode-file: exclusive between periods, when the slideshow shows
only the dashboard.
"""

import argparse
import csv
import datetime as dt
import html
import json
import os
import re
import sys
import time

SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"
CALENDAR_API = "https://www.googleapis.com/calendar/v3/calendars"
CALENDAR_DAYS = 15   # how far ahead calendars are read

# Tab name -> kind (first match wins).
KINDS = [
    ("bells", ("bell",)),
    ("lessons", ("lesson", "music")),
    ("clubs", ("club", "activit")),
    ("sports", ("sport", "athlet", "game")),
    ("events", ("event", "assembl", "happening", "calendar", "request", "form response")),
]

# Column headings -> field (exact match first, then "contains").
COLUMNS = [
    ("day", ("day", "days", "date", "dates", "when")),
    ("period", ("period", "block")),
    ("start", ("start", "time", "from", "begins", "start time", "times")),
    ("end", ("end", "until", "to", "ends", "end time")),
    ("name", ("student", "name", "club", "team", "event", "activity", "title", "what")),
    ("detail", ("instrument", "opponent", "vs", "details", "detail", "notes", "description")),
    ("who", ("teacher", "advisor", "coach", "instructor", "leader")),
    ("place", ("room", "location", "where", "place", "venue", "home/away")),
    ("approved", ("approved", "approve", "ok to show", "on screen")),
]
# Columns a Google Form adds that are never shown (and must not be taken for a "time").
IGNORED_COLUMNS = ("timestamp", "email address", "email", "username")
# An Approved column: only rows ticked / marked like this are shown.
APPROVED = ("true", "yes", "y", "x", "\u2713", "\u2714", "approved", "ok", "1")

WEEKDAYS = {
    "mon": 0, "monday": 0, "m": 0,
    "tue": 1, "tues": 1, "tuesday": 1, "tu": 1, "t": 1,
    "wed": 2, "weds": 2, "wednesday": 2, "w": 2,
    "thu": 3, "thur": 3, "thurs": 3, "thursday": 3, "th": 3, "r": 3,
    "fri": 4, "friday": 4, "f": 4,
    "sat": 5, "saturday": 5, "sa": 5,
    "sun": 6, "sunday": 6, "su": 6,
}
EVERY_SCHOOL_DAY = {"", "daily", "every day", "everyday", "all", "weekdays", "each day", "school days"}
DATE_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y",
                "%d %B %Y", "%d %b %Y"]
SHORT_DATE_FORMATS = ["%m/%d", "%B %d", "%b %d", "%d %B", "%d %b"]


# ---------------------------------------------------------------- reading the sheets

def kind_of(tab):
    t = tab.lower()
    for kind, keys in KINDS:
        if any(k in t for k in keys):
            return kind
    return None


def sheet_id(source):
    m = re.search(r"/spreadsheets/d/([A-Za-z0-9_-]+)", source)
    return m.group(1) if m else source


def google_session(key_file, scope):
    """-> (session, service account email), read-only, with the service account key."""
    if not os.path.isfile(key_file):
        raise RuntimeError(f"no Google key file at {key_file} (see 'Letting the Pi read the "
                           "sheet' in the README)")
    try:
        from google.oauth2 import service_account
        from google.auth.transport.requests import AuthorizedSession
    except ImportError:
        raise RuntimeError("the Google modules are missing: sudo apt install python3-google-auth "
                           "python3-requests")

    creds = service_account.Credentials.from_service_account_file(
        key_file, scopes=[f"https://www.googleapis.com/auth/{scope}"])
    return AuthorizedSession(creds), creds.service_account_email


def google_reason(resp, email, what):
    """A plain explanation of a Google 403/404, with Google's own message."""
    try:
        msg = resp.json().get("error", {}).get("message", "")
    except ValueError:
        msg = ""
    low = msg.lower()
    if "has not been used" in low or "is disabled" in low or "not been enabled" in low:
        hint = ("the %s API is not turned on in the Google Cloud project: APIs & Services > Library, "
                "enable it, wait a few minutes" % what)
    elif resp.status_code == 404:
        hint = "not found: check the link/ID, and that it is shared with " + email
    elif "not supported for this document" in low:
        hint = "it is an .xlsx file: open it and use File > Save as Google Sheets, then use the new link"
    else:
        hint = "not shared with " + email + " (or sharing outside the school is blocked)"
    return "HTTP %d, %s. Google says: %s" % (resp.status_code, hint, msg or "(nothing)")


def fetch_google(source, key_file):
    """-> (title, {tab: rows}) for one spreadsheet, read with a service account (read-only)."""
    session, email = google_session(key_file, "spreadsheets.readonly")
    sid = sheet_id(source)
    meta = session.get(f"{SHEETS_API}/{sid}", timeout=30,
                       params={"fields": "properties.title,sheets.properties.title"})
    if meta.status_code in (400, 403, 404):
        raise RuntimeError("can't open the sheet: " + google_reason(meta, email, "Google Sheets"))
    meta.raise_for_status()
    info = meta.json()
    tabs = [s["properties"]["title"] for s in info.get("sheets", []) if kind_of(s["properties"]["title"])]
    data = {}
    if tabs:
        ranges = [("ranges", "'" + t.replace("'", "''") + "'") for t in tabs]
        resp = session.get(f"{SHEETS_API}/{sid}/values:batchGet", params=ranges, timeout=30)
        resp.raise_for_status()
        for tab, vr in zip(tabs, resp.json().get("valueRanges", [])):
            data[tab] = vr.get("values", [])
    return info.get("properties", {}).get("title", sid), data


def is_calendar(source):
    return source.lower().startswith("calendar:") or "calendar.google.com" in source or \
        bool(re.fullmatch(r"[^\s/@]+@[^\s/@]+\.[a-z]+", source.split(":", 1)[-1]))


def calendar_id(source):
    """'calendar:[sports:|events:]ID or link' -> (kind or None, calendar ID)."""
    from urllib.parse import urlparse, parse_qs, unquote
    import base64
    s = re.sub(r"(?i)^calendar:", "", source.strip())
    kind = None
    m = re.match(r"(?i)(sports|events):(.*)", s)
    if m:
        kind, s = m.group(1).lower(), m.group(2)
    if s.startswith("http"):
        q = parse_qs(urlparse(s).query)
        if q.get("src"):
            s = q["src"][0]
        elif q.get("cid"):
            s = q["cid"][0]
            if "@" not in s:   # "Add to calendar" links hold the ID base64-encoded
                try:
                    s = base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)).decode()
                except ValueError:
                    pass
        else:
            m = re.search(r"/ical/([^/]+)/", s)
            if m:
                s = m.group(1)
    return kind, unquote(s)


def calendar_rows(events, today, days=CALENDAR_DAYS):
    """Calendar API events -> sheet-style rows: Date | Start | End | Title | Location."""
    rows = [["Date", "Start", "End", "Title", "Location"]]
    last = today + dt.timedelta(days=days)
    for ev in events:
        title = norm(ev.get("summary"))
        if ev.get("status") == "cancelled" or not title:
            continue   # (no title: the calendar is shared as free/busy only)
        start, end = ev.get("start", {}), ev.get("end", {})
        place = norm(ev.get("location"))
        if "date" in start:   # all day, maybe several days (the end date is the day after)
            d = dt.date.fromisoformat(start["date"])
            stop = dt.date.fromisoformat(end.get("date", start["date"]))
            stop = max(stop, d + dt.timedelta(days=1))
            while d < stop and d <= last:
                if d >= today:
                    rows.append([d.isoformat(), "", "", title, place])
                d += dt.timedelta(days=1)
        elif "dateTime" in start:   # in the Pi's own time zone
            a = dt.datetime.fromisoformat(start["dateTime"].replace("Z", "+00:00")).astimezone()
            b = dt.datetime.fromisoformat(end.get("dateTime", start["dateTime"]).replace("Z", "+00:00")).astimezone()
            rows.append([a.date().isoformat(), a.strftime("%H:%M"),
                         b.strftime("%H:%M") if b.date() == a.date() else "", title, place])
    return rows


def fetch_calendar(source, key_file, now=None):
    """-> (title, {"Events" or "Sports": rows}) for the next CALENDAR_DAYS days of a calendar."""
    from urllib.parse import quote
    kind, cid = calendar_id(source)
    session, email = google_session(key_file, "calendar.readonly")
    url = f"{CALENDAR_API}/{quote(cid, safe='')}"
    meta = session.get(url, timeout=30, params={"fields": "summary"})
    if meta.status_code in (403, 404):
        raise RuntimeError(f"can't open the calendar {cid}: " +
                           google_reason(meta, email, "Google Calendar").replace(
                               "not shared with " + email, "not shared with " + email + " (\"See all event details\")"))
    meta.raise_for_status()
    title = meta.json().get("summary", cid)
    now = (now or dt.datetime.now()).astimezone()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    events, page = [], None
    while True:
        params = {"singleEvents": "true", "orderBy": "startTime", "maxResults": 2500,
                  "timeMin": start.isoformat(),
                  "timeMax": (start + dt.timedelta(days=CALENDAR_DAYS + 1)).isoformat(),
                  "fields": "nextPageToken,items(status,summary,location,start,end)"}
        if page:
            params["pageToken"] = page
        resp = session.get(f"{url}/events", params=params, timeout=30)
        resp.raise_for_status()
        body = resp.json()
        events += body.get("items", [])
        page = body.get("nextPageToken")
        if not page:
            break
    if not kind:
        kind = "sports" if kind_of(title) == "sports" else "events"
    return title, {kind.capitalize(): calendar_rows(events, start.date())}


def fetch_local(path):
    """A folder of .csv files (file name = tab name) or one .csv file. For testing / offline."""
    files = [path] if os.path.isfile(path) else sorted(
        os.path.join(path, f) for f in os.listdir(path) if f.lower().endswith(".csv"))
    data = {}
    for f in files:
        tab = os.path.splitext(os.path.basename(f))[0]
        if kind_of(tab):
            with open(f, newline="", encoding="utf-8-sig") as fh:
                data[tab] = list(csv.reader(fh))
    return os.path.basename(path.rstrip("/")), data


def refresh_cache(sources, key_file, cache_file, max_age_minutes, force=False, log=print):
    """Fetch every source if the cache is old. A source that fails keeps its last good data."""
    try:
        with open(cache_file, encoding="utf-8") as f:
            cache = json.load(f)
    except (OSError, ValueError):
        cache = {"fetched": 0, "sources": {}}
    if not force and time.time() - cache.get("fetched", 0) < max_age_minutes * 60 and \
            set(cache.get("sources", {})) >= set(sources):
        return cache
    for src in sources:
        try:
            if os.path.exists(src):
                title, data = fetch_local(src)
            elif is_calendar(src):
                title, data = fetch_calendar(src, key_file)
            else:
                title, data = fetch_google(src, key_file)
            cache["sources"][src] = {"title": title, "tabs": data}
        except Exception as e:   # keep the old copy; say why once per fetch
            log(f"dashboard: could not read {src}: {e}")
    cache["sources"] = {s: v for s, v in cache["sources"].items() if s in sources}
    cache["fetched"] = time.time()
    tmp = cache_file + ".tmp"
    os.makedirs(os.path.dirname(cache_file) or ".", exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cache, f)
    os.replace(tmp, cache_file)
    return cache


# ---------------------------------------------------------------- understanding the rows

def norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def map_columns(header):
    heads = [norm(h).lower() for h in header]
    heads = ["" if h in IGNORED_COLUMNS else h for h in heads]
    found = {}
    for field, names in COLUMNS:
        for i, h in enumerate(heads):
            if i not in found.values() and h in names:
                found[field] = i
                break
    for field, names in COLUMNS:
        if field in found:
            continue
        for i, h in enumerate(heads):
            if i not in found.values() and h and any(n in h for n in names):
                found[field] = i
                break
    return found


def parse_time(s):
    """'10:05', '10:05 AM', '3pm', '15:30', 'noon' -> minutes after midnight, or None."""
    s = norm(s).lower().replace(".", "")
    if not s:
        return None
    if s == "noon":
        return 12 * 60
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?(?::\d{2})?\s*([ap])?m?", s)
    if not m:
        return None
    h, mins, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if h > 23 or mins > 59:
        return None
    if ap == "p" and h < 12:
        h += 12
    elif ap == "a" and h == 12:
        h = 0
    elif not ap and 1 <= h <= 6:
        h += 12   # school hours: "1:30" means 1:30 PM
    return h * 60 + mins


def parse_time_range(s):
    """'3:00-4:30', '3:00 PM to 4:30 PM' or one time -> (start, end)."""
    parts = re.split(r"\s*(?:-|–|—|\bto\b)\s*", norm(s).lower(), maxsplit=1)
    start = parse_time(parts[0]) if parts else None
    end = parse_time(parts[1]) if len(parts) > 1 else None
    if start is not None and end is not None and end < start and end < 12 * 60:
        end += 12 * 60   # "11:30-1:00"
    return start, end


def parse_date(s, today):
    s = norm(s)
    s = re.sub(r"^[A-Za-z]+,\s*", "", s)   # "Wednesday, December 9, 2026"
    s = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", s)
    for fmt in DATE_FORMATS:
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    for fmt in SHORT_DATE_FORMATS:
        try:
            d = dt.datetime.strptime(f"{s} {today.year}", fmt + " %Y").date()
            if (today - d).days > 180:   # "Jan 5" seen in December means next year
                d = d.replace(year=today.year + 1)
            return d
        except ValueError:
            pass
    return None


def day_matches(raw, day):
    """Does a Day/Date cell ('Mon', 'Tue/Thu', 'MWF', 'Daily', '12/9') include this date?"""
    s = norm(raw).lower()
    if s in EVERY_SCHOOL_DAY:
        return day.weekday() < 5
    d = parse_date(raw, day)
    if d:
        return d == day
    days = set()
    for tok in re.split(r"[\s,/&+;]+|\band\b", s):
        tok = tok.strip(".")
        if not tok:
            continue
        if tok not in WEEKDAYS and tok.endswith("s") and tok[:-1] in WEEKDAYS:
            tok = tok[:-1]   # "Wednesdays"
        if tok in WEEKDAYS:
            days.add(WEEKDAYS[tok])
        elif re.fullmatch(r"[mtwrf]+", tok):   # MWF, TR
            days.update(WEEKDAYS[c] for c in tok)
    return day.weekday() in days


def norm_period(s):
    """'3', '3rd', 'Period 3', 'P3' -> '3'; 'Lunch' -> 'lunch'."""
    s = norm(s).lower()
    m = re.search(r"\d+", s)
    return m.group() if m else re.sub(r"\bperiod\b", "", s).strip()


def read_rows(cache):
    """-> {kind: [row dicts]} from every tab of every source."""
    out = {k: [] for k, _ in KINDS}
    for src in cache.get("sources", {}).values():
        for tab, values in src.get("tabs", {}).items():
            kind = kind_of(tab)
            if not kind or not values:
                continue
            cols = map_columns(values[0])
            for raw in values[1:]:
                get = lambda f: norm(raw[cols[f]]) if f in cols and cols[f] < len(raw) else ""
                row = {f: get(f) for f, _ in COLUMNS}
                if not any(row.values()):
                    continue
                if "approved" in cols and row["approved"].lower() not in APPROVED:
                    continue   # waiting for someone to approve it
                start, end = parse_time_range(row["start"])
                if end is None and row["end"]:
                    end = parse_time(row["end"])
                row.update(kind=kind, start_min=start, end_min=end)
                out[kind].append(row)
    return out


def bell_schedule(rows):
    bells = []
    for r in rows:
        name = r["period"] or r["name"]
        if name and r["start_min"] is not None and r["end_min"] is not None:
            bells.append({"name": name, "key": norm_period(name), "start": r["start_min"], "end": r["end_min"]})
    return sorted(bells, key=lambda b: b["start"])


# ---------------------------------------------------------------- what to show now

def fmt_time(minutes):
    h, m = divmod(int(minutes), 60)
    return f"{(h - 1) % 12 + 1}:{m:02d} {'AM' if h < 12 else 'PM'}"


def period_label(name):
    s = norm(name)
    if re.fullmatch(r"\d+", s):
        n = int(s)
        suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
        return f"{n}{suffix} Period"
    return s


def fmt_name(name, style):
    name = norm(name)
    if "," in name:   # "Smith, Maya" -> "Maya Smith"
        last, first = [p.strip() for p in name.split(",", 1)]
        name = f"{first} {last}"
    parts = name.split()
    if style == "full" or len(parts) < 2:
        return name
    if style == "first":
        return parts[0]
    return f"{parts[0]} {parts[-1][0]}."


DAY_OFF = re.compile(r"(?i)\b(break|holiday|vacation|recess|school closed|closed|no classes)\b")


def day_off(r):
    """'No School ...', or an all-day 'Winter Break', 'Holiday', 'School Closed' event."""
    text = r["name"] + " " + r["detail"]
    return "no school" in text.lower() or (r["start_min"] is None and bool(DAY_OFF.search(text)))


def no_school(rows, day):
    return any(day_matches(r["day"], day) and day_off(r) for r in rows["events"])


def school_day(rows, bells, day):
    return bool(bells) and day.weekday() < 5 and not no_school(rows, day)


def next_school_day(rows, bells, day):
    for i in range(1, 120):   # (a long break, or the summer)
        d = day + dt.timedelta(days=i)
        if school_day(rows, bells, d):
            return d
    return day + dt.timedelta(days=1)


BREAK_DAYS = 5   # the next school day this many days away (or more): today starts a break


def occasion(rows, now):
    """"break" on the last school day before a break (February break, spring break, summer...),
    for the fireworks; "" otherwise. A plain weekend, even a long one, is not a break."""
    today = now.date()
    bells = bell_schedule(rows["bells"])
    if not school_day(rows, bells, today):
        return ""
    for i in range(1, BREAK_DAYS):
        if school_day(rows, bells, today + dt.timedelta(days=i)):
            return ""
    return "break"


# ---------------------------------------------------------------- decorations
# The dashboard's decoration theme (drawn live by infobar.lua) and its colours.
DECORATIONS = ["winter", "valentine", "science", "stpatrick", "piday", "spring", "fireworks",
               "history", "autumn", "aprilfools"]
EVENT_THEMES = "history day=history, constitution day=history, science fair=science, pi day=piday"


# The themes that come by the date (auto), first match wins: (checklist key, theme,
# from (month, day), to (month, day), a season: also needs DASHBOARD_SEASONS=yes).
# infobar.lua has the same dates, for when the dashboard hasn't said yet.
DATE_THEMES = [
    ("winter", "winter", (12, 1), (1, 6), False),
    ("valentine", "valentine", (2, 7), (2, 14), False),
    ("piday", "piday", (3, 14), (3, 14), False),
    ("stpatrick", "stpatrick", (3, 10), (3, 17), False),
    ("july4", "fireworks", (7, 1), (7, 4), False),
    ("constitution", "history", (9, 17), (9, 17), False),
    ("spring", "spring", (3, 20), (6, 15), True),
    ("autumn", "autumn", (9, 22), (11, 30), True),
]
# The checklist of automatic decorations (DASHBOARD_AUTO_THEMES), in calendar order.
AUTO_CHOICES = [
    ("winter", "Winter lights and snow (Dec 1 – Jan 6)"),
    ("valentine", "Valentine's hearts (Feb 7 – 14)"),
    ("stpatrick", "St. Patrick's shamrocks (Mar 10 – 17)"),
    ("piday", "Pi Day pies (Mar 14)"),
    ("spring", "Spring flowers and butterflies (Mar 20 – Jun 15)"),
    ("aprilfools", "April Fools' ducks and pop-in picture (Apr 1)"),
    ("july4", "Fourth of July fireworks (Jul 1 – 4)"),
    ("constitution", "Constitution Day: history theme (Sep 17)"),
    ("autumn", "Autumn leaves (Sep 22 – Nov 30)"),
    ("events", "Events in the schedule (Themes for events: History Day, Science Fair...)"),
    ("breaks", "Fireworks on the last school day before a break"),
]
ALL_AUTO = ",".join(k for k, _ in AUTO_CHOICES)
THEME_NAMES = {
    "winter": "Winter lights and snow", "valentine": "Valentine's hearts",
    "piday": "Pi Day pies", "stpatrick": "St. Patrick's shamrocks",
    "fireworks": "Fireworks", "history": "History (bunting, stars, quills)",
    "spring": "Spring flowers and butterflies", "autumn": "Autumn leaves",
    "science": "Science (bubbles, atoms)", "aprilfools": "April Fools' ducks and pop-in picture",
    "lights": "Winter lights only", "snow": "Snow only",
}


def auto_set(text):
    """"winter,valentine" -> {"winter", "valentine"} (None or "all" = everything)."""
    if text is None or text.strip().lower() == "all":
        return {k for k, _ in AUTO_CHOICES}
    return {w for w in re.split(r"[\s,]+", text.lower()) if w}


def parse_theme_dates(text):
    """"12/17=history, 5/1-5/7=spring" -> [((12, 17), (12, 17), "history"), ...] (the school's
    own dates, every year; "none" = no decorations then)."""
    out = []
    for part in re.split(r"[,;\n]", text or ""):
        m = re.fullmatch(r"\s*(\d{1,2})/(\d{1,2})(?:\s*-\s*(\d{1,2})/(\d{1,2}))?\s*=\s*([a-z]+)\s*",
                         part.lower())
        if not m:
            continue
        start = (int(m.group(1)), int(m.group(2)))
        end = (int(m.group(3)), int(m.group(4))) if m.group(3) else start
        theme = m.group(5)
        try:
            dt.date(2000, *start), dt.date(2000, *end)   # a real day (Feb 29 too)
        except ValueError:
            continue
        if theme in DECORATIONS + ["lights", "snow", "none"]:
            out.append((start, end, theme))
    return out


def in_window(day, start, end):
    md = (day.month, day.day)
    return start <= md <= end if start <= end else (md >= start or md <= end)   # (winter: over New Year)


def date_theme(day, seasons=True, auto=None):
    """-> (theme, window) for a date from DATE_THEMES (only the ticked ones), or (None, None)."""
    on = auto_set(auto)
    for key, theme, start, end, needs_seasons in DATE_THEMES:
        if key in on and (seasons or not needs_seasons) and in_window(day, start, end):
            return theme, (start, end)
    return None, None


def season(day, seasons=True, auto=None):
    """The decoration theme for a date (auto), or None."""
    return date_theme(day, seasons, auto)[0]


def parse_event_themes(text):
    """"history day=history, science fair=science" -> [("history day", "history"), ...]"""
    out = []
    for part in re.split(r"[,;\n]", text or ""):
        if "=" in part:
            words, theme = (x.strip().lower() for x in part.split("=", 1))
            if words and theme in DECORATIONS + ["none"]:
                out.append((words, theme))
    return out


def decoration(rows, now, setting="auto", break_fireworks=True, seasons=True, event_themes=EVENT_THEMES,
               april_fools=True, auto=None, own_dates=""):
    """-> (theme, colours): what infobar.lua draws, and whose lights and page colours to use.
    auto: an event today named in event_themes ("History Day"), then the school's own dates,
    then the last school day before a break (fireworks, with the season's lights), then the
    date. Only what is ticked in `auto` (DASHBOARD_AUTO_THEMES) comes on."""
    return decoration_why(rows, now, setting, break_fireworks, seasons, event_themes, april_fools,
                          auto, own_dates)[:2]


def window_text(start, end):
    fmt = lambda md: dt.date(2000, *md).strftime("%b ") + str(md[1])
    return fmt(start) if start == end else f"{fmt(start)} – {fmt(end)}"


def decoration_why(rows, now, setting="auto", break_fireworks=True, seasons=True,
                   event_themes=EVENT_THEMES, april_fools=True, auto=None, own_dates=""):
    """-> (theme, colours, why): decoration(), and why it was chosen, in words."""
    if setting not in ("auto", ""):
        theme = {"both": "winter"}.get(setting, setting)
        if theme in DECORATIONS + ["lights", "snow"]:
            return theme, theme, f"Decorations is set to {theme}, not auto"
        return None, None, "Decorations is set to none"
    on = auto_set(auto)
    today = now.date()
    if "events" in on:
        titles = [r["name"] for r in rows["events"] + rows["sports"] if day_matches(r["day"], today)]
        for words, theme in parse_event_themes(event_themes):
            for t in titles:
                if words in t.lower():
                    why = f'today\'s event "{t}" matches "{words}" in Themes for events'
                    return (theme, theme, why) if theme != "none" else (None, None, why)
    for start, end, theme in parse_theme_dates(own_dates):
        if in_window(today, start, end):
            why = f"it's one of your own dates ({window_text(start, end)}={theme})"
            return (theme, theme, why) if theme != "none" else (None, None, why)
    here, window = date_theme(today, seasons, auto)
    if "breaks" in on and break_fireworks and occasion(rows, now) == "break":
        return "fireworks", here or "fireworks", "it's the last school day before a break"
    if "aprilfools" in on and april_fools and (today.month, today.day) == (4, 1):
        return "aprilfools", "aprilfools", "it's April Fools' Day"   # ducks, and a picture that pops in
    if here:
        return here, here, f"the date is in {window_text(*window)}"
    off = [key for key, theme, start, end, _ in DATE_THEMES if key not in on and in_window(today, start, end)]
    if off:
        return None, None, "nothing is ticked for this date (%s is unticked)" % dict(AUTO_CHOICES)[off[0]]
    return None, None, "nothing is set for this date" + ("" if seasons else " (Seasons is off)")


def decoration_calendar(rows, today, seasons=True, event_themes=EVENT_THEMES, break_fireworks=True,
                        april_fools=True, days=366, auto=None, own_dates=""):
    """-> (by date, from the schedule): when each theme comes on.
    by date: [(label, "Dec 1 – Jan 6", on, note)]: the built-in dates and the school's own;
    from the schedule: [(date, theme, why)] for the next `days` days (events named in
    event_themes, and the last school days before breaks), as far ahead as the sheets and
    calendars go."""
    on = auto_set(auto)
    when = {key: window_text(start, end) for key, _, start, end, _ in DATE_THEMES}
    when["aprilfools"] = "Apr 1"
    fixed = []
    for key, label in AUTO_CHOICES:
        if key not in when:
            continue
        needs = any(k == key and n for k, _, _, _, n in DATE_THEMES)
        note = ""
        if needs and not seasons:
            note = "off: Seasons is no"
        elif key == "aprilfools" and not april_fools:
            note = "off: the ducks and the pop-in picture are both off"
        elif key == "stpatrick":
            note = "Pi Day wins on Mar 14"
        fixed.append((label.split(" (")[0], when[key], key in on and not note.startswith("off"), note))
    for start, end, theme in parse_theme_dates(own_dates):
        fixed.append(("Your date: " + (THEME_NAMES.get(theme, "no decorations")), window_text(start, end),
                      True, ""))
    found = []
    themes = parse_event_themes(event_themes) if "events" in on else []
    bells = bell_schedule(rows["bells"])
    for i in range(days):
        day = today + dt.timedelta(days=i)
        titles = [r["name"] for r in rows["events"] + rows["sports"] if day_matches(r["day"], day)]
        hit = next(((t, words, theme) for words, theme in themes for t in titles if words in t.lower()), None)
        if hit:
            t, words, theme = hit
            found.append((day, theme, f'"{t}"'))
        elif ("breaks" in on and break_fireworks and bells
              and occasion(rows, dt.datetime.combine(day, dt.time(12))) == "break"):
            found.append((day, "fireworks", "last school day before a break"))
    return fixed, found


# Header and highlight colours for each theme (with DASHBOARD_HOLIDAY_COLOURS=yes). The five
# colour settings still win over these.
HOLIDAY_COLOURS = {
    "valentine": {"header": "#A3264F", "highlight": "#FF9EC7"},
    "science": {"header": "#0F4C5C", "highlight": "#6EF0C2"},
    "stpatrick": {"header": "#1C6B3A", "highlight": "#F2C94C"},
    "piday": {"header": "#7A3E16", "highlight": "#F6C36A"},
    "spring": {"header": "#3B7A4B", "highlight": "#FFB3CC"},
    "fireworks": {"header": "#1C3566", "highlight": "#FF6B6B"},
    "history": {"header": "#1F2F55", "highlight": "#E2C27D"},
    "autumn": {"header": "#8A3A12", "highlight": "#F5A83B"},
}


def period_of(row, bells):
    """The bell period a lesson/club belongs to: its Period column, or the period its time falls in."""
    if row["period"]:
        return norm_period(row["period"])
    if row["start_min"] is not None:
        for b in bells:
            if b["start"] <= row["start_min"] < b["end"]:
                return b["key"]
    return None


MORNING_COUNTDOWN = 10   # before school: the countdown to the first bell starts this many minutes ahead


def day_state(bells, now_min):
    """-> (state, current bell, next bell). state: before, period, passing, after."""
    if now_min < bells[0]["start"]:
        return "before", None, bells[0]
    for i, b in enumerate(bells):
        if b["start"] <= now_min < b["end"]:
            return "period", b, bells[i + 1] if i + 1 < len(bells) else None
        if i + 1 < len(bells) and b["end"] <= now_min < bells[i + 1]["start"]:
            return "passing", b, bells[i + 1]
    return "after", None, None


def lesson_item(r, style):
    sub = " · ".join(x for x in (r["detail"], r["place"]) if x)
    return {"title": fmt_name(r["name"], style), "sub": sub}


def club_item(r):
    sub = " · ".join(x for x in (r["place"], r["who"]) if x)
    return {"title": r["name"], "sub": sub}


def timeline_item(r):
    when = fmt_time(r["start_min"]) if r["start_min"] is not None else "All day"
    title = r["name"]
    if r["kind"] == "sports" and r["detail"]:
        opp = r["detail"]
        title += f" {opp}" if re.match(r"(?i)\s*(vs\b|@|at\b)", opp) else f" vs. {opp}"
    elif r["kind"] != "sports" and r["detail"]:
        title += f" – {r['detail']}"
    return {"when": when, "title": title, "place": r["place"], "kind": r["kind"],
            "sort": r["start_min"] if r["start_min"] is not None else -1}


def timeline(rows, bells, day, after_min=None, later=False):
    """Events, sports and after-school clubs on a day, in time order (finished ones dropped).
    later: a day still to come – "No school" notices are kept, weekly clubs left out."""
    items = []
    for r in rows["events"] + rows["sports"]:
        if day_matches(r["day"], day) and (later or "no school" not in r["name"].lower()):
            items.append((r, timeline_item(r)))
    weekly_ok = not later and not no_school(rows, day)   # weekly clubs don't meet on a "No school" day
    for r in rows["clubs"]:   # clubs with a time outside the school day
        if weekly_ok and day_matches(r["day"], day) and r["start_min"] is not None and period_of(r, bells) is None:
            items.append((r, timeline_item(r)))
    if after_min is not None:
        def still_on(r):
            if r["start_min"] is None:
                return True
            return (r["end_min"] if r["end_min"] is not None else r["start_min"] + 60) > after_min
        items = [(r, i) for r, i in items if still_on(r)]
    return [i for _, i in sorted(items, key=lambda x: x[1]["sort"])]


def day_heading(day, today):
    n = (day - today).days
    if n == 0:
        return "Today"
    if n == 1:
        return "Tomorrow"
    return f"{day.strftime('%A')} {day.strftime('%b')} {day.day}"


def upcoming(rows, bells, today, now_min, days):
    """-> (title, entries): what is left today, then the next DAYS days, each under a heading
    ({"head": ...}). An all-day item that goes on for several days (a break) is shown once."""
    entries = []
    first = timeline(rows, bells, today, now_min)
    seen = {i["title"] for i in timeline(rows, bells, today, later=True) if i["sort"] < 0}
    later = []
    for n in range(1, max(days, 0) + 1):
        day = today + dt.timedelta(days=n)
        items = timeline(rows, bells, day, later=True)
        all_day = {i["title"] for i in items if i["sort"] < 0}
        if items or day.weekday() < 5:   # (an empty weekend doesn't end a break)
            seen, items = all_day, [i for i in items if not (i["sort"] < 0 and i["title"] in seen)]
        if items:
            later += [{"head": day_heading(day, today)}] + items
    if not later:
        return "Today", first
    if first:
        entries = [{"head": "Today"}] + first
    return "Coming up", entries + later


def plan(rows, now, name_style, between_periods, upcoming_days=0, between_title="Head to class",
         countdown=True):
    """Decide everything the dashboard shows at this moment."""
    today, now_min = now.date(), now.hour * 60 + now.minute
    bells = bell_schedule(rows["bells"])
    view = {"status": "", "status_sub": "", "next": "", "focus": [], "timeline_title": "Today",
            "timeline": [], "exclusive": False, "between": False, "countdown": None}

    def focus_for(day, keys, heading_for):
        sections = []
        lessons = [r for r in rows["lessons"] if day_matches(r["day"], day) and period_of(r, bells) in keys]
        clubs = [r for r in rows["clubs"] if day_matches(r["day"], day) and period_of(r, bells) in keys]
        if lessons:
            sections.append({"heading": heading_for("Music lessons"),
                             "items": [lesson_item(r, name_style) for r in lessons], "kind": "lessons"})
        if clubs:
            sections.append({"heading": heading_for("Clubs"), "items": [club_item(r) for r in clubs],
                             "kind": "clubs"})
        return sections

    def after_school(day, after_min=None, suffix=""):   # lessons with a time after the last bell
        slots = {}
        for r in rows["lessons"]:
            if day_matches(r["day"], day) and r["start_min"] is not None and period_of(r, bells) is None:
                end = r["end_min"] if r["end_min"] is not None else r["start_min"] + 30
                if after_min is None or end > after_min:
                    slots.setdefault(r["start_min"], []).append(r)
        return [{"heading": f"Music lessons · {fmt_time(t)}{suffix}",
                 "items": [lesson_item(r, name_style) for r in slot], "kind": "lessons"}
                for t, slot in sorted(slots.items())]

    def whole_day(day, suffix=""):   # every period's lessons and clubs, in bell order
        out = []
        for b in bells:
            out += focus_for(day, {b["key"]}, lambda what, b=b: f"{what} · {period_label(b['name'])}{suffix}")
        return out + after_school(day, suffix=suffix)

    if not school_day(rows, bells, today):
        nxt = next_school_day(rows, bells, today)
        view["status"] = "No school today" if bells and today.weekday() < 5 else (
            "Weekend" if today.weekday() >= 5 else "Today")
        if bells:
            view["status_sub"] = f"Back {nxt.strftime('%A, %B')} {nxt.day}"
        days = max(upcoming_days, min((nxt - today).days, 15))
        view["timeline_title"], view["timeline"] = upcoming(rows, bells, today, now_min, days)
        return view

    state, cur, nxt = day_state(bells, now_min)
    view["timeline_title"], view["timeline"] = upcoming(rows, bells, today, now_min, upcoming_days)
    if state == "before":
        view["status"] = "Good morning"
        view["status_sub"] = f"{period_label(nxt['name'])} starts at {fmt_time(nxt['start'])}"
        if nxt["start"] - now_min <= MORNING_COUNTDOWN:   # the last minutes before the first bell
            view["countdown"] = (nxt["start"], period_label(nxt["name"]))
        view["focus"] = whole_day(today)
    elif state in ("period", "passing"):
        if state == "period":
            view["status"] = period_label(cur["name"])
            view["status_sub"] = f"{fmt_time(cur['start'])} – {fmt_time(cur['end'])}"
            if nxt:
                view["next"] = f"Next: {period_label(nxt['name'])} at {fmt_time(nxt['start'])}"
            focus_bell, word = cur, "now"
        else:
            # Between classes: infobar.lua counts down to the bell in the box's right-hand end.
            view["status"] = between_title or "Head to class"
            view["status_sub"] = f"{period_label(nxt['name'])} starts at {fmt_time(nxt['start'])}"
            view["between"] = True
            view["countdown"] = (nxt["start"], period_label(nxt["name"]))
            view["exclusive"] = between_periods
            focus_bell, word = nxt, "next"
        label = period_label(focus_bell["name"])
        view["focus"] = focus_for(today, {focus_bell["key"]},
                                  lambda what: f"{what} · {label}")
    else:   # after school
        tomorrow = next_school_day(rows, bells, today)
        view["status"] = "After school"
        view["status_sub"] = f"Classes ended at {fmt_time(bells[-1]['end'])}"
        if upcoming_days < 1 and not view["timeline"]:
            view["timeline_title"] = f"Coming up {tomorrow.strftime('%A')}"
            view["timeline"] = timeline(rows, bells, tomorrow)
        view["focus"] = after_school(today, now_min) or whole_day(tomorrow, f" {tomorrow.strftime('%a')}")
    if not countdown:
        view["countdown"] = None
    return view


# ---------------------------------------------------------------- weather

def wx_kind(code, is_day=1):
    code = int(code if code is not None else -1)
    if code in (0, 1):
        return "sun" if is_day else "moon"
    if code == 2:
        return "partly" if is_day else "partly-night"
    if code == 3:
        return "cloud"
    if code in (45, 48):
        return "fog"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    if code in (95, 96, 99):
        return "storm"
    if code >= 51:
        return "rain"
    return "cloud"


_SUN = ('<circle cx="32" cy="32" r="12" fill="#FFC53D"/><g stroke="#FFC53D" stroke-width="4" '
        'stroke-linecap="round">' + "".join(
            f'<line x1="{32 + 18 * c:.1f}" y1="{32 + 18 * s:.1f}" x2="{32 + 25 * c:.1f}" y2="{32 + 25 * s:.1f}"/>'
            for c, s in [(1, 0), (0.707, 0.707), (0, 1), (-0.707, 0.707), (-1, 0), (-0.707, -0.707),
                         (0, -1), (0.707, -0.707)]) + '</g>')
_MOON = '<path d="M40 10a22 22 0 1 0 14 34A18 18 0 0 1 40 10z" fill="#E8E3C9"/>'
_CLOUD = ('<path d="M20 50h28a11 11 0 0 0 0-22 15 15 0 0 0-28-4 12 12 0 0 0 0 26z" fill="{c}"/>')
ICONS = {
    "sun": _SUN,
    "moon": _MOON,
    "partly": '<g transform="translate(-8,-8) scale(.8)">' + _SUN + '</g>' + _CLOUD.format(c="#DCE3EC"),
    "partly-night": '<g transform="translate(-4,-6) scale(.75)">' + _MOON + '</g>' + _CLOUD.format(c="#DCE3EC"),
    "cloud": _CLOUD.format(c="#C9D3DF"),
    "fog": _CLOUD.format(c="#AEB8C4") + '<g stroke="#AEB8C4" stroke-width="4" stroke-linecap="round">'
           '<line x1="12" y1="57" x2="52" y2="57"/><line x1="18" y1="63" x2="46" y2="63"/></g>',
    "rain": _CLOUD.format(c="#B9C4D1") + '<g stroke="#5AB0FF" stroke-width="4" stroke-linecap="round">'
            '<line x1="24" y1="55" x2="20" y2="63"/><line x1="34" y1="55" x2="30" y2="63"/>'
            '<line x1="44" y1="55" x2="40" y2="63"/></g>',
    "snow": _CLOUD.format(c="#C9D3DF") + '<g fill="#FFFFFF"><circle cx="22" cy="58" r="3"/>'
            '<circle cx="32" cy="62" r="3"/><circle cx="42" cy="58" r="3"/></g>',
    "storm": _CLOUD.format(c="#98A4B3") + '<path d="M34 50l-8 10h7l-4 9 11-13h-7l4-6z" fill="#FFC53D"/>',
}


def icon(kind, size):
    return f'<svg width="{size}" height="{size}" viewBox="0 0 64 64">{ICONS.get(kind, ICONS["cloud"])}</svg>'


def load_weather(path):
    try:
        with open(path, encoding="utf-8") as f:
            w = json.load(f)
        if time.time() - w.get("fetched", 0) > 3 * 3600:
            return None   # old forecast: better none than wrong
        return w
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- the page

# Colour themes: page background, header, cards, text, highlight (headings, times, header line).
THEMES = {
    "hudson": {"background": "#141414", "header": "#9E1B2C", "cards": "#222222",
               "text": "#F7F3EA", "highlight": "#F5BE1E"},
    "navy": {"background": "#0E1A2B", "header": "#13243A", "cards": "#16283F",
             "text": "#F2F5F9", "highlight": "#7FC4FF"},
}
COLOUR_PARTS = ["background", "header", "cards", "text", "highlight"]


def theme_colours(theme, overrides, holiday=None, between=""):
    """The colours: a theme, then a holiday's colours, then any #RRGGBB overrides. "between"
    (the box between classes and its countdown) is the highlight colour unless one is given."""
    colours = dict(THEMES.get(theme, THEMES["hudson"]))
    colours.update(HOLIDAY_COLOURS.get(holiday, {}))
    for part, value in overrides.items():
        if value and re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            colours[part] = value
    colours["between"] = between if re.fullmatch(r"#[0-9A-Fa-f]{6}", between or "") else colours["highlight"]
    return colours


def theme_css(theme, overrides, holiday=None, between=""):
    """:root colour variables (see theme_colours)."""
    colours = theme_colours(theme, overrides, holiday, between)
    return (":root { --bg: %(background)s; --header: %(header)s; --card: %(cards)s; "
            "--text: %(text)s; --hi: %(highlight)s; --between: %(between)s;\n"
            "  --muted: color-mix(in srgb, var(--text) 68%%, var(--card));\n"
            "  --faint: color-mix(in srgb, var(--text) 45%%, var(--card));\n"
            "  --rule: color-mix(in srgb, var(--text) 14%%, var(--card)); }\n" % colours)


# The school website's fonts (Alike for headings, Inter for text), kept in fonts/ so the
# pages look right with no internet. Both are free (SIL Open Font License).
FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")


def font_css(folder=FONTS):
    """@font-face rules for the fonts in folder (left out if a file is missing)."""
    out = []
    for family, name, weight in (("Alike", "Alike-Regular.ttf", "400"), ("Inter", "Inter.ttf", "100 900")):
        path = os.path.join(folder, name)
        if os.path.exists(path):
            out.append(f'@font-face {{ font-family: "{family}"; font-weight: {weight}; '
                       f'src: url("file://{path}") format("truetype"); }}')
    return "\n".join(out) + "\n"


CSS = """
* { box-sizing: border-box; margin: 0; padding: 0; }
html, body { width: 1920px; height: 1080px; overflow: hidden; }
body { background: var(--bg); color: var(--text);
       font-family: "Inter", "Liberation Sans", "DejaVu Sans", Arial, sans-serif; }
header { height: 128px; display: flex; align-items: center; padding: 0 56px;
         background: var(--header); border-bottom: 4px solid var(--hi); }
header .logo { height: 88px; max-width: 260px; object-fit: contain; margin-right: 26px; }
header .title { font-family: "Alike", Georgia, serif; font-size: 56px; font-weight: 400; }
header .date { font-size: 34px; color: color-mix(in srgb, var(--text) 75%, var(--header));
               margin-left: 28px; padding-left: 28px;
               border-left: 2px solid color-mix(in srgb, var(--text) 30%, var(--header)); }
main { display: grid; grid-template-columns: 1fr 1fr 0.92fr; grid-template-rows: auto 1fr;
       gap: 28px; padding: 30px 40px; height: 952px; }
.now { grid-column: 1 / 3; }
.focus { grid-column: 1; grid-row: 2; }
.tl { grid-column: 2; grid-row: 2; }
.wx { grid-column: 3; grid-row: 1 / 3; }
.card { background: var(--card); border-radius: 22px; padding: 30px 36px; overflow: hidden; }
.now { display: flex; align-items: baseline; gap: 28px; flex-wrap: wrap; }
.now .status { font-family: "Alike", Georgia, serif; font-size: 80px; font-weight: 400;
               color: var(--text); }
.now .sub { font-size: 38px; color: var(--muted); }
.now .next { width: 100%; font-size: 32px; color: var(--hi); margin-top: 6px; }
.now.passing { background: color-mix(in srgb, var(--between) 16%, var(--card)); }
.now.timed { position: relative; min-height: 214px; padding-right: 420px; }
.now.passing .status { color: var(--between); }
/* The countdown: infobar.lua draws the minutes and seconds above the words (top right). */
.now .cd { position: absolute; top: 26px; right: 40px; width: 380px; height: 158px;
           display: flex; align-items: flex-end; justify-content: flex-end;
           font-size: 28px; font-weight: 500; color: var(--between); opacity: .85; text-align: right; }
.focus, .tl { min-height: 0; display: flex; flex-direction: column; }
.slide { padding: 0; position: relative; overflow: hidden; }
.focus.wide { grid-column: 1 / 3; }
.slide .bg { position: absolute; inset: -60px; background-size: cover;
                   background-position: center; filter: blur(30px) brightness(.5); }
.slide img { position: relative; width: 100%; height: 100%; object-fit: contain; }
.dayhead { font-size: 24px; font-weight: 700; text-transform: uppercase; letter-spacing: 2px;
           color: var(--muted); padding: 18px 0 4px; border-bottom: 2px solid var(--rule); }
.dayhead:first-child { padding-top: 0; }
.scroll { flex: 1; min-height: 0; overflow: hidden; }
.strip { position: absolute; background: var(--card); padding-bottom: 70px; }
h2 { font-size: 28px; font-weight: 600; text-transform: uppercase; letter-spacing: 2.5px; color: var(--hi);
     margin-bottom: 18px; }
.section + .section { margin-top: 26px; }
.grid { display: grid; grid-template-columns: 1fr 1fr; column-gap: 34px; row-gap: 14px; }
.item .t { font-size: 34px; font-weight: 600; white-space: nowrap; overflow: hidden;
           text-overflow: ellipsis; }
.item .s { font-size: 25px; color: var(--muted); white-space: nowrap; overflow: hidden;
           text-overflow: ellipsis; }
.more { font-size: 28px; color: var(--hi); margin-top: 12px; }
.empty { font-size: 34px; color: var(--faint); }
.wx-now { display: flex; align-items: center; gap: 18px; }
.wx-temp { font-family: "Alike", Georgia, serif; font-size: 112px; font-weight: 400; line-height: 1; }
.wx-desc { font-size: 36px; }
.wx-meta { font-size: 28px; color: var(--muted); margin-top: 14px; line-height: 1.4; }
.hours { display: flex; justify-content: space-between; margin-top: 26px; padding-top: 22px;
         border-top: 2px solid var(--rule); }
.hour { text-align: center; font-size: 26px; color: var(--muted); }
.hour b { display: block; font-size: 32px; color: var(--text); }
.days { margin-top: 18px; padding-top: 10px; border-top: 2px solid var(--rule); }
.day { display: grid; grid-template-columns: 96px 64px 1fr auto; align-items: center;
       font-size: 32px; padding: 6px 0; }
.day .lo { color: var(--faint); }
.day .pop { color: var(--hi); font-size: 24px; margin-left: 12px; }
.row { display: grid; grid-template-columns: 150px 1fr; gap: 16px; padding: 12px 0;
       border-bottom: 1px solid var(--rule); align-items: baseline; }
.row:last-child { border-bottom: 0; }
.row .w { font-size: 27px; color: var(--hi); font-weight: 600; }
.row .t { font-size: 29px; font-weight: 600; line-height: 1.25; display: -webkit-box;
          -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.row .p { font-size: 25px; color: var(--muted); white-space: nowrap; overflow: hidden;
          text-overflow: ellipsis; }
.tag { font-size: 20px; padding: 3px 10px; border-radius: 8px; margin-right: 10px;
       vertical-align: 4px; font-weight: 700; letter-spacing: 1px; }
.tag.sports { background: #2E5C3E; color: #A7F3C0; }
.tag.events { background: #4A3A6B; color: #D8C8FF; }
.tag.clubs { background: #5A4524; color: #FFD9A0; }
"""

TAG = {"sports": "SPORTS", "events": "EVENT", "clubs": "CLUB"}


def e(s):
    return html.escape(str(s or ""))


# Lists too long for their card scroll on the screen (mpv mode). The page lays a full copy of
# each such list below the 1080-pixel screen, and records where everything is; the picture
# of the whole page is then cut into the screen and the strips (see "layout" and "cut").
SCROLL_JS = """<script>
window.addEventListener("load", function () {
  var y = 1080, out = {cards: [], strips: []};
  document.querySelectorAll(".card").forEach(function (c) {
    var r = c.getBoundingClientRect();
    out.cards.push([r.left, r.top, r.width, r.height]);
  });
  document.querySelectorAll(".scroll").forEach(function (v) {
    var r = v.getBoundingClientRect(), inner = v.firstElementChild;
    if (inner.getBoundingClientRect().height <= r.height + 1) return;
    var copy = inner.cloneNode(true);
    copy.className += " strip";
    copy.style.left = r.left + "px"; copy.style.top = y + "px"; copy.style.width = r.width + "px";
    document.body.appendChild(copy);
    var h = Math.ceil(copy.getBoundingClientRect().height);
    out.strips.push({x: r.left, y: r.top, w: r.width, h: r.height, top: y, height: h});
    y += h + 10;
  });
  out.total = y;
  document.documentElement.style.height = document.body.style.height = y + "px";
  var d = document.createElement("div");
  d.id = "layout"; d.hidden = true; d.textContent = JSON.stringify(out);
  document.body.appendChild(d);
});
</script>"""


def cmd_layout(dom_file, out):
    """The page's layout from Chromium's --dump-dom: saved to OUT; prints the page height."""
    with open(dom_file, encoding="utf-8", errors="replace") as f:
        m = re.search(r'<div id="layout" hidden="">(.*?)</div>', f.read(), re.S)
    layout = json.loads(html.unescape(m.group(1))) if m else {"total": 1080, "cards": [], "strips": []}
    with open(out, "w") as f:
        json.dump(layout, f)
    print(int(layout["total"]))


def cmd_cut(shot, layout_file, scale, out_png, manifest):
    """Cut the picture of the whole page into the screen (OUT_PNG) and one raw BGRA strip per
    scrolling list, each followed by a second copy so the list can loop without a jump."""
    from PIL import Image
    with open(layout_file) as f:
        layout = json.load(f)
    img = Image.open(shot).convert("RGBA")
    W, H = round(1920 * scale), round(1080 * scale)
    tmp = out_png + ".tmp.png"
    img.crop((0, 0, W, H)).convert("RGB").save(tmp)
    os.replace(tmp, out_png)
    folder = os.path.dirname(os.path.abspath(manifest))
    version = int(time.time() * 1000)
    px = lambda v: int(round(v * scale))
    strips = []
    for i, st in enumerate(layout.get("strips", [])):
        x, w, top, height = px(st["x"]), px(st["w"]), px(st["top"]), px(st["height"])
        piece = img.crop((x, top, x + w, min(top + height, img.height))).tobytes("raw", "BGRA")
        name = os.path.join(folder, f"strip-{version}-{i}.raw")
        with open(name, "wb") as f:
            f.write(piece + piece)
        os.chmod(name, 0o644)
        # Soft edges: the card's colour fading out over the top and bottom of the window.
        r, g, b, _ = img.getpixel((max(x - 8, 0), px(st["y"])))
        band = px(36)
        fades = {}
        for edge in ("top", "bottom"):
            rows = []
            for i_row in range(band):
                a = 1 - (i_row + 0.5) / band if edge == "top" else (i_row + 0.5) / band
                a = a * a   # fades quickly near the list
                rows.append(bytes((round(b * a), round(g * a), round(r * a), round(255 * a))) * w)
            fades[edge] = os.path.join(folder, f"strip-{version}-{i}-{edge}.raw")
            with open(fades[edge], "wb") as f:
                f.write(b"".join(rows))
            os.chmod(fades[edge], 0o644)
        strips.append({"file": name, "x": x, "y": px(st["y"]), "w": w, "h": px(st["h"]),
                       "loop": len(piece) // (w * 4), "stride": w * 4,
                       "fade_top": fades["top"], "fade_bottom": fades["bottom"], "fade_h": band})
    info = {"version": version, "png_mtime": int(os.stat(out_png).st_mtime), "size": [W, H],
            "scale": scale, "cards": [[px(v) for v in c] for c in layout.get("cards", [])],
            "strips": strips}
    with open(manifest + ".tmp", "w") as f:
        json.dump(info, f)
    os.chmod(manifest + ".tmp", 0o644)
    os.replace(manifest + ".tmp", manifest)
    keep = {s[k] for s in strips for k in ("file", "fade_top", "fade_bottom")}
    for old in os.listdir(folder):   # strips of older pictures, after a minute
        path = os.path.join(folder, old)
        if old.startswith("strip-") and path not in keep and time.time() - os.stat(path).st_mtime > 60:
            os.remove(path)


def render_focus(sections, limit_rows, scroll=False):
    if not sections:
        return '<div class="empty">Nothing scheduled.</div>'
    if scroll:   # all of it: the screen scrolls through a list that doesn't fit
        return '<div class="scroll"><div class="inner">%s</div></div>' % "".join(
            f'<div class="section"><h2>{e(sec["heading"])}</h2><div class="grid">'
            + "".join(f'<div class="item"><div class="t">{e(i["title"])}</div>'
                      f'<div class="s">{e(i["sub"]) or "&nbsp;"}</div></div>' for i in sec["items"])
            + '</div></div>' for sec in sections)
    out, rows_left = [], limit_rows
    for sec in sections:
        if rows_left <= 1:
            out.append(f'<div class="more">+ more for later today</div>')
            break
        items = sec["items"]
        per_col = max(1, min((len(items) + 1) // 2, rows_left - 1))
        shown = items[:per_col * 2]
        rows_left -= per_col + 1
        cells = "".join(f'<div class="item"><div class="t">{e(i["title"])}</div>'
                        f'<div class="s">{e(i["sub"]) or "&nbsp;"}</div></div>' for i in shown)
        more = f'<div class="more">+ {len(items) - len(shown)} more</div>' if len(items) > len(shown) else ""
        out.append(f'<div class="section"><h2>{e(sec["heading"])}</h2><div class="grid">{cells}</div>{more}</div>')
    return "".join(out)


def render_weather(w):
    if not w:
        return '<div class="card wx"><h2>Weather</h2><div class="empty">Weather not available right now.</div></div>'
    cur, u = w["current"], w.get("units", "F")
    line2 = []
    if cur.get("feels") is not None:
        line2.append(f"Feels like {round(cur['feels'])}°")
    if cur.get("wind") is not None:
        line2.append(f"Wind {round(cur['wind'])} {w.get('wind_units', 'mph')}")
    today = w["daily"][0] if w.get("daily") else None
    meta = [f"High {round(today['hi'])}° · Low {round(today['lo'])}°" if today else ""] + line2
    hours = "".join(
        f'<div class="hour">{e(h["label"])}{icon(wx_kind(h["code"], h.get("is_day", 1)), 56)}'
        f'<b>{round(h["temp"])}°</b></div>' for h in w.get("hourly", [])[:12:2])
    days = "".join(
        f'<div class="day"><span>{e(d["label"])}</span>{icon(wx_kind(d["code"]), 48)}'
        f'<span>{round(d["hi"])}° <span class="lo">{round(d["lo"])}°</span></span>'
        f'<span class="pop">{(str(round(d["pop"])) + "%") if d.get("pop") else ""}</span></div>'
        for d in w.get("daily", [])[1:5])
    return (f'<div class="card wx"><h2>Weather</h2><div class="wx-now">'
            f'{icon(wx_kind(cur.get("code"), cur.get("is_day", 1)), 140)}'
            f'<div><div class="wx-temp">{round(cur["temp"])}°{e(u)}</div>'
            f'<div class="wx-desc">{e(cur.get("desc", ""))}</div>'
            f'<div class="wx-meta">{"<br>".join(e(m) for m in meta if m)}</div></div></div>'
            f'<div class="hours">{hours}</div><div class="days">{days}</div></div>')


def render_timeline(title, items, limit, scroll=False):
    def row(i):
        if "head" in i:
            return f'<div class="dayhead">{e(i["head"])}</div>'
        return (f'<div class="row"><div class="w">{e(i["when"])}</div><div>'
                f'<div class="t"><span class="tag {i["kind"]}">{TAG.get(i["kind"], "")}</span>{e(i["title"])}</div>'
                f'{"<div class=p>" + e(i["place"]) + "</div>" if i["place"] else ""}</div></div>')
    if scroll:
        limit = len(items)
    shown = items[:limit]
    while shown and "head" in shown[-1]:   # never end on a day's heading
        shown.pop()
    if not items:
        body = '<div class="empty">Nothing else scheduled.</div>'
    else:
        body = "".join(row(i) for i in shown)
        left = sum(1 for i in items[len(shown):] if "head" not in i)
        if left:
            body += f'<div class="more">+ {left} more</div>'
        if scroll:
            body = f'<div class="scroll"><div class="inner">{body}</div></div>'
    return f'<div class="card tl"><h2>{e(title)}</h2>{body}</div>'


SLIDE_MINUTES = 2   # an empty box shows a different photo this often (--empty-pick rotate)


def pick_slide(list_file, now, fixed="", pick="rotate"):
    """The photo for an empty box: FIXED (a picture chosen on the settings page) when PICK is
    "fixed"; otherwise one of the slideshow's photos (from LIST_FILE, one path per line, in name
    order), a new one every SLIDE_MINUTES. "fixed" with no picture chosen = the first photo, so it
    still stays put. "" if there is nothing to show."""
    if pick == "fixed" and fixed and os.path.isfile(fixed):
        return fixed
    try:
        with open(list_file, encoding="utf-8") as f:
            photos = [l.strip() for l in f if l.strip() and os.path.isfile(l.strip())]
    except (OSError, TypeError):
        return ""
    if not photos:
        return ""
    if pick == "fixed":
        return photos[0]
    return photos[int(now.timestamp() // 60 // SLIDE_MINUTES) % len(photos)]


def empty_boxes(view, which):
    """Which of the two boxes have nothing to list and may show a photo: WHICH is lessons, events,
    both or no ("yes", the old setting, = lessons)."""
    which = "lessons" if which == "yes" else which
    lessons = which in ("lessons", "both") and not view["focus"]
    events = which in ("events", "both") and not view["timeline"]
    return lessons, events


def photo_why(view, args, now):
    """One line for check: whether an empty box shows a photo right now, and which, or why not."""
    which = "lessons" if args.empty_boxes == "yes" else args.empty_boxes
    if which == "no" or not args.slides:
        return "Photo in an empty box: switched off"
    lessons, events = empty_boxes(view, which)
    if not (lessons or events):
        return "Photo in an empty box: none needed right now (the box has something to list)"
    path = pick_slide(args.slides, now, args.empty_picture, args.empty_pick)
    if not path:
        return ("Photo in an empty box: nothing to show (no photos in the slideshow yet, or a USB "
                "stick is shown on its own; videos, PDFs and web pages don't count)")
    if not slide_data(path, args.thumbs):
        return f"Photo in an empty box: {os.path.basename(path)} couldn't be opened"
    where = "lessons and events" if lessons and events else "lessons" if lessons else "events"
    how = ("the chosen picture" if path == args.empty_picture else
           "the first photo by name (no picture chosen)" if args.empty_pick == "fixed" else
           f"changes every {SLIDE_MINUTES} minutes, in name order")
    return f"Photo in an empty box ({where}): {os.path.basename(path)} – {how}"


def make_peek(picture, caption, folder, scale=1.0):
    """April Fools': the picture that pops up from the bottom corner, ready for mpv (infobar.lua):
    folder/peek.bgra (premultiplied BGRA pixels, rounded corners and a white edge) and
    folder/peek.json (its size, the caption). Made again only when something changed; with no
    picture, both are removed."""
    info_path = os.path.join(folder, "peek.json")
    try:
        st = os.stat(picture) if picture else None
    except OSError:
        st = None
    if st is None:
        for name in ("peek.json", "peek.bgra"):
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass
        return
    key = f"{picture}|{st.st_size}|{st.st_mtime}|{scale:.3f}"
    try:
        with open(info_path, encoding="utf-8") as f:
            old = json.load(f)
        if old.get("key") == key:
            if old.get("caption") != caption:   # only the words changed
                old["caption"] = caption
                with open(info_path + ".tmp", "w", encoding="utf-8") as f:
                    json.dump(old, f)
                os.replace(info_path + ".tmp", info_path)
            return
    except (OSError, ValueError):
        pass
    try:
        from PIL import Image, ImageChops, ImageDraw, ImageOps
        img = ImageOps.exif_transpose(Image.open(picture)).convert("RGBA")
    except Exception:
        return
    box_w, box_h = int(440 * scale), int(400 * scale)   # at most, on a 1080-line screen
    img.thumbnail((box_w, box_h))
    edge, radius = max(2, int(8 * scale)), int(30 * scale)
    w, h = img.width + 2 * edge, img.height + 2 * edge
    card = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    card.paste(img, (edge, edge), img)
    big = Image.new("L", (w * 4, h * 4), 0)   # a smooth rounded mask (drawn large, then shrunk)
    pen, W, H, R = ImageDraw.Draw(big), w * 4 - 1, h * 4 - 1, radius * 4
    if hasattr(pen, "rounded_rectangle"):
        pen.rounded_rectangle((0, 0, W, H), R, fill=255)
    else:   # Pillow before 8.2
        pen.rectangle((R, 0, W - R, H), fill=255)
        pen.rectangle((0, R, W, H - R), fill=255)
        for x, y in ((0, 0), (W - 2 * R, 0), (0, H - 2 * R), (W - 2 * R, H - 2 * R)):
            pen.ellipse((x, y, x + 2 * R, y + 2 * R), fill=255)
    mask = big.resize((w, h), Image.LANCZOS)
    r, g, b, _ = card.split()
    r, g, b = (ImageChops.multiply(c, mask) for c in (r, g, b))   # mpv wants premultiplied alpha
    data = Image.merge("RGBA", (b, g, r, mask)).tobytes()          # (in B, G, R, A order)
    os.makedirs(folder, exist_ok=True)
    raw = os.path.join(folder, "peek.bgra")
    with open(raw + ".tmp", "wb") as f:
        f.write(data)
    os.chmod(raw + ".tmp", 0o644)
    os.replace(raw + ".tmp", raw)
    with open(info_path + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"file": raw, "w": w, "h": h, "stride": w * 4, "caption": caption, "key": key}, f)
    os.chmod(info_path + ".tmp", 0o644)
    os.replace(info_path + ".tmp", info_path)


def slide_data(path, thumbs):
    """The photo as a small JPEG data: URL (made once, kept in THUMBS), or "" if it can't be read."""
    import base64, hashlib
    if not path:
        return ""
    try:
        st = os.stat(path)
        key = hashlib.sha1(f"{path}|{st.st_size}|{st.st_mtime}".encode()).hexdigest()[:20]
        small = os.path.join(thumbs, key + ".jpg")
        if not os.path.exists(small):
            from PIL import Image, ImageOps
            os.makedirs(thumbs, exist_ok=True)
            for old in os.listdir(thumbs):   # keep the folder small
                if time.time() - os.stat(os.path.join(thumbs, old)).st_mtime > 86400:
                    os.remove(os.path.join(thumbs, old))
            with Image.open(path) as img:
                img = ImageOps.exif_transpose(img).convert("RGB")
                img.thumbnail((1400, 1400))
                img.save(small + ".tmp", "JPEG", quality=85)
            os.replace(small + ".tmp", small)
        else:
            os.utime(small)
        with open(small, "rb") as f:
            return "data:image/jpeg;base64," + base64.b64encode(f.read()).decode()
    except Exception:   # no Pillow, or not a picture it can open
        return ""


def logo_data(path):
    """The logo as a data: URL (PNG, JPEG, GIF, WebP or SVG), or "" if there isn't one."""
    import base64
    try:
        with open(path, "rb") as f:
            data = f.read(3 * 1024 * 1024)
    except (OSError, TypeError):
        return ""
    if data.startswith(b"\x89PNG"):
        kind = "image/png"
    elif data.startswith(b"\xff\xd8"):
        kind = "image/jpeg"
    elif data.startswith(b"GIF8"):
        kind = "image/gif"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        kind = "image/webp"
    elif b"<svg" in data[:2000]:
        kind = "image/svg+xml"
    else:
        return ""
    return "data:%s;base64,%s" % (kind, base64.b64encode(data).decode())


def render(view, weather, title, now, logo="", colours="", scroll=False, slide="", boxes=(True, False)):
    date = f"{now.strftime('%A, %B')} {now.day}"
    now_cls = "card now" + (" passing" if view.get("between") else "") + (" timed" if view.get("countdown") else "")
    nxt = f'<div class="next">{e(view["next"])}</div>' if view["next"] else ""
    if view.get("countdown"):
        nxt += f'<div class="cd">until {e(view["countdown"][1])}</div>'

    def photo(cls):
        return (f'<div class="card {cls} slide"><div class="bg" style="background-image:url({slide})">'
                f'</div><img src="{slide}" alt=""></div>')
    lessons, events = boxes if slide else (False, False)   # nothing to list: a photo instead
    if lessons and events:   # both empty: one photo across the two
        focus, tl = photo("focus wide"), ""
    else:
        focus = photo("focus") if lessons else f'<div class="card focus">{render_focus(view["focus"], 9, scroll)}</div>'
        tl = photo("tl") if events else render_timeline(view["timeline_title"], view["timeline"], 5, scroll)
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{font_css()}{colours}{CSS}</style></head><body>
<header>{f'<img class="logo" src="{logo}" alt="">' if logo else ""}<div class="title">{e(title)}</div><div class="date">{e(date)}</div></header>
<main>
 <div class="{now_cls}"><div class="status">{e(view["status"])}</div><div class="sub">{e(view["status_sub"])}</div>{nxt}</div>
 {focus}
 {tl}
 {render_weather(weather)}
</main>{SCROLL_JS if scroll else ""}</body></html>
"""


# ---------------------------------------------------------------- commands

def common_args(p):
    p.add_argument("--source", action="append", default=[], help="Google Sheet link/ID, or a .csv folder")
    p.add_argument("--key", default="/etc/av-display-google.json", help="service account key (JSON)")
    p.add_argument("--cache", default="/var/lib/av-display/dashboard-cache.json")
    p.add_argument("--fetch-minutes", type=float, default=5)
    p.add_argument("--weather", default="/run/av-display/weather.json")
    p.add_argument("--title", default="")
    p.add_argument("--logo", default="", help="picture shown before the title")
    p.add_argument("--theme", default="hudson", help="colour theme: " + ", ".join(THEMES))
    for part in COLOUR_PARTS:
        p.add_argument("--" + part, default="", help="#RRGGBB instead of the theme's " + part)
    p.add_argument("--names", default="initial", choices=["initial", "first", "full"])
    p.add_argument("--between-periods", default="yes", choices=["yes", "no"])
    p.add_argument("--decorations", default="auto", help="auto or a theme: " + ", ".join(DECORATIONS))
    p.add_argument("--break-fireworks", default="yes", choices=["yes", "no"])
    p.add_argument("--seasons", default="yes", choices=["yes", "no"], help="auto: spring and autumn too")
    p.add_argument("--auto-themes", default=ALL_AUTO,
                   help="auto: which decorations come on by themselves (" + ALL_AUTO + ")")
    p.add_argument("--theme-dates", default="",
                   help='auto: the school\'s own dates, every year, e.g. "12/17=history, 5/1-5/5=spring"')
    p.add_argument("--event-themes", default=EVENT_THEMES,
                   help="events that bring a theme for their day: \"words in the title=theme, ...\"")
    p.add_argument("--holiday-colours", default="yes", choices=["yes", "no"],
                   help="the decoration theme changes the header and highlight colours")
    p.add_argument("--upcoming-days", type=int, default=7,
                   help="the calendar box also lists this many days ahead (0 = today only)")
    p.add_argument("--slides", default="", help="file listing the slideshow's photos: one fills "
                   "an empty box")
    p.add_argument("--empty-boxes", default="lessons", choices=["lessons", "events", "both", "no", "yes"],
                   help="which boxes show a photo when they have nothing to list")
    p.add_argument("--empty-pick", default="rotate", choices=["rotate", "fixed"],
                   help="rotate = the slideshow's photos in name order, a new one every "
                   f"{SLIDE_MINUTES} minutes; fixed = always the same picture")
    p.add_argument("--empty-picture", default="", help="the picture for --empty-pick fixed")
    p.add_argument("--thumbs", default="/run/av-display/slide-thumbs")
    p.add_argument("--april-fools", default="yes", choices=["yes", "no"],
                   help="auto: the April Fools' theme (ducks, the pop-in picture) on 1 April")
    p.add_argument("--between-title", default="Head to class",
                   help="the heading between classes (with a countdown to the next bell)")
    p.add_argument("--between-colour", default="",
                   help="#RRGGBB for the box between classes and the countdown (empty = the highlight colour)")
    p.add_argument("--countdown", default="yes", choices=["yes", "no"],
                   help="count down to the next bell between classes (and before the first)")
    p.add_argument("--hurry-seconds", type=int, default=60,
                   help="the countdown flashes for this many seconds before the bell")
    p.add_argument("--now", help="pretend it is this time, e.g. '2026-12-09 10:52' (testing)")


def print_calendar(rows, now, args):
    opts = dict(setting=args.decorations, break_fireworks=args.break_fireworks == "yes",
                seasons=args.seasons == "yes", event_themes=args.event_themes,
                april_fools=args.april_fools == "yes", auto=args.auto_themes, own_dates=args.theme_dates)
    theme, lights, why = decoration_why(rows, now, **opts)
    print(f"Today ({now:%a %b} {now.day}): {THEME_NAMES.get(theme, theme or 'no decorations')}, because {why}.")
    if args.decorations not in ("auto", ""):
        print("Decorations isn't auto, so the dates below don't apply until it is.")
    del opts["setting"]
    fixed, found = decoration_calendar(rows, now.date(), **{k: v for k, v in opts.items()})
    print("\nBy the date, every year ([x] = ticked in Automatic decorations):")
    for label, when, on, note in fixed:
        print(f"  [{'x' if on else ' '}] {when:<16} {label}" + (f"  ({note})" if note else ""))
    on = auto_set(args.auto_themes)
    print("\nFrom the schedule (these win over the dates):")
    if "events" in on:
        print("  [x] Events whose name contains: " + ", ".join(
            f'"{w}" -> {t}' for w, t in parse_event_themes(args.event_themes)) + " (Themes for events)")
    else:
        print("  [ ] Events in the schedule (unticked)")
    print("  [%s] Fireworks on the last school day before a break (5+ days off)"
          % ("x" if "breaks" in on and args.break_fireworks == "yes" else " "))
    if found:
        print("\nComing up (as far ahead as the sheets and calendars go):")
        for day, theme, why in found:
            print(f"  {day:%a %b} {day.day:<3} {THEME_NAMES.get(theme, theme)}: {why}")
    else:
        print("\nNothing from the schedule in the coming year (calendars are read 15 days ahead).")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    common_args(b)
    b.add_argument("--out", required=True, help="the dashboard page (.html)")
    b.add_argument("--mode-file", required=True)
    b.add_argument("--occasion-file", default="",
                   help="gets the decoration theme and its lights (for infobar.lua), or \"none\"")
    b.add_argument("--peek-picture", default="", help="April Fools': the picture that pops in")
    b.add_argument("--peek-caption", default="Surprise!")
    b.add_argument("--peek-dir", default="", help="where to put it, ready for infobar.lua")
    b.add_argument("--screen-scale", type=float, default=1.0)
    b.add_argument("--countdown-file", default="",
                   help="gets the next bell's time between classes, for infobar.lua (else empty)")
    b.add_argument("--scroll", default="no", choices=["yes", "no"], help="long lists scroll (mpv)")
    c = sub.add_parser("check")
    common_args(c)
    cal = sub.add_parser("calendar", help="when each decoration theme comes on")
    common_args(cal)
    lay = sub.add_parser("layout", help="(used by av-display) read the page layout")
    lay.add_argument("--dom", required=True)
    lay.add_argument("--out", required=True)
    cut = sub.add_parser("cut", help="(used by av-display) cut the page picture into screen + strips")
    cut.add_argument("--shot", required=True)
    cut.add_argument("--layout", required=True)
    cut.add_argument("--scale", type=float, default=1.0)
    cut.add_argument("--out", required=True)
    cut.add_argument("--manifest", required=True)
    args = p.parse_args(argv)
    if args.cmd == "layout":
        return cmd_layout(args.dom, args.out)
    if args.cmd == "cut":
        return cmd_cut(args.shot, args.layout, args.scale, args.out, args.manifest)

    now = dt.datetime.strptime(args.now, "%Y-%m-%d %H:%M") if args.now else dt.datetime.now()
    log = lambda msg: print(msg, file=sys.stderr)
    cache = refresh_cache(args.source, args.key, args.cache, args.fetch_minutes,
                          force=(args.cmd in ("check", "calendar")), log=log)
    rows = read_rows(cache)
    view = plan(rows, now, args.names, args.between_periods == "yes", args.upcoming_days,
                args.between_title, args.countdown == "yes")
    deco_why = decoration_why(rows, now, args.decorations, args.break_fireworks == "yes", args.seasons == "yes",
                              args.event_themes, args.april_fools == "yes", args.auto_themes, args.theme_dates)
    deco = deco_why[:2]

    if args.cmd == "calendar":
        print_calendar(rows, now, args)
        return 0

    if args.cmd == "check":
        for src, v in cache.get("sources", {}).items():
            tabs = ", ".join(f"{t} ({kind_of(t)}, {max(len(r) - 1, 0)} rows)" for t, r in v["tabs"].items())
            print(f"{v['title']}: {tabs or 'no Bells/Lessons/Clubs/Sports/Events tabs found'}")
        missing = [s for s in args.source if s not in cache.get("sources", {})]
        for s in missing:
            print(f"{s}: could not be read (see the message above)")
        print(f"\nAt {now:%A %H:%M}: {view['status']} – {view['status_sub']}")
        why = deco_why[2]
        print(f"  Decorations: {deco[0] or 'none'}" + (f" (with {deco[1]} lights)" if deco[1] != deco[0] else "")
              + f", because {why}")
        for sec in view["focus"]:
            print(f"  {sec['heading']}: " + ", ".join(i["title"] for i in sec["items"]))
        print(f"  {view['timeline_title']}: " + ", ".join(
            f"[{i['head']}]" if "head" in i else f"{i['when']} {i['title']}" for i in view["timeline"]))
        print("  " + photo_why(view, args, now))
        return 0 if not missing else 1

    boxes = empty_boxes(view, args.empty_boxes) if args.slides else (False, False)
    palette = theme_colours(args.theme, {part: getattr(args, part) for part in COLOUR_PARTS},
                            deco[1] if args.holiday_colours == "yes" else None, args.between_colour)
    colours = theme_css(args.theme, {part: getattr(args, part) for part in COLOUR_PARTS},
                        deco[1] if args.holiday_colours == "yes" else None, args.between_colour)
    page = render(view, load_weather(args.weather), args.title, now, logo_data(args.logo), colours,
                  args.scroll == "yes",
                  slide_data(pick_slide(args.slides, now, args.empty_picture, args.empty_pick), args.thumbs)
                  if any(boxes) else "", boxes)
    try:
        with open(args.out, encoding="utf-8") as f:
            changed = f.read() != page
    except OSError:
        changed = True
    if changed:
        tmp = args.out + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(page)
        os.chmod(tmp, 0o644)   # Chromium reads it as the avdisplay user
        os.replace(tmp, args.out)
        print("changed")
    if args.occasion_file:
        with open(args.occasion_file + ".tmp", "w") as f:
            f.write((f"{deco[0]} {deco[1]}" if deco[0] else "none") + "\n")
        os.chmod(args.occasion_file + ".tmp", 0o644)
        os.replace(args.occasion_file + ".tmp", args.occasion_file)
    if args.peek_dir:
        make_peek(args.peek_picture, args.peek_caption, args.peek_dir, args.screen_scale)
    if args.countdown_file:   # "SECONDS-SINCE-1970 HURRY-SECONDS RRGGBB": when the next bell rings
        line = ""
        if view["countdown"]:
            bell = dt.datetime.combine(now.date(), dt.time(view["countdown"][0] // 60, view["countdown"][0] % 60))
            line = "%d %d %s\n" % (round(time.time() + (bell - now).total_seconds()), args.hurry_seconds,
                                    palette["between"].lstrip("#").upper())
        with open(args.countdown_file + ".tmp", "w") as f:
            f.write(line)
        os.chmod(args.countdown_file + ".tmp", 0o644)
        os.replace(args.countdown_file + ".tmp", args.countdown_file)
    mode = "exclusive" if view["exclusive"] else "rotate"
    with open(args.mode_file + ".tmp", "w") as f:
        f.write(mode + "\n")
    os.replace(args.mode_file + ".tmp", args.mode_file)
    return 0


if __name__ == "__main__":
    sys.exit(main())
