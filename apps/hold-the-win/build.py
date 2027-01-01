#!/usr/bin/env python3
"""Build the whole trainer: site/ for a web server, and hold-the-win.html,
one file with everything inside that opens straight from a computer's disk.
usage: build.py [--plain-js] [games.db USERNAME /path/to/stockfish] [set white_fill black_fill]
The three in the middle come from settings.sh if it is loaded, so they can be left out.
--plain-js puts the engine without WebAssembly in the one-file version, for hosts that refuse WebAssembly.
needs: pip install chess, and access to registry.npmjs.org the first time.
Files already in site/ are not downloaded again."""
import base64, hashlib, os, pathlib, subprocess, sys, tarfile, urllib.request
import make_positions

VERSION = "1.6.1"
SETTINGS = ["CHESS_COACH_DB", "CHESS_COACH_USERNAME", "CHESS_COACH_STOCKFISH"]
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
    plain, args = "--plain-js" in sys.argv, [a for a in sys.argv[1:] if not a.startswith("--")]
    if not (args and pathlib.Path(args[0]).is_file()) and all(os.environ.get(s) for s in SETTINGS):
        args = [os.environ[s] for s in SETTINGS] + args
    if len(args) < 3 or not pathlib.Path(args[0]).is_file():
        sys.exit(__doc__)
    db, user, stockfish, *look = args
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

    updated = make_positions.run(db, user, stockfish, site / "positions.json")
    subprocess.run([sys.executable, "make_pieces.py", *look], check=True)

    page = pathlib.Path("index.template.html").read_text()
    for mark, value in {"@@PIECES@@": pathlib.Path("pieces.html").read_text().strip(),
                        "@@CREDIT@@": pathlib.Path("credit.txt").read_text(),
                        "@@VERSION@@": VERSION, "@@UPDATED@@": updated}.items():
        if page.count(mark) != 1:
            sys.exit(f"{mark} should appear once in index.template.html")
        page = page.replace(mark, value)
    (site / "tactics.js").write_text(pathlib.Path("tactics.js").read_text())
    # host.js is yours, not the guide's: it connects the page to your host, for example with window.progressStore. It loads before the app
    host = pathlib.Path("host.js").read_text() if pathlib.Path("host.js").exists() else ""
    if "</script" in host.lower(): sys.exit("host.js can't contain a closing script tag")
    (site / "host.js").write_text(host) if host else (site / "host.js").unlink(missing_ok=True)
    scripts = '<script src="chess.js"></script>\n<script src="tactics.js"></script>'
    (site / "index.html").write_text(page.replace(scripts, scripts + ('\n<script src="host.js"></script>' if host else "")))

    # the same page as one file: swap each external file for its contents
    def block(id_, type_, text):
        if "</script" in text.lower():
            sys.exit(f"cannot put {id_} inside the page")
        return f'<script type="{type_}" id="{id_}">{text}</script>\n'
    read = lambda name: (site / name).read_text()
    outside = scripts
    licence = 'href="engine/copying.txt"'
    if page.count(outside) != 1 or page.count(licence) != 1:
        sys.exit("index.template.html is not the version this build expects")
    single = page.replace(licence, 'href="https://www.gnu.org/licenses/gpl-3.0.txt"').replace(outside,
        block("data", "application/json", read("positions.json"))
        + (block("sfasm", "text/plain", read("engine/stockfish-asm.js")) if plain else block("sfjs", "text/plain", read("engine/stockfish.js"))
            + block("wasm", "text/plain", base64.b64encode((site / "engine/stockfish.wasm").read_bytes()).decode()))
        + block("gpl", "text/plain", read("engine/copying.txt"))
        + "<script>" + read("chess.js") + "</script>\n<script>" + read("tactics.js") + "</script>" + ("\n<script>" + host + "</script>" if host else ""))
    pathlib.Path("hold-the-win.html").write_text(single)
    print(f"built version {VERSION}, games up to {updated}: site/ and hold-the-win.html")

if __name__ == "__main__":
    main()