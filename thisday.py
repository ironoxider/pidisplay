#!/usr/bin/env python3
"""This Day in History: a slide for the AV Display slideshow.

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


# "selected" is Wikipedia's short list for the day, "events" the long one; both are read and
# the lightest entries win (see whimsy()).
WIKIPEDIA = "https://en.wikipedia.org/api/rest_v1/feed/onthisday/{feed}/{m:02d}/{d:02d}"
FEEDS = ("selected", "events")
USER_AGENT = "AV-Display/1.0 (school lobby display; https://github.com/ironoxider/pidisplay)"
SHOW = 10            # entries on the slide
FROM_WIKIPEDIA = 5   # of which (at most) this many from Wikipedia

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
    "suicide", "suicide bomb", "car bomb", "hostage", "kidnap", "abduct", "murder",
    "serial killer", "lynch", "behead", "decapitat", "tortur", "mutilat", "cannibal",
    "execution", "executed", "hanged", "electrocuted", "burned at the stake", "child abuse",
    "abuse", "overdose", "heroin", "cocaine", "mass grave", "death camp", "concentration camp",
    "extermination", "starvation",
    # death tolls and injuries (what can be is cut off the entry first, see trim())
    "killed", "kills", "killing", "death toll", "with the loss of", "deaths", "dead", "loss of life", "casualt",
    "fatalit", "victim", "wounded", "injur", "perish", "drown", "burned alive", "bodies",
    "corpse", "bloodbath", "gruesome", "maimed",
]
_BLOCKED = re.compile(r"(?i)\b(" + "|".join(re.escape(w) for w in BLOCKED) + r")")

# The death toll at the end of an entry ("..., killing all 256 people on board.") is cut off,
# so the entry can still be shown.
_TOLL = re.compile(
    r"(?i)(?:,|;|\s-|\s–|\s—)\s*(?:killing|kills|leaving|causing|resulting in|with the loss of|"
    r"claiming|taking)\b[^.;]*?\b(?:dead|deaths?|killed|lives|life|people|passengers|crew|"
    r"miners|workers|soldiers|sailors|residents|men|women|children|hands|aboard|board|casualt\w*|fatalit\w*|injur\w*|wounded)\b[^.;]*")

# Words that end in a full stop without ending the sentence.
_ABBR = {"st", "mt", "ft", "dr", "mr", "mrs", "ms", "jr", "sr", "gen", "col", "lt", "capt",
         "gov", "sen", "rep", "no", "vs", "co", "inc", "ltd", "ca", "approx", "u.s", "u.k", "d.c"}
# A clause at the end that only explains ("..., providing information on ...").
_TAIL = re.compile(r"(?:,|\s[–—-])\s+(?:[a-z]+ly\s+)?(?:[a-z]+ing|which|who|whose|where|while|after|following|"
                   r"thereby|as part of|in what|at the time)\b")
_KEEP = re.compile(r"(?i)\b(first|youngest|oldest|largest|biggest|smallest|fastest|longest|"
                   r"tallest|highest|record|only)\b")
SHORT = 130   # characters: longer entries lose their explanations
# Words and phrases that can go without changing the story.
_FILLER = [
    (r"\b(?:successfully|officially|undisputed|controversial|effectively) ", ""),
    (r" (?:in|at) an? (?:tournament|ceremony|match|game|race|competition|event|meeting) "
     r"(?:held )?in [^,.;]*", ""),
    (r", (?:beating|defeating) [^,.;]*? to become ", " to become "),
    (r" to come from ", " from "),
]

def shorten(text, year=None):
    """Just the key point: the first sentence, no brackets, and (when it's long) no clause
    at the end that only explains, unless that's where the fun is ("..., the youngest ever")."""
    text = re.sub(r"\s*\([^()]*\)|\s*\[[^\]]*\]", "", text)
    for m in re.finditer(r"[.!?](?=\s+[\"“A-Z])", text):
        word = re.search(r"(\S*)$", text[:m.start()]).group(1).lower()
        if word in _ABBR or re.fullmatch(r"[a-z]", word):   # "St. John's", "John F. Kennedy"
            continue
        text = text[:m.end()]
        break
    if len(text) > SHORT:
        text = re.sub(r";.*$", ".", text)
    if year is not None:   # "wins the 2021 Grand Prix" under a big 2021
        text = re.sub(r"\b(the|a|an) %s " % re.escape(str(year)), r"\1 ", text)
    if len(text) > SHORT:
        for pattern, by in _FILLER:
            text = re.sub(pattern, by, text)
    if len(text) > SHORT:   # "The Delhi Durbar, a mass assembly at ..., was held."
        text = re.sub(r", (?:a|an) [^,.;]{20,}?,(?= (?:was|were|is|are|has|had|opens|opened)\b)", "",
                      text, count=1)
    while len(text) > SHORT:
        tails = [m for m in _TAIL.finditer(text) if m.start() >= 45]
        if not tails:
            break
        cut = tails[-1] if len(text[:tails[-1].start()]) > SHORT * 0.6 else tails[0]
        if _KEEP.search(text[cut.start():]) and not _KEEP.search(text[:cut.start()]):
            if cut is tails[0]:
                break
            cut = tails[0]
            if _KEEP.search(text[cut.start():]):
                break
        text = text[:cut.start()].rstrip(" ,") + "."
    text = re.sub(r"\s+([.,;:])", r"\1", text).strip()
    return re.sub(r"[.,;:]*$", "", text) + ("." if not text.endswith(("!", "?")) else "")


def trim(text):
    """The entry without its location notes ("(pictured)") and death toll."""
    text = re.sub(r"\s*\((?:pictured|shown|left|right|center|centre|top|bottom)[^)]*\)", "", text)
    text = _TOLL.sub("", text)
    text = re.sub(r"(?i),?\s+with the loss of (?:all|\d[\d,]*|[a-z-]+) (?:\w+ )?(?:men|lives|"
                  r"people|crew|hands|passengers|sailors|soldiers)\b[^.;]*", "", text)
    return re.sub(r"\s+([.,;])", r"\1", text).strip()


def blocked(item):
    """The word that keeps a Wikipedia entry off the screen, or None."""
    text = trim(item.get("text", "")) + " " + " ".join(
        (p.get("normalizedtitle") or p.get("title") or "") + " " + (p.get("description") or "")
        for p in item.get("pages", []))
    m = _BLOCKED.search(text)
    return m.group(1).lower() if m else None


# Lighter entries first: words that make an entry fun for students add to its score, words
# of war and politics take away from it (matched at the start of a word, like BLOCKED).
FUN = [
    "invent", "patent", "toy", "game", "puzzle", "crossword", "cartoon", "animat", "comic",
    "film", "movie", "premiere", "song", "album", "music", "band", "orchestra", "symphony",
    "first", "discover", "dinosaur", "fossil", "animal", "zoo", "dog", "cat", "bird", "elephant",
    "panda", "whale", "food", "chocolate", "candy", "pizza", "ice cream", "cookie", "sandwich",
    "space", "astronaut", "moon", "planet", "comet", "telescope", "satellite", "rocket",
    "olympic", "champion", "world record", "chess", "baseball", "basketball", "football",
    "soccer", "hockey", "tennis", "museum", "library", "national park", "theme park",
    "opens to the public", "opened to the public", "broadcast", "radio", "television",
    "telephone", "computer", "internet", "website", "robot", "airplane", "aircraft", "flight",
    "balloon", "science", "scientist", "nobel", "youngest", "book", "novel", "author",
    "poem", "painting", "artist", "photograph", "encyclopedia", "school", "student", "children",
]
SERIOUS = [
    "war", "battle", "army", "troops", "soldier", "invasion", "invade", "siege", "military",
    "coup", "revolution", "rebel", "insurgen", "assassin", "occupation", "occupied", "annex",
    "nuclear", "missile", "weapon", "regime", "junta", "dictator", "martial law", "uprising",
    "election", "elected", "parliament", "congress", "senate", "court", "resolution", "treaty",
    "sanction", "protest", "riot", "arrest", "prison", "impeach", "communist", "secession",
    "nazi", "hitler", "captur", "fascis", "outlaw",
    # disasters are history too, but the lighter entries come first
    "disaster", "crash", "collision", "collided", "derail", "shipwreck", "sank", "sink",
    "capsiz", "explosion", "explode", "bomb", "earthquake", "tsunami", "hurricane", "tornado",
    "flood", "fire", "famine", "epidemic", "pandemic", "plague", "eruption", "erupt",
]
_FUN = re.compile(r"(?i)\b(" + "|".join(re.escape(w) for w in FUN) + r")")
_SERIOUS = re.compile(r"(?i)\b(" + "|".join(re.escape(w) for w in SERIOUS) + r")")

def whimsy(item):
    """How light an entry is: above 0 fun, 0 neutral, below 0 war or politics."""
    text = item.get("text", "") + " " + " ".join(
        (p.get("description") or "") for p in item.get("pages", [])[:2])
    return min(3, len(set(m.lower() for m in _FUN.findall(text)))) \
        - 2 * len(set(m.lower() for m in _SERIOUS.findall(text))) \
        - 2 * (len(shorten(trim(item.get("text", "")), item.get("year"))) > 135)   # too long to read in passing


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
    """Wikipedia's "On this day" entries (both lists), read once a day (kept in cache_dir)."""
    os.makedirs(cache_dir, exist_ok=True)
    path = os.path.join(cache_dir, f"wikipedia-all-{month:02d}-{day:02d}.json")
    try:
        if time.time() - os.stat(path).st_mtime < 20 * 3600:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
    except (OSError, ValueError):
        pass
    try:
        import requests
        feeds, errors = {}, []
        for feed in FEEDS:   # one list is better than none
            try:
                resp = requests.get(WIKIPEDIA.format(feed=feed, m=month, d=day), timeout=30,
                                    headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
                resp.raise_for_status()
                feeds[feed] = resp.json().get(feed, [])
            except Exception as err:
                errors.append(err)
        if not feeds:
            raise errors[0]
        items = merge(feeds)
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


def merge(feeds):
    """One list from Wikipedia's lists, without the entries that are on both."""
    out, seen = [], set()
    for feed in FEEDS:
        for item in feeds.get(feed) or []:
            key = (item.get("year"), re.sub(r"\W+", "", item.get("text", "").lower())[:40])
            if key not in seen:
                seen.add(key)
                out.append(item)
    return out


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
    (either fills in for the other), the same all day, oldest first. From Wikipedia the
    lightest entries are taken (see whimsy()), then the plainer ones if there aren't enough."""
    rnd = random.Random(date.toordinal())
    school, wiki = school[:], wiki[:]
    rnd.shuffle(school)
    rnd.shuffle(wiki)
    wiki.sort(key=lambda i: -i["score"])   # a stable sort: the same score stays shuffled
    # one entry a year: the two Wikipedia lists (and the school's) often tell the same story
    years = {str(i["year"]) for i in school}
    unique = []
    for i in wiki:
        if str(i["year"]) not in years:
            years.add(str(i["year"]))
            unique.append(i)
    wiki = unique
    n_wiki = min(len(wiki), max(FROM_WIKIPEDIA, SHOW - len(school)))
    picked = wiki[:n_wiki] + school[:SHOW - n_wiki]
    return sorted(picked, key=lambda i: int(re.sub(r"\D", "", str(i["year"])) or 0))


CSS = """
* { box-sizing: border-box; margin: 0; padding: 0; }
html, body { width: 1920px; height: 1080px; overflow: hidden; }
body { background: var(--bg); color: var(--text);
       font-family: "Inter", "Liberation Sans", "DejaVu Sans", sans-serif; }
header { height: 128px; display: flex; align-items: center; padding: 0 56px;
         background: var(--header); border-bottom: 4px solid var(--hi); }
header .logo { height: 88px; max-width: 260px; object-fit: contain; margin-right: 28px; }
header .title { font-family: "Alike", Georgia, serif; font-size: 56px; }
header .date { font-size: 34px; font-weight: 500; margin-left: auto; opacity: .85; }
main { display: grid; grid-template-columns: 1fr 1fr; grid-auto-rows: 1fr; gap: 18px 26px;
       padding: 28px 40px 44px; height: 952px; }
main.one { grid-template-columns: 1fr; }
.card { background: var(--card); border-radius: 20px; padding: 14px 30px; overflow: hidden;
        display: flex; gap: 28px; align-items: center; min-height: 0; }
.when { flex: none; width: 150px; text-align: center; }
.year { font-family: "Alike", Georgia, serif; font-size: 50px; color: var(--hi); line-height: 1; }
.ago { font-size: 19px; font-weight: 500; color: var(--muted); margin-top: 6px; }
.text { flex: 1; font-size: 28px; line-height: 1.3; display: -webkit-box; -webkit-line-clamp: 3;
        -webkit-box-orient: vertical; overflow: hidden; }
.pic { flex: none; width: 128px; height: 128px; border-radius: 14px; object-fit: cover; }
.fools { color: var(--hi); font-weight: 600; margin-right: 18px; }
footer.fools { font-size: 24px; bottom: 8px; opacity: 1; margin: 0; }
footer { position: absolute; bottom: 12px; right: 44px; font-size: 17px; color: var(--faint); }
"""


def render(entries, date, title, logo, colours, fonts="", fools=False):
    def card(i):
        year = str(i["year"])
        ago = ""
        if year.lstrip("-").isdigit():
            n = date.year - int(year)
            ago = f"{n} years ago" if n > 1 else ("Last year" if n == 1 else "")
            if int(year) < 0:
                year = f"{-int(year)} BC"
        pic = f'<img class="pic" src="{i["picture"]}" alt="">' if i.get("picture") else ""
        return (f'<div class="card"><div class="when"><div class="year">{html.escape(year)}</div>'
                f'<div class="ago">{ago}</div></div><div class="text">{html.escape(i["text"])}</div>'
                f'{pic}</div>')
    body = "".join(card(i) for i in entries) or (
        '<div class="card"><div class="text">Nothing for today.</div></div>')
    wiki = any(i["source"] == "wikipedia" for i in entries)
    foot = '<footer>Some entries from Wikipedia, "On this day" (CC BY-SA)</footer>' if wiki else ""
    when = f"{date.strftime('%A')}, {date.strftime('%B')} {date.day}"
    if fools:   # made up: said plainly, so nobody takes it home as fact
        when = f'<span class="fools">April Fools\' Day!</span> {when}'
        foot = "<footer class=\"fools\">Happy April Fools' Day! None of these really happened.</footer>"
    logo_img = f'<img class="logo" src="{logo}" alt="">' if logo else ""
    cls = ' class="one"' if len(entries) <= 3 else ""
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{fonts}{colours}{CSS}</style></head><body>
<header>{logo_img}<div class="title">{html.escape(title or "This Day in History")}</div>
<div class="date">{when}</div></header>
<main{cls}>{body}</main>{foot}</body></html>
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
    p.add_argument("--title", default="This Day in History")
    p.add_argument("--logo", default="")
    p.add_argument("--theme", default="hudson")
    p.add_argument("--april-fools", default="yes", choices=["yes", "no"],
                   help="on 1 April, made-up entries (the aprilfools rows of the list) instead")
    p.add_argument("--occasion-file", default="",
                   help="the dashboard's choice of decorations (its colours are used here too)")
    p.add_argument("--holiday-colours", default="yes", choices=["yes", "no"])
    for part in dashboard.COLOUR_PARTS:
        p.add_argument("--" + part, default="")
    args = p.parse_args(argv)

    today = dt.date.today()
    if args.date:
        m, d = (int(x) for x in re.split(r"[-/]", args.date))
        today = today.replace(month=m, day=d)
    log = lambda msg: print(msg, file=sys.stderr)
    school = read_csv(args.csv, today.month, today.day)
    fools = args.april_fools == "yes" and (today.month, today.day) == (4, 1) and any(
        i["kind"] == "aprilfools" for i in school)
    school = [i for i in school if (i["kind"] == "aprilfools") == fools]
    wiki_raw = []
    if args.wikipedia_file and not fools:
        with open(args.wikipedia_file, encoding="utf-8") as f:
            wiki_raw = merge(json.load(f))
    elif args.wikipedia == "yes" and not fools:
        wiki_raw = fetch_wikipedia(today.month, today.day, args.cache, log)
    wiki, dropped = [], []
    for item in wiki_raw:
        why = blocked(item)
        if why:
            dropped.append((why, item))
        elif item.get("text") and item.get("year") is not None:
            text = shorten(trim(item["text"]), item["year"])
            wiki.append({"year": item["year"], "text": text, "kind": "wikipedia",
                         "source": "wikipedia", "raw": item, "score": whimsy(item)})
    entries = choose(school, wiki, today)

    if args.cmd == "check":
        print(f"{today:%B} {today.day}: {len(school)} of the school's own, {len(wiki)} from Wikipedia "
              f"({len(dropped)} filtered out)")
        for i in entries:
            print(f"  {i['year']}  [{i['source']}{' %+d' % i['score'] if 'score' in i else ''}] {i['text']}")
        for why, item in dropped:
            print(f"  filtered ({why}): {item.get('year')} {item.get('text', '')[:90]}")
        return 0

    for i in entries:
        if i["source"] == "wikipedia" and not args.wikipedia_file:
            i["picture"] = picture(i["raw"], args.cache)
    holiday = None   # the holiday's colours, as on the dashboard ("THEME LIGHTS" in the file)
    if args.holiday_colours == "yes" and args.occasion_file:
        try:
            with open(args.occasion_file, encoding="utf-8") as f:
                words = f.read().split()
            holiday = words[-1] if words and words[0] != "none" else None
        except OSError:
            pass
    colours = dashboard.theme_css(args.theme, {k: getattr(args, k) for k in dashboard.COLOUR_PARTS},
                                  holiday)
    page = render(entries, today, args.title, dashboard.logo_data(args.logo), colours, dashboard.font_css(), fools)
    with open(args.out + ".tmp", "w", encoding="utf-8") as f:
        f.write(page)
    os.chmod(args.out + ".tmp", 0o644)
    os.replace(args.out + ".tmp", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
