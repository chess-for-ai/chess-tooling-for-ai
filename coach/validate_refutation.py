#!/usr/bin/env python3
"""Engine-labelled validation of Blunder Tutor refutation keys.

Three blunder keys have no Lichess theme: exposed_piece, bad_capture
and refuted_material. Truth here is one Stockfish analysis of the
position after the blunder (opponent to move, depth 12), on the same
stride sample as validate_puzzles.py / validate_threat.py:

  exposed_piece   static rule: the blunder newly left a piece (not
                  the moved piece) capturable. It names the square,
                  so truth is exact: the engine PV captures on that
                  square within its first 5 plies and the opponent
                  nets >= 1 pawn relative to before the blunder.
                  The detector consumes no engine line: independent.
  bad_capture     static rule: captured with a more valuable piece
                  and a recapture exists. Truth: the engine's first
                  PV move is that recapture and the opponent nets
                  >= 1 pawn relative to before the blunder.
                  Also engine-free: independent.
  refuted_material  arithmetic on the refutation PV it is fed
                  (here the puzzle solution; in real games the
                  stored engine PV). Truth: engine PV nets the
                  opponent >= 1 pawn relative to before the blunder
                  (or mates). Reported, but NOT gated into
                  vocabulary.MEASURED: in deployment the detector
                  restates the same engine line the truth is read
                  from, so a high score would be definitional --
                  the upstream ignored_threat trap from
                  validate_threat.py.

Recall caveat: Blunder Tutor emits one blunder key by priority
(missed_mate > hanging > exposed > ignored_threat > bad_capture >
refuted > cp_loss), so higher keys mask lower ones and recall is a
lower bound for the underlying rule, worst for refuted_material.
Precision is the gating number, as elsewhere.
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

try:
    import blunder_tutor_voter
except Exception:  # pragma: no cover - optional voter
    blunder_tutor_voter = None

VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3,
         chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}
PV_PLIES = 5
MIN_NET = 1


def captured_value(board: chess.Board, move: chess.Move) -> int:
    if board.is_en_passant(move):
        return 1
    taken = board.piece_at(move.to_square)
    return VALUE[taken.piece_type] if taken else 0


def refutation_truths(board: chess.Board, blunder: chess.Move,
                      pv: list[chess.Move], mate: int | None) -> dict:
    """Truths from the engine PV after the blunder.

    board is before the blunder; pv starts with the opponent's reply.
    Net is relative to before the blunder, so a blunder that captured
    a piece must lose more than it took to count as refuted.
    """
    after = board.copy()
    after.push(blunder)
    opponent = after.turn
    probe, net = after.copy(), -captured_value(board, blunder)
    opp_capture_squares = []
    for move in pv[:PV_PLIES]:
        if move not in probe.legal_moves:
            break
        gain = captured_value(probe, move)
        if move.promotion:
            gain += VALUE[move.promotion] - 1
        if probe.turn == opponent:
            net += gain
            if gain:
                opp_capture_squares.append(move.to_square)
        else:
            net -= gain
        probe.push(move)
    material = net >= MIN_NET or (mate is not None and mate > 0)
    return {
        "net_gain": net,
        "material_refuted": material,
        "opp_capture_squares": opp_capture_squares,
        "first_reply": pv[0] if pv else None,
        # Exact-square truth is filled in per detector below.
        "captures_square": lambda sq: bool(
            material and sq in opp_capture_squares),
        "recaptures": bool(material and pv
                           and pv[0].to_square == blunder.to_square
                           and captured_value(after, pv[0])),
    }


def validate(path, engine_path, limit=2000, stride=50, depth=12):
    import zstandard
    stats = collections.defaultdict(
        lambda: {"tp": 0, "fp": 0, "fn": 0, "tn": 0})
    key_counts = collections.Counter()
    truth_counts = collections.Counter()
    seen = sampled = skipped = 0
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
                    if blunder not in board.legal_moves:
                        skipped += 1
                        continue
                    after = board.copy()
                    after.push(blunder)
                    info = engine.analyse(
                        after, chess.engine.Limit(depth=depth))
                    pv = info.get("pv") or []
                    mate = info["score"].relative.mate()
                    truth = refutation_truths(board, blunder, pv, mate)
                    bt = None
                    if (blunder_tutor_voter is not None
                            and blunder_tutor_voter._GENERATE):
                        bt = blunder_tutor_voter.vote(
                            board.fen(), blunder.uci(), None, 300,
                            None, moves[1:])
                except Exception:
                    skipped += 1
                    continue
                sampled += 1
                key = ((bt or {}).get("blunder_key", "silent")
                       .rsplit(".", 1)[-1])
                key_counts[key] += 1
                params = (bt or {}).get("blunder_params") or {}
                exposed_sq = params.get("square")
                fired = {
                    "exposed_piece": key == "exposed_piece",
                    "bad_capture": key == "bad_capture",
                    "refuted_material": key == "refuted_material",
                }
                is_true = {
                    # Detector names the square; score that square.
                    # For recall, truth is the engine taking any
                    # non-moved piece: a masked exposed piece still
                    # counts as a miss for the emitted key.
                    "exposed_piece": (
                        truth["captures_square"](
                            chess.parse_square(exposed_sq))
                        if fired["exposed_piece"] and exposed_sq
                        else bool(truth["material_refuted"] and any(
                            sq != blunder.to_square
                            for sq in truth["opp_capture_squares"]))),
                    "bad_capture": truth["recaptures"],
                    "refuted_material": truth["material_refuted"],
                }
                for name in fired:
                    truth_counts[name] += is_true[name]
                    s = stats[f"blunder_tutor:{name}"]
                    if fired[name] and is_true[name]:
                        s["tp"] += 1
                    elif fired[name]:
                        s["fp"] += 1
                    elif is_true[name]:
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
        "skipped": skipped, "stride": stride, "engine_depth": depth,
        "truth_counts": dict(truth_counts),
        "blunder_tutor_key_counts": dict(key_counts.most_common()),
        "detectors": detectors,
        "caveats": [
            "Ground truth is a Stockfish definition (PV nets the "
            "opponent >=1 pawn relative to before the blunder over "
            "5 plies, or mates), not a human label; depth-12 lines "
            "near the boundary are noisy.",
            "exposed_piece/bad_capture are static rules consuming no "
            "engine line, so their scores are independent evidence. "
            "refuted_material restates the refutation PV it is fed "
            "(solution here, stored engine PV in games): reported "
            "for information, deliberately not precision-gated.",
            "One blunder key by priority: higher keys mask lower "
            "ones, so recall is a lower bound for the underlying "
            "rule, worst for refuted_material.",
            "Puzzle blunders are selected for a tactic existing; "
            "base rates do not transfer to ordinary games.",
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
