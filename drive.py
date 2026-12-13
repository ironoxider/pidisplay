#!/usr/bin/env python3
"""Copy a Google Drive folder to the Pi, for the slideshow.

  drive.py sync --folder LINK-OR-ID --key KEY.json --out DIR [--verbose]

Everything in the folder (and its sub-folders) that the slideshow can show is copied to DIR:
photos, videos, PDFs, iPhone photos, .url web pages. Google Slides and Google Docs are saved
as PDFs (the slideshow shows each page as a slide), and Google Drawings as pictures. Only new
or changed files are downloaded; files removed from Drive are removed from DIR. If Drive can't
be reached, DIR is left as it is, so the slideshow keeps going.

The folder is read with the dashboard's service account (read-only): share the folder with
its e-mail address as a Viewer.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dashboard  # noqa: E402  (google_session, google_reason)

API = "https://www.googleapis.com/drive/v3/files"
FOLDER = "application/vnd.google-apps.folder"
SHORTCUT = "application/vnd.google-apps.shortcut"
# Google's own files, and what they are saved as.
EXPORT = {
    "application/vnd.google-apps.presentation": ("application/pdf", "pdf"),   # Slides
    "application/vnd.google-apps.document": ("application/pdf", "pdf"),       # Docs
    "application/vnd.google-apps.drawing": ("image/png", "png"),              # Drawings
}
# What the slideshow can show (as in av-display.sh).
SHOWN = {"jpg", "jpeg", "png", "gif", "bmp", "mp4", "m4v", "mov", "mkv", "avi", "h264", "mpg",
         "mpeg", "webm", "url", "pdf", "heic", "heif", "webp"}
# For files without an extension in their name.
BY_TYPE = {"image/jpeg": "jpg", "image/png": "png", "image/gif": "gif", "image/bmp": "bmp",
           "image/heic": "heic", "image/heif": "heif", "image/webp": "webp", "video/mp4": "mp4",
           "video/quicktime": "mov", "video/x-matroska": "mkv", "video/webm": "webm",
           "video/mpeg": "mpg", "video/x-msvideo": "avi", "application/pdf": "pdf"}
MAX_SIZE = 4 * 1024 ** 3   # bigger files are skipped
STATE = ".drive-state.json"


def folder_id(text):
    """The folder's ID, from a link (.../folders/ID?usp=sharing, ...?id=ID) or the ID itself."""
    text = text.strip()
    m = re.search(r"/folders/([A-Za-z0-9_-]+)", text) or re.search(r"[?&]id=([A-Za-z0-9_-]+)", text)
    return m.group(1) if m else text


def clean(name):
    """A file name that is safe on the Pi (no slashes, not hidden)."""
    name = re.sub(r"[/\\\x00-\x1f]", "_", name).strip().lstrip(".")
    return name[:180] or "untitled"


class Drive:
    def __init__(self, session, email):
        self.session, self.email = session, email

    def get(self, url, **params):
        params.setdefault("supportsAllDrives", "true")
        resp = self.session.get(url, params=params, timeout=60)
        if resp.status_code != 200:
            raise RuntimeError(dashboard.google_reason(resp, self.email, "Google Drive"))
        return resp

    def children(self, fid):
        out, token = [], None
        while True:
            params = {"q": "'%s' in parents and trashed = false" % fid, "pageSize": 1000,
                      "includeItemsFromAllDrives": "true", "orderBy": "name",
                      "fields": "nextPageToken, files(id, name, mimeType, modifiedTime, size, "
                                "shortcutDetails)"}
            if token:
                params["pageToken"] = token
            data = self.get(API, **params).json()
            out += data.get("files", [])
            token = data.get("nextPageToken")
            if not token:
                return out

    def meta(self, fid):
        return self.get(API + "/" + fid, fields="id, name, mimeType, modifiedTime, size").json()

    def download(self, item, path):
        """Save the file (or its export) to path, by way of a hidden file (never half-shown)."""
        tmp = os.path.join(os.path.dirname(path), ".part-" + os.path.basename(path))
        if item["mimeType"] in EXPORT:
            url = API + "/" + item["id"] + "/export"
            params = {"mimeType": EXPORT[item["mimeType"]][0]}
        else:
            url = API + "/" + item["id"]
            params = {"alt": "media"}
        params["supportsAllDrives"] = "true"
        with self.session.get(url, params=params, timeout=300, stream=True) as resp:
            if resp.status_code != 200:
                raise RuntimeError(dashboard.google_reason(resp, self.email, "Google Drive"))
            with open(tmp, "wb") as f:
                for chunk in resp.iter_content(1 << 20):
                    f.write(chunk)
        os.replace(tmp, path)


def wanted(drive, fid, prefix="", depth=0, seen=None, log=print):
    """{local path: (item, version)} for everything in the folder that can be shown."""
    seen = seen if seen is not None else set()
    if fid in seen or depth > 8:   # (a folder that holds a shortcut to itself)
        return {}
    seen.add(fid)
    out, used = {}, set()
    for item in drive.children(fid):
        if item["mimeType"] == SHORTCUT:   # a shortcut: the file it points to
            target = (item.get("shortcutDetails") or {}).get("targetId")
            if not target:
                continue
            try:
                real = drive.meta(target)
            except RuntimeError as err:
                log("drive: can't open the shortcut %s: %s" % (item["name"], err))
                continue
            item = dict(real, name=item["name"])
        name = clean(item["name"])
        mime = item["mimeType"]
        if mime == FOLDER:
            out.update(wanted(drive, item["id"], prefix + name + "/", depth + 1, seen, log))
            continue
        if mime in EXPORT:
            ext = EXPORT[mime][1]
            name = name + "." + ext
        else:
            ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
            if ext not in SHOWN and BY_TYPE.get(mime):
                ext = BY_TYPE[mime]
                name = name + "." + ext
            if ext not in SHOWN:
                continue   # a spreadsheet, a Word file, ...: not for the screen
            if int(item.get("size") or 0) > MAX_SIZE:
                log("drive: skipping %s (over 4 GB)" % item["name"])
                continue
        base, n = name, 2
        while name.lower() in used:   # two files with the same name
            stem, dot, ext2 = base.rpartition(".")
            name = "%s (%d).%s" % (stem, n, ext2) if dot else "%s (%d)" % (base, n)
            n += 1
        used.add(name.lower())
        out[prefix + name] = (item, item["id"] + " " + item.get("modifiedTime", ""))
    return out


def sync(folder, key, out, verbose=False, log=print, session=None):
    """Bring out up to date with the folder. -> 0 when done, 1 if Drive couldn't be read."""
    os.makedirs(out, exist_ok=True)
    state_path = os.path.join(out, STATE)
    try:
        with open(state_path, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    try:
        drive = Drive(*(session or dashboard.google_session(key, "drive.readonly")))
        files = wanted(drive, folder_id(folder), log=log)
    except Exception as err:   # no network, not shared, ...: keep what is there
        log("drive: could not read the Google Drive folder (%s); showing the last copy" % err)
        return 1
    got = failed = 0
    for path, (item, version) in sorted(files.items()):
        full = os.path.join(out, path)
        if state.get(path) == version and os.path.isfile(full):
            continue
        os.makedirs(os.path.dirname(full), exist_ok=True)
        try:
            drive.download(item, full)
        except Exception as err:
            failed += 1
            log("drive: could not copy %s (%s)" % (path, err))
            continue
        state[path] = version
        got += 1
        if verbose:
            log("drive: copied %s" % path)
    removed = 0
    for root, dirs, names in os.walk(out, topdown=False):
        for name in names:
            full = os.path.join(root, name)
            rel = os.path.relpath(full, out)
            if rel == STATE:
                continue
            if rel not in files or name.startswith(".part-"):
                os.remove(full)
                state.pop(rel, None)
                removed += 1
        if root != out and not os.listdir(root):
            os.rmdir(root)
    state = {p: v for p, v in state.items() if p in files}
    with open(state_path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(state_path + ".tmp", state_path)
    if got or removed or failed or verbose:
        log("drive: folder checked: %d copied, %d removed%s (%d files in all)" % (
            got, removed, ", %d could not be copied" % failed if failed else "", len(files)))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=["sync"])
    p.add_argument("--folder", required=True, help="the folder's link or ID")
    p.add_argument("--key", default="/etc/av-display-google.json")
    p.add_argument("--out", required=True)
    p.add_argument("--verbose", action="store_true")
    args = p.parse_args(argv)
    log = lambda msg: print(msg, file=sys.stderr)
    return sync(args.folder, args.key, args.out, args.verbose, log)


if __name__ == "__main__":
    sys.exit(main())
