"""Paste-a-game: parsing, colour, turning point, clocks."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import chess  # noqa: E402
from paste_game import analyse_pgn  # noqa: E402

PGN = """[White "player_one"]
[Black "opponent"]
[Result "0-1"]

1. e4 {[%clk 0:09:50]} e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 0-1
"""


def fake_analyser_factory():
    """White is fine until after 4.Ba4, then losing: cp flips when
    the bishop reaches a4 (ply 6 position onwards)."""
    def analyser(board):
        fen = board.fen()
        cp = -600 if "B7" in fen.split()[0] or "/B" in fen else 30
        # simpler: bishop on a4 square
        piece = board.piece_at(chess.A4)
        cp = -600 if piece and piece.piece_type == chess.BISHOP else 30
        pv = list(board.legal_moves)[:1]
        return cp, None, pv
    return analyser


def test_turning_point_and_colour_by_username():
    r = analyse_pgn(PGN, username="player_one",
                    analyser=fake_analyser_factory())
    assert r["player_color"] == "white"
    assert r["player_color_decided_by"].startswith("username")
    assert r["plies"] == 8 and not r["partial"]
    assert r["turning_point"]["played_san"] == "Ba4"
    assert r["turning_point"]["wp_loss"] > 40
    assert r["costly_moves"] == 1 and r["blunders"] == 1
    first = r["player_moves"][0]
    assert first["clock_after_seconds"] == 590.0


def test_explicit_black_and_assumption_stated():
    r = analyse_pgn(PGN, color="black",
                    analyser=fake_analyser_factory())
    assert r["player_color"] == "black"
    assert r["player_moves"][0]["played_san"] == "e5"
    r2 = analyse_pgn(PGN, username="someone_else",
                     analyser=fake_analyser_factory())
    assert "assumed White" in r2["player_color_decided_by"]


def test_bad_pgn_rejected():
    for pgn in ("", "[White \"x\"]\n\n*"):
        try:
            analyse_pgn(pgn, analyser=fake_analyser_factory())
        except ValueError:
            pass
        else:
            raise AssertionError(pgn)


FULL_PGN = """[White "player_one"]
[Black "opponent"]
[WhiteElo "1043"]
[BlackElo "1073"]
[Result "0-1"]
[TimeControl "600"]
[ECO "C70"]
[ECOUrl "https://www.chess.com/openings/Ruy-Lopez-Opening"]
[Termination "opponent won by resignation"]
[Link "https://www.chess.com/game/live/123"]

1. e4 {[%clk 0:09:50]} e5 {[%clk 0:09:55]} 2. Nf3 {[%clk 0:09:40]} Nc6 {[%clk 0:09:45]} 3. Bb5 {[%clk 0:09:30]} a6 {[%clk 0:09:35]} 4. Ba4 {[%clk 0:09:20]} Nf6 {[%clk 0:09:25]} 0-1
"""


def test_default_reply_six_sections():
    r = analyse_pgn(FULL_PGN, username="player_one",
                    analyser=fake_analyser_factory())
    text = r["reply_text"]
    lines = text.splitlines()
    for n in range(1, 7):
        assert any(l.startswith(f"{n}. ") for l in lines), text
    # 1 facts
    assert "you were white" in lines[0] and "1043" in lines[0]
    assert "1073" in lines[0] and "0-1" in lines[0]
    assert "resignation" in lines[0] and "600" in lines[0]
    assert "https://www.chess.com/game/live/123" in lines[0]
    # 2 opening name+code+exit wp
    assert "Ruy Lopez Opening (C70)" in lines[1]
    assert "win chance when the opening phase finished" in lines[1]
    # 3 whole game one line, white wp + clock per move
    game_line = [l for l in lines if l.startswith("3. ")][0]
    assert "1.e4(" in game_line and ",590s)" in game_line
    assert "Ba4(" in game_line and "Nf6(" in game_line
    # 4 critical moments include FEN, best, wp, clock
    assert "4. Critical moments" in text and "best:" in text
    assert "position: " in text and "clock 560s" in text
    # 5 phases
    for phase in ("opening:", "middlegame:", "endgame:"):
        assert phase in text
    # 6 conversion: reached winning? fake analyser caps wp ~52
    assert "6. Conversion: best win chance" in text
    # structured fields behind the text
    assert r["game_facts"]["link"].endswith("/123")
    assert r["opening"]["eco"] == "C70"
    assert len(r["moves"]) == 8
    assert r["phase_summary"]["opening"]["moves"] == 4
    assert r["phase_summary"]["opening"]["time_spent_seconds"] == 40.0


def test_critical_moments_both_players_capped_six():
    # Alternating eval flips make every move costly for the mover.
    state = {"n": 0}

    def flip(board):
        state["n"] += 1
        cp = 800 if state["n"] % 2 else -800
        return cp, None, list(board.legal_moves)[:1]

    pgn = FULL_PGN.replace("0-1\n", "5. O-O Be7 6. Re1 b5 0-1\n")
    r = analyse_pgn(pgn, username="player_one", analyser=flip)
    crit = r["critical_moments"]
    assert 0 < len(crit) <= 6
    assert {m["color"] for m in crit} == {"white", "black"}
    assert [m["ply"] for m in crit] == sorted(m["ply"] for m in crit)
    for m in crit:
        assert m["fen"] and m["best_line_san"]
        assert m["wp_loss"] >= 10


def test_conversion_held_and_not_held():
    def winning_then(board):
        piece = board.piece_at(chess.A4)
        cp = -600 if piece and piece.piece_type == chess.BISHOP else 600
        return cp, None, list(board.legal_moves)[:1]

    r = analyse_pgn(FULL_PGN, username="player_one",
                    analyser=winning_then)
    assert r["conversion"]["best_wp_player"] > 75
    assert r["conversion"]["verdict"] == "not held (lost)"
    r2 = analyse_pgn(FULL_PGN.replace('"0-1"', '"1-0"'),
                     username="player_one", analyser=winning_then)
    assert r2["conversion"]["verdict"] == "held"


def _mate0_analyser(board):
    """Simulate Stockfish: mate 0 on a checkmated board, else level
    with mate-in-1 for the mover when a mating move exists."""
    if board.is_checkmate():
        return None, 0, []
    for mv in board.legal_moves:
        board.push(mv)
        mate = board.is_checkmate()
        board.pop()
        if mate:
            return None, (1 if board.turn == chess.WHITE else -1), [mv]
    return 0, None, list(board.legal_moves)[:1]


def test_white_mating_move_not_blunder():
    pgn = ('[White "player_one"]\n[Black "opponent"]\n[Result "1-0"]\n\n'
           '1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0\n')
    r = analyse_pgn(pgn, username="player_one", analyser=_mate0_analyser)
    last = r["moves"][-1]
    assert last["played_san"] == "Qxf7#"
    assert last["wp_white_after"] == 100.0 and last["wp_loss"] == 0.0
    assert last["kind"] == "ok"
    assert r["turning_point"]["played_san"] != "Qxf7#"
    assert all(m["played_san"] != "Qxf7#" for m in r["critical_moments"])
    assert "Qxf7#(100," in r["reply_text"]


def test_black_mating_move_not_blunder():
    pgn = ('[White "opponent"]\n[Black "player_one"]\n[Result "0-1"]\n\n'
           '1. f3 e5 2. g4 Qh4# 0-1\n')
    r = analyse_pgn(pgn, username="player_one", analyser=_mate0_analyser)
    last = r["moves"][-1]
    assert last["played_san"] == "Qh4#"
    assert last["wp_white_after"] == 0.0 and last["wp_loss"] == 0.0
    assert last["kind"] == "ok" and r["blunders"] == 0
    assert r["turning_point"]["played_san"] != "Qh4#"
    assert "Qh4#(0," in r["reply_text"]
