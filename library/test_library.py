#!/usr/bin/env python3
"""Checks the library code and that the sample library keeps every promise in CONTRACT.md. Needs no network and no Stockfish.
usage: .venv/bin/python test_library.py [games.db]      with a path, checks that library's contents too, read-only"""
import json, os, pathlib, shutil, sqlite3, subprocess, sys, tempfile
import chess, chess.pgn, io

HERE = pathlib.Path(__file__).resolve().parent; bad = 0
def check(name, ok, detail=""):
    global bad; bad += not ok; print(("pass  " if ok else "FAIL  ") + name + ("" if ok else f"\n      {detail}"))
def run(script, *args, **env):
    r = subprocess.run([sys.executable, str(HERE / script), *args], capture_output=True, text=True, env={**os.environ, "CHESS_COACH_USERNAME": "sample_player", **env}); return r.returncode, r.stdout + r.stderr

def promises(path, label):
    """What the contract says about the contents, tested on every game."""
    db = sqlite3.connect(pathlib.Path(path).resolve().as_uri() + "?mode=ro", uri=True); wrong = {k: [] for k in ("position", "move", "count", "score", "mate", "best", "side", "result")}
    for url, color, result, pgn in db.execute("SELECT url, color, result, pgn FROM games JOIN game_analysis USING (url)").fetchall():
        game = chess.pgn.read_game(io.StringIO(pgn)); board = game.board(); moves = list(game.mainline_moves())
        rows = db.execute("SELECT ply, fen, turn, move_san, move_uci, cp, best_uci, mate, pv FROM positions JOIN position_detail USING (url, ply) WHERE url = ? ORDER BY ply", (url,)).fetchall()
        if len(rows) != len(moves) + 1: wrong["count"].append(url); continue
        for i, (ply, fen, turn, san, uci, cp, best, mate, pv) in enumerate(rows):
            if ply != i or board.fen() != fen: wrong["position"].append((url, i))
            if (turn == "white") != board.turn: wrong["side"].append((url, i))
            if not -1000 <= cp <= 1000: wrong["score"].append((url, i, cp))
            if mate and (mate > 0) != (cp > 0): wrong["mate"].append((url, i, mate, cp))
            if pv and pv.split()[0] != best: wrong["best"].append((url, i))
            if i < len(moves):
                if uci != moves[i].uci() or san != board.san(moves[i]): wrong["move"].append((url, i))
                board.push(moves[i])
            elif uci is not None: wrong["move"].append((url, i))
        if board.is_checkmate():      # the last score is from White's side, whoever the player is
            if (rows[-1][5] > 0) != (board.turn == chess.BLACK): wrong["score"].append((url, "mate at the end"))
            if (result == "win") != ((color == "white") == (board.turn == chess.BLACK)): wrong["result"].append(url)
    for k, name in {"count": "one row for each position, and one after the last move", "position": "ply counts from 0, and fen is the position before the move", "side": "turn is the side to move", "move": "move_san and move_uci are the move played, and empty in the last row",
                    "score": "cp is from White's side, never beyond 1000", "mate": "mate has the same sign as cp", "best": "pv starts with best_uci", "result": "result is the player's own result"}.items(): check(f"{label}: {name}", not wrong[k], wrong[k][:3])

sample = HERE / "sample" / "sample.db"; code, out = run("status.py", str(sample)); s = json.loads(out); check("status.py reads the sample and finds nothing wrong", code == 0 and s["contract_ok"] and s["games"] == s["analysed"] == 40, out)
promises(sample, "sample")
D = pathlib.Path(tempfile.mkdtemp()); copy = D / "games.db"; shutil.copy(sample, copy)
def change(sql): c = sqlite3.connect(copy); c.execute(sql); c.commit(); c.close()
try:
    import fcntl
    with open(str(copy) + ".lock", "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX); code, out = run("pipeline.py", CHESS_COACH_DB=str(copy)); check("a second run leaves the first alone", code == 0 and "still going" in out, out)
except ImportError: pass
change("UPDATE library_info SET contract = 99"); code, out = run("status.py", str(copy)); check("status.py says when the contract is another one", code == 1 and "contract 99" in out, out)
before = copy.read_bytes(); code, out = run("pipeline.py", CHESS_COACH_DB=str(copy)); check("an old pipeline won't touch a newer library", code != 0 and "contract 99" in out and "Traceback" not in out, out)
change("UPDATE library_info SET contract = 1"); change("ALTER TABLE positions RENAME COLUMN cp TO score"); code, out = run("status.py", str(copy)); check("a missing column is named", code == 1 and "positions has no cp" in out, out)
code, out = run("status.py", str(D / "none.db")); check("no library yet is said plainly", code != 0 and "no library" in out and "Traceback" not in out, out)
code, out = run("pipeline.py", CHESS_COACH_DB=""); check("a missing setting is said plainly", code == 2 and "CHESS_COACH_DB" in out, out)
shutil.rmtree(D)
if len(sys.argv) > 1: promises(sys.argv[1], "your library")
print(f"{bad} failed"); sys.exit(bool(bad))
