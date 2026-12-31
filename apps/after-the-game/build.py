#!/usr/bin/env python3
"""Build After the game: site/ for a web server, and after-the-game.html,
one file with everything inside that opens straight from a computer's disk.
usage: build.py [--plain-js] [--with-reviews] [set white_fill black_fill]
--plain-js puts the engine without WebAssembly in the one-file version, for hosts that refuse WebAssembly.
--with-reviews also makes after-the-game-with-reviews.html: the one-file version with site/ready.json and site/games.json inside, for hosts that take a single page. Run it after each publish.
needs: pip install chess, and access to registry.npmjs.org the first time.
Files already in site/ are not downloaded again."""
import json, base64, hashlib, pathlib, re, shutil, subprocess, sys, tarfile, urllib.request

NPM = "https://registry.npmjs.org/"
FILES = {  # package file: (place in site/, sha256)
    "chess.js/-/chess.js-0.10.3.tgz": {
        "package/chess.js": ("chess.js", "1a6803b787dc4a6f71aabdd0b010cee7bf0fc70ce032f5ed8d7738684d431bfc")},
    "stockfish/-/stockfish-17.1.0.tgz": {
        "package/src/stockfish-17.1-lite-single-03e3232.js": ("engine/stockfish.js", "1c8265e52fdaef797684b4979b42c5dcfe0350df3e11a87e48e4ec5f86e0ca5c"),
        "package/src/stockfish-17.1-lite-single-03e3232.wasm": ("engine/stockfish.wasm", "7ca31bedd166148931a1cc84dbd8dd9cf001744e9994caf23a3c6ff4988d7086"),
        "package/src/stockfish-17.1-asm-341ff22.js": ("engine/stockfish-asm.js", "3651fc70f951d14fdc90f7497941ab62d59c9e70b967a451a69f92b3a3f377f0"),
        "package/Copying.txt": ("engine/copying.txt", None)},
}

def less_memory(d, first=32, most=256):
    """The engine asks for up to 2 GB, and iPhones refuse that outright. This lowers its first and largest memory, in MB. Same length, same moves."""
    i = 8
    while i < len(d):
        kind, j, n, s = d[i], i + 1, 0, 0
        while True:
            b = d[j]; j += 1; n |= (b & 127) << s; s += 7
            if b < 128: break
        if kind == 5:
            if n != 7 or d[j:j + 2] != b"\x01\x01": sys.exit("the engine's memory settings are not where they should be")
            pad = lambda v, k: bytes(v >> 7 * x & 127 | (128 if x < k - 1 else 0) for x in range(k))
            return d[:j + 2] + pad(first * 16, 2) + pad(most * 16, 3) + d[j + 7:]
        i = j + n
    sys.exit("the engine has no memory settings")

def main():
    plain, packed = "--plain-js" in sys.argv, "--with-reviews" in sys.argv; look = [a for a in sys.argv[1:] if not a.startswith("--")]
    site = pathlib.Path("site")
    (site / "engine").mkdir(parents=True, exist_ok=True)
    for package, wanted in FILES.items():
        if all((site / to).exists() for to, _ in wanted.values()):
            continue
        print("downloading", package)      # the Stockfish package is about 147 MB
        local, _ = urllib.request.urlretrieve(NPM + package)
        with tarfile.open(local) as tar:
            for name, (to, want) in wanted.items():
                data = tar.extractfile(name).read()
                if want and hashlib.sha256(data).hexdigest() != want:
                    sys.exit(f"{name} is not the expected file; stopping")
                (site / to).write_bytes(data)
        pathlib.Path(local).unlink()
    engine = site / "engine/stockfish.wasm"
    engine.write_bytes(less_memory(engine.read_bytes()))

    subprocess.run([sys.executable, "make_pieces.py", *look], check=True)
    page = pathlib.Path("app.template.html").read_text()
    for mark, value in {"@@PIECES@@": pathlib.Path("pieces.html").read_text().strip(),
                        "@@CREDIT@@": pathlib.Path("credit.txt").read_text().strip()}.items():
        if page.count(mark) != 1:
            sys.exit(f"{mark} should appear once in app.template.html")
        page = page.replace(mark, value)
    # the page's own script goes in a file, so the site also works where a host allows no scripts inside a page
    inside = re.findall(r"<script>\n(.*?)</script>", page, re.S)
    if len(inside) != 1:
        sys.exit("app.template.html is not the version this build expects")
    (site / "app.js").write_text(inside[0])
    # host.js is yours, not the guide's: it connects the page to your host, for example with window.askCoach. It loads before the app
    host = pathlib.Path("host.js").read_text() if pathlib.Path("host.js").exists() else ""
    if "</script" in host.lower(): sys.exit("host.js can't contain a closing script tag")
    if host: (site / "host.js").write_text(host)
    (site / "index.html").write_text(page.replace("<script>\n" + inside[0] + "</script>", ('<script src="host.js"></script>' if host else "") + '<script src="app.js"></script>'))
    for name in ("tactics.js", "coach.js", "explain.js"):
        shutil.copy(name, site / name)

    # the same page as one file: swap each external file for its contents
    def block(id_, text):
        if "</script" in text.lower():
            sys.exit(f"cannot put {id_} inside the page")
        return f'<script type="text/plain" id="{id_}">{text}</script>\n'
    read = lambda name: (site / name).read_text()
    single = page.replace('href="engine/copying.txt"', 'href="https://www.gnu.org/licenses/gpl-3.0.txt"')
    if host: single = single.replace("<script>\n" + inside[0], "<script>\n" + host + "\n</script><script>\n" + inside[0])
    for name in ("chess.js", "tactics.js", "coach.js", "explain.js"):
        tag = f'<script src="{name}"></script>'
        if single.count(tag) != 1:
            sys.exit("app.template.html is not the version this build expects")
        first = name == "chess.js"
        single = single.replace(tag, ((block("sfasm", read("engine/stockfish-asm.js")) if plain else block("sfjs", read("engine/stockfish.js"))
            + block("wasm", base64.b64encode((site / "engine/stockfish.wasm").read_bytes()).decode()))
            + block("gpl", read("engine/copying.txt")) if first else "") + "<script>" + read(name) + "</script>")
    pathlib.Path("after-the-game.html").write_text(single)
    if packed:
        load = lambda name: json.loads((site / name).read_text()) if (site / name).exists() else []; games, more = load("ready.json"), load("games.json")
        pack = lambda id_, what: block(id_, json.dumps(what, ensure_ascii=False).replace("<", "\\u003c"))
        first = '<script type="text/plain" id="' + ("sfasm" if plain else "sfjs") + '">'
        pathlib.Path("after-the-game-with-reviews.html").write_text(single.replace(first, pack("ready-json", games) + pack("games-json", more) + first, 1))
        print("packed", len(games), "reviews into after-the-game-with-reviews.html. It holds the player's games, so don't pass it on as the app")
    print("built After the game", re.search(r"VERSION='([\d.]+)'", page)[1] + ": site/ and after-the-game.html")

if __name__ == "__main__":
    main()
