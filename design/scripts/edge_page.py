"""Headless Edge for pages the kit draws: the DOM after the page's scripts ran, and screenshots.

    import edge_page
    html = edge_page.dom(page_text)                     the rendered DOM of a page (scripts included)
    edge_page.screenshot(page_text, out_png, 1920, 1080)

Edge 156 returns from `--dump-dom` before it has printed anything and leaves its headless processes running (the same
change that broke `--screenshot`, VERSIONS.md 2026-10-23). So dom() serves the page from a local server on 127.0.0.1,
the page posts its own DOM back once it is drawn (after `window.pageReady`, a promise the page may set, e.g. while
Vega-Lite renders), and the Edge processes started with this call's own profile are stopped afterwards. Nothing
leaves the machine except what the page itself loads (the wireframe's pinned Vega-Lite scripts, when online).
screenshot() uses Edge's --screenshot and waits for a complete PNG (svg_to_png.wait_for_png).
"""
import http.server, ntpath, os, pathlib, shutil, subprocess, sys, tempfile, threading

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import svg_to_png  # noqa: E402

EDGE = svg_to_png.EDGE
WAIT = float(os.environ.get("EDGE_WAIT", "30"))
POST_BACK = """<script>(function () {
  function post() { fetch('/dump', {method: 'POST', body: document.documentElement.outerHTML}); }
  window.addEventListener('load', function () { setTimeout(function () {
    Promise.resolve(window.pageReady).catch(function () {}).then(function () { setTimeout(post, 50); }); }, %d); });
})();</script>"""


def available():
    return pathlib.Path(EDGE).exists()


def _serve(page):
    """A local server for one page: GET / returns it, POST /dump stores the body. Returns (server, url, got, box)."""
    got, box = threading.Event(), {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):                    # noqa: N802
            body = page.encode("utf-8")
            self.send_response(200 if self.path in ("/", "/page.html") or self.path.startswith("/page.html") else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):                   # noqa: N802
            n = int(self.headers.get("Content-Length") or 0)
            box["dom"] = self.rfile.read(n).decode("utf-8", errors="replace")
            self.send_response(204)
            self.end_headers()
            got.set()

        def log_message(self, *a):           # quiet
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/page.html", got, box


def stop_edge(profile):
    """Stop the browser processes started with this profile folder (Edge 156 leaves them running). The process name
    comes from EDGE, so a Chrome set there (chrome.exe) is stopped too."""
    if os.name != "nt":
        return
    exe = ntpath.basename(EDGE).replace("'", "") or "msedge.exe"
    ps = (f"Get-CimInstance Win32_Process -Filter \"Name='{exe}'\" | Where-Object {{ $_.CommandLine -like "
          f"'*{str(profile)}*' }} | ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force -ErrorAction "
          "SilentlyContinue }")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True)


def dom(page, delay_ms=200, timeout=None, hash_="", height=1200):
    """The page's DOM after its scripts ran (and window.pageReady settled), as text. Raises RuntimeError if Edge
    doesn't post it back within timeout seconds (default EDGE_WAIT). `height`: the window's height (v1.13.4: a check
    that reads what is on screen passes the tallest page, so nothing below 1200px is left out)."""
    text = page.replace("</body>", POST_BACK % delay_ms + "</body>", 1) if "</body>" in page \
        else page + POST_BACK % delay_ms
    srv, url, got, box = _serve(text)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="edge_page-"))
    try:
        subprocess.Popen([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars",
                          "--run-all-compositor-stages-before-draw",   # every tile painted before the shot (v1.12)
                          f"--user-data-dir={tmp / 'profile'}", f"--window-size=1920,{max(int(height), 600)}", url + hash_],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not got.wait(WAIT if timeout is None else timeout):
            raise RuntimeError("Edge didn't post the page back (set EDGE_WAIT to wait longer)")
        return box["dom"]
    finally:
        srv.shutdown()
        stop_edge(tmp / "profile")
        shutil.rmtree(tmp, ignore_errors=True)


def screenshot(page, out, width=1920, height=1080, hash_="", budget_ms=8000, timeout=None):
    """A PNG of the page at width x height (what a viewer sees at the top of the page). The page is served the same
    way as dom(), so its scripts run alike; Edge waits up to budget_ms of virtual time for loads and timers."""
    srv, url, _, _ = _serve(page)
    out = pathlib.Path(out).resolve()      # Edge resolves a relative --screenshot path against its own folder
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="edge_page-"))
    try:
        subprocess.Popen([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars",
                          "--run-all-compositor-stages-before-draw",   # every tile painted before the shot (v1.12)
                          f"--user-data-dir={tmp / 'profile'}", f"--window-size={width},{height}",
                          f"--virtual-time-budget={budget_ms}", f"--screenshot={out}", url + hash_],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        svg_to_png.wait_for_png(out, timeout)
        return out
    finally:
        srv.shutdown()
        stop_edge(tmp / "profile")
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- v1.13.23: a page in a frame of exact size
FILE_TYPES = {".css": "text/css", ".js": "text/javascript", ".mjs": "text/javascript", ".json": "application/json",
              ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
              ".gif": "image/gif", ".webp": "image/webp", ".woff": "font/woff", ".woff2": "font/woff2",
              ".ttf": "font/ttf"}
OFFLINE = ["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"]


def _serve_files(pages, base=None):
    """A local server for several pages ({"/ref.html": text or bytes}); `base`: a folder whose styles, scripts and
    pictures (FILE_TYPES, nothing else) are served beside them, for a page that links to them. POST /dump stores the
    body. Returns (server, root url, got, box)."""
    got, box = threading.Event(), {}
    base = pathlib.Path(base).resolve() if base else None

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):                    # noqa: N802
            import urllib.parse
            path = urllib.parse.unquote(self.path.split("?")[0].split("#")[0])
            body, kind = pages.get(path), "image/png" if path.lower().endswith(".png") else "text/html; charset=utf-8"
            if body is None and base:
                f = (base / path.lstrip("/")).resolve()
                if base in f.parents and f.suffix.lower() in FILE_TYPES and f.is_file():
                    body, kind = f.read_bytes(), FILE_TYPES[f.suffix.lower()]
            body = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(200 if body is not None else 404)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body or b"")))
            self.end_headers()
            self.wfile.write(body or b"")

        def do_POST(self):                   # noqa: N802
            n = int(self.headers.get("Content-Length") or 0)
            box["body"] = self.rfile.read(n).decode("utf-8", errors="replace")
            self.send_response(204)
            self.end_headers()
            got.set()

        def log_message(self, *a):           # quiet
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}", got, box


def framed(width, height, src="/ref.html"):
    """A page holding `src` in a frame of exactly width x height (a headless window's own page is about 26 px narrower
    than --window-size asks for)."""
    return ("<!DOCTYPE html><html><body style='margin:0;overflow:hidden;background:#fff'><iframe "
            f"src='{src}' style='border:0;display:block;width:{int(width)}px;height:{int(height)}px'></iframe>"
            "</body></html>")


def _browse(args, page, width, height, base, pages, until, offline):
    srv, root, got, box = _serve_files({"/": framed(width, height), "/ref.html": page, **(pages or {})}, base)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="edge_page-"))
    try:
        subprocess.Popen([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars",
                          *(OFFLINE if offline else []), *args, f"--user-data-dir={tmp / 'profile'}", root + "/"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return until(got, box)
    finally:
        srv.shutdown()
        stop_edge(tmp / "profile")
        shutil.rmtree(tmp, ignore_errors=True)


def ask(page, width, height, base=None, timeout=None, offline=False, pages=None):
    """Show `page` in a frame of exactly width x height and return what its own script posts to /dump (text)."""
    def until(got, box):
        if not got.wait(WAIT if timeout is None else timeout):
            raise RuntimeError("Edge didn't answer (set EDGE_WAIT to wait longer)")
        return box["body"]
    return _browse([f"--window-size={int(width) + 40},{int(height) + 120}"], page, width, height, base, pages, until,
                   offline)


def picture(page, out, width, height, base=None, timeout=None, offline=False, budget_ms=8000, pages=None):
    """A PNG of `page` at exactly width x height, drawn in a frame of that size."""
    out = pathlib.Path(out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    return _browse(["--run-all-compositor-stages-before-draw", f"--window-size={int(width)},{int(height)}",
                    f"--virtual-time-budget={budget_ms}", f"--screenshot={out}"], page, width, height, base, pages,
                   lambda got, box: svg_to_png.wait_for_png(out, timeout), offline)
