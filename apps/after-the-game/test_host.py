#!/usr/bin/env python3
"""Runs the built site under the rules a strict host sets: no workers, no eval, no scripts inside the page, 16 KB of storage, and then no WebAssembly either. About four minutes.
usage: python3 test_host.py [webkit]    webkit is close to an iPhone, if Playwright can install it"""
import functools, http.server, json, pathlib, re, sys, threading
from playwright.sync_api import sync_playwright

RULES = "default-src 'self' data:; script-src 'self' 'wasm-unsafe-eval'; worker-src 'none'; style-src 'self' 'unsafe-inline'; connect-src 'self'"
GAME = '[White "Anna"]\n[Black "Ben"]\n[Result "0-1"]\n[Date "2026.01.02"]\n%s\n1. e4 e5 2. Nf3 Nc6 3. Bc4 Nd4 4. Nxe5 Qg5 5. Nxf7 Qxg2 6. Rf1 Qxe4+ 7. Be2 Nf3# 0-1'
CAP = "const put = Storage.prototype.setItem; Storage.prototype.setItem = function (k, v) { if (v.length > 16384) throw new DOMException('too big', 'QuotaExceededError'); window.stored = v.length; return put.call(this, k, v) };"
CUT = CAP.replace("if (v.length > 16384) throw new DOMException('too big', 'QuotaExceededError'); window.stored = v.length;", "v = v.slice(0, 16384); window.stored = v.length;")
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Mobile/15E148 Safari/604.1"
bad = []

def serve(rules):
    class Page(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
        def end_headers(self): self.send_header("Content-Security-Policy", rules); super().end_headers()
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Page, directory="site")); threading.Thread(target=s.serve_forever, daemon=True).start(); return f"http://127.0.0.1:{s.server_port}/"

def check(name, ok, detail=""):
    print("pass" if ok else "FAIL", name, "" if ok else "| " + str(detail)[:500]); ok or bad.append(name)

with sync_playwright() as p:
    browser = (p.webkit if "webkit" in sys.argv else p.chromium).launch()
    def visit(rules, feed=None, init=""):
        g = browser.new_context(viewport={"width": 390, "height": 844}, user_agent=IPHONE).new_page(); g.add_init_script(init or "0")
        g.route("**/ready.json", lambda r: r.fulfill(json=feed) if feed else r.fulfill(status=404)); g.route("**/example.json", lambda r: r.fulfill(status=404)); g.route("**/games.json", lambda r: r.fulfill(status=404)); g.route("**/host.js", lambda r: r.fulfill(content_type="text/javascript", body="")); g.goto(serve(rules)); g.wait_for_selector("#home:not([hidden]),#over:not([hidden])"); return g
    def paste(g): g.evaluate("document.querySelector('#paste').open = true"); g.fill("#pgn", GAME % ""); g.click("#asw"); g.wait_for_selector("#over:not([hidden]),#err:not([hidden])", timeout=240000)
    g = visit(RULES); paste(g); check("a whole game is analysed with no worker", g.is_visible("#over"), g.inner_text("body"))
    feed = None
    if g.is_visible("#over"):
        kept = g.evaluate("JSON.parse(localStorage.getItem('after-the-game-v1')).games[0]")
        g.locator("#over button:has-text('5. Nxf7')").first.click(); g.click("[data-s=d2]"); g.click("[data-s=d3]")
        for _ in range(150):
            if not g.inner_text("#say h2").startswith(("Checking", "Loading")): break
            g.wait_for_timeout(200)
        check("a retry is judged", "win chance" in g.inner_text("#say"), g.inner_text("#say"))
        feed = [{**kept, "id": f"https://example.invalid/{n}|w|x", "pgn": GAME % f'[UTCDate "2026.{n // 28 + 1:02}.{n % 28 + 1:02}"]\n[Link "https://example.invalid/{n}"]\n', "whyV": 1, "why": {}, "done": {}} for n in range(100, 0, -1)]
        past = "localStorage.length || localStorage.setItem('after-the-game-v1', JSON.stringify({games: [], got: Array.from({length: 190}, (_, n) => 'https://example.invalid/old/' + n + '|w|' + 'x'.repeat(70))}));"
        for how, rule in (("refuses long values", CAP), ("cuts long values short without saying so", CUT), ("refuses long values, after 190 earlier games", past + CAP)):
            g = visit(RULES, feed, rule); g.click("#recent .main"); g.click("button:has-text('Step through')")
            while g.inner_text("#next") != "Finish": g.wait_for_timeout(430); g.click("#next")
            g.click("#next"); size = g.evaluate("window.stored"); g.reload(); g.wait_for_selector("#home:not([hidden])"); g.click(".more1"); [g.click(".more2") for _ in range(9) if g.locator(".more2").count()]; games = g.evaluate("JSON.parse(localStorage.getItem('after-the-game-v1')).games")
            check(f"100 reviews and the player's progress survive storage that {how}", g.locator("#recent .line").count() == 97 and "Look at it again" in g.inner_text("#recent") and sum(bool(x.get("finished")) for x in games) == 1, (size, len(games)))
    if feed:
        busy = [{**x, "finished": True, "seen": True, "done": {str(k * 7): "tried" for k in range(9)}} for x in feed]
        g = visit(RULES, busy, CAP); g.click("#recent .main"); g.click("#top"); kept = g.evaluate("JSON.parse(localStorage.getItem('after-the-game-v1') || '{}').games || []")
        check("when even the progress is too much, the newest is kept", 60 < len(kept) < 100 and all(x.get("finished") for x in kept), len(kept))
    g = visit(RULES.replace(" 'wasm-unsafe-eval'", "").replace("connect-src 'self'", "connect-src 'none'")); paste(g); check("a whole game is analysed with no WebAssembly and no downloads", g.is_visible("#over"), g.inner_text("body"))
    if g.is_visible("#over"):
        g.click("#over button:has-text('Step through')")
        while g.locator("#acts button:has-text('Play on from here')").count() == 0: g.wait_for_timeout(430); g.click("#next")
        g.click("#acts button:has-text('Play on from here')")
        for _ in range(100):
            if "They play" in g.inner_text("#say") or "Your move" in g.inner_text("#say"): break
            g.wait_for_timeout(200)
        check("and Play on gets going", "They play" in g.inner_text("#say") or "our move" in g.inner_text("#say"), g.inner_text("#say"))
    g = visit(RULES.replace(" 'wasm-unsafe-eval'", "")); g.route("**/engine/*", lambda r: r.abort()); paste(g); check("when nothing is allowed, the message says what was tried", "Tried" in g.inner_text("#err") and "connection" not in g.inner_text("#err"), g.inner_text("#err"))
    # a host that bundles the page can put the engine's bytes inside and forget its script. Every other way is still tried, and the message names what is missing
    whole = pathlib.Path("after-the-game.html").read_text(); half = re.sub(r'<script type="text/plain" id="sfjs">.*?</script>', "", whole, count=1, flags=re.S); torn = whole.replace('id="wasm">', 'id="wasm">!', 1)
    OWN = "window.engineFactory = async bytes => { window.given = bytes.length; const o = {terminate() {}, postMessage(t) { setTimeout(() => t === 'uci' && o.onmessage({data: 'uciok'}), 5) }}; return o }"
    def start(page, init="", files=()):
        g = browser.new_context().new_page(); g.add_init_script(init or "0")
        def answer(r):
            name = r.request.url.split("host.test/")[-1]
            r.fulfill(body=page, content_type="text/html") if name == "page" else r.fulfill(body=pathlib.Path("site", name).read_text(), content_type="text/javascript") if name in files else r.fulfill(status=404)
        g.route("**/*", answer); g.goto("https://host.test/page"); return g.evaluate("() => load().then(() => window.given ? 'host' : 'started', e => fault(e).join(' '))")
    if 'id="sfjs">' in whole:
        r = start(whole); check("the one-file page starts its engine", r == "started", r)
        r = start(half); check("a missing engine script is named", "(#sfjs): missing" in r and "It stopped" not in r, r)
        r = start(half, OWN); check("and the host's own engine is still used", r == "host", r)
        r = start(half, files=["engine/stockfish.js"]); check("and so is a script served as a file", r == "started", r)
        r = start(torn); check("engine bytes that can't be read are named", "(#wasm): can’t be read" in r, r)
print(len(bad), "failed"); sys.exit(bool(bad))
