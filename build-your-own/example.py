#!/usr/bin/env python3
"""A worked example: turns the player's most expensive repeated mistake into one-move exercises. Prints JSON.
usage: example.py [games.db USERNAME /path/to/stockfish] [--exercises 5]      the first three come from settings.sh if it is loaded
It only reads the library. Each exercise is one position from the player's own game, one decision, and every move that is good enough."""
import collections, json, math, os, pathlib, sqlite3, sys
import chess, chess.engine

MADE_FOR = 1                                       # the library contract this was written for
COSTLY, CLOSE, DEPTH = 15, 10, 16                  # points of win chance, points of win chance, moves deep
WORDS = {"left_piece_hanging": "left a piece undefended", "moved_piece_hangs": "moved a piece to a square where it could be taken", "allowed_fork": "allowed a fork", "allowed_pin_or_skewer": "allowed a pin or a skewer",
         "allowed_discovered_attack": "allowed a discovered attack", "ignored_threat": "missed a threat", "missed_capture": "missed a capture", "missed_check": "missed a check", "missed_mate": "missed a mate"}

def win(cp): return 100 / (1 + math.exp(-0.00368208 * cp))

def open_library(path):
    db = sqlite3.connect(pathlib.Path(path).resolve().as_uri() + "?mode=ro", uri=True); db.row_factory = sqlite3.Row
    try: found = db.execute("SELECT contract FROM library_info").fetchone()[0]
    except (sqlite3.OperationalError, TypeError): sys.exit("This library doesn't say which contract it follows. Run library/pipeline.py once, then try again.")
    if found != MADE_FOR: sys.exit(f"The library follows contract {found}, and this was made for contract {MADE_FOR}.")
    return db

def mistakes(db, user):
    """Every costly move the player made, with what it cost them and the library's hint at why."""
    rows = db.execute("""SELECT g.url, g.color, g.end_time, p.ply, p.fen, p.move_san, p.move_uci, p.cp, n.cp AS after, m.tags
        FROM games g JOIN positions p ON p.url = g.url JOIN positions n ON n.url = p.url AND n.ply = p.ply + 1 LEFT JOIN move_motif m ON m.url = p.url AND m.ply = p.ply
        WHERE g.username = ? AND p.turn = g.color ORDER BY g.end_time DESC, p.ply""", (user.lower(),))
    for r in rows:
        sign = 1 if r["color"] == "white" else -1       # cp is from White's side, so turn it to the player's
        cost = win(sign * r["cp"]) - win(sign * r["after"])
        if cost >= COSTLY: yield {**dict(r), "cost": cost, "tags": [t for t in json.loads(r["tags"] or "[]") if t in WORDS]}

def exercise(engine, m):
    """Score every legal move, deeper than the library did. None if the deeper look disagrees that it was a mistake."""
    board = chess.Board(m["fen"]); seen = {}
    for info in engine.analyse(board, chess.engine.Limit(depth=DEPTH), multipv=board.legal_moves.count()):
        seen[board.san(info["pv"][0])] = (win(info["score"].pov(board.turn).score(mate_score=2000)), board.variation_san(info["pv"][:5]))
    best = max(w for w, _ in seen.values()); played = seen[m["move_san"]][0]
    if best - played < COSTLY: return None
    return {"game": m["url"], "fen": m["fen"], "you_have": m["color"], "good_moves": [s for s, (w, _) in seen.items() if best - w < CLOSE], "best_line": max(seen.values())[1],
            "played": m["move_san"], "win_chance": {"best": round(best), "played": round(played)}}

def main():
    args = sys.argv[1:]; want = 5
    if "--exercises" in args: i = args.index("--exercises"); want = int(args[i + 1]); del args[i:i + 2]
    if not args: args = [os.environ.get(k, "") for k in ("CHESS_COACH_DB", "CHESS_COACH_USERNAME", "CHESS_COACH_STOCKFISH")]
    if len(args) != 3 or not all(args): sys.exit(__doc__)
    all_of_them = list(mistakes(open_library(args[0]), args[1])); cost = collections.Counter(); count = collections.Counter()
    for m in all_of_them:
        for t in m["tags"]: cost[t] += m["cost"]; count[t] += 1
    if not cost: sys.exit("No repeated mistake with a known cause yet. More games are needed.")
    theme = cost.most_common(1)[0][0]; out = []; engine = chess.engine.SimpleEngine.popen_uci(args[2])
    try:
        for m in sorted((m for m in all_of_them if theme in m["tags"]), key=lambda m: -m["end_time"]):      # newest first
            if len(out) == want: break
            if e := exercise(engine, m): out.append(e)
    finally: engine.quit()
    print(json.dumps({"theme": WORDS[theme], "times": count[theme], "costly_moves": len(all_of_them), "exercises": out}, indent=1, ensure_ascii=False))

if __name__ == "__main__": main()
