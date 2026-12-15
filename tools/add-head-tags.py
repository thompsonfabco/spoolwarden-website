#!/usr/bin/env python3
"""Insert or update the favicon links and structured data on every page.

Run from the repository root after adding or renaming pages:
    python3 tools/add-head-tags.py
Tags sit between marker comments, so running it again replaces them.

- <!-- icons -->: SVG favicon, favicon.ico fallback and Apple touch icon.
- <!-- ld -->: BreadcrumbList for every indexable page except the homepage,
  plus TechArticle for guides, dated from git history.
Pages with <meta name="robots" content="noindex"> get icons only.
"""
import datetime
import html
import json
import pathlib
import re
import subprocess

SITE = "https://thompsonfabco.com/"
ICONS = ('<!-- icons --><link rel="icon" href="/images/icons/spoolwarden.svg" type="image/svg+xml">'
         '<link rel="icon" href="/favicon.ico" sizes="32x32">'
         '<link rel="apple-touch-icon" href="/images/icons/apple-touch-icon.png"><!-- /icons -->')
PARENTS = {"diagrams": ("Architecture diagrams", SITE + "diagrams/")}
root = pathlib.Path(__file__).resolve().parent.parent


def block(name, content):
    return f"<!-- {name} -->{content}<!-- /{name} -->"


def put(page_html, name, content):
    pattern = re.compile(re.escape(f"<!-- {name} -->") + ".*?" + re.escape(f"<!-- /{name} -->"), re.S)
    if not content:
        return pattern.sub("", page_html)
    tag = block(name, content) if not content.startswith("<!--") else content
    if pattern.search(page_html):
        return pattern.sub(lambda _: tag, page_html, count=1)
    anchor = page_html.find("</head>")
    if anchor < 0:
        raise SystemExit("No </head>")
    return page_html[:anchor] + tag + page_html[anchor:]


def git_dates(path):
    out = subprocess.run(["git", "log", "--follow", "--format=%cs", "--", str(path)], cwd=root,
                         capture_output=True, text=True).stdout.split()
    today = datetime.date.today().isoformat()
    return (out[-1], out[0]) if out else (today, today)


def url_for(rel):
    s = rel.as_posix()
    return SITE + (s[: -len("index.html")] if s.endswith("index.html") else s)


def short_title(page_html):
    t = html.unescape(re.search(r"<title>(.*?)</title>", page_html, re.S).group(1).strip())
    return re.split(r" \| | — | · ", t)[0].strip()


for page in sorted(root.rglob("*.html")):
    if ".git" in page.parts:
        continue
    rel = page.relative_to(root)
    text = page.read_text(encoding="utf-8")
    updated = put(text, "icons", ICONS)
    ld = None
    noindex = re.search(r'<meta name="robots" content="[^"]*noindex', text)
    if rel.as_posix() != "index.html" and not noindex:
        url, name = url_for(rel), short_title(text)
        crumbs = [("Home", SITE)]
        if rel.parts[0] in PARENTS and rel.name != "index.html":
            crumbs.append(PARENTS[rel.parts[0]])
        crumbs.append((name, url))
        graph = [{"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": i, "name": n, "item": u} for i, (n, u) in enumerate(crumbs, 1)]}]
        if rel.parts[0] == "guides":
            published, modified = git_dates(rel)
            desc = re.search(r'<meta name="description" content="(.*?)"', text)
            graph.append({"@type": "TechArticle", "headline": name, "url": url,
                          "description": html.unescape(desc.group(1)) if desc else "",
                          "image": SITE + "images/og/spoolwarden.png",
                          "datePublished": published, "dateModified": modified,
                          "author": {"@type": "Organization", "name": "Thompson FabCo", "url": SITE},
                          "publisher": {"@type": "Organization", "name": "Thompson FabCo", "url": SITE},
                          "about": {"@type": "SoftwareApplication", "name": "Spoolwarden", "url": SITE}})
        data = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False, separators=(",", ":"))
        ld = '<script type="application/ld+json">' + data.replace("</", "<\\/") + "</script>"
    updated = put(updated, "ld", ld)
    if updated != text:
        page.write_text(updated, encoding="utf-8")
        print("updated", rel)
