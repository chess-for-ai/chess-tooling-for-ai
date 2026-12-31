#!/usr/bin/env python3
"""Engine-labelled validation of `ignored_threat` votes on puzzles.

Lichess themes have no ignored-threat label, so this uses Stockfish
as ground truth instead. For each sampled puzzle (same stride sample
as validate_puzzles.py), the blunder move is Moves[0] and the solver
reply is Moves[1]. The threat question is counterfactual: was the
punishment already threatened before the blunder, i.e. if the mover
had passed (null move), could the opponent already win?

Two truths, both from one Stockfish analysis of the null position.
Absolute eval is the wrong truth (a mover already down material
would count as "threatened" with nothing to ignore), so truth is
what the pass lets the opponent *gain*: net material swing >= 2
pawns over the first 5 plies of the engine PV, or a forced mate.
  any_threat    that gain exists after the pass: a winning threat
                pre-existed the blunder.
  same_threat   any_threat and the engine's best move after the
                pass is the solver move itself: the very tactic
                played was already on the board.

Detectors:
  upstream  chess-coach tag_move given threat_pv = the engine null
            PV (its real input in games) and pv_after = solution.
            Caveat: this partly validates consistency between its
            material-swing rule and the engine score that produced
            its input line, not a fully independent label.
  blunder_tutor  its ignored_threat key (static profitable-attack
            rule, no engine input): fully independent of the truth.
            Note it is one key among several by priority, so other
            keys (hanging/exposed) can mask an ignored threat --
            recall is a lower bound for the underlying rule.

Precision here is not a lower bound like theme precision: the
engine truth is a definition, and depth-12 scores near the 200cp
boundary are noisy. Report both truths; gate on any_threat.
"""
import argparse
import collections
import csv
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import chess
import chess.engine

import vocabulary as vocab

try:
    import blunder_tutor_voter
except Exception:  # pragma: no cover - optional voter
    blunder_tutor_voter = None

WIN_CP = 200  # retained for output schema; truth is swing-based
VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3,
         chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}
MIN_SWING = 2
SWING_PLIES = 5


def threat_truth(board, solver, engine, depth):
    """(any_threat, same_threat, threat_pv_uci) or None if in check."""
    if board.is_check():
        return None
    # Flip the turn via FEN (clearing en passant) rather than pushing
    # a null move: same position, no UCI history warning.
    parts = board.fen().split()
    parts[1] = "b" if parts[1] == "w" else "w"
    parts[3] = "-"
    null_board = chess.Board(" ".join(parts))
    info = engine.analyse(null_board, chess.engine.Limit(depth=depth))
    pv = info.get("pv") or []
    mate = info["score"].relative.mate()  # opponent to move
    # Net material the opponent gains along the PV (capture values,
    # promotion counted), first SWING_PLIES plies.
    probe, swing = null_board.copy(), 0
    for move in pv[:SWING_PLIES]:
        if move not in probe.legal_moves:
            break
        taken = probe.piece_at(move.to_square)
        gain = VALUE[taken.piece_type] if taken else (
            1 if probe.is_en_passant(move) else 0)
        if move.promotion:
            gain += VALUE[move.promotion] - 1
        swing += gain if probe.turn == null_board.turn else -gain
        probe.push(move)
    any_threat = (mate is not None and mate > 0) or swing >= MIN_SWING
    same_threat = bool(any_threat and pv and pv[0] == solver)
    return any_threat, same_threat, [m.uci() for m in pv]


def validate(path, engine_path, limit=2000, stride=50, depth=12):
    import zstandard
    stats = collections.defaultdict(
        lambda: {"tp": 0, "fp": 0, "fn": 0, "tn": 0})
    seen = sampled = skipped = in_check = 0
    truth_counts = collections.Counter()
    with chess.engine.SimpleEngine.popen_uci(engine_path) as engine:
        with open(path, "rb") as fh:
            reader = csv.DictReader(io.TextIOWrapper(
                zstandard.ZstdDecompressor().stream_reader(fh)))
            for row in reader:
                seen += 1
                if seen % stride:
                    continue
                if sampled >= limit:
                    break
                moves = row["Moves"].split()
                if len(moves) < 2:
                    skipped += 1
                    continue
                try:
                    board = chess.Board(row["FEN"])
                    blunder = chess.Move.from_uci(moves[0])
                    solver = chess.Move.from_uci(moves[1])
                    if blunder not in board.legal_moves:
                        skipped += 1
                        continue
                    probe = board.copy()
                    probe.push(blunder)
                    if solver not in probe.legal_moves:
                        skipped += 1
                        continue
                    truth = threat_truth(board, solver, engine, depth)
                    if truth is None:
                        in_check += 1
                        continue
                    any_threat, same_threat, threat_pv = truth
                    fired = {}
                    # Tagger directly, with the engine threat line.
                    from chess_coach.motifs import tag_move
                    tags = list(tag_move(board.copy(), blunder, None, [],
                                         moves[1:], threat_pv, None))
                    fired["upstream:ignored_threat"] = (
                        "ignored_threat" in tags)
                    if (blunder_tutor_voter is not None
                            and blunder_tutor_voter._GENERATE):
                        bt = blunder_tutor_voter.vote(
                            board.fen(), blunder.uci(), None, 300, None,
                            moves[1:])
                        concepts, _ = vocab.blunder_tutor_canonical(bt)
                        fired["blunder_tutor:ignored_threat"] = (
                            "ignored_threat" in concepts)
                except Exception:
                    skipped += 1
                    continue
                sampled += 1
                truth_counts["any_threat"] += any_threat
                truth_counts["same_threat"] += same_threat
                for name, did_fire in fired.items():
                    for label, is_true in (("any", any_threat),
                                           ("same", same_threat)):
                        s = stats[f"{name}[{label}]"]
                        if did_fire and is_true:
                            s["tp"] += 1
                        elif did_fire:
                            s["fp"] += 1
                        elif is_true:
                            s["fn"] += 1
                        else:
                            s["tn"] += 1
    detectors = {}
    for name, s in sorted(stats.items()):
        prec = s["tp"] / (s["tp"] + s["fp"]) if s["tp"] + s["fp"] else None
        rec = s["tp"] / (s["tp"] + s["fn"]) if s["tp"] + s["fn"] else None
        detectors[name] = {
            **s,
            "precision": round(prec, 3) if prec is not None else None,
            "recall_coverage": round(rec, 3) if rec is not None else None,
        }
    return {
        "corpus": path, "rows_scanned": seen, "sampled": sampled,
        "skipped": skipped, "in_check_no_null": in_check,
        "stride": stride, "engine_depth": depth, "win_cp": WIN_CP,
        "truth_counts": dict(truth_counts),
        "detectors": detectors,
        "caveats": [
            "Ground truth is a Stockfish definition (null-move PV gains "
            ">=2 pawns net or mates), not a human label.",
            "Upstream receives the engine threat PV as input, as in "
            "real games: its score measures swing-rule vs engine "
            "consistency, partly by construction.",
            "Blunder Tutor emits one blunder key by priority; hanging/"
            "exposed keys can mask ignored threats, so its recall "
            "here is a lower bound for the underlying rule.",
            "Puzzle blunders are selected for a tactic existing; "
            "threat base rates do not transfer to ordinary games.",
        ],
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("corpus")
    ap.add_argument("--engine", required=True)
    ap.add_argument("--limit", type=int, default=2000)
    ap.add_argument("--stride", type=int, default=50)
    ap.add_argument("--depth", type=int, default=12)
    args = ap.parse_args()
    print(json.dumps(validate(args.corpus, args.engine, args.limit,
                              args.stride, args.depth), indent=1))
