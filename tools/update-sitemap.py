#!/usr/bin/env python3
"""Rebuild sitemap.xml from the pages in the repository, with <lastmod> from git.

Run from the repository root after adding pages or before a release:
    python3 tools/update-sitemap.py
Every .html page is listed except pages marked noindex. The date is the last
commit that touched the page; a page with uncommitted changes gets today.
"""
import datetime
import pathlib
import re
import subprocess

SITE = "https://thompsonfabco.com/"
root = pathlib.Path(__file__).resolve().parent.parent
today = datetime.date.today().isoformat()


def lastmod(rel):
    dirty = subprocess.run(["git", "status", "--porcelain", "--", str(rel)], cwd=root,
                           capture_output=True, text=True).stdout.strip()
    if dirty:
        return today
    out = subprocess.run(["git", "log", "-1", "--format=%cs", "--", str(rel)], cwd=root,
                         capture_output=True, text=True).stdout.strip()
    return out or today


def url(rel):
    s = rel.as_posix()
    return SITE + (s[: -len("index.html")] if s.endswith("index.html") else s)


def order(rel):
    # homepage first, then top-level sections, then nested pages, each alphabetically
    return (rel.as_posix() != "index.html", len(rel.parts), rel.as_posix())


pages = []
for page in root.rglob("*.html"):
    rel = page.relative_to(root)
    if ".git" in rel.parts or "tools" in rel.parts:
        continue
    if re.search(r'<meta name="robots" content="[^"]*noindex', page.read_text(encoding="utf-8")):
        continue
    pages.append(rel)

lines = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
lines += [f"  <url><loc>{url(p)}</loc><lastmod>{lastmod(p)}</lastmod></url>" for p in sorted(pages, key=order)]
lines.append("</urlset>")
(root / "sitemap.xml").write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"sitemap.xml: {len(pages)} pages")
