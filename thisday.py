#!/usr/bin/env python3
"""This day in history: a slide for the AV Display slideshow.

Each day it picks a few things that happened on this date: some from the school-friendly
list that comes with AV Display (thisday.csv, which you can add to), and some from
Wikipedia's "On this day" list. Wikipedia's entries are filtered first: nothing sexual, no
massacres, terror attacks, murders and the like (wars and other plain history stay in).
The page is drawn in the dashboard's colours, and av-display turns it into a picture.

    thisday.py build --out page.html [--date 12-11] [--wikipedia yes|no] [--csv thisday.csv]
    thisday.py check [--date 12-11]      what would be shown, and what was filtered out
"""
import argparse
import base64
import csv
import datetime as dt
import html
import json
import os
import random
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dashboard  # noqa: E402  (the colours, the logo)

WIKIPEDIA = "https://en.wikipedia.org/api/rest_v1/feed/onthisday/selected/{m:02d}/{d:02d}"
USER_AGENT = "AV-Display/1.0 (school lobby display; https://github.com/ironoxider/pidisplay)"
SHOW = 4             # entries on the slide
FROM_WIKIPEDIA = 2   # of which (at most) this many from Wikipedia

# Never shown, from Wikipedia. Words are matched at the start of a word ("sex" also
# catches "sexual", "sexually"), in the entry and in the titles of the pages it links to.
BLOCKED = [
    # sexual
    "sex", "porn", "erotic", "dildo", "vibrator", "condom", "contracepti", "prostitut",
    "brothel", "rape", "raped", "rapist", "molest", "nude", "nudity", "naked", "playboy",
    "strip club", "stripper", "orgy", "incest", "pedophil", "paedophil", "obscen", "fetish",
    "lingerie", "viagra", "adult film", "adult entertainment", "sodomy", "masturbat",
    # massacres, terror, killings, cruelty
    "massacre", "genocide", "holocaust", "pogrom", "ethnic cleansing", "atrocit", "slaughter",
    "mass shooting", "school shooting", "shooting spree", "gunman", "gunmen", "terroris",
    "suicide", "suicide bomb", "car bomb", "hostage", "kidnap", "abduct", "murder", "killing",
    "serial killer", "lynch", "behead", "decapitat", "tortur", "mutilat", "cannibal",
    "execution", "executed", "hanged", "electrocuted", "burned at the stake", "child abuse",
    "abuse", "overdose", "heroin", "cocaine", "mass grave", "death camp", "concentration camp",
    "extermination", "starvation",
]
_BLOCKED = re.compile(r"(?i)\b(" + "|".join(re.escape(w) for w in BLOCKED) + r")")

# Small pictures for the school's own entries (by their Kind column).
ICONS = {
    "space": '<circle cx="32" cy="32" r="14" fill="#C9D3DF"/><circle cx="27" cy="28" r="3" fill="#9AA6B4"/>'
             '<circle cx="37" cy="37" r="2" fill="#9AA6B4"/><ellipse cx="32" cy="32" rx="26" ry="8" '
             'fill="none" stroke="var(--hi)" stroke-width="3" transform="rotate(-20 32 32)"/>',
    "science": '<path d="M24 8h16M27 8v16L14 50a4 4 0 0 0 4 6h28a4 4 0 0 0 4-6L37 24V8" fill="none" '
               'stroke="var(--hi)" stroke-width="3.5" stroke-linejoin="round"/><path d="M19 44h26l4 8H15z" '
               'fill="var(--hi)" opacity=".6"/>',
    "invention": '<path d="M32 8a16 16 0 0 0-9 29v7h18v-7a16 16 0 0 0-9-29z" fill="var(--hi)" opacity=".85"/>'
                 '<rect x="24" y="47" width="16" height="4" rx="2" fill="#C9D3DF"/>'
                 '<rect x="26" y="53" width="12" height="4" rx="2" fill="#C9D3DF"/>',
    "nation": '<path d="M16 8v50" stroke="#C9D3DF" stroke-width="4" stroke-linecap="round"/>'
              '<path d="M18 10h30l-6 10 6 10H18z" fill="var(--hi)"/>',
    "world": '<circle cx="32" cy="32" r="22" fill="none" stroke="var(--hi)" stroke-width="3.5"/>'
             '<ellipse cx="32" cy="32" rx="10" ry="22" fill="none" stroke="var(--hi)" stroke-width="3"/>'
             '<path d="M10 32h44M14 20h36M14 44h36" stroke="var(--hi)" stroke-width="3"/>',
    "birthday": '<rect x="12" y="32" width="40" height="22" rx="4" fill="var(--hi)"/>'
                '<path d="M12 40c6 4 10 4 13 0 3 4 9 4 14 0 3 4 7 4 13 0" fill="none" stroke="#F7F3EA" '
                'stroke-width="3"/><path d="M32 30V20" stroke="#C9D3DF" stroke-width="4"/>'
                '<path d="M32 8c4 4 4 8 0 10-4-2-4-6 0-10z" fill="#FFC53D"/>',
    "arts": '<path d="M26 46V14l24-6v32" fill="none" stroke="var(--hi)" stroke-width="4"/>'
            '<ellipse cx="20" cy="46" rx="7" ry="5" fill="var(--hi)"/>'
            '<ellipse cx="44" cy="40" rx="7" ry="5" fill="var(--hi)"/>',
    "sports": '<circle cx="32" cy="32" r="22" fill="none" stroke="var(--hi)" stroke-width="3.5"/>'
              '<path d="M14 20c10 4 26 4 36 0M14 44c10-4 26-4 36 0M32 10v44" fill="none" '
              'stroke="var(--hi)" stroke-width="3"/>',
    "history": '<path d="M14 12h30a6 6 0 0 1 6 6v34H20a6 6 0 0 1-6-6z" fill="#E8DCC0"/>'
               '<path d="M20 22h24M20 30h24M20 38h16" stroke="#8A7A5A" stroke-width="3"/>',
}
ICONS["wikipedia"] = ('<circle cx="32" cy="32" r="24" fill="#F2F2F2"/><text x="32" y="43" font-size="30" '
                      'font-family="Liberation Serif, DejaVu Serif, serif" text-anchor="middle" '
                      'fill="#222">W</text>')


def blocked(item):
    """The word that keeps a Wikipedia entry off the screen, or None."""
    text = item.get("text", "") + " " + " ".join(
        (p.get("normalizedtitle") or p.get("title") or "") + " " + (p.get("description") or "")
        for p in item.get("pages", []))
    m = _BLOCKED.search(text)
    return m.group(1).lower() if m else None


def read_csv(path, month, day):
    """The school's own entries for this date (thisday.csv: Date, Year, Kind, Text)."""
    out = []
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                when = (row.get("Date") or "").strip()
                m = re.fullmatch(r"(\d{1,2})[-/](\d{1,2})", when)
                if not m or (int(m.group(1)), int(m.group(2))) != (month, day):
                    continue
                text = (row.get("Text") or "").strip()
                if text:
                    out.append({"year": (row.get("Year") or "").strip(), "text": text,
                                "kind": (row.get("Kind") or "history").strip().lower(),
                                "source": "school"})
    except OSError:
        pass
    return out


def fetch_wikipedia(month, day, cache_dir, log=print):
    """Wikipedia's selected "On this day" entries, read once a day (kept in cache_dir)."""
    os.makedirs(cache_dir, exist_ok=True)
    path = os.path.join(cache_dir, f"wikipedia-{month:02d}-{day:02d}.json")
    try:
        if time.time() - os.stat(path).st_mtime < 20 * 3600:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
    except (OSError, ValueError):
        pass
    try:
        import requests
        resp = requests.get(WIKIPEDIA.format(m=month, d=day), timeout=30,
                            headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        resp.raise_for_status()
        items = resp.json().get("selected", [])
    except Exception as err:   # no network, or Wikipedia is down: yesterday's file, or nothing
        log(f"thisday: could not read Wikipedia ({err})")
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return []
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(items, f)
    os.replace(path + ".tmp", path)
    return items


def picture(item, cache_dir):
    """A data: URL for the first picture on the entry's Wikipedia pages, or ""."""
    for p in item.get("pages", []):
        url = (p.get("thumbnail") or {}).get("source")
        if not url:
            continue
        name = os.path.join(cache_dir, "pic-" + re.sub(r"[^A-Za-z0-9.]+", "_", url)[-80:])
        try:
            if not os.path.exists(name):
                import requests
                resp = requests.get(url, timeout=30, headers={"User-Agent": USER_AGENT})
                resp.raise_for_status()
                with open(name, "wb") as f:
                    f.write(resp.content)
            with open(name, "rb") as f:
                data = f.read()
        except Exception:
            continue
        kind = "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"
        return f"data:{kind};base64," + base64.b64encode(data).decode()
    return ""


def choose(school, wiki, date):
    """Up to SHOW entries: up to FROM_WIKIPEDIA from Wikipedia, the rest the school's own
    (either fills in for the other), the same all day, oldest first."""
    rnd = random.Random(date.toordinal())
    school, wiki = school[:], wiki[:]
    rnd.shuffle(school)
    rnd.shuffle(wiki)
    n_wiki = min(len(wiki), max(FROM_WIKIPEDIA, SHOW - len(school)))
    picked = wiki[:n_wiki] + school[:SHOW - n_wiki]
    return sorted(picked, key=lambda i: int(re.sub(r"\D", "", str(i["year"])) or 0))


CSS = """
* { box-sizing: border-box; margin: 0; padding: 0; }
html, body { width: 1920px; height: 1080px; overflow: hidden; }
body { background: var(--bg); color: var(--text);
       font-family: "Liberation Sans", "DejaVu Sans", Arial, sans-serif; }
header { height: 128px; display: flex; align-items: center; padding: 0 56px;
         background: var(--header); border-bottom: 4px solid var(--hi); }
header .logo { height: 88px; max-width: 260px; object-fit: contain; margin-right: 26px; }
header .title { font-size: 50px; font-weight: 700; }
header .date { font-size: 34px; margin-left: 28px; padding-left: 28px; opacity: .8;
               border-left: 2px solid color-mix(in srgb, var(--text) 30%, var(--header)); }
main { display: grid; grid-template-columns: 1fr 1fr; grid-template-rows: 1fr 1fr; gap: 28px;
       padding: 30px 40px 24px; height: 900px; }
main.n1 { grid-template-columns: 1fr; grid-template-rows: 1fr; }
main.n2 { grid-template-rows: 1fr; }
main.n3 > .card:first-child { grid-row: 1 / 3; }
.card { background: var(--card); border-radius: 22px; padding: 34px 40px; overflow: hidden;
        display: flex; gap: 30px; align-items: flex-start; }
.pic { flex: none; width: 200px; height: 200px; border-radius: 16px; object-fit: cover; }
.icon { flex: none; width: 120px; height: 120px; }
.year { font-size: 64px; font-weight: 700; color: var(--hi); line-height: 1; }
.ago { font-size: 26px; color: var(--muted); margin: 8px 0 18px; }
.text { font-size: 36px; line-height: 1.3; display: -webkit-box; -webkit-line-clamp: 6;
        -webkit-box-orient: vertical; overflow: hidden; }
footer { position: absolute; bottom: 14px; right: 44px; font-size: 20px; color: var(--faint); }
"""


def render(entries, date, title, logo, colours):
    def card(i):
        if i.get("picture"):
            art = f'<img class="pic" src="{i["picture"]}" alt="">'
        else:
            kind = "wikipedia" if i["source"] == "wikipedia" else i["kind"]
            art = (f'<svg class="icon" viewBox="0 0 64 64">{ICONS.get(kind, ICONS["history"])}</svg>')
        year = str(i["year"])
        ago = ""
        if year.lstrip("-").isdigit():
            n = date.year - int(year)
            ago = f"{n} years ago" if n > 1 else ("Last year" if n == 1 else "")
            if int(year) < 0:
                year = f"{-int(year)} BC"
        return (f'<div class="card">{art}<div><div class="year">{html.escape(year)}</div>'
                f'<div class="ago">{ago}</div><div class="text">{html.escape(i["text"])}</div></div></div>')
    n = len(entries)
    body = "".join(card(i) for i in entries) or (
        '<div class="card"><div class="text">Nothing for today.</div></div>')
    wiki = any(i["source"] == "wikipedia" for i in entries)
    foot = '<footer>W = from Wikipedia, "On this day" (CC BY-SA)</footer>' if wiki else ""
    logo_img = f'<img class="logo" src="{logo}" alt="">' if logo else ""
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{colours}{CSS}</style></head><body>
<header>{logo_img}<div class="title">{html.escape(title or "This day in history")}</div>
<div class="date">{date.strftime('%B')} {date.day}</div></header>
<main class="n{min(n, 4)}">{body}</main>{foot}</body></html>
"""


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=["build", "check"])
    p.add_argument("--out", help="the page (.html) to write (build)")
    p.add_argument("--date", help="MM-DD (default: today)")
    p.add_argument("--csv", default=os.path.join(HERE, "thisday.csv"), help="the school's own entries")
    p.add_argument("--wikipedia", default="yes", choices=["yes", "no"])
    p.add_argument("--wikipedia-file", help="testing: read Wikipedia's entries from this JSON file")
    p.add_argument("--cache", default="/var/lib/av-display/thisday")
    p.add_argument("--title", default="This day in history")
    p.add_argument("--logo", default="")
    p.add_argument("--theme", default="hudson")
    for part in dashboard.COLOUR_PARTS:
        p.add_argument("--" + part, default="")
    args = p.parse_args(argv)

    today = dt.date.today()
    if args.date:
        m, d = (int(x) for x in re.split(r"[-/]", args.date))
        today = today.replace(month=m, day=d)
    log = lambda msg: print(msg, file=sys.stderr)
    school = read_csv(args.csv, today.month, today.day)
    wiki_raw = []
    if args.wikipedia_file:
        with open(args.wikipedia_file, encoding="utf-8") as f:
            wiki_raw = json.load(f).get("selected", [])
    elif args.wikipedia == "yes":
        wiki_raw = fetch_wikipedia(today.month, today.day, args.cache, log)
    wiki, dropped = [], []
    for item in wiki_raw:
        why = blocked(item)
        if why:
            dropped.append((why, item))
        elif item.get("text") and item.get("year") is not None:
            wiki.append({"year": item["year"], "text": item["text"], "kind": "wikipedia",
                         "source": "wikipedia", "raw": item})
    entries = choose(school, wiki, today)

    if args.cmd == "check":
        print(f"{today:%B} {today.day}: {len(school)} of the school's own, {len(wiki)} from Wikipedia "
              f"({len(dropped)} filtered out)")
        for i in entries:
            print(f"  {i['year']}  [{i['source']}] {i['text']}")
        for why, item in dropped:
            print(f"  filtered ({why}): {item.get('year')} {item.get('text', '')[:90]}")
        return 0

    for i in entries:
        if i["source"] == "wikipedia" and not args.wikipedia_file:
            i["picture"] = picture(i["raw"], args.cache)
    colours = dashboard.theme_css(args.theme, {k: getattr(args, k) for k in dashboard.COLOUR_PARTS})
    page = render(entries, today, args.title, dashboard.logo_data(args.logo), colours)
    with open(args.out + ".tmp", "w", encoding="utf-8") as f:
        f.write(page)
    os.chmod(args.out + ".tmp", 0o644)
    os.replace(args.out + ".tmp", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
