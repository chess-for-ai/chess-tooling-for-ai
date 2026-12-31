#!/usr/bin/env python3
"""Makes sample.db, a small library of invented games. Nobody played them: a weakened Stockfish plays both sides, with slips.
usage: make_sample.py OUT.db /path/to/stockfish [games]      run it with library/.venv/bin/python
sample.db is already here, so this is only needed after the contract changes."""
import os, pathlib, random, sys
import chess, chess.engine, chess.pgn

OUT, STOCKFISH = sys.argv[1], sys.argv[2]; COUNT = int(sys.argv[3]) if len(sys.argv) > 3 else 40
os.environ.update(CHESS_COACH_USERNAME="sample_player", CHESS_COACH_DB=OUT, CHESS_COACH_STOCKFISH=STOCKFISH)
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent)); import pipeline
RIVALS = ["Ann", "Ben", "Cara", "Dev", "Ella", "Finn", "Gus"]; START = 1767261600      # 1 January 2026, 10:00 UTC

def choose(rng, engine, board):
    """Usually a sensible move, sometimes a slip, as a club player might."""
    if rng.random() < .05: return rng.choice(list(board.legal_moves))
    lines = engine.analyse(board, chess.engine.Limit(depth=6), multipv=6)
    return lines[min(int(rng.expovariate(1.1)), len(lines) - 1)]["pv"][0]

def play(rng, engine, n):
    board, clocks, steps = chess.Board(), {True: 600.0, False: 600.0}, []
    while not board.is_game_over(claim_draw=True) and len(steps) < 160:
        used = min(rng.expovariate(1 / 7) + 1, clocks[board.turn] / 3); move = choose(rng, engine, board); clocks[board.turn] -= used
        steps.append((move, clocks[board.turn])); board.push(move)
        if len(steps) > 40 and len(steps) % 8 < 2:      # some games end with a resignation
            score = engine.analyse(board, chess.engine.Limit(depth=8))["score"].white().score(mate_score=2000)
            if abs(score) > 900 and rng.random() < .35: return steps, "1-0" if score > 0 else "0-1", "resigned"
    done = board.result(claim_draw=True)
    return steps, ("1/2-1/2" if done == "*" else done), "checkmated" if board.is_checkmate() else "agreed" if done == "*" else "stalemate" if board.is_stalemate() else "insufficient" if board.is_insufficient_material() else "repetition"

def main():
    pathlib.Path(OUT).unlink(missing_ok=True); conn = pipeline.connect(); pipeline.ensure_schema(conn)
    engine = pipeline.default_engine_factory(pipeline.stockfish_path(), threads=1)()
    for n in range(COUNT):
        rng = random.Random(1000 + n); steps, result, how = play(rng, engine, n); white = n % 2 == 0; rival = RIVALS[n % len(RIVALS)]; day = f"2026.01.{n + 1:02d}"
        game = chess.pgn.Game(); names = ("sample_player", rival) if white else (rival, "sample_player")
        for k, v in {"Event": "Invented game", "Site": "Nowhere", "Date": day, "Round": "-", "White": names[0], "Black": names[1], "Result": result, "UTCDate": day, "UTCTime": "10:00:00", "WhiteElo": "1000", "BlackElo": "1000", "TimeControl": "600"}.items(): game.headers[k] = v
        node = game
        for move, left in steps: node = node.add_variation(move); node.set_clock(round(left, 1))
        won = result == ("1-0" if white else "0-1"); outcome = "win" if won else how
        url = f"https://example.com/sample/{101 + n}"
        conn.execute("INSERT INTO games VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (url, "sample_player", START + n * 86400, "rapid", "600", "chess", 1, "white" if white else "black", 1000, 1000, outcome, str(game)))
        conn.commit(); pipeline.process_one(conn, engine, url); print(url, result, outcome, len(steps), "moves", flush=True)
    conn.execute("UPDATE game_analysis SET seconds = 0, analyzed_at = ?", (START,)); conn.execute("UPDATE motif_game SET tagged_at = ?", (START,)); conn.commit(); conn.execute("VACUUM"); engine.quit()

if __name__ == "__main__": main()
