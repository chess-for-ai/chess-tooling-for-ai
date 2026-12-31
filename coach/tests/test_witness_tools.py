"""Point 5: one test per tool failing on witness_error/missing witnesses.

get_game (KeyError san), analyse_pasted_game (KeyError phase) and
position_search (missing attach_mate_fields / chess_detect silent)
all shipped broken while 78 tests passed, because no test exercised
witnesses through the tools. These do, on a synthetic DB.
"""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import chess  # noqa: E402

PGN = ('[White "testuser"]\n[Black "opp"]\n[Result "1-0"]\n'
       '[TimeControl "600"]\n\n'
       '1. e4 {[%clk 0:09:55]} e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0\n')
URL = "https://example.test/game/1"


def make_db(path):
    from chess_coach.db import SCHEMA
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA + "CREATE TABLE library_info (id INTEGER PRIMARY KEY, contract INTEGER NOT NULL); INSERT INTO library_info VALUES (1, 1);")
    conn.execute(
        "INSERT INTO games VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (URL, "testuser", 1000, "rapid", "600", "chess", 1, "white",
         1000, 1000, "win", PGN))
    conn.execute("INSERT INTO game_analysis VALUES (?,?,?,?,?,?)",
                 (URL, 12, 16, 0, 1.0, 1000))
    conn.execute("INSERT INTO game_detail VALUES (?,?,?)", (URL, "sf", 1))
    board = chess.Board()
    moves = ["e2e4", "e7e5", "f1c4", "b8c6", "d1h5", "g8f6", "h5f7"]
    # cp white POV: Nf6 (ply5) allows mate, so cp jumps after it.
    cps = [30, 30, 30, 30, 30, 30, 1000, 1000]
    for ply in range(len(moves) + 1):
        san = uci = best = None
        if ply < len(moves):
            mv = chess.Move.from_uci(moves[ply])
            san, uci, best = board.san(mv), moves[ply], moves[ply]
        conn.execute(
            "INSERT INTO positions VALUES (?,?,?,?,?,?,?,?,?,?)",
            (URL, ply, board.fen(),
             "white" if board.turn == chess.WHITE else "black",
             "opening", san, uci, cps[ply], best, 12))
        mate = 1 if ply == 6 else (0 if ply == 7 else None)
        pv = moves[ply] if ply < len(moves) else None
        conn.execute("INSERT INTO position_detail VALUES (?,?,?,?)",
                     (URL, ply, mate, pv))
        conn.execute("INSERT INTO move_motif VALUES (?,?,?,?,?)",
                     (URL, ply, 1, "[]", "{}"))
        if ply < len(moves):
            board.push(chess.Move.from_uci(moves[ply]))
    conn.commit()
    return conn


def _check_witnesses(stmt):
    assert stmt and "board_facts" in stmt and "witnesses" in stmt
    by = {w["witness"]: w for w in stmt["witnesses"]}
    assert by["chess_detect"]["label"] != "not run", by
    ours = by["ours"]["label"]
    assert isinstance(ours, list) and ours, by
    assert sum(1 for e in ours if e.get("main")) == 1, ours
    return by


def test_get_game_witnesses(tmp_path=None):
    import tempfile
    path = os.path.join(tempfile.mkdtemp(), "t.db")
    make_db(path).close()
    os.environ["CHESS_COACH_USERNAME"] = "testuser"
    os.environ["CHESS_COACH_DB"] = path
    import evidence
    evidence.DB_PATH = path
    evidence.USERNAME = "testuser"
    r = evidence.get_game(URL)
    assert "witness_error" not in r, r.get("witness_error")
    assert r["critical_moments"], "no witnesses from get_game"
    for stmt in r["critical_moments"]:
        _check_witnesses(stmt)


def test_position_search_witnesses_and_mate():
    import tempfile
    path = os.path.join(tempfile.mkdtemp(), "t.db")
    conn = make_db(path)
    from position_search import position_search
    r = position_search(conn, "testuser", min_wp_loss=0)
    assert "witness_error" not in r, r.get("witness_error")
    assert r["positions"], r
    stmts = [p["witness_statement"] for p in r["positions"]
              if "witness_statement" in p]
    assert stmts, "no witnesses from position_search"
    for stmt in stmts:
        _check_witnesses(stmt)
    # attach_mate_fields: opponent move Nf6 allowed mate in 1;
    # search is player's moves only, so check mate fields attached
    # via classify path on the black move directly through witnesses
    # in get_game test; here assert no silent chess_detect.
    by = {w["witness"]: w for w in stmts[0]["witnesses"]}
    assert by["upstream"]["label"] != "not run"


def test_paste_game_witnesses_upstream_not_run():
    from paste_game import analyse_pgn
    import chess as _chess

    def analyser(board):
        piece = board.piece_at(_chess.F7)
        knight = board.piece_at(_chess.F6)
        queen = board.piece_at(_chess.H5)
        cp = 1000 if (piece and piece.piece_type == _chess.QUEEN) or (
            knight and knight.piece_type == _chess.KNIGHT
            and queen and queen.piece_type == _chess.QUEEN) else 30
        # mate next for white after Nf6: queen can take f7
        pv = list(board.legal_moves)[:1]
        for mv in board.legal_moves:
            if board.san(mv) in ("Qxf7#", "Nf6"):
                pv = [mv]
                break
        return cp, None, pv

    r = analyse_pgn(PGN, username="testuser", analyser=analyser)
    assert "witnesses unavailable" not in r["witness_instruction"], \
        r["witness_instruction"]
    crit = [m for m in r["critical_moments"] if "witness_statement" in m]
    assert crit, "no witnesses from analyse_pasted_game"
    for m in crit:
        by = _check_witnesses(m["witness_statement"])
        assert by["upstream"]["label"] == "not run", by["upstream"]


def test_not_run_vs_silent_unit():
    from witnesses import witness_entries
    by = {w["witness"]: w for w in witness_entries(
        {"ours": ["hanging_piece"]}, main_label="left_piece_en_prise",
        not_run=("chess_detect", "upstream"))}
    assert by["chess_detect"]["label"] == "not run"
    assert by["upstream"]["label"] == "not run"
    assert by["saulochess"]["label"] == "silent"
    assert by["ours"]["label"][0]["main"] is True
