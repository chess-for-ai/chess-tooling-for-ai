#!/usr/bin/env python3
"""Build the whole trainer: site/ for a web server, and find-the-mate.html,
one small file with everything inside, for a host that takes a single page.
usage: build.py [games.db USERNAME /path/to/stockfish] [--time-class rapid] [set white_fill black_fill]
The first three come from settings.sh if it is loaded, so they can be left out.
needs: pip install chess, and access to registry.npmjs.org the first time.
A second run reuses the puzzles it already worked out, so it is much quicker."""
import hashlib, os, pathlib, subprocess, sys, tarfile, urllib.request
import make_mates

VERSION = "1.3.0"
SETTINGS = ["CHESS_COACH_DB", "CHESS_COACH_USERNAME", "CHESS_COACH_STOCKFISH"]
CHESS = ("https://registry.npmjs.org/chess.js/-/chess.js-0.10.3.tgz", "package/chess.js", "1a6803b787dc4a6f71aabdd0b010cee7bf0fc70ce032f5ed8d7738684d431bfc")

def main():
    args, kind = sys.argv[1:], "all"
    if "--time-class" in args:
        i = args.index("--time-class"); kind = args[i + 1]; del args[i:i + 2]
    if not (args and pathlib.Path(args[0]).is_file()) and all(os.environ.get(s) for s in SETTINGS):
        args = [os.environ[s] for s in SETTINGS] + args
    if len(args) < 3 or not pathlib.Path(args[0]).is_file():
        sys.exit(__doc__)
    db, user, stockfish, *look = args
    site = pathlib.Path("site"); site.mkdir(exist_ok=True)
    if not (site / "chess.js").exists():
        local, _ = urllib.request.urlretrieve(CHESS[0])
        with tarfile.open(local) as tar: data = tar.extractfile(CHESS[1]).read()
        pathlib.Path(local).unlink(); (site / "chess.js").write_bytes(data)
    if hashlib.sha256((site / "chess.js").read_bytes()).hexdigest() != CHESS[2]:
        sys.exit("chess.js is not the expected file; stopping")

    updated = make_mates.run(db, user, stockfish, site / "mates.json", kind)
    subprocess.run([sys.executable, "make_pieces.py", *look], check=True)

    page = pathlib.Path("index.template.html").read_text()
    for mark, value in {"@@PIECES@@": pathlib.Path("pieces.html").read_text().strip(), "@@CREDIT@@": pathlib.Path("credit.txt").read_text(),
                        "@@VERSION@@": VERSION, "@@UPDATED@@": updated}.items():
        if page.count(mark) != 1:
            sys.exit(f"{mark} should appear once in index.template.html")
        page = page.replace(mark, value)

    # in site/ every script is its own file, for hosts that refuse scripts inside the page
    start = page.rindex("<script>") + 8; end = page.index("</script>", start); app = page[start:end]
    (site / "app.js").write_text(app)
    # host.js is yours, not the guide's: it connects the page to your host, for example with window.progressStore. It loads before the app
    host = pathlib.Path("host.js").read_text() if pathlib.Path("host.js").exists() else ""
    if "</script" in host.lower(): sys.exit("host.js can't contain a closing script tag")
    (site / "host.js").write_text(host) if host else (site / "host.js").unlink(missing_ok=True)
    (site / "index.html").write_text(page[:start - 8] + ('<script src="host.js"></script>' if host else "") + '<script src="app.js"></script>' + page[end + 9:])

    # the same page as one file
    data = (site / "mates.json").read_text().replace("<", "\\u003c"); library = (site / "chess.js").read_text()
    outside = '<script src="chess.js"></script>'
    if page.count(outside) != 1 or "</script" in library.lower():
        sys.exit("index.template.html or chess.js is not the version this build expects")
    single = page.replace(outside, f'<script type="application/json" id="data">{data}</script>\n<script>{library}</script>' + (f'\n<script>{host}</script>' if host else ''))
    pathlib.Path("find-the-mate.html").write_text(single)
    print(f"built version {VERSION}, games up to {updated}: site/ and find-the-mate.html")

if __name__ == "__main__":
    main()
