#!/usr/bin/env python3
"""Prove that the claim check turns red for each change made on purpose, and rehearse the next release.

Run with Python 3 and git; no browser, no network, nothing outside a temporary folder. The next release is
invented here (0.9.0, one row ending and one beginning) and nothing is published.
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
        take(site, hub, hub_with(hub, data), "0.8.2")
        assert claims.check(site, hub) == ([], []), claims.check(site, hub)

        # one row changed to "planned": every page that states it is named
        changed = copy.deepcopy(data)
        row = next(r for r in changed["claims"] if r["id"] == "prusa")
        row["state"] = "planned"
        take(site, hub, hub_with(hub, changed), "0.8.2")
        listed = {p["file"] for p in row["places"] if p["repo"] == "site"}
        assert named(claims.check(site, hub)[0], "the list says planned") == listed
        take(site, hub, hub_with(hub, data), "0.8.2")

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
        for new_text in (b"<p>New in Spoolwarden 0.9.0</p>", b"<p>Spoolwarden 0.8.0 with made-up data</p>"):
            page.write_bytes(before.replace(b"</body>", new_text + b"</body>"))
            assert any("index.html: names release" in line for line in claims.check(site, hub)[0]), new_text
        page.write_bytes(before)

        # the release number changed at its one place only
        conf = site / "content" / "release.json"
        kept = conf.read_text(encoding="utf-8")
        conf.write_text(kept.replace('"release": "0.8.2"', '"release": "0.9.0"'), encoding="utf-8")
        wrong = claims.check(site, hub)[0]
        numbered = {name for name, text in claims.pages(site)
                    if "v0.8.2" in text and name.endswith(".html") and not name.startswith("changelog/")}
        assert numbered and numbered <= named(wrong, "the site is for 0.9.0"), (numbered, wrong)
        assert any("content/claims.json is for 0.8.2" in line for line in wrong)
        conf.write_text(kept, encoding="utf-8")

        # rehearsal of 0.9.0: the sample-data row ends with 0.8.2 and an invented one begins
        coming = copy.deepcopy(data)
        old = next(r for r in coming["claims"] if r["id"] == "sample-data")
        new = copy.deepcopy(old)
        old["until"] = "0.8.2"
        new.update({"from": "0.9.0", "state": "released", "wording": ["Invented for the rehearsal: sample data can be switched on."]})
        for r in list(coming["claims"]):
            if r is old:
                continue
            if r["until"] == "0.8.2":  # it ends with this release; an invented successor says the same
                coming["claims"].append(dict(r, **{"from": "0.9.0", "until": "", "checked_for": "0.9.0"}))
            else:
                r["checked_for"] = "0.9.0"
        new["checked_for"], new["until"] = "0.9.0", ""
        coming["claims"].append(new)
        commit = hub_with(hub, coming)
        claims.set_release(site, "0.9.0")
        made = take(site, hub, commit, "0.9.0")
        ids = [r["id"] for r in made["claims"]]
        assert sorted(ids) == sorted(r["id"] for r in real["claims"])
        assert next(r for r in made["claims"] if r["id"] == "sample-data")["from"] == "0.9.0"
        wrong = claims.check(site, hub)[0]
        places = {p["file"] for p in new["places"] if p["repo"] == "site"}
        assert {line.split(":")[0] for line in wrong} == places and all("sample-data" in line for line in wrong), wrong
        for name in places:
            path = site / name
            path.write_bytes(path.read_bytes().replace(
                b'data-state="deferred">Sample data cannot be switched on in this release.',
                b'data-state="released">Invented for the rehearsal: sample data can be switched on.'))
        assert claims.check(site, hub) == ([], []), claims.check(site, hub)
        for name in ("index.html", "docs.html"):
            text = (site / name).read_text(encoding="utf-8")
            assert "v0.8.2" not in text and ("0.9.0" in text), name
        # a row nobody has checked for the release is refused
        try:
            take(site, hub, commit, "0.10.0")
        except ValueError as err:
            assert "not checked for 0.10.0" in str(err)
        else:
            raise AssertionError("a stale row was copied")
    print("claim checks: every change made on purpose was caught; the 0.9.0 rehearsal passed")


if __name__ == "__main__":
    main()
