#!/usr/bin/env python3
"""Witness statements: classifiers testify, the coach decides.

Ships alongside computed consensus (v2.3.1 behaviour restored
2026-12-26; witness design not adopted as replacement verdict).
board_facts are kept whichever design wins. Each critical
moment returns engine facts, verified board facts, and one entry per
classifier (label or "silent", measured precision + what it was
measured on or "unmeasured", and any dependency). No consensus field,
combined score or validated status is returned. Consensus code
(ensemble.row_consensus) remains for testing/validation only.
"""
from __future__ import annotations
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chess
import vocabulary as vocab

INSTRUCTION = (
    "These are witnesses, not a verdict. Do not count votes. Weigh "
    "each by precision and independence, and treat linked witnesses "
    "as one. Silence is not disagreement. Check any explanation "
    "against the board facts and engine line, and use `live_engine` "
    "if unsure. State the cause, your confidence and any "
    "contradicting evidence. If it is not settled, say \"unclear\".")

DEPENDENCIES = {
    "ours": "consumes upstream motif tags and engine PVs; linked "
            "with upstream (treat as one); feeds board_facts",
    "upstream": "consumes engine threat/best lines; linked with "
                "ours (treat as one)",
    "chess_detect": "independent static themes on opponent reply; "
                    "no engine line",
    "blunder_tutor": "consumes engine PVs; some keys restate the "
                     "engine line",
    "saulochess": "independent static classifiers; no engine line",
}
# Labels firing on nearly every move carry no information (measured
# recall ~1.0, precision 0.11-0.14 on 5,000 puzzles): omitted.
NEAR_ALWAYS = {("saulochess", "missed_fork"),
               ("saulochess", "missed_capture"),
               ("saulochess", "missed_pin")}
MEASURED_ON = {
    "ours": "engine-labelled Lichess game corpora (depth-18 truth) "
            "and/or 5,000 Lichess puzzles; see vocabulary.MEASURED",
    "upstream": "5,000 Lichess puzzles",
    "chess_detect": "5,000 Lichess puzzles",
    "blunder_tutor": "5,000 Lichess puzzles / engine-labelled "
                     "refutation sample",
    "saulochess": "5,000 Lichess puzzles",
}
VOTERS = ("ours", "upstream", "chess_detect", "blunder_tutor",
          "saulochess")


def _piece(board, sq):
    pc = board.piece_at(sq)
    return {"square": chess.square_name(sq),
            "piece": chess.piece_name(pc.piece_type) if pc else None,
            "color": "white" if pc and pc.color == chess.WHITE
                     else "black" if pc else None}


def board_facts(fen: str, played_uci: str | None,
                reply_uci: str | None = None) -> dict:
    """Verified facts after the played move. Pure board computation."""
    board = chess.Board(fen)
    mover = board.turn
    played = chess.Move.from_uci(played_uci) if played_uci else None
    after = board.copy()
    if played and played in after.legal_moves:
        after.push(played)
    undefended, pins = [], []
    for sq, pc in after.piece_map().items():
        if pc.piece_type == chess.KING:
            continue
        if (pc.color == mover and after.attackers(not mover, sq)
                and not after.attackers(mover, sq)):
            undefended.append({**_piece(after, sq),
                               "attackers": [chess.square_name(s) for s in
                                             after.attackers(not mover, sq)]})
        if after.is_pinned(pc.color, sq):
            pins.append(_piece(after, sq))
    # Key square: opponent reply target, else played-to square.
    key_sq = None
    if reply_uci:
        try:
            key_sq = chess.Move.from_uci(reply_uci).to_square
        except Exception:
            key_sq = None
    if key_sq is None and played:
        key_sq = played.to_square
    key = None
    if key_sq is not None:
        def entries(color, recapture=False):
            out = []
            for sq in after.attackers(color, key_sq):
                # Capture/recapture legality: is the capture of the
                # key square a legal move for that piece now? For
                # defenders, simulate opponent capturing first.
                legal = None
                sim = after.copy()
                if recapture and reply_uci:
                    try:
                        sim.push(chess.Move.from_uci(reply_uci))
                    except Exception:
                        sim = None
                if sim is not None:
                    legal = chess.Move(sq, key_sq) in sim.legal_moves or \
                        any(m.from_square == sq and m.to_square == key_sq
                            for m in sim.legal_moves)
                out.append({**_piece(after, sq),
                            "pinned": after.is_pinned(color, sq),
                            "capture_legal": legal,
                            "recapture_legal": legal if recapture else None})
            return out
        key = {"square": chess.square_name(key_sq),
               "piece": _piece(after, key_sq),
               "attackers": entries(not mover),
               "defenders": entries(mover, recapture=True)}
    return {"undefended_pieces": undefended, "pins": pins,
            "key_square": key,
            "fen_after_played": after.fen()}


def witness_entries(canonical: dict, main_label=None,
                    not_run=()) -> list[dict]:
    """One entry per classifier. "not run" is distinct from "silent":
    a classifier that was never invoked must not read as disagreement
    or agreement. main_label = our primary label; the corresponding
    ours concept is marked main=True (point 6)."""
    main_concept = vocab.OURS_PRIMARY.get(main_label) if main_label else None
    out = []
    for voter in VOTERS:
        if voter in (not_run or ()):
            out.append({"witness": voter, "label": "not run",
                        "dependency": DEPENDENCIES[voter]})
            continue
        labels, dropped = [], []
        for concept in sorted(canonical.get(voter, [])):
            if (voter, concept) in NEAR_ALWAYS:
                dropped.append(concept)
                continue
            measured = vocab.MEASURED.get((voter, concept))
            entry = {
                "label": concept,
                "precision": measured[0] if measured else "unmeasured",
                "measured_on": MEASURED_ON[voter] if measured
                               else "unmeasured",
                "fires_in_measurement": measured[2] if measured else None,
            }
            if voter == "ours":
                entry["main"] = (concept == main_concept)
                if concept == main_concept:
                    entry["main_primary_label"] = main_label
            labels.append(entry)
        # If main concept somehow absent, still surface it marked.
        if voter == "ours" and main_concept and not any(
                e["label"] == main_concept for e in labels):
            measured = vocab.MEASURED.get((voter, main_concept))
            labels.append({
                "label": main_concept, "main": True,
                "main_primary_label": main_label,
                "precision": measured[0] if measured else "unmeasured",
                "measured_on": MEASURED_ON[voter] if measured
                               else "unmeasured",
                "fires_in_measurement": measured[2] if measured else None})
        out.append({
            "witness": voter,
            "label": labels if labels else "silent",
            "dependency": DEPENDENCIES[voter],
            **({"omitted_near_always_labels": dropped} if dropped else {}),
        })
    return out


def witness_statement(*, fen, played_san=None, played_uci=None,
                      best_line_san=None, best_san=None,
                      wp_before=None, wp_after=None, clock_seconds=None,
                      canonical=None, reply_uci=None,
                      move_number=None, color=None, main_label=None,
                      not_run=()) -> dict:
    return {
        "engine": {"position_fen": fen, "move_number": move_number,
                   "color": color, "move_played": played_san,
                   "played_uci": played_uci, "best_move": best_san,
                   "best_line": best_line_san or [],
                   "wp_before": wp_before, "wp_after": wp_after,
                   "clock_seconds": clock_seconds},
        "board_facts": board_facts(fen, played_uci, reply_uci),
        "witnesses": witness_entries(canonical or {}, main_label=main_label, not_run=not_run),
        "instruction": INSTRUCTION,
    }


def canonical_for_move(move, tags, pv_before, pv_after,
                       ext_reply_themes=None, bt_vote=None):
    """Classifier responses for one move.

    move must be the FULL move dict classify() expects (fen, uci,
    best_uci, color, san, phase, wp_before/after/loss, clock_before,
    base_time, time_spent, kind, move_number, url, outcome);
    partial dicts caused KeyError san/phase in tools.
    tags=None means upstream not run; ext_reply_themes=None means
    chess_detect not run. Not-run classifiers are reported in
    ours["_not_run"], never as "silent"."""
    from ensemble import saulochess_vote, _cp_loss
    import blunder_tutor_voter
    from error_anatomy import classify
    not_run = []
    if tags is None:
        not_run.append("upstream")
    if ext_reply_themes is None:
        not_run.append("chess_detect")
    ours = classify(move, tags or [], pv_before or [], pv_after or [])
    upstream = [t for t in (tags or []) if t != "untagged"]
    bt = bt_vote
    if bt is None and blunder_tutor_voter:
        try:
            bt = blunder_tutor_voter.vote(
                move["fen"], move["uci"], move.get("best_uci"),
                _cp_loss(move), pv_before or [], pv_after or [])
        except Exception:
            bt = None
    if bt is None and getattr(blunder_tutor_voter, "_GENERATE", None) is None:
        not_run.append("blunder_tutor")
    ours["_not_run"] = not_run
    canonical = {}
    for voter, (concepts, _u) in {
        "ours": vocab.ours_canonical(ours),
        "upstream": vocab.upstream_canonical(upstream),
        "chess_detect": vocab.chess_detect_canonical(ext_reply_themes or []),
        "blunder_tutor": vocab.blunder_tutor_canonical(bt),
        "saulochess": vocab.saulochess_canonical(
            saulochess_vote(move["fen"], move["uci"])),
    }.items():
        canonical[voter] = sorted(concepts)
    return canonical, ours
