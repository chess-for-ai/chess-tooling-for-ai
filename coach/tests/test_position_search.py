"""Position search: filters, denominator, unknown handling."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from position_search import search_moves  # noqa: E402


def move(**kw):
    base = {
        "url": "https://example.test/game/1", "end_time": 100,
        "color": "white", "outcome": "L", "opening": "French Defense",
        "phase": "endgame", "move_number": 40, "ply": 78,
        # White: K f2, R h1, pawn f3. Black: K b8, R b3, pawn a2.
        "fen": "2k5/8/8/8/8/1r3P2/p4K2/7R w - - 0 40",
        "san": "f4", "uci": "f3f4", "best_uci": "h1a1",
        "wp_before": 49.5, "wp_after": 9.2, "wp_loss": 40.3,
        "clock_before": 214.8, "time_spent": 11.4,
    }
    base.update(kw)
    return base


def test_filters_and_denominator():
    moves = [move(), move(url="b2", color="black", phase="opening",
                           wp_before=90.0, wp_after=85.0, wp_loss=5.0)]
    r = search_moves(moves, phase="endgame", min_wp_loss=10)
    assert r["searched_moves"] == 2
    assert r["matched_moves"] == 1 and r["matched_games"] == 1
    p = r["positions"][0]
    assert p["played_san"] == "f4" and p["best_san"] == "Ra1"
    assert p["piece_moved"] == "pawn"
    assert p["material_diff"] == 0  # R+P vs R+P
    assert p["lichess_analysis_url"].startswith("https://lichess.org/analysis/")


def test_winning_collapse_hunch():
    moves = [move(wp_before=82.0, wp_after=30.0, wp_loss=52.0),
             move(url="b2", wp_before=82.0, wp_after=80.0, wp_loss=2.0),
             move(url="b3", wp_before=40.0, wp_after=5.0, wp_loss=35.0)]
    r = search_moves(moves, min_wp_before=75, max_wp_after=50)
    assert r["matched_moves"] == 1 and r["searched_moves"] == 3


def test_unknown_clock_excluded_and_counted():
    moves = [move(clock_before=None), move(url="b2", clock_before=30.0)]
    r = search_moves(moves, max_clock_seconds=60)
    assert r["matched_moves"] == 1
    assert r["excluded_unknown_value"] == 1


def test_piece_opening_and_best_line():
    pv = {("https://example.test/game/1", 78): ["h1a1", "b3b2"]}
    r = search_moves([move()], pv, piece_moved="pawn",
                     opening_contains="french")
    assert r["matched_moves"] == 1
    assert r["positions"][0]["best_line_san"] == ["Ra1", "Rb2+"]


def test_bad_filter_rejected():
    for kw in ({"phase": "mid"}, {"piece_moved": "dragon"},
               {"color": "red"}, {"sort": "random"}):
        try:
            search_moves([move()], **kw)
        except ValueError:
            pass
        else:
            raise AssertionError(kw)
