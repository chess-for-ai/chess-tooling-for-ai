#!/usr/bin/env python3
"""Build positions.json for Hold the win.
usage: make_positions.py games.db USERNAME /path/to/stockfish positions.json
needs: pip install chess"""
import datetime, hashlib, io, json, math, sqlite3, sys
import chess, chess.engine, chess.pgn

WIN, RUN, DROP, DEPTH = 75, 3, 20, 17   # see "Which positions count"
LOST = {"checkmated", "resigned", "timeout", "abandoned", "lose"}

def win_pct(cp):                        # cp from the point of view you want
    return 100 / (1 + math.exp(-0.00368208 * cp))

def time_spent(pgn, time_control, ply):
    """Seconds the player spent on the move at this ply, from [%clk], or None."""
    base, _, inc = str(time_control).partition("+")
    game = chess.pgn.read_game(io.StringIO(pgn))
    nodes = list(game.mainline()) if game else []
    if not base.isdigit() or ply >= len(nodes) or nodes[ply].clock() is None:
        return None
    before = nodes[ply - 2].clock() if ply >= 2 else float(base)
    return None if before is None else round(max(0, before + float(inc or 0) - nodes[ply].clock()), 1)

def check_library(conn, made_for=1):
    """Stop if the library follows a contract this app wasn't tested with (library/CONTRACT.md)."""
    try: found = conn.execute("SELECT contract FROM library_info").fetchone()[0]
    except (sqlite3.OperationalError, TypeError): sys.exit("This library doesn't say which contract it follows. Run library/pipeline.py once, then try again.")
    if found != made_for: sys.exit(f"The library follows contract {found}, and this app was made for contract {made_for}. Update both with update.py, then try again.")

def pick(conn, user):
    """The move that threw each clearly won, lost game."""
    out = []
    games = conn.execute(
        "SELECT url, color, result, end_time, pgn, time_control FROM games WHERE username=? AND "
        "time_class='rapid' ORDER BY end_time", (user,)).fetchall()
    held = 0
    for url, color, result, end, pgn, tc in games:
        if result not in LOST:
            continue
        sign = 1 if color == "white" else -1
        rows = conn.execute("SELECT ply, fen, move_uci, cp FROM positions "
                            "WHERE url=? ORDER BY ply", (url,)).fetchall()
        mine = []
        for i, (ply, fen, uci, cp) in enumerate(rows[:-1]):
            if fen.split()[1] == color[0] and uci:
                before, after = win_pct(sign * cp), win_pct(sign * rows[i + 1][3])
                mine.append({"ply": ply, "fen": fen, "uci": uci, "before": before,
                             "loss": max(0, before - after),
                             "prev": rows[i - 1][2] if i else None})
        if not any(min(m["before"] for m in mine[i:i + RUN]) >= WIN
                   for i in range(len(mine) - RUN + 1)):
            continue
        held += 1
        last = [m for m in mine if m["before"] >= WIN][-1]
        if last["loss"] >= DROP:
            out.append({**last, "url": url, "color": color, "end": end,
                        "spent": time_spent(pgn, tc, last["ply"])})
    print(f"{len(games)} rapid games, {held} lost from a sustained win, "
          f"{len(out)} thrown in one move")
    newest = max((g[3] for g in games), default=0)
    return out, newest

def score(engine, m):
    """Score EVERY legal move, best first. JS keeps this key order."""
    b = chess.Board(m["fen"])
    moves = {}
    for info in engine.analyse(b, chess.engine.Limit(depth=DEPTH),
                               multipv=b.legal_moves.count()):
        pv, s = info["pv"], info["score"].pov(b.turn)
        cp = max(-1500, min(1500, s.score(mate_score=10000)))
        a = b.copy(); san = a.san(pv[0]); a.push(pv[0])
        d = {"s": san, "w": round(win_pct(cp)), "f": a.board_fen()}
        if s.mate() is not None: d["m"] = s.mate()
        if a.is_checkmate(): d["end"] = 1
        if len(pv) > 1:
            r = pv[1]
            d["r"], d["ru"] = a.san(r), r.uci()
            if a.is_capture(r) or a.gives_check(r): d["t"] = 1
            line, z = [], a.copy()
            for q in pv[1:6]:
                line.append(z.san(q)); z.push(q)
            d["l"] = line
        moves[pv[0].uci()] = d
    return {"id": m["url"].rsplit("/", 1)[1], "full": m["fen"],
            "fen": m["fen"].split()[0], "col": m["color"],
            "n": b.fullmove_number, "played": m["uci"], "prev": m["prev"],
            "url": m["url"], "date": day(m["end"], "%d %b"),
            "spent": m["spent"], "mv": moves}

def day(t, fmt):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime(fmt).lstrip("0")

def run(db, user, sf, dest):
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True); check_library(conn)
    engine = chess.engine.SimpleEngine.popen_uci(sf)
    try:
        chosen, newest = pick(conn, user)
        out = [score(engine, m) for m in chosen]
    finally:
        engine.quit()
    # mixed order that does not change when new games are added
    out.sort(key=lambda q: hashlib.md5(q["id"].encode()).hexdigest())
    for q in out:                       # self-check: the game move must be a miss
        best = max(m["w"] for m in q["mv"].values())
        if q["mv"][q["played"]]["w"] >= best - 10:
            print("check by hand, deeper search disagrees:", q["url"])
    with open(dest, "w") as f:
        f.write("[\n" + ",\n".join(json.dumps(q, separators=(",", ":")) for q in out) + "\n]")
    print(f"wrote {len(out)} positions")
    return day(newest, "%d %b %Y")

if __name__ == "__main__":
    run(*sys.argv[1:5])