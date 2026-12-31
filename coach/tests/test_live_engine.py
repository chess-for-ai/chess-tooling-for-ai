"""Live engine: validation, caps, candidate scoring."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import live_engine  # noqa: E402

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
MATE_IN_1 = "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"  # Rd8#? no: use Q
MATE_IN_1 = "6k1/5ppp/8/8/8/8/5PPP/3Q2K1 w - - 0 1"  # Qd8#


def test_bad_fen_and_illegal_candidate_rejected():
    for fen, cands in (("not a fen", None), (START, ["Nb4"]),
                       (START, ["e5"])):
        try:
            live_engine.analyse_position(fen, cands, time_ms=100)
        except ValueError:
            pass
        else:
            raise AssertionError((fen, cands))


def test_caps_enforced():
    assert live_engine.MAX_DEPTH == 24
    assert live_engine.MAX_MULTIPV == 5
    assert live_engine.MAX_CANDIDATES == 10
    os.environ["CHESS_COACH_ENGINE_MAX_MS"] = "999999"
    try:
        assert live_engine.engine_max_ms() == 30000
    finally:
        del os.environ["CHESS_COACH_ENGINE_MAX_MS"]


def test_live_analysis_if_engine_available():
    if not live_engine.stockfish_path():
        # No engine in this environment: must fail loudly, not fake.
        try:
            live_engine.analyse_position(START, time_ms=100)
        except RuntimeError:
            return
        raise AssertionError("expected RuntimeError without engine")
    r = live_engine.analyse_position(
        MATE_IN_1, candidate_moves=["Qd8"], time_ms=1000, depth=12)
    assert r["lines"][0]["best_move_san"].startswith("Qd8")
    assert r["candidates"][0]["san"].startswith("Qd8")
    assert r["candidates"][0]["wp_for_mover"] == 100.0
    assert r["engine_time_budget_ms"] <= 1000
