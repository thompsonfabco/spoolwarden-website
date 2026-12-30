#!/usr/bin/env python3
"""Prove that the claim check turns red for each change made on purpose, and rehearse the next release.

Run with Python 3 and git; no browser, no network, nothing outside a temporary folder. The next release is
invented here (one row ending and one beginning) and nothing is published.
"""
import copy
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]  # the site
SPEC = importlib.util.spec_from_file_location("site_claims", ROOT / "tools" / "claims.py")  # the tool under test
claims = importlib.util.module_from_spec(SPEC)  # the tool, loaded from its file
SPEC.loader.exec_module(claims)
NOW = json.loads((ROOT / "content" / "release.json").read_text(encoding="utf-8"))["release"]  # the release shown
MAJOR, MINOR = claims.version(NOW)[:2]  # the parts the invented releases count on from
NEXT, AFTER = f"{MAJOR}.{MINOR + 1}.0", f"{MAJOR}.{MINOR + 2}.0"  # the rehearsed release and one nobody checked for


def git(where, *args):
    return subprocess.run(["git", "-C", str(where), "-c", "user.name=rehearsal", "-c", "user.email=rehearsal@invalid",
                           *args], check=True, capture_output=True, text=True).stdout.strip()


def hub_with(where, data):
    """A throwaway Hub repository that holds `data` as its list; returns the commit."""
    (where / "docs").mkdir(parents=True, exist_ok=True)
    if not (where / ".git").exists():
        git(where, "init", "-q")
    (where / claims.SOURCE).write_text(json.dumps(data), encoding="utf-8")
    git(where, "add", "-A")
    git(where, "commit", "-qm", "list", "--allow-empty")
    return git(where, "rev-parse", "HEAD")


def take(site, hub, commit, release):
    made = claims.make_copy(hub, commit, release, preview=True)
    (site / "content" / "claims.json").write_text(json.dumps(made), encoding="utf-8")
    return made


def named(wrong, text):
    return {line.split(":")[0] for line in wrong if text in line}


def main():
    os.environ.pop("CI", None)  # the rehearsal copies from a throwaway repository: always a preview
    real = json.loads((ROOT / "content" / "claims.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="sw-claims-") as work:
        work = Path(work)
        site, hub = work / "site", work / "hub"
        shutil.copytree(ROOT, site, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        data = {"claims": copy.deepcopy(real["claims"])}
        take(site, hub, hub_with(hub, data), NOW)
        assert claims.check(site, hub) == ([], []), claims.check(site, hub)

        # one row changed to "planned": every page that states it is named
        changed = copy.deepcopy(data)
        row = next(r for r in changed["claims"] if r["id"] == "prusa")
        row["state"] = "planned"
        take(site, hub, hub_with(hub, changed), NOW)
        listed = {p["file"] for p in row["places"] if p["repo"] == "site"}
        assert named(claims.check(site, hub)[0], "the list says planned") == listed
        take(site, hub, hub_with(hub, data), NOW)

        # a page changed alone: its words, then its state
        page = site / "compatibility" / "index.html"
        before = page.read_bytes()
        for old, new in ((b"tag no\">Not working<", b"tag ok\">Supported<"), (b'data-state="experimental"', b'data-state="released"')):
            assert old in before
            page.write_bytes(before.replace(old, new, 1))
            assert named(claims.check(site, hub)[0], "compatibility/index.html") == {"compatibility/index.html"}
        page.write_bytes(before)

        # a fact stated without its mark
        page.write_bytes(before.replace(b"</body>", b"<p>Prusa support is planned.</p></body>"))
        assert any("without its mark" in line for line in claims.check(site, hub)[0])
        page.write_bytes(before)

        # the site's copy changed alone: with a stale checksum, and with a new one
        copied = site / "content" / "claims.json"
        kept = copied.read_text(encoding="utf-8")
        edited = json.loads(kept)
        edited["claims"][0]["limit"] = "changed by hand"
        copied.write_text(json.dumps(edited), encoding="utf-8")
        assert any("checksum" in line for line in claims.check(site, hub)[0])
        edited["checksum"] = claims.checksum(edited["claims"])
        copied.write_text(json.dumps(edited), encoding="utf-8")
        assert any("differs from its source" in line for line in claims.check(site, hub)[0])
        copied.write_text(kept, encoding="utf-8")

        # a copy of a commit that is not there: with the Hub at hand, and as GitHub answers
        forged = json.loads(kept)
        forged.update(commit="0" * 40, preview=False)
        copied.write_text(json.dumps(forged), encoding="utf-8")
        assert any("is not in" in line for line in claims.check(site, hub)[0])
        real_open = claims.urllib.request.urlopen
        for error, red in ((claims.urllib.error.HTTPError("", 404, "", None, None), True),
                           (claims.urllib.error.URLError("offline"), False)):
            def refuse(*_args, error=error, **_kwargs):
                raise error
            claims.urllib.request.urlopen = refuse
            wrong, skipped = claims.check(site, None)
            assert bool(wrong) == red and bool(skipped) != red, (wrong, skipped)
        claims.urllib.request.urlopen = real_open
        copied.write_text(kept, encoding="utf-8")

        # a diagram and a script are read like a page
        for name, extra in (("diagrams/01-spoolman.html", b"<p>Try the sample data.</p>"),
                            ("demo/demo.js", b"\n// Interface languages: German\n")):
            path = site / name
            was = path.read_bytes()
            path.write_bytes(was + extra)
            assert named(claims.check(site, hub)[0], "without its mark") == {name}
            path.write_bytes(was)

        # another release number where the page has no such history, even one that stands in the history elsewhere
        page = site / "index.html"
        before = page.read_bytes()
        for new_text in (f"<p>New in Spoolwarden {NEXT}</p>".encode(), b"<p>Spoolwarden 0.8.0 with made-up data</p>"):
            page.write_bytes(before.replace(b"</body>", new_text + b"</body>"))
            assert any("index.html: names release" in line for line in claims.check(site, hub)[0]), new_text
        page.write_bytes(before)

        # the release number changed at its one place only
        conf = site / "content" / "release.json"
        kept = conf.read_text(encoding="utf-8")
        conf.write_text(kept.replace(f'"release": "{NOW}"', f'"release": "{NEXT}"'), encoding="utf-8")
        wrong = claims.check(site, hub)[0]
        numbered = {name for name, text in claims.pages(site)
                    if f"v{NOW}" in text and name.endswith(".html") and not name.startswith("changelog/")}
        assert numbered and numbered <= named(wrong, f"the site is for {NEXT}"), (numbered, wrong)
        assert any(f"content/claims.json is for {NOW}" in line for line in wrong)
        conf.write_text(kept, encoding="utf-8")

        # rehearsal of the next release: the boards row ends with the present one and an invented one begins
        coming = copy.deepcopy(data)
        old = next(r for r in coming["claims"] if r["id"] == "boards")
        said, state = old["wording"][0], old["state"]
        new = copy.deepcopy(old)
        new.update({"from": NEXT, "state": "released", "wording": ["Invented for the rehearsal: the boards are on sale."]})
        for r in list(coming["claims"]):
            if r is old:
                continue
            if r["until"] == NOW:  # it ends with this release; an invented successor says the same
                coming["claims"].append(dict(r, **{"from": NEXT, "until": "", "checked_for": NEXT}))
            else:
                r["checked_for"] = NEXT
        old["until"] = NOW
        new["checked_for"], new["until"] = NEXT, ""
        coming["claims"].append(new)
        commit = hub_with(hub, coming)
        claims.set_release(site, NEXT)
        made = take(site, hub, commit, NEXT)
        ids = [r["id"] for r in made["claims"]]
        assert sorted(ids) == sorted(r["id"] for r in real["claims"])
        assert next(r for r in made["claims"] if r["id"] == "boards")["from"] == NEXT
        wrong = claims.check(site, hub)[0]
        places = {p["file"] for p in new["places"] if p["repo"] == "site"}
        assert places and {line.split(":")[0] for line in wrong} == places and all("boards" in line for line in wrong), wrong
        for name in places:
            path = site / name
            path.write_bytes(path.read_bytes().replace(
                f'data-state="{state}">{said}'.encode(), f'data-state="released">{new["wording"][0]}'.encode()))
        assert claims.check(site, hub) == ([], []), claims.check(site, hub)
        for name in ("index.html", "docs.html"):
            text = (site / name).read_text(encoding="utf-8")
            assert f"v{NOW}" not in text and (NEXT in text), name
        # a row nobody has checked for the release is refused
        try:
            take(site, hub, commit, AFTER)
        except ValueError as err:
            assert f"not checked for {AFTER}" in str(err)
        else:
            raise AssertionError("a stale row was copied")
    print("claim checks: every change made on purpose was caught; the rehearsal of the next release passed")


if __name__ == "__main__":
    main()
