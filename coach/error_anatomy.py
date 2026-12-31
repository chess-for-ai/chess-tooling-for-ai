#!/usr/bin/env python3
"""Error anatomy: classify every costly move, not just named motifs.

Upstream motif tagging labels only about a third of costly moves,
because most real punishment is a plain capture or a quiet move, not a
named tactic. This layer gives every costly move a primary label from
a fixed hierarchy, plus independent axes, so coverage is 100% and the
residual category is measured instead of hidden.

Axes:
  primary      one label, checked in severity order (see classify)
  mechanism    how the punishment arrives: mate, plain capture, check,
               named motif, quiet move, slow positional slide
  decision     what kind of choice failed: greed, wrong recapture,
               pawn weakening, king technique, plan/activity, ...
  context      winning vigilance, time trouble, hasty vs considered
  refutation   plies until material/mate consequence lands in the PV

All inputs are deterministic engine facts already in the database:
evaluations, best moves, principal variations, motif tags, clocks.
No LLM judgement is used in classification.
"""

from __future__ import annotations

import collections
import json
import sqlite3

import chess

VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3,
          chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}

# Clear-mate bound for allowed_mate, matching ground_truth.MATE_MAX and
# upstream mates.MISSED_MATE_MAX. Pre-existing constant, not tuned.
ALLOWED_MATE_MAX = 5


def _opponent_mate_in(mate_white: int | None, mover: str) -> int | None:
    """Moves the opponent needs to mate the mover, or None.

    position_detail.mate is white-POV: >0 white mates in N, <0 black
    mates in |N|, 0 = side to move is checkmated (the mover just
    delivered mate after their move, or the game was already over
    before it) -- neither is an allowed mate.
    """
    if mate_white is None or mate_white == 0:
        return None
    if mover == "white":
        return -mate_white if mate_white < 0 else None
    return mate_white if mate_white > 0 else None


def attach_mate_fields(conn: sqlite3.Connection, moves: list[dict]) -> None:
    """Add mate_before_opponent / mate_after_opponent to move dicts.

    Upstream my_moves only reports the mover's own mate
    (mate_before_mover is never negative), so the opponent's forced
    mate after the played move must come from position_detail, the
    detector engine layer. Truth layers are never read here.
    Move dicts need url, ply and mover colour in 'color'.
    """
    mates = {(u, p): m for u, p, m in conn.execute(
        "SELECT url, ply, mate FROM position_detail")}
    for move in moves:
        move["mate_before_opponent"] = _opponent_mate_in(
            mates.get((move["url"], move["ply"])), move["color"])
        move["mate_after_opponent"] = _opponent_mate_in(
            mates.get((move["url"], move["ply"] + 1)), move["color"])


def material(board: chess.Board, color: chess.Color) -> int:
    return sum(VALUES[p.piece_type] for p in board.piece_map().values()
               if p.color == color)


def pv_material_swing(board: chess.Board, pv: list[str], color: chess.Color,
                      max_plies: int = 6) -> tuple[int, int | None]:
    """Material change for `color` along pv, and the ply at which a
    loss of >=2 points first lands (None if it never does)."""
    start = material(board, color)
    b = board.copy()
    landing = None
    for i, uci in enumerate(pv[:max_plies]):
        try:
            b.push(chess.Move.from_uci(uci))
        except Exception:
            break
        if landing is None and material(b, color) - start <= -2:
            landing = i + 1
    return material(b, color) - start, landing


def net_pv_swing(board: chess.Board, pv: list[str], color: chess.Color,
                 max_plies: int = 6) -> int:
    """Net material change (color minus opponent) along pv.

    Net, not own-material: capturing a hanging queen leaves your own
    material unchanged, so an own-material swing calls every missed
    capture a non-event (see GROUND-TRUTH.md)."""
    def net(b):
        return material(b, color) - material(b, not color)
    start = net(board)
    b = board.copy()
    for uci in pv[:max_plies]:
        try:
            b.push(chess.Move.from_uci(uci))
        except Exception:
            break
    return net(b) - start


# failed_to_punish gate: thresholds are the pre-registered T2 truth
# definition (GROUND-TRUTH.md), applied to the detector layer's PVs.
# Not tuned on any corpus; re-measured held-out (test T8).
PUNISH_MIN_SWING = 2
PUNISH_MIN_LET_GO = 2

# capture_decision gate: same T2 truth definition applied to the
# detector layer -- played capture whose net swing is >=2 worse than
# the best line, or a bad trade (recapture, material level, wp drop
# >=15). Not tuned on any corpus; re-measured held-out (test T9).
CAPTURE_MIN_WORSE = 2
BAD_TRADE_MIN_WP_LOSS = 15


def classify(move: dict, tags: list[str], pv_before: list[str],
             pv_after: list[str]) -> dict:
    board = chess.Board(move["fen"])
    mover = chess.WHITE if move["color"] == "white" else chess.BLACK
    played = chess.Move.from_uci(move["uci"])
    best = chess.Move.from_uci(move["best_uci"]) if move["best_uci"] else None
    played_piece = board.piece_at(played.from_square)
    best_piece = board.piece_at(best.from_square) if best else None

    after = board.copy()
    after.push(played)
    opp_reply = chess.Move.from_uci(pv_after[0]) if pv_after else None
    reply_is_capture = bool(opp_reply and after.is_capture(opp_reply))
    reply_is_check = bool(opp_reply and after.gives_check(opp_reply))
    swing_after, landing = pv_material_swing(after, pv_after, mover)
    swing_best, _ = pv_material_swing(board, pv_before, mover)
    net_swing_best = net_pv_swing(board, pv_before, mover)
    net_swing_played = net_pv_swing(
        board, [move["uci"]] + list(pv_after), mover)

    played_capture = board.is_capture(played)
    best_capture = bool(best and board.is_capture(best))
    best_check = bool(best and board.gives_check(best))
    hanging = bool(set(tags) & {"moved_piece_hangs", "left_piece_hanging"})
    # Immediate en prise: opponent's best reply captures a piece worth
    # >=3 that has no defender, or wins >=2 material within 2 plies
    # by capturing the piece just moved / left loose.
    if opp_reply and reply_is_capture:
        target = after.piece_at(opp_reply.to_square)
        defenders = after.attackers(mover, opp_reply.to_square)
        if target and VALUES[target.piece_type] >= 3 and not defenders:
            hanging = True
    allowed_tactic = any(t.startswith("allowed_") for t in tags)
    missed = bool(set(tags) & {"missed_capture", "missed_check", "missed_mate"})
    named_motif = [t for t in tags if t != "untagged"]

    # Bad trade: played move captures, opponent recaptures on the same
    # square, material is level but evaluation collapses. The error is
    # the simplification decision, not the recapture. A checking or
    # forcing alternative usually existed.
    bad_trade = bool(
        played_capture and opp_reply and reply_is_capture
        and opp_reply.to_square == played.to_square
        and move["wp_loss"] >= 10)

    # Pinned defender: opponent's reply captures a piece whose defender
    # cannot recapture because it is pinned to the king. This is the
    # mechanism a plain-capture label hides (e.g. bishop on f5 defended
    # only by an e6 pawn pinned by a rook on the e-file).
    pinned_defender = False
    if opp_reply and reply_is_capture:
        for sq in after.attackers(mover, opp_reply.to_square):
            if after.is_pinned(mover, sq):
                pinned_defender = True
    if best and best_capture:
        for sq in board.attackers(not mover, best.to_square):
            if board.is_pinned(not mover, sq):
                pinned_defender = True

    # Board facts a coach would see: who attacks/defends the target of
    # the opponent's reply, whether defenders are pinned or overloaded
    # (defending two attacked pieces), and loose pieces after the move.
    board_facts = {}
    if opp_reply and reply_is_capture:
        target_sq = opp_reply.to_square
        defenders = list(after.attackers(mover, target_sq))
        board_facts["reply_target"] = chess.square_name(target_sq)
        board_facts["attackers"] = len(after.attackers(not mover, target_sq))
        board_facts["defenders"] = len(defenders)
        board_facts["pinned_defenders"] = [
            chess.square_name(sq) for sq in defenders
            if after.is_pinned(mover, sq)]
        overloaded = []
        for sq in defenders:
            defended_attacked = [
                chess.square_name(t) for t in after.attacks(sq)
                if (pc := after.piece_at(t)) and pc.color == mover
                and after.attackers(not mover, t)]
            if len(defended_attacked) >= 2:
                overloaded.append({"defender": chess.square_name(sq),
                                   "defends": defended_attacked})
        board_facts["overloaded_defenders"] = overloaded
    loose = []
    for sq, pc in after.piece_map().items():
        if pc.color == mover and pc.piece_type != chess.KING \
                and after.attackers(not mover, sq) \
                and not after.attackers(mover, sq):
            loose.append(chess.square_name(sq))
    board_facts["loose_pieces_after_move"] = loose

    # Allowed mate in one: opponent has a checkmating reply. This
    # outranks every other mechanism label.
    mating_replies = []
    for reply in after.legal_moves:
        after.push(reply)
        if after.is_checkmate():
            mating_replies.append(reply)
        after.pop()
    allowed_mate_in_one = bool(mating_replies)
    # Allowed forced mate beyond mate-in-1: detector engine says the
    # opponent mates within ALLOWED_MATE_MAX after the move, and did
    # not already have such a mate before it (else the move allowed
    # nothing; the position was already lost by force).
    mate_after_opp = move.get("mate_after_opponent")
    mate_before_opp = move.get("mate_before_opponent")
    allowed_forced_mate = bool(
        mate_after_opp is not None and mate_after_opp <= ALLOWED_MATE_MAX
        and not (mate_before_opp is not None
                 and mate_before_opp <= ALLOWED_MATE_MAX))

    # --- mechanism: how punishment arrives ---
    if allowed_mate_in_one or allowed_forced_mate:
        mechanism = "allowed_mate"
    elif bad_trade:
        mechanism = "bad_trade"
    elif pinned_defender:
        mechanism = "pinned_defender"
    elif reply_is_capture and swing_after <= -2:
        mechanism = "plain_capture"
    elif reply_is_check:
        mechanism = "check"
    elif named_motif:
        mechanism = "named_motif"
    elif landing is not None and landing <= 3:
        mechanism = "forcing_sequence"
    elif swing_after <= -1:
        mechanism = "material_slide"
    else:
        mechanism = "quiet_positional"

    # --- decision: what kind of choice failed ---
    if bad_trade:
        decision = "bad_trade_or_simplification"
    elif played_capture and best and not best_capture and not best_check:
        decision = "greedy_capture_over_quiet"
    elif played_capture and best_capture:
        decision = "wrong_capture_choice"
    elif best_capture and not played_capture:
        decision = "missed_capture_opportunity"
    elif best_check and not board.gives_check(played):
        decision = "missed_check_opportunity"
    elif move["phase"] == "endgame" and played_piece and \
            played_piece.piece_type in (chess.KING, chess.PAWN, chess.ROOK):
        decision = "endgame_technique"
    elif played_piece and played_piece.piece_type == chess.PAWN:
        decision = "pawn_move_weakening_or_timing"
    elif played_piece and played_piece.piece_type == chess.KING:
        decision = "king_safety_or_activity"
    else:
        decision = "plan_or_piece_activity"

    # --- context ---
    context = []
    if move["wp_before"] >= 75:
        context.append("while_winning")
    if move["wp_before"] >= 75 and move["wp_after"] < 50:
        context.append("conversion_collapse")
    if move.get("base_time") and move.get("clock_before") is not None and \
            move["clock_before"] < 0.10 * move["base_time"]:
        context.append("time_trouble")
    if move.get("time_spent") is not None:
        if move["time_spent"] <= 2:
            context.append("hasty")
        elif move["time_spent"] >= 5:
            context.append("considered")

    # Why a plain capture works. Every plain capture gets a reason:
    # undefended, pinned defender, overloaded defender, more attackers
    # than defenders, losing exchange (cheaper attacker), trapped
    # piece with no safe square, or defender removed/deflected in PV.
    capture_reason = None
    if opp_reply and reply_is_capture:
        target_sq = opp_reply.to_square
        target = after.piece_at(target_sq)
        attackers = list(after.attackers(not mover, target_sq))
        defenders = list(after.attackers(mover, target_sq))
        live_defenders = [sq for sq in defenders
                          if not after.is_pinned(mover, sq)]
        attacker_piece = after.piece_at(opp_reply.from_square)
        if pinned_defender:
            capture_reason = "pinned_defender"
        elif not defenders:
            capture_reason = "undefended"
        elif not live_defenders:
            capture_reason = "all_defenders_pinned"
        elif board_facts.get("overloaded_defenders"):
            capture_reason = "overloaded_defender"
        elif len(attackers) > len(live_defenders):
            capture_reason = "more_attackers_than_defenders"
        elif attacker_piece and target and \
                VALUES[attacker_piece.piece_type] < VALUES[target.piece_type]:
            capture_reason = "cheaper_attacker_wins_exchange"
        elif target and target.piece_type in (chess.BISHOP, chess.KNIGHT):
            safe = [m for m in after.legal_moves
                    if m.from_square == target_sq
                    and not after.attackers(not mover, m.to_square)]
            capture_reason = "trapped_piece" if not safe else "defender_deflected_or_removed"
        else:
            capture_reason = "defender_deflected_or_removed"

    # --- primary label, severity order, exactly one ---
    if "time_trouble" in context:
        primary = "time_trouble"
    elif mechanism in ("mate", "allowed_mate"):
        primary = "allowed_mate"
    elif move.get("missed_mate"):
        primary = "missed_mate"
    elif "conversion_collapse" in context:
        primary = "conversion_collapse"
    elif hanging:
        primary = "left_piece_en_prise"
    elif allowed_tactic:
        primary = "walked_into_tactic"
    elif (missed or decision in ("missed_capture_opportunity",
                                 "missed_check_opportunity")) \
            and net_swing_best >= PUNISH_MIN_SWING \
            and net_swing_played <= net_swing_best - PUNISH_MIN_LET_GO:
        # A missed capture/check tag alone is not failed_to_punish:
        # the detector line must show a material opportunity that
        # the played move actually let go (T8 gate, T2 thresholds).
        primary = "failed_to_punish"
    elif decision == "endgame_technique" or (
            move["phase"] == "endgame" and played_piece and
            played_piece.piece_type in (chess.KING, chess.PAWN, chess.ROOK)):
        primary = "endgame_technique"
    elif played_capture and (
            net_swing_played <= net_swing_best - CAPTURE_MIN_WORSE
            or (bad_trade and abs(net_swing_played) <= 1
                and move["wp_loss"] >= BAD_TRADE_MIN_WP_LOSS)):
        # A played capture alone is not a capture_decision error: the
        # detector line must show it costing >=2 net material against
        # the best line, or simplifying by trade into a much worse
        # position (T9 gate, T2 thresholds). No decision restriction,
        # so bad-trade captures can take this primary.
        primary = "capture_decision"
    elif decision == "pawn_move_weakening_or_timing" or (
            played_piece and played_piece.piece_type == chess.PAWN):
        primary = "pawn_structure"
    elif decision == "king_safety_or_activity" or (
            played_piece and played_piece.piece_type == chess.KING):
        primary = "king_safety"
    else:
        primary = "calculation_or_plan"

    # Explanation built only from computed board facts, plus audit
    # flags for label/fact inconsistencies. A label that cannot be
    # explained from facts is flagged, not asserted.
    audit_flags = []
    if mechanism == "plain_capture" and bad_trade:
        audit_flags.append("plain_capture_label_on_trade")
    if capture_reason == "undefended" and board_facts.get("defenders"):
        audit_flags.append("undefended_but_defenders_exist")
    if primary == "left_piece_en_prise" and not hanging:
        audit_flags.append("en_prise_without_hanging_fact")
    explanation = (
        f"{move['san']} ({primary}; mechanism {mechanism}"
        + (f", capture reason {capture_reason}" if capture_reason else "")
        + f"; decision {decision}). "
        f"Best was {board.san(best) if best else 'unknown'}. "
        f"Win chance {move['wp_before']:.0f}% -> {move['wp_after']:.0f}%."
    )
    if board_facts.get("pinned_defenders"):
        explanation += (f" Defender(s) on "
                        f"{', '.join(board_facts['pinned_defenders'])} "
                        f"pinned to the king.")
    if board_facts.get("loose_pieces_after_move"):
        explanation += (f" Loose after move: "
                        f"{', '.join(board_facts['loose_pieces_after_move'])}.")
    if bad_trade:
        explanation += " Trade simplified into a worse ending."
    if mechanism == "allowed_mate" and not allowed_mate_in_one \
            and mate_after_opp is not None:
        explanation += f" Opponent has forced mate in {mate_after_opp}."

    return {
        "explanation": explanation,
        "audit_flags": audit_flags,
        "primary": primary,
        "mechanism": mechanism,
        "decision": decision,
        "context": context,
        "phase": move["phase"],
        "color": move["color"],
        "kind": move["kind"],
        "wp_loss": round(move["wp_loss"], 1),
        "wp_before": round(move["wp_before"], 1),
        "move_number": move["move_number"],
        "played_san": move["san"],
        "best_san": board.san(best) if best else None,
        "url": move["url"],
        "outcome": move["outcome"],
        "motif_tags": named_motif,
        "pinned_defender": pinned_defender,
        "board_facts": board_facts,
        "capture_reason": capture_reason,
        "bad_trade": bad_trade,
        "material_swing_if_punished": swing_after,
        "material_swing_best_line": swing_best,
        "net_swing_best_line": net_swing_best,
        "net_swing_played_line": net_swing_played,
        "refutation_landing_ply": landing,
        "time_spent": move.get("time_spent"),
    }


def error_anatomy(conn: sqlite3.Connection, username: str,
                  time_class: str = "rapid", last_n: int | None = 40) -> dict:
    """Classify every costly move in the last `last_n` games."""
    from chess_coach.moves import my_moves

    moves = my_moves(conn, username, time_class=time_class, last_n=last_n)
    costly = [m for m in moves if m["kind"] in ("mistake", "blunder")]
    attach_mate_fields(conn, costly)
    tags = {(u, p): json.loads(t) for u, p, t in
            conn.execute("SELECT url, ply, tags FROM move_motif")}
    pvs = {(u, p): (pv.split() if pv else []) for u, p, pv in
           conn.execute("SELECT url, ply, pv FROM position_detail")}

    classified = []
    for m in costly:
        classified.append(classify(
            m,
            tags.get((m["url"], m["ply"]), []),
            pvs.get((m["url"], m["ply"]), []),
            pvs.get((m["url"], m["ply"] + 1), []),
        ))

    total_wp = sum(c["wp_loss"] for c in classified) or 1.0

    def summarise(key):
        groups = collections.defaultdict(list)
        for c in classified:
            values = c[key] if isinstance(c[key], list) else [c[key]]
            for v in values:
                groups[v].append(c)
        return {
            k: {
                "count": len(v),
                "share_pct": round(100 * len(v) / len(classified), 1) if classified else 0,
                "wp_loss": round(sum(x["wp_loss"] for x in v), 1),
                "wp_share_pct": round(100 * sum(x["wp_loss"] for x in v) / total_wp, 1),
                "blunders": sum(x["kind"] == "blunder" for x in v),
                "games": len({x["url"] for x in v}),
            }
            for k, v in sorted(groups.items(),
                               key=lambda kv: -sum(x["wp_loss"] for x in kv[1]))
        }

    untagged = [c for c in classified if not c["motif_tags"]]
    return {
        "games": last_n,
        "time_class": time_class,
        "costly_moves": len(classified),
        "coverage_pct": 100.0,
        "upstream_motif_coverage_pct": round(
            100 * (len(classified) - len(untagged)) / len(classified), 1)
        if classified else 0,
        "by_primary": summarise("primary"),
        "by_mechanism": summarise("mechanism"),
        "by_decision": summarise("decision"),
        "by_context": summarise("context"),
        "by_phase": summarise("phase"),
        "by_capture_reason": summarise("capture_reason"),
        "costliest": sorted(classified, key=lambda c: -c["wp_loss"])[:10],
        "definitions": {
            "primary": "one label per costly move, severity order: "
                       "time_trouble, allowed_mate, missed_mate, "
                       "conversion_collapse, left_piece_en_prise, "
                       "walked_into_tactic, failed_to_punish, "
                       "endgame_technique, capture_decision, "
                       "pawn_structure, king_safety, calculation_or_plan",
            "mechanism": "how punishment arrives in the engine line",
            "decision": "what kind of choice failed",
            "coverage": "every costly move is classified; residual "
                        "calculation_or_plan is measured, not hidden",
        },
    }
