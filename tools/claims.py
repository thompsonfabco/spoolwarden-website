#!/usr/bin/env python3
"""The site's copy of the Hub's release claims, the pages that state them, and the one release number.

  claims.py check [--hub DIR]                       what is wrong on the site (also run by test-website.py)
  claims.py copy --hub DIR --commit C [--preview]   make content/claims.json from docs/claims.json at C
  claims.py release X.Y.Z                           change the release number, here and on every page

The release stands in content/release.json and nowhere else by hand. content/claims.json is never edited:
it is copied from a commit on origin/unstable or from a tag (--preview allows a local commit).
An element that states one of the claimed facts carries data-claim (the row's id) and data-state, and its
words are one of the row's `wording` entries.
"""
import argparse
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent.parent  # the site
SOURCE = "docs/claims.json"  # the list in the Hub repository
RAW = "https://raw.githubusercontent.com/thompsonfabco/Spoolwarden/"  # where a published commit is read
EXCEPT_PAGES = ("tools/",)  # our own tools: not part of what a visitor reads
# The roadmap page names three facts, but builds its vote ids from the visible titles: correcting one loses votes.
ROADMAP = "roadmap/index.html"  # the one page left out by name until its ids are fixed
FACTS = {  # how a page names each claimed fact
    "sample-data": r"sample data",
    "prusa": r"\bprusa\b(?!slicer)",
    "hub-webhooks": r"\bhub\b[^.]{0,40}webhook|(?<!syslog / )webhooks?\b(?![^.]{0,40}print management)",  # the diagram's SIEM line is Enterprise
    "print-management-webhooks": r"print management[^.]{0,40}webhook",
    "languages": r"interface languages?|translat(ed|ions?) |russian|german\b",
    "slicer-sync-platforms": r"(windows|linux|mac ?os)\b[^.]{0,70}(slicer sync|companion)|"
                             r"slicer sync\b[^.]{0,90}\b(windows|linux|mac ?os)\b",
    "bambu-tested": r"H2D, X2D and P2S|H2D, X2D, P2S(?!, X1)|physically (validated|confirmed)",
}
BLOCKS = {"p", "li", "tr", "h1", "h2", "h3", "h4", "div", "section", "text", "title", "figcaption", "dt", "dd",
          "a", "body", "head", "main", "footer", "nav", "ul", "ol", "table", "svg"}  # where a run of text ends
VERSION = re.compile(r"(?<![\d.])0\.\d{1,2}\.\d{1,2}(?![\d.]*\d)")  # a release number written in a page
TAG_LINK = re.compile(r"(?:/(?:blob|tree)/|githubusercontent\.com/[\w-]+/[\w-]+/)v(\d+\.\d+\.\d+)")  # links into a tag
NAME = re.compile(r"thompson[\s_-]*fab[\s_-]*co", re.I)  # the company name, however it is spelled
NAMES = {"ThompsonFabco", "thompsonfabco", "thompson-fabco"}  # its right spelling, and the account and store addresses


class Page(HTMLParser):
    """The words of a page: the marked statements, and the text outside them."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.marks = []  # (id, state, words) of every marked element
        self.free = []  # runs of text outside marked elements
        self.run = []  # the run being read
        self.open = []  # [tag, depth, id, state, words] of the marked element being read
        self.json = False  # inside a JSON-LD block
        self.skip = False  # inside a script or style

    def flush(self):
        text = " ".join("".join(self.run).split())
        if text:
            self.free.append(text)
        self.run = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        claim = attrs.get("data-claim")
        if tag == "script":
            self.json = attrs.get("type") == "application/ld+json"
        if tag in ("script", "style"):
            self.skip = True
        if tag in ("td", "th", "br"):  # cells and line breaks part words
            (self.open[4] if self.open else self.run).append(" ")
        if self.open:
            self.open[1] += tag == self.open[0]
            return
        if tag in BLOCKS:
            self.flush()
        for name in ("alt", "aria-label", "title") + (("content",) if tag == "meta" else ()):
            if attrs.get(name) and not claim:
                self.free.append(attrs[name])
        if claim:
            self.flush()
            if tag == "meta":
                self.marks.append((claim, attrs.get("data-state"), attrs.get("content", "")))
            else:
                self.open = [tag, 1, claim, attrs.get("data-state"), []]

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = self.json = False
        if self.open and tag == self.open[0]:
            self.open[1] -= 1
            if not self.open[1]:
                self.marks.append((self.open[2], self.open[3], " ".join("".join(self.open[4]).split())))
                self.open = []
        elif not self.open and tag in BLOCKS:
            self.flush()

    def handle_data(self, data):
        if self.json:
            self.free.append(data)  # search engines read it: it is checked like page text
        elif self.skip:
            self.free.append(data)  # a script can write words onto the page
        else:
            (self.open[4] if self.open else self.run).append(data)


def version(text):
    return tuple(int(part) for part in text.split("."))


def pages(root):
    for path in sorted(root.rglob("*")):
        name = path.relative_to(root).as_posix()
        if path.suffix in (".html", ".svg", ".js") and not name.startswith(EXCEPT_PAGES) and not name.startswith("."):
            yield name, path.read_text(encoding="utf-8")


def checksum(rows):
    return hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def rows_for(data, release):
    """The rows of the Hub's list that are true for `release`; each must have been checked for it."""
    rows = [r for r in data["claims"] if version(r["from"]) <= version(release)
            and (not r["until"] or version(release) <= version(r["until"]))]
    stale = [r["id"] for r in rows if r["checked_for"] != release]
    if stale:
        raise ValueError(f"not checked for {release}: {', '.join(stale)}")
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError(f"two rows with one id are true for {release}")
    return rows


def git(hub, *args):
    return subprocess.run(["git", "-C", str(hub), *args], capture_output=True, text=True, encoding="utf-8")


def make_copy(hub, commit, release, preview=False):
    found = git(hub, "rev-parse", "--verify", "--quiet", commit + "^{commit}")
    if found.returncode:
        raise ValueError(f"no commit {commit} in {hub}")
    commit = found.stdout.strip()
    published = (git(hub, "merge-base", "--is-ancestor", commit, "origin/unstable").returncode == 0
                 or git(hub, "describe", "--exact-match", "--tags", commit).returncode == 0)
    if not published and not preview:
        raise ValueError(f"{commit[:9]} is neither on origin/unstable nor a tag (--preview for a local preview)")
    rows = rows_for(json.loads(git(hub, "show", f"{commit}:{SOURCE}").stdout), release)
    return {"made_by": "tools/claims.py copy; do not edit", "release": release, "commit": commit,
            "preview": not published, "checksum": checksum(rows), "claims": rows}


def source_rows(copy, hub):
    """The rows the copy's commit holds, or None when nobody can say; ValueError when the commit is not there."""
    if hub:
        found = git(hub, "show", f"{copy['commit']}:{SOURCE}")
        if found.returncode:
            raise ValueError(f"commit {copy['commit'][:9]} is not in {hub}")
        data = found.stdout
    else:
        try:
            with urllib.request.urlopen(f"{RAW}{copy['commit']}/{SOURCE}", timeout=10) as answer:
                data = answer.read().decode()
        except urllib.error.HTTPError as err:
            if err.code == 404 and not copy["preview"]:  # a preview's commit is not published yet; CI refuses previews
                raise ValueError(f"commit {copy['commit'][:9]} is not published") from err
            data = None
        except OSError:
            data = None
    return None if data is None else rows_for(json.loads(data), copy["release"])


def check_copy(root, release, hub):
    """(rows, wrong, skipped) for content/claims.json."""
    copy = json.loads((root / "content" / "claims.json").read_text(encoding="utf-8"))
    rows, wrong, skipped = copy["claims"], [], []
    if copy["release"] != release:
        wrong.append(f"content/claims.json is for {copy['release']}, the site shows {release}")
    if copy["checksum"] != checksum(rows):
        wrong.append("content/claims.json was changed by hand (checksum)")
    if copy["preview"] and os.environ.get("CI"):
        wrong.append("content/claims.json is a preview copy: copy it again from a published commit")
    try:
        source = source_rows(copy, hub)
    except ValueError as err:
        source, wrong = [], wrong + [f"source of content/claims.json: {err}"]
    if source is None:
        skipped.append(f"content/claims.json not compared with its source: commit {copy['commit'][:9]} not readable")
    elif source != rows:
        wrong.append("content/claims.json differs from its source")
    return rows, wrong, skipped


def check_pages(root, rows):
    wrong, seen = [], {r["id"]: set() for r in rows}
    by_id = {r["id"]: r for r in rows}
    for name, text in pages(root):
        page = Page()
        if name.endswith(".js"):
            page.free = [text]
        else:
            page.feed(text)
            page.close()
            page.flush()
        for claim, state, words in page.marks:
            row = by_id.get(claim)
            if row is None:
                wrong.append(f"{name}: mark '{claim}' has no row for this release")
                continue
            seen[claim].add(name)
            if state != row["state"]:
                wrong.append(f"{name}: '{claim}' is shown as {state}, the list says {row['state']}")
            if words not in row["wording"]:
                wrong.append(f"{name}: '{claim}' does not use the list's words: {words!r}")
        if name == ROADMAP:
            continue
        for free in page.free:
            if free.lstrip().startswith(("{", "[")):  # JSON-LD repeats marked sentences: those are checked above
                for row in rows:
                    for words in row["wording"]:
                        free = free.replace(words, "")
            for claim, pattern in FACTS.items():
                found = re.search(pattern, free, re.I)
                if found:
                    wrong.append(f"{name}: names '{claim}' without its mark: {free[max(0, found.start() - 40):found.end() + 40]!r}")
    for row in rows:
        listed = {p["file"] for p in row["places"] if p["repo"] == "site"}
        wrong += [f"{f}: listed for '{row['id']}' but has no mark" for f in sorted(listed - seen[row["id"]])]
        wrong += [f"{f}: marked '{row['id']}' but not among its places" for f in sorted(seen[row["id"]] - listed)]
    return wrong


def numbered(name):
    """Whether the release number is looked for in this file (drawings hold numbers that look like one)."""
    return name.endswith((".html", ".js")) and not name.startswith("changelog/")


def check_release(root, release, history):
    """`history` holds, for each page, the exact phrases that may name another release."""
    wrong = []
    for name, text in pages(root):
        if not numbered(name):
            continue
        told = bytearray(len(text))  # 1 where the text is one of the page's history phrases; phrases may overlap
        for phrase in history.get(name, []):
            found = [m.start() for m in re.finditer("(?=" + re.escape(phrase) + ")", text)]
            if not found:
                wrong.append(f"content/release.json: {name} no longer says {phrase!r}")
            for start in found:
                told[start:start + len(phrase)] = b"\1" * len(phrase)
        text = "".join(" " if old else char for char, old in zip(text, told))
        for number in sorted(set(VERSION.findall(text)) - {release}):
            wrong.append(f"{name}: names release {number}; the site is for {release}")
        for number in sorted(set(TAG_LINK.findall(text)) - {release}):
            wrong.append(f"{name}: links into v{number}; the site is for {release}")
    return wrong


def check_name(root):
    return [f"{name}: the name is spelled {found!r}, not ThompsonFabco"
            for name, text in pages(root) for found in sorted(set(NAME.findall(text)) - NAMES)]


def check(root=ROOT, hub=None):
    """(wrong, skipped) for the whole site."""
    conf = json.loads((root / "content" / "release.json").read_text(encoding="utf-8"))
    rows, wrong, skipped = check_copy(root, conf["release"], hub)
    wrong += check_pages(root, rows) + check_release(root, conf["release"], conf["history"]) + check_name(root)
    return wrong, skipped


def set_release(root, new):
    """Write `new` into content/release.json and, in place of the old number, into every page."""
    path = root / "content" / "release.json"
    conf = json.loads(path.read_text(encoding="utf-8"))
    old = re.compile(r"(?<![\d.])" + re.escape(conf["release"]) + r"(?![\d.]*\d)")
    changed = []
    for name, text in pages(root):
        if numbered(name) and old.search(text):
            (root / name).write_bytes(old.sub(new, text).encode())
            changed.append(name)
    conf["release"] = new
    path.write_bytes((json.dumps(conf, indent=2) + "\n").encode())
    return changed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("command", choices=("check", "copy", "release"))
    parser.add_argument("number", nargs="?", help="the new release, for `release`")
    parser.add_argument("--hub", help="a checkout of the Hub repository")
    parser.add_argument("--commit")
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "release":
        if not args.number or not re.fullmatch(r"\d+\.\d+\.\d+", args.number):
            parser.error("release needs X.Y.Z")
        print("\n".join(set_release(ROOT, args.number)) + f"\nrelease {args.number}; now copy the claims for it")
        return 0
    if args.command == "copy":
        if not (args.hub and args.commit):
            parser.error("copy needs --hub and --commit")
        release = json.loads((ROOT / "content" / "release.json").read_text(encoding="utf-8"))["release"]
        copy = make_copy(args.hub, args.commit, release, args.preview)
        (ROOT / "content" / "claims.json").write_bytes((json.dumps(copy, indent=2, ensure_ascii=False) + "\n").encode())
        print(f"content/claims.json: {len(copy['claims'])} rows for {release} from {copy['commit'][:9]}")
        return 0
    wrong, skipped = check(ROOT, args.hub)
    for line in skipped:
        print("SKIPPED " + line)
    for line in wrong:
        print("WRONG " + line)
    print(f"{len(wrong)} wrong, {len(skipped)} skipped")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
