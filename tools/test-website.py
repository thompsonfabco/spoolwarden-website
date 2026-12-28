"""Browser regression checks for the public static website.

Run with Python 3, Chrome/Chromium and a matching chromedriver on PATH.
External GitHub responses are fixtures: this tests the viewer, not GitHub availability.
"""
import functools
import http.server
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import threading
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
VERSION = json.loads((ROOT / "content" / "release.json").read_text(encoding="utf-8"))["release"]  # the one release number
RELEASE = f"https://github.com/thompsonfabco/Spoolwarden/blob/v{VERSION}/"
RAW = f"https://raw.githubusercontent.com/thompsonfabco/Spoolwarden/v{VERSION}/"
FIXTURE = """<h1>Migration fixture</h1><p><a id="listed" href="compatible-inventory-api.md#what-is-served">API</a>
<a id="unlisted" href="architecture/EXTENSIBILITY_FRAMEWORKS.md#guided-inventory-migration">Reference</a>
<a id="unsafe" href="javascript:alert(1)">Unsafe</a></p>
<div><a id="local-anchor" href="#example">Example</a></div>
<div style="height:1500px"></div><h2 id="user-content-example">Example</h2>"""


def wait(predicate, description, timeout=12):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.05)
    raise AssertionError(description)


def request(base, path, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return json.load(response)["value"]
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")
        raise RuntimeError(f"WebDriver {path}: {detail}") from exc


def test(base, origin):
    browser = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    if not browser:
        raise RuntimeError("Chrome or Chromium not found")
    capabilities = {"browserName": "chrome", "pageLoadStrategy": "eager",
                    "goog:chromeOptions": {"binary": browser, "args": [
                        "--headless=new", "--no-sandbox", "--disable-dev-shm-usage",
                        "--window-size=1440,900"]}}
    session = request(base, "/session", {"capabilities": {"alwaysMatch": capabilities}})["sessionId"]
    prefix = "/session/" + session

    def call(path, body):
        return request(base, prefix + path, body)

    def js(source, *args):
        return call("/execute/sync", {"script": source, "args": args})

    def cdp(command, params):
        return call("/goog/cdp/execute", {"cmd": command, "params": params})

    def visit(path):
        call("/url", {"url": origin + path})

    def click(selector):
        js("document.querySelector(arguments[0]).scrollIntoView({block: 'center', behavior: 'instant'})", selector)
        element = call("/element", {"using": "css selector", "value": selector})
        call("/element/" + element["element-6066-11e4-a52e-4f735466cecf"] + "/click", {})

    def visible(selector):
        return js("const e=document.querySelector(arguments[0]);return !!e&&e.getClientRects().length>0", selector)

    def contents(selector):
        return js("return document.querySelector(arguments[0])?.textContent||''", selector)

    try:
        cdp("Network.enable", {})
        cdp("Network.setBlockedURLs", {"urls": ["https://*"]})
        cdp("Page.addScriptToEvaluateOnNewDocument", {"source": """
          const actualFetch=window.fetch.bind(window);
          window.fetch=async (input,init)=>{
            const url=typeof input==='string'?input:input.url;
            if(url.startsWith(""" + json.dumps(RAW) + """))return new Response('# Migration');
            if(url==='https://api.github.com/markdown'){
              return location.search.includes('failure=1')?new Response('',{status:503}):
                new Response(""" + json.dumps(FIXTURE) + """);
            }
            if(url.endsWith('/releases/latest'))return new Response(""" + json.dumps(json.dumps({"tag_name": "v" + VERSION})) + """);
            if(url.includes('/repos/thompsonfabco/Spoolwarden/releases?'))return new Response(JSON.stringify([
              {tag_name:'v0.8.2',name:'Spoolwarden 0.8.2',published_at:'2026-12-10T12:00:00Z',html_url:'https://github.com/thompsonfabco/Spoolwarden/releases/tag/v0.8.2',
               body:'## Fixes\\n- **Inventory** import <b>keeps</b> IDs\\n- See [notes](https://example.com/x)'},
              {tag_name:'v0.8.3-rc1',name:'',prerelease:true,published_at:'2026-12-12T12:00:00Z',html_url:'javascript:alert(1)',body:''},
              {tag_name:'v0.9.0',draft:true,name:'Draft',body:'secret'}]));
            return actualFetch(input,init);
          };
        """})
        cdp("Browser.grantPermissions", {"origin": origin, "permissions": ["clipboardReadWrite", "clipboardSanitizedWrite"]})
        visit("/")
        wait(lambda: visible("[data-home-lifecycle] [data-stage='2']"), "Homepage player failed to mount")
        click("[data-home-lifecycle] [data-stage='2']")
        assert "Register in the Hub" in contents("[data-home-lifecycle] h3")
        assert "INVENTORY" in contents("[data-home-lifecycle] svg")
        assert "releases/latest/download/get.sh" in contents("#command")
        assert "--migrate" not in contents("#command")
        assert "Hub overview · " + VERSION in contents(".hero")
        click("#copy")
        wait(lambda: contents("#copy") == "Copied", "Copy command did not succeed")
        copied = call("/execute/async", {"script": "navigator.clipboard.readText().then(arguments[arguments.length-1])", "args": []})
        assert copied == contents("#command")
        assert js("return document.querySelector('#migrate a').getAttribute('href')") == "/spoolman-integration/"
        print("Homepage: native registration, separate migration, clipboard passed", flush=True)

        visit("/docs.html")
        assert "Spoolwarden documentation" in contents("#content")
        js("const e=document.querySelector('#search');e.value='compatible api';e.dispatchEvent(new Event('input'))")
        assert visible("a.doc[href='?doc=docs%2Fcompatible-inventory-api.md']")
        assert not visible("a.doc[href='?doc=docs%2Finstall-server.md']")
        visit("/docs.html?doc=docs%2Fupdate-from-spoolman.md")
        wait(lambda: visible("#listed"), "Migration guide did not render")
        assert js("return document.querySelector('#listed').getAttribute('href')") == "?doc=docs%2Fcompatible-inventory-api.md#what-is-served"
        assert js("return document.querySelector('#unlisted').getAttribute('href')") == RELEASE + "docs/architecture/EXTENSIBILITY_FRAMEWORKS.md#guided-inventory-migration"
        assert js("return document.querySelector('#unsafe').hasAttribute('href')") is False
        click("#local-anchor")
        wait(lambda: js("return document.querySelector('#user-content-example').getBoundingClientRect().top < innerHeight"), "Guide fragment did not scroll")
        visit("/docs.html?doc=docs%2Fupdate-from-spoolman.md&failure=1")
        wait(lambda: "could not be loaded" in contents("#content"), "GitHub failure fallback missing")
        assert js("return document.querySelector('#content a').href") == RELEASE + "docs/update-from-spoolman.md"
        print("Docs: landing, search, linked and unlisted guides, fragment, fallback passed (fixtures)", flush=True)

        visit("/demo/")
        wait(lambda: visible("[data-demo-lifecycle] [data-stage='0']"), "Demo player failed to mount")
        player = "[data-demo-lifecycle] "
        for stage, grams in enumerate([1000, 1000, 1000, 1000, 1000, 1000, 1000, 1000, 720, 120, 0, 0]):
            click(player + "[data-stage='%d']" % stage)
            assert contents(player + ".remaining") == f"{grams} g", stage
        assert contents(player + ".location") == "Archived"
        assert "archived" in contents("[data-live]")
        click(player + "[data-act='prev']")
        assert contents(player + ".remaining") == "0 g"
        click(player + "[data-act='reset']")
        assert contents(player + ".record") == "Not registered"
        click(player + "[data-act='play']")
        wait(lambda: "STAGE 2" in contents(player + ".scene-title"), "Autoplay did not advance", timeout=15)
        click(player + "[data-act='play']")
        click(player + "[data-stage='6']")
        click("[data-tab='printers']")
        assert "AMS 2" in contents("[data-panel='printers']")
        assert "SW-0042" in contents("[data-panel='printers']")
        click("[data-tab='inventory']")
        js("const e=document.querySelector('[data-filter]');e.value='PETG';e.dispatchEvent(new Event('change',{bubbles:true}))")
        assert "SW-0038" in contents("[data-panel='inventory'] tbody")
        assert "SW-0042" not in contents("[data-panel='inventory'] tbody")
        js("const e=document.querySelector('[data-search]');e.value='blue';e.dispatchEvent(new Event('input',{bubbles:true}))")
        assert "SW-0038" in contents("[data-panel='inventory'] tbody")
        js("const e=document.querySelector('[data-search]');e.value='orange';e.dispatchEvent(new Event('input',{bubbles:true}))")
        assert contents("[data-panel='inventory'] tbody").strip() == ""
        cdp("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}]})
        click("[data-tab='lifecycle']")
        click(player + "[data-stage='8']")
        assert contents(player + ".remaining") == "720 g"
        assert js("return getComputedStyle(document.querySelector('[data-demo-lifecycle] .meter span')).transitionDuration") == "0s"
        print("Demo: all 12 stages, rewind, playback, slot assignment, filter and reduced motion passed", flush=True)

        visit("/diagrams/#01-spoolman.html")
        wait(lambda: "Built-in Inventory" in contents("#cur-title"), "Legacy diagram route did not select native inventory")
        wait(lambda: js("return document.querySelector('#viewer').contentDocument?.querySelector('h1')?.textContent.includes('Built-in Inventory')"), "Inventory iframe did not load")
        assert js("return document.querySelector('#open-standalone').getAttribute('href')") == "01-spoolman.html"
        js("const e=document.querySelector('#search');e.value='spoolman';e.dispatchEvent(new Event('input'))")
        assert visible("[data-file='01-spoolman.html']")
        js("document.querySelector('#viewer').contentDocument.querySelector('[data-id=hub_api]').dispatchEvent(new MouseEvent('click',{bubbles:true}))")
        wait(lambda: "Core Hub" in contents("#cur-title"), "Linked diagram navigation failed")
        click("#theme-btn")
        wait(lambda: js("return document.querySelector('#viewer').contentDocument?.documentElement.dataset.theme===document.documentElement.dataset.theme"), "Iframe theme did not synchronize")
        print("Diagrams: legacy deep link, search, linked navigation and theme passed", flush=True)

        visit("/changelog/")
        wait(lambda: "most recent releases" in contents("#release-status"), "Changelog did not render releases")
        assert js("return document.querySelectorAll('#releases article').length") == 2
        assert "Draft" not in contents("#releases")
        assert js("return document.querySelector('#releases b')") is None, "release notes HTML was not escaped"
        assert js("return document.querySelector('#releases strong').textContent") == "Inventory"
        assert js("return [...document.querySelectorAll('#releases a')].every(a=>a.href.startsWith('https://'))")
        assert js("return document.querySelector('link[type=\"application/atom+xml\"]').href").endswith("/releases.atom")
        print("Changelog: releases, drafts hidden, escaping and feed link passed (fixtures)", flush=True)

        visit("/faq/")
        faq = js("return JSON.parse([...document.querySelectorAll('script[type=\"application/ld+json\"]')].map(s=>s.textContent).find(t=>t.includes('FAQPage')))")
        assert len(faq["mainEntity"]) == js("return document.querySelectorAll('main details').length")
        print("FAQ: FAQPage data matches the visible questions", flush=True)

        cdp("Emulation.setDeviceMetricsOverride", {"width":390,"height":844,"deviceScaleFactor":1,"mobile":True})
        for path in ["/", "/demo/", "/docs.html", "/spoolman-integration/", "/faq/", "/compatibility/", "/compare/spoolman/", "/changelog/"]:
            visit(path)
            wait(lambda: js("return document.readyState==='complete'"), "Mobile page did not finish loading: "+path)
            width = js("return [document.documentElement.scrollWidth,document.documentElement.clientWidth]")
            assert width[0] <= width[1] + 1, (path, width)
        print("Mobile: changed user-facing routes fit 390px viewport", flush=True)
    finally:
        req = urllib.request.Request(base + prefix, method="DELETE")
        with urllib.request.urlopen(req, timeout=10):
            pass


def check_claims():
    """The claim list, the marks on the pages and the release number, before any browser is started."""
    for name in ("claims", "test-claims"):
        spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "tools" / (name + ".py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        if name == "claims":
            wrong, skipped = module.check(ROOT, os.environ.get("SPOOLWARDEN_HUB"))
            print("".join(f"SKIPPED {line}\n" for line in skipped), end="", flush=True)
            assert not wrong, "\n".join(wrong)
            print("Claims: pages, copy, release number and name passed", flush=True)
        else:
            module.main()


def main():
    check_claims()
    driver = shutil.which("chromedriver")
    if not driver and os.environ.get("CHROMEWEBDRIVER"):
        candidate = Path(os.environ["CHROMEWEBDRIVER"]) / "chromedriver"
        if candidate.is_file():
            driver = str(candidate)
    if not driver:
        raise RuntimeError("chromedriver not found")
    with socket.socket() as port:
        port.bind(("127.0.0.1", 0))
        number = port.getsockname()[1]
    base = f"http://127.0.0.1:{number}"
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    with subprocess.Popen([driver, f"--port={number}", "--allowed-ips=127.0.0.1"]) as process:
        try:
            def driver_ready():
                try:
                    return request(base, "/status")["ready"]
                except (OSError, urllib.error.URLError):
                    return False
            wait(driver_ready, "ChromeDriver did not start")
            test(base, f"http://127.0.0.1:{server.server_port}")
        finally:
            process.terminate()
            server.shutdown()


if __name__ == "__main__":
    main()
