#!/usr/bin/env python3
"""Serve this checkout for a look before anything is published, and list the changed pages.

    python3 tools/preview.py [--port 8765] [--host ADDRESS] [--against origin/main]
Without --host only this computer can reach it; give the computer's home network address to show it there.
"""
import argparse
import functools
import http.server
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]  # the site

parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
parser.add_argument("--host", default="127.0.0.1")
parser.add_argument("--port", type=int, default=8765)
parser.add_argument("--against", default="origin/main")
args = parser.parse_args()
changed = subprocess.run(["git", "diff", "--name-only", args.against], cwd=ROOT, capture_output=True, text=True,
                         check=True).stdout.split()
base = f"http://{args.host}:{args.port}/"
print("Changed pages:")
for name in changed:
    if name.endswith(".html") and not name.startswith("tools/"):
        print("  " + base + name.removesuffix("index.html"))
handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
with http.server.ThreadingHTTPServer((args.host, args.port), handler) as server:
    server.serve_forever()
