#!/usr/bin/env python3
"""Lists the games to review now, saves each as a PGN, and writes site/games.json, the games the player can ask for.

python3 next_games.py games.db [--time-class rapid] [--days 3] [--limit 3] [--ask 1234567 ...] [--site site] [--reviews reviews] [--queue queue] [--moves]

--ask records games the player has asked for, by number or link. They come first, whatever their age or kind, and stay listed until published.
--moves also writes site/library.json, the moves of every game in that list. Only a page that can ask an AI itself needs it (a Claude page): it then makes a review on the spot.
After them come new games that library/pipeline.py has analysed and tagged but nobody has reviewed, newest first. One that is half reviewed is listed again, so an interrupted run carries on.
It only reads the database."""
import argparse, json, pathlib, re, sqlite3, sys, time

a = argparse.ArgumentParser(); a.add_argument("db"); a.add_argument("--time-class", default="rapid"); a.add_argument("--days", type=float, default=3); a.add_argument("--limit", type=int, default=3)
a.add_argument("--ask", nargs="+", default=[]); a.add_argument("--site", default="site"); a.add_argument("--reviews", default="reviews"); a.add_argument("--queue", default="queue"); a.add_argument("--moves", action="store_true"); a = a.parse_args()
name_of = lambda link: re.sub(r"[^\w-]", "", link.split("|")[0].rstrip("/").rsplit("/", 1)[-1])      # the last part of the address, whether it is a number or not
read = lambda p, other: json.loads(p.read_text()) if p.exists() else other
def write(p, what): p.parent.mkdir(parents=True, exist_ok=True); new = p.with_name(p.name + ".new"); new.write_text(json.dumps(what, ensure_ascii=False, separators=(",", ":"))); new.replace(p)

def check_library(conn, made_for=1):
    """Stop if the library follows a contract this app wasn't tested with (library/CONTRACT.md)."""
    try: found = conn.execute("SELECT contract FROM library_info").fetchone()[0]
    except (sqlite3.OperationalError, TypeError): sys.exit("This library doesn't say which contract it follows. Run library/pipeline.py once, then try again.")
    if found != made_for: sys.exit(f"The library follows contract {found}, and this app was made for contract {made_for}. Update both with update.py, then try again.")

db = sqlite3.connect(pathlib.Path(a.db).resolve().as_uri() + "?mode=ro", uri=True); check_library(db)
games = {name_of(url): (url, color, pgn, end, kind) for url, color, pgn, end, kind in db.execute("SELECT url, color, pgn, end_time, time_class FROM games WHERE rules = 'chess' ORDER BY end_time DESC")}
tagged = {name_of(u) for u, in db.execute("SELECT g.url FROM games g JOIN game_analysis USING (url) JOIN motif_game USING (url)")}
def head(pgn, k): return (re.search(rf'^\[{k} "([^"]*)"', pgn, re.M) or [0, ""])[1]
def when(pgn, side): return (head(pgn, "UTCDate"), head(pgn, "UTCTime"), head(pgn, "Black" if side[0] == "w" else "White").lower(), side[0])
ready = read(pathlib.Path(a.site, "ready.json"), []); links = {name_of(x["id"]) for x in ready}; starts = {w for w in (when(x["pgn"], x["side"]) for x in ready) if w[1]}
in_app = {n for n, g in games.items() if n in links or when(g[2], g[1]) in starts}      # a PGN copied from the Chess.com app can carry another link for the same game
folder = lambda n: pathlib.Path(a.reviews, n)
state = lambda n: read(folder(n) / "review.json", None)
skipped = lambda n: (folder(n) / "skipped.txt").exists()      # too short to review, such as a game abandoned at the start

book = pathlib.Path(a.reviews, "asked.json"); asked = read(book, {})
for given in a.ask:
    n = name_of(given)
    if n not in games: print(f"Not in the library: {n or 'that link'}. Sync first. If it still isn't there, ask the player for the PGN.")
    elif n in in_app: print(f"Already reviewed, and in the app: {n}")
    elif skipped(n): print(f"Too short to review: {n}")
    else: asked.setdefault(n, int(time.time()))
asked = {n: t for n, t in asked.items() if n in games and n not in in_app and not skipped(n)}
if asked or book.exists(): write(book, asked)

def job(n):
    url, color, pgn, *_ = games[n]; s = state(n)
    if s: return f"node review.js {'publish' if s.get('published') else 'next'} {n}"      # published once, then dropped from a full list
    if "[Link " not in pgn: pgn = f'[Link "{url}"]\n' + pgn
    pathlib.Path(a.queue).mkdir(exist_ok=True); p = pathlib.Path(a.queue, n + ".pgn"); p.write_text(pgn); return f"node review.js prepare {p} --side {color}"
new = [n for n, (_, _, _, end, kind) in games.items() if n in tagged and n not in asked and n not in in_app and a.time_class in ("all", kind) and end >= time.time() - a.days * 86400 and not skipped(n) and not (state(n) or {}).get("published")][:a.limit]
if asked: print("# Asked for by the player, first come first served")
for n in sorted(asked, key=asked.get): print(job(n))
if asked and new: print("# New games")
for n in new: print(job(n))
if not asked and not new: print("Nothing new to review.")

def moves(pgn): return len(re.findall(r"(?<!\S)(?:[KQRBNa-h][\w=+#-]+|O-O(?:-O)?[+#]?)(?!\S)", re.sub(r"\{[^}]*\}|^\[.*$", " ", pgn, flags=re.M)))
def light(n):      # what a line in the app needs, and no moves
    url, color, pgn, end, kind = games[n]; white = color == "white"; res = head(pgn, "Result")
    return {"n": n, "link": url, "side": color[0], "opp": head(pgn, "Black" if white else "White"), "elo": head(pgn, "BlackElo" if white else "WhiteElo"), "won": {"1-0": 1, "0-1": -1}.get(res, 0) * (1 if white else -1) if res in ("1-0", "0-1", "1/2-1/2") else None,
            "start": (head(pgn, "UTCDate") + " " + head(pgn, "UTCTime")).strip(), "end": time.strftime("%Y.%m.%d %H:%M:%S", time.gmtime(end)), "kind": kind.capitalize(), **({"asked": True} if n in asked else {}), **({"m": 1} if a.moves else {})}
if pathlib.Path(a.site).is_dir():
    rest = [n for n in games if n not in in_app and not skipped(n) and moves(games[n][2]) >= 4][:2000]
    if a.moves: write(pathlib.Path(a.site, "library.json"), {n: ("" if "[Link " in games[n][2] else f'[Link "{games[n][0]}"]\n') + games[n][2] for n in rest})
    write(pathlib.Path(a.site, "games.json"), [light(n) for n in rest])
