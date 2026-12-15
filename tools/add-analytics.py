#!/usr/bin/env python3
"""Insert or update the Google Tag Manager container tag on every page of the site.

GA4 itself is configured inside the GTM container, not here.

Run from the repository root after changing CONTAINER_ID, or after adding
new pages:  python3 tools/add-analytics.py
The tag sits between the ga4 marker comments, so running it again replaces
the existing tag instead of adding a second one.
"""
import pathlib
import re

CONTAINER_ID = "GTM-5G3789ZP"

START, END = "<!-- ga4 -->", "<!-- /ga4 -->"
TAG = (
    f'{START}<script async src="https://www.googletagmanager.com/gtm.js?id={CONTAINER_ID}"></script>'
    "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}"
    f"gtag('js',new Date());</script>{END}"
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
