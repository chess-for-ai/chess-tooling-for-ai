"""T2 ground-truth definition tests, from hand-checked positions.
Definitions are pre-registered in GROUND-TRUTH.md; these tests pin the
implementation to them, including the net-material-swing correction."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ground_truth import truth_labels


def _move(fen, uci, phase="middlegame", **kw):
    return {"fen": fen, "uci": uci, "color": "white", "phase": phase,
            "clock_before": None, "base_time": None, **kw}


def _truth(cp, pv, mate=None):
    return {"cp": cp, "mate": mate, "pv": pv}


def test_left_piece_en_prise_direct_capture():
    # White queen e4, black pawn d5 attacks it. White plays Ke2 instead
    # of moving/capturing; truth reply dxe4 wins the queen.
    labels = truth_labels(
        _move("4k3/8/8/3p4/4Q3/8/8/4K3 w - - 0 1", "e1e2"),
        _truth(800, ["e4d5"]),
        _truth(-100, ["d5e4"]))
    assert labels["left_piece_en_prise"]
    assert not labels["walked_into_tactic"]
    assert labels["material_loss_refuted"]
    assert labels["_facts"]["swing_played"] == -9


def test_failed_to_punish_missed_capture_uses_net_swing():
    # Black queen d5 hangs to the e4 pawn. White plays Ke2. Capturing
    # would not change White's own material -- net swing must catch it.
    labels = truth_labels(
        _move("4k3/8/8/3q4/4P3/8/8/4K3 w - - 0 1", "e1e2"),
        _truth(800, ["e4d5"]),
        _truth(0, ["d5e4"]))
    assert labels["failed_to_punish"]
    assert labels["missed_capture_truth"]
    assert labels["_facts"]["swing_best"] == 9


def test_allowed_and_missed_mate():
    fen = "6k1/5ppp/8/8/8/8/8/4K2R w - - 0 1"
    # Truth: White had mate in 2, played move lets Black mate in 3.
    labels = truth_labels(
        _move(fen, "e1e2"),
        _truth(1000, ["h1h7"], mate=2),
        _truth(-1000, ["g8h8"], mate=-3))
    assert labels["missed_mate"]
    assert labels["allowed_mate"]


def test_conversion_collapse_thresholds():
    fen = "4k3/8/8/8/8/8/8/4K2R w - - 0 1"
    labels = truth_labels(
        _move(fen, "e1e2"),
        _truth(400, ["h1h7"]),    # wp ~81
        _truth(-100, ["e8e7"]))   # wp ~41
    assert labels["conversion_collapse"]
    assert labels["conversion_70_50"]
    assert labels["conversion_80_50"]
    assert not labels["conversion_75_40"]


def test_bad_trade_level_material_eval_collapse():
    # White rook takes rook, recaptured, material level, eval collapses.
    fen = "3rk3/8/8/8/8/8/8/3RK3 w - - 0 1"
    labels = truth_labels(
        _move(fen, "d1d8"),
        _truth(300, ["e1e2"]),
        _truth(-300, ["e8d8"]))
    assert labels["bad_trade_truth"]
    assert labels["capture_decision"]
    assert labels["_facts"]["swing_played"] == 0


def test_residual_calculation_or_plan():
    # Quiet knight move, no forcing truth, no material swing.
    fen = "4k3/8/8/8/8/5N2/8/4K3 w - - 0 1"
    labels = truth_labels(
        _move(fen, "f3d4"),
        _truth(100, ["f3g5"]),
        _truth(-50, ["e8e7"]))
    assert labels["calculation_or_plan"]
    assert not labels["_facts"]["any_tactical"]


def test_descriptive_bucket_excludes_tactical():
    # Pawn move that hangs the queen is en-prise, not pawn_structure.
    labels = truth_labels(
        _move("4k3/8/8/3p4/4Q3/5P2/8/4K3 w - - 0 1", "f3f4"),
        _truth(800, ["e4d5"]),
        _truth(-100, ["d5e4"]))
    assert labels["left_piece_en_prise"]
    assert not labels["pawn_structure"]
