#!/usr/bin/env python3
"""Build mates.json for Find the mate: every mate in 1, 2 or 3 the player had and didn't play.
usage: make_mates.py games.db USERNAME /path/to/stockfish mates.json [time class]
needs: pip install chess"""
import datetime, io, json, os, sqlite3, sys
import chess, chess.engine, chess.pgn

RULES = 1                               # raise this if the way puzzles are worked out changes
LONGEST, SURE, DEPTH = 3, 400, 20       # mates up to this many moves; ignore positions scored below this; search depth
HOW = {"checkmated": "by checkmate", "resigned": "by resignation", "timeout": "on time", "abandoned": "when the game was abandoned",
       "stalemate": "by stalemate", "agreed": "by agreement", "repetition": "by repetition", "insufficient": "without enough pieces left to mate",
       "timevsinsufficient": "on time, without enough pieces left to mate", "50move": "by the 50-move rule"}

def mates_now(b):
    """Every move that is checkmate."""
    out = []
    for m in b.legal_moves:
        if b.gives_check(m):
            b.push(m)
            if b.is_checkmate(): out.append(m)
            b.pop()
    return out

def forced_in_2(b, m):
    """Exact: does m mate now, or force mate next move against every reply?"""
    b.push(m)
    try:
        if b.is_checkmate(): return True
        replies = list(b.legal_moves)
        if not replies or b.is_insufficient_material(): return False
        for r in replies:
            b.push(r); ok = bool(mates_now(b)); b.pop()
            if not ok: return False
        return True
    finally:
        b.pop()

def mate_in_2(b):
    """Exact: is there any move that forces mate within two?"""
    return any(forced_in_2(b, m) for m in sorted(b.legal_moves, key=lambda m: not b.gives_check(m)))

def left_after(b, r, n):
    """After the reply r, is there still a forced mate within n? n is 1 or 2."""
    b.push(r); found = bool(mates_now(b)) or (n == 2 and mate_in_2(b)); b.pop()
    return found

def way_out(b, n, first=None):
    """The opponent to move: a reply after which there is no mate within n, trying `first` first. None means every reply loses."""
    for r in ([first] if first else []) + [r for r in b.legal_moves if r != first]:
        if not left_after(b, r, n): return r

def node(engine, b, n):
    """One turn for the player with a forced mate in n (2 or more). Stockfish suggests replies, and the exact search decides.
    w: moves that keep the mate -> the reply that holds out longest, and the next turn
    x: every other move -> [the reply that spoils it, mate in how many it still is, or 0]"""
    w, x = {}, {}
    for info in engine.analyse(b, chess.engine.Limit(depth=DEPTH if n > 2 else 14), multipv=b.legal_moves.count(), game=object()):
        m, pv, mate = info["pv"][0], info["pv"], info["score"].pov(b.turn).mate()
        b.push(m); reply = pv[1] if len(pv) > 1 and b.is_legal(pv[1]) else None
        if b.is_checkmate(): b.pop(); continue
        if b.is_game_over():
            x[m.uci()] = ["", 0]
        else:
            out = way_out(b, n - 1, reply)
            if out:
                x[m.uci()] = [out.uci(), mate if mate and mate >= n + 1 else 0]
            else:
                if n > 2 and (reply is None or left_after(b, reply, 1)):      # hold out as long as possible
                    reply = next((r for r in b.legal_moves if not left_after(b, r, 1)), reply)
                reply = reply or next(iter(b.legal_moves)); b.push(reply); short = bool(mates_now(b))
                w[m.uci()] = {"r": reply.uci()} if short else {"r": reply.uci(), "next": node(engine, b, n - 1)}
                b.pop()
        b.pop()
    return {"w": w, "x": x}

def clocks(pgn, time_control, ply):
    """Seconds spent on the move at this ply, from [%clk], or None."""
    base, _, inc = str(time_control).partition("+")
    game = chess.pgn.read_game(io.StringIO(pgn)); nodes = list(game.mainline()) if game else []
    if not base.isdigit() or ply >= len(nodes) or nodes[ply].clock() is None: return None
    before = nodes[ply - 2].clock() if ply >= 2 else float(base)
    return None if before is None else round(max(0, before + float(inc or 0) - nodes[ply].clock()), 1)

def pick(conn, engine, user, kind):
    """The player's turns with a mate in 1 to 3 that the move played didn't take.
    One chance can last several turns. It gives one puzzle for each length of mate, the first time it was there."""
    games = conn.execute("SELECT url, color, result, end_time, pgn, time_control, time_class FROM games WHERE username=? AND rules='chess'"
                         + ("" if kind == "all" else " AND time_class=?") + " ORDER BY end_time DESC", (user,) if kind == "all" else (user, kind)).fetchall()
    out, missed = [], 0
    for url, color, result, end, pgn, tc, cls in games:
        rows = conn.execute("SELECT ply, fen, move_uci, cp FROM positions WHERE url=? ORDER BY ply", (url,)).fetchall()
        head = chess.pgn.read_headers(io.StringIO(pgn)); seen, sign = set(), 1 if color == "white" else -1
        mine = [(i, *r) for i, r in enumerate(rows) if r[1].split()[1] == color[0] and r[2]]
        for i, ply, fen, uci, cp in mine:
            if sign * cp < SURE: seen = set(); continue
            b = chess.Board(fen); now = mates_now(b)
            n = 1 if now else engine.analyse(b, chess.engine.Limit(depth=16), game=object())["score"].pov(b.turn).mate()
            if not n or not 0 < n <= LONGEST: seen = set(); continue
            if n == 3 and mate_in_2(b): n = 2
            m = chess.Move.from_uci(uci)
            if n == 1: took = m in now
            elif n == 2: took = forced_in_2(b, m)
            else:
                b.push(m); took = b.is_checkmate() or (not b.is_game_over() and way_out(b, 2) is None); b.pop()
            if took: continue
            missed += 1
            if n in seen: continue
            seen.add(n)
            lost = result not in ("win",) and result in ("checkmated", "resigned", "timeout", "abandoned", "lose")
            how = head.get("Termination", "").lower(); why = result if result != "win" else next((k for k, t in (("checkmated", "checkmate"), ("resigned", "resign"), ("timeout", "on time"), ("abandoned", "abandon")) if t in how), "")
            turns = sum(1 for r in rows if r[1].split()[1] == color[0] and r[0] > ply and r[2])
            out.append({"id": f"{url.rsplit('/', 1)[1]}-{ply}", "url": url, "n": n, "fen": fen, "col": color, "move": b.fullmove_number,
                        "opp": head.get("Black" if color == "white" else "White", ""), "end": end, "cls": cls, "res": "win" if result == "win" else "lose" if lost else "draw",
                        "how": HOW.get(why, ""), "sooner": turns - (n - 1), "played": uci, "san": b.san(m), "prev": rows[i - 1][2] if i else None, "spent": clocks(pgn, tc, ply)})
    print(f"{len(games)} games, {missed} times a mate in {LONGEST} or less was there and wasn't played, {len(out)} puzzles from {len({o['url'] for o in out})} games")
    return out, max((g[3] for g in games), default=0)

def check_library(conn, made_for=1):
    """Stop if the library follows a contract this app wasn't tested with (library/CONTRACT.md)."""
    try: found = conn.execute("SELECT contract FROM library_info").fetchone()[0]
    except (sqlite3.OperationalError, TypeError): sys.exit("This library doesn't say which contract it follows. Run library/pipeline.py once, then try again.")
    if found != made_for: sys.exit(f"The library follows contract {found}, and this app was made for contract {made_for}. Update both with update.py, then try again.")

def run(db, user, sf, dest, kind="all"):
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True); check_library(conn); engine = chess.engine.SimpleEngine.popen_uci(sf)
    try:
        out, newest = pick(conn, engine, user, kind); keep = []
        done = {}
        if os.path.exists(dest):                # puzzles worked out by an earlier build are kept, so only new ones take time
            with open(dest) as f: done = {q["id"]: q["tree"] for q in json.load(f) if "tree" in q and q.get("v") == RULES}
        for q in out:
            if q["n"] > 1:
                q["v"] = RULES; q["tree"] = done.get(q["id"]) or node(engine, chess.Board(q["fen"]), q["n"])
                if not q["tree"]["w"] or q["played"] in q["tree"]["w"]: continue      # a deeper look disagrees, so leave it out
            keep.append(q)
    finally:
        engine.quit()
    keep.sort(key=lambda q: (q["n"], -q["end"], q["move"]))      # shortest mates first, newest games first
    with open(dest, "w") as f: f.write("[\n" + ",\n".join(json.dumps(q, separators=(",", ":"), ensure_ascii=False) for q in keep) + "\n]")
    print("wrote", len(keep), "puzzles:", ", ".join(f"{sum(q['n'] == n for q in keep)} mate in {n}" for n in range(1, LONGEST + 1)))
    return datetime.datetime.fromtimestamp(newest, datetime.timezone.utc).strftime("%d %b %Y").lstrip("0")

if __name__ == "__main__":
    print("games up to", run(*sys.argv[1:6]))
