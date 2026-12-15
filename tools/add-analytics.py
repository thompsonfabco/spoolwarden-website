#!/usr/bin/env python3
"""Insert or update the Google Analytics 4 tag on every page of the site.

Run from the repository root after changing MEASUREMENT_ID, or after adding
new pages:  python3 tools/add-analytics.py
The tag sits between the ga4 marker comments, so running it again replaces
the existing tag instead of adding a second one.
"""
import pathlib
import re

MEASUREMENT_ID = "G-XXXXXXXXXX"

START, END = "<!-- ga4 -->", "<!-- /ga4 -->"
TAG = (
    f'{START}<script async src="https://www.googletagmanager.com/gtag/js?id={MEASUREMENT_ID}"></script>'
    "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}"
    f"gtag('js',new Date());gtag('config','{MEASUREMENT_ID}');</script>{END}"
)
EXISTING = re.compile(re.escape(START) + ".*?" + re.escape(END), re.S)
CHARSET = re.compile(r'<meta charset="utf-8"\s*/?>', re.I)

root = pathlib.Path(__file__).resolve().parent.parent
for page in sorted(root.rglob("*.html")):
    if ".git" in page.parts:
        continue
    html = page.read_text(encoding="utf-8")
    if EXISTING.search(html):
        updated = EXISTING.sub(lambda _: TAG, html, count=1)
    else:
        anchor = CHARSET.search(html) or re.search(r"<head[^>]*>", html, re.I)
        if not anchor:
            raise SystemExit(f"No <head> in {page.relative_to(root)}")
        updated = html[: anchor.end()] + TAG + html[anchor.end() :]
    if updated != html:
        page.write_text(updated, encoding="utf-8")
        print("tagged", page.relative_to(root))
