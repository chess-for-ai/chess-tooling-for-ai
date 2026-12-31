"""Regression positions from real games that exposed classifier gaps."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from error_anatomy import classify

def move(fen, san, uci, best_uci, color, wp_before=50, wp_after=20):
    return {"fen": fen, "san": san, "uci": uci, "best_uci": best_uci,
            "color": color, "phase": "middlegame", "kind": "blunder",
            "wp_before": wp_before, "wp_after": wp_after,
            "wp_loss": wp_before - wp_after, "move_number": 11,
            "url": "test", "outcome": "L", "time_spent": 10,
            "clock_before": 300, "base_time": 600,
            "mate_before_mover": None, "missed_mate": False, "ply": 0}

def test_pinned_defender():
    # 11...Qf7 allows Nxc5; bishop defended only by d6 pawn pinned
    # to Kd8 by Rd1. Mechanism must be pinned_defender.
    fen = "rn1kq2r/1pp5/p2p1p1p/2b1p3/2P1N3/5P2/PPP3PP/1K1RQ1NR b - - 0 11"
    c = classify(move(fen, "Qf7", "e8f7", "b8d7", "black"),
                 ["left_piece_hanging"], ["b8d7"], ["e4c5", "d6c5"])
    assert c["mechanism"] == "pinned_defender", c
    assert c["capture_reason"] == "pinned_defender", c
    assert c["board_facts"]["pinned_defenders"] == ["d6"], c

def test_bad_trade():
    # 41...Rxe2+ trades rooks into a losing ending; c3+ wins.
    fen = "4r3/1p6/p4p2/P7/1kp3Pp/7P/1NPKR3/8 b - - 0 41"
    c = classify(move(fen, "Rxe2+", "e8e2", "c4c3", "black", 89, 19),
                 [], ["c4c3"], ["d2e2"])
    assert c["mechanism"] == "bad_trade", c
    assert c["decision"] == "bad_trade_or_simplification", c
    assert not c["audit_flags"], c

def test_undefended():
    fen = "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"
    c = classify(move(fen, "Qh5", "d1h5", "g1f3", "white"),
                 [], ["g1f3"], ["g7g6"])
    assert c["explanation"]

def test_allowed_forced_mate_beyond_mate_in_one():
    # Detector engine: opponent mates in 3 after the move, no mate
    # before it. Previously allowed_mate only fired on mate-in-1
    # (mate_before_mover is never negative upstream).
    fen = "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"
    m = move(fen, "Qh5", "d1h5", "g1f3", "white")
    m["mate_before_opponent"] = None
    m["mate_after_opponent"] = 3
    c = classify(m, [], ["g1f3"], ["g7g6"])
    assert c["mechanism"] == "allowed_mate", c
    assert c["primary"] == "allowed_mate", c
    assert "forced mate in 3" in c["explanation"], c

def test_already_lost_mate_is_not_allowed_mate():
    # Opponent already had mate in 2 before the move: the move
    # allowed nothing, so no allowed_mate label.
    fen = "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"
    m = move(fen, "Qh5", "d1h5", "g1f3", "white")
    m["mate_before_opponent"] = 2
    m["mate_after_opponent"] = 1
    c = classify(m, [], ["g1f3"], ["g7g6"])
    assert c["mechanism"] != "allowed_mate", c
    assert c["primary"] != "allowed_mate", c

def test_distant_mate_beyond_bound_not_labelled():
    fen = "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"
    m = move(fen, "Qh5", "d1h5", "g1f3", "white")
    m["mate_before_opponent"] = None
    m["mate_after_opponent"] = 9
    c = classify(m, [], ["g1f3"], ["g7g6"])
    assert c["primary"] != "allowed_mate", c

def test_opponent_mate_conversion():
    from error_anatomy import _opponent_mate_in
    assert _opponent_mate_in(-3, "white") == 3   # black mates white
    assert _opponent_mate_in(3, "black") == 3    # white mates black
    assert _opponent_mate_in(3, "white") is None  # mover's own mate
    assert _opponent_mate_in(0, "white") is None  # mate delivered
    assert _opponent_mate_in(None, "black") is None

def test_failed_to_punish_real_opportunity():
    # Rook can take the hanging queen; played a3 instead. Detector
    # best-line net swing +9, played line 0: gate passes.
    fen = "4k3/8/8/3q4/8/8/P7/3RK3 w - - 0 1"
    c = classify(move(fen, "a3", "a2a3", "d1d5", "white"),
                 ["missed_capture"], ["d1d5"], ["e8e7"])
    assert c["primary"] == "failed_to_punish", c
    assert c["net_swing_best_line"] == 9, c
    assert c["net_swing_played_line"] == 0, c

def test_missed_capture_of_pawn_is_not_failed_to_punish():
    # Best capture wins only a pawn (net +1 < T2 threshold +2):
    # a missed_capture tag alone must not label failed_to_punish.
    fen = "4k3/8/8/3p4/8/8/P7/3RK3 w - - 0 1"
    c = classify(move(fen, "a3", "a2a3", "d1d5", "white"),
                 ["missed_capture"], ["d1d5"], ["e8e7"])
    assert c["primary"] != "failed_to_punish", c
    assert c["primary"] == "pawn_structure", c
    assert c["net_swing_best_line"] == 1, c

def test_opportunity_not_let_go_is_not_failed_to_punish():
    # Best line wins the queen, but the played line wins it too
    # (queen still hanging after a3, rook takes next): nothing let go.
    fen = "4k3/8/8/3q4/8/8/P7/3RK3 w - - 0 1"
    c = classify(move(fen, "a3", "a2a3", "d1d5", "white"),
                 ["missed_capture"], ["d1d5"], ["e8e7", "d1d5"])
    assert c["primary"] != "failed_to_punish", c

def test_capture_losing_exchange_is_capture_decision():
    # Rxd5 wins a pawn, exd5 wins the rook, cxd5 recaptures the pawn:
    # detector net swing -3 vs best line 0, so the T9 gate passes.
    # The c4 pawn defends d5, so this is not left_piece_en_prise.
    fen = "4k3/8/4p3/3p4/2P5/8/8/3RK3 w - - 0 1"
    c = classify(move(fen, "Rxd5", "d1d5", "e1e2", "white"),
                 [], ["e1e2"], ["e6d5", "c4d5"])
    assert c["primary"] == "capture_decision", c
    assert c["net_swing_played_line"] == -3, c
    assert c["net_swing_best_line"] == 0, c

def test_winning_capture_is_not_capture_decision():
    # Rxd5 wins a pawn outright (net +1 vs best 0): a played capture
    # alone must not label capture_decision.
    fen = "4k3/8/8/3p4/8/8/8/3RK3 w - - 0 1"
    c = classify(move(fen, "Rxd5", "d1d5", "e1e2", "white"),
                 [], ["e1e2"], ["e8e7"])
    assert c["primary"] != "capture_decision", c
    assert c["primary"] == "calculation_or_plan", c
    assert c["net_swing_played_line"] == 1, c

def test_bad_trade_capture_is_capture_decision():
    # Same rook trade as test_bad_trade but without conversion
    # context (60 -> 40, wp loss 20 >= 15, material level): the
    # bad-trade branch of the T9 gate takes the primary. (d3 pawn
    # defends e2, else left_piece_en_prise masks it in hierarchy.)
    fen = "4r3/1p6/p4p2/P7/1kp3Pp/3p3P/1NPKR3/8 b - - 0 41"
    c = classify(move(fen, "Rxe2+", "e8e2", "c4c3", "black", 60, 40),
                 [], ["c4c3"], ["d2e2"])
    assert c["mechanism"] == "bad_trade", c
    assert c["primary"] == "capture_decision", c

def test_small_wp_loss_trade_is_not_capture_decision():
    # Same trade, wp loss only 12 (< T2's 15) and material level:
    # neither branch of the gate passes.
    fen = "4r3/1p6/p4p2/P7/1kp3Pp/3p3P/1NPKR3/8 b - - 0 41"
    c = classify(move(fen, "Rxe2+", "e8e2", "c4c3", "black", 60, 48),
                 [], ["c4c3"], ["d2e2"])
    assert c["primary"] != "capture_decision", c
