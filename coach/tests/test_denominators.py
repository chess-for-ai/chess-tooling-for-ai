"""Denominators: rates carry their denominators."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from denominators import compute_rates  # noqa: E402

ROOK_FEN = "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 40"
# black rook too, only K/R/P:
ROOK_FEN = "3r2k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 40"
QUEEN_FEN = "3q2k1/5ppp/8/8/8/8/5PPP/3Q2K1 w - - 0 40"


def move(url="g1", outcome="W", wp_before=80.0, wp_after=78.0,
         clock=300.0, phase="middlegame", fen=QUEEN_FEN, rating=1000):
    return {"url": url, "outcome": outcome, "wp_before": wp_before,
            "wp_after": wp_after, "wp_loss": max(0.0, wp_before - wp_after),
            "clock_before": clock, "phase": phase, "fen": fen,
            "my_rating": rating}


def test_collapses_per_winning_position():
    moves = [
        move("g1", "L", 90, 20, clock=60),    # collapse, low clock
        move("g1", "L", 85, 84, clock=90),    # winning, held
        move("g2", "W", 80, 79, clock=400),   # winning, converted
        move("g3", "L", 40, 10, clock=400),   # never winning
    ]
    r = compute_rates(moves)
    w = r["winning"]
    assert r["games"] == 3 and r["moves"] == 4
    assert w["moves"] == 3 and w["games_reached"] == 2
    assert w["collapse_moves"] == 1 and w["collapse_games"] == 1
    assert w["collapses_per_100_winning_moves"] == round(100 / 3, 2)
    assert w["share_of_reached_games_with_collapse"] == 0.5
    assert w["conversion_rate_won"] == 0.5
    assert w["by_clock"]["under_2min"]["winning_moves"] == 2
    assert w["by_clock"]["under_2min"]["collapse_moves"] == 1
    assert w["by_clock"]["2min_or_more"]["collapse_moves"] == 0


def test_unknown_clock_counted_not_dropped():
    r = compute_rates([move(clock=None), move("g2", clock=30)])
    assert r["winning"]["by_clock"]["clock_unknown_moves"] == 1
    assert r["winning"]["by_clock"]["under_2min"]["winning_moves"] == 1


def test_losing_saved_and_rook_endings():
    moves = [
        move("g1", "D", 10, 12, fen=ROOK_FEN),
        move("g2", "L", 5, 2, fen=QUEEN_FEN),
        move("g3", "W", 50, 55, fen=ROOK_FEN),
    ]
    r = compute_rates(moves)
    assert r["losing"]["games_reached"] == 2
    assert r["losing"]["saved_rate_draw_or_win"] == 0.5
    assert r["rook_endings"]["games_reached"] == 2
    assert r["rook_endings"]["share_of_games"] == round(2 / 3, 4)


def test_phase_costly_rate_and_empty():
    moves = [move(phase="endgame", wp_before=60, wp_after=30),
             move("g2", phase="endgame", wp_before=60, wp_after=59)]
    r = compute_rates(moves)
    assert r["phases"]["endgame"]["costly_per_100_moves"] == 50.0
    empty = compute_rates([])
    assert empty["games"] == 0
    assert empty["winning"]["conversion_rate_won"] is None
