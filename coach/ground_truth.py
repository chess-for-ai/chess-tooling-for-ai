#!/usr/bin/env python3
"""T2 ground-truth labels for costly moves. Definitions: GROUND-TRUTH.md
(pre-registered 2026-12-25, before corpus results were seen).

Inputs are the depth-18 truth layer (truth_position rows at ply and
ply+1), board geometry and clocks -- never the detector layer's PV, best
move, tags or evals. Truth is multi-label: several can hold at once.
"""
from __future__ import annotations

import chess

from chess_coach.classify import mover_win_pct
from error_anatomy import VALUES, material


def net_swing(board: chess.Board, pv: list[str], mover: chess.Color,
              max_plies: int = 6) -> int:
    """Net material change (mover minus opponent) along pv. Net, not
    own-material: capturing a hanging queen leaves your own material
    unchanged."""
    def net(b):
        return material(b, mover) - material(b, not mover)
    start = net(board)
    b = board.copy()
    for uci in pv[:max_plies]:
        try:
            b.push(chess.Move.from_uci(uci))
        except Exception:
            break
    return net(b) - start

MATE_MAX = 5        # clear-mate bound, as upstream mates.MISSED_MATE_MAX
SWING_PLIES = 6
TACTICAL = ("allowed_mate", "missed_mate", "left_piece_en_prise",
            "walked_into_tactic", "failed_to_punish", "capture_decision")


def _mate_for(mate_white: int | None, color: str) -> int | None:
    """Moves `color` needs to mate, or None (0 = already checkmate)."""
    if mate_white is None:
        return None
    if mate_white == 0:
        return 0
    n = mate_white if color == "white" else -mate_white
    return n if n > 0 else None


def truth_labels(move: dict, truth_before: dict, truth_after: dict) -> dict:
    """move: fen, uci, color (mover), phase, clock_before, base_time.
    truth_*: cp (white POV), mate (white POV), pv (list of UCI).
    Returns {label: bool, ..., '_facts': {...}}."""
    board = chess.Board(move["fen"])
    mover = chess.WHITE if move["color"] == "white" else chess.BLACK
    opp = "black" if move["color"] == "white" else "white"
    played = chess.Move.from_uci(move["uci"])
    played_piece = board.piece_at(played.from_square)

    after = board.copy()
    after.push(played)
    pv_before = truth_before["pv"]
    pv_after = truth_after["pv"]
    reply = chess.Move.from_uci(pv_after[0]) if pv_after else None
    best = chess.Move.from_uci(pv_before[0]) if pv_before else None

    wp_before = mover_win_pct(truth_before["cp"], move["color"])
    wp_after = mover_win_pct(truth_after["cp"], move["color"])
    swing_best = net_swing(board, pv_before, mover, SWING_PLIES)
    swing_played = net_swing(
        board, [move["uci"]] + pv_after, mover, SWING_PLIES)

    mate_mover_before = _mate_for(truth_before["mate"], move["color"])
    mate_mover_after = _mate_for(truth_after["mate"], move["color"])
    mate_opp_before = _mate_for(truth_before["mate"], opp)
    mate_opp_after = _mate_for(truth_after["mate"], opp)

    reply_capture = bool(reply and after.is_capture(reply))
    reply_check = bool(reply and after.gives_check(reply))
    reply_target_value = 0
    if reply_capture:
        target = after.piece_at(reply.to_square)
        reply_target_value = VALUES[target.piece_type] if target else 0

    labels = {}
    labels["allowed_mate"] = bool(
        mate_opp_after is not None and mate_opp_after <= MATE_MAX
        and not (mate_opp_before is not None
                 and mate_opp_before <= MATE_MAX))
    labels["missed_mate"] = bool(
        mate_mover_before is not None and 0 < mate_mover_before <= MATE_MAX
        and mate_mover_after != 0
        and (mate_mover_after is None
             or mate_mover_after > mate_mover_before - 1))
    labels["left_piece_en_prise"] = bool(
        reply_capture and reply_target_value >= 3 and swing_played <= -2)
    labels["walked_into_tactic"] = bool(
        (reply_check or reply_capture) and swing_played <= -2
        and not labels["left_piece_en_prise"])
    labels["failed_to_punish"] = bool(
        (swing_best >= 2
         or (mate_mover_before is not None
             and 0 < mate_mover_before <= MATE_MAX))
        and swing_played <= swing_best - 2)
    labels["missed_capture_truth"] = bool(
        best and board.is_capture(best) and labels["failed_to_punish"])
    labels["missed_check_truth"] = bool(
        best and board.gives_check(best) and not board.gives_check(played)
        and labels["failed_to_punish"])
    played_capture = board.is_capture(played)
    labels["bad_trade_truth"] = bool(
        played_capture and reply_capture
        and reply.to_square == played.to_square
        and abs(swing_played) <= 1
        and wp_before - wp_after >= 15)
    labels["capture_decision"] = bool(
        played_capture
        and (swing_played <= swing_best - 2 or labels["bad_trade_truth"]))
    labels["material_loss_refuted"] = swing_played <= -2

    labels["conversion_collapse"] = wp_before >= 75 and wp_after < 50
    labels["conversion_70_50"] = wp_before >= 70 and wp_after < 50
    labels["conversion_80_50"] = wp_before >= 80 and wp_after < 50
    labels["conversion_75_40"] = wp_before >= 75 and wp_after < 40
    labels["time_trouble"] = bool(
        move.get("base_time") and move.get("clock_before") is not None
        and move["clock_before"] < 0.10 * move["base_time"])

    any_tactical = any(labels[k] for k in TACTICAL)
    piece_type = played_piece.piece_type if played_piece else None
    labels["endgame_technique"] = bool(
        move["phase"] == "endgame"
        and piece_type in (chess.KING, chess.PAWN, chess.ROOK)
        and not any_tactical)
    labels["pawn_structure"] = bool(
        piece_type == chess.PAWN and not any_tactical)
    labels["king_safety"] = bool(
        piece_type == chess.KING and not any_tactical)
    labels["calculation_or_plan"] = bool(
        not any_tactical and not labels["endgame_technique"]
        and not labels["pawn_structure"] and not labels["king_safety"])

    labels["_facts"] = {
        "wp_before": round(wp_before, 1),
        "wp_after": round(wp_after, 1),
        "swing_best": swing_best,
        "swing_played": swing_played,
        "reply_uci": reply.uci() if reply else None,
        "reply_capture": reply_capture,
        "reply_check": reply_check,
        "truth_best_uci": best.uci() if best else None,
        "any_tactical": any_tactical,
    }
    return labels
