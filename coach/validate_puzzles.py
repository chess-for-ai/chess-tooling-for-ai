#!/usr/bin/env python3
"""Precision/coverage validation on the Lichess puzzle corpus.

Ground truth: Lichess Themes. A puzzle exists because the opponent's
first move (Moves[0]) allowed a tactic the solver then plays
(Moves[1]). We test each detector two ways, per canonical concept:

  recall/coverage  theme present -> detector fires
  precision        detector fires -> theme present

Caveats, stated in the output: Lichess themes are not exhaustive, so
precision is a lower bound; some detectors are narrower than the theme
(e.g. discovered check vs discovered attack), so recall is too.
Sampling is a fixed stride over the file (deterministic, spread across
the corpus), not the first N rows.

Detectors (engine-free):
  chess-detect themes on the solver's move (via a synthetic PGN)
  saulochess classifiers on the solver's / blunder move
  error_anatomy hanging/mate facts on the blunder move
  Blunder Tutor blunder key (best move unknown from a puzzle, so
  best_uci=None; refutation PV = the puzzle solution line, the
  analogue of the engine PV it gets in real games; cp_loss=300 as a
  puzzle blunder is by construction costly -- it only gates the
  generic cp_loss fallback key, which claims no concept)
  upstream chess-coach motif tagger (tag_move is pure geometry given
  PVs: blunder side gets pv_after=solution, best/threat unknown, so
  moved/left hanging + allowed fork/discovered/pin can fire but
  missed_*/ignored_threat cannot; missed side gets best=solver,
  pv_before=solution, pv_after empty, so missed_capture/check can
  fire. missed_mate is not scored: deriving it from a solution that
  ends in mate and scoring against the mate theme is tautological)
  error_anatomy.classify exact code path (synthetic wp 50->20, no
  clock, best unknown blunder-side; upstream tags passed as in the
  real ensemble, so its hanging label is the composite voter label)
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
import chess.pgn

import vocabulary as vocab
from ensemble import chess_detect_themes, saulochess_vote

try:
    import blunder_tutor_voter
except Exception:  # pragma: no cover - optional voter
    blunder_tutor_voter = None

try:
    from chess_coach.motifs import tag_move as _upstream_tag_move
except Exception:  # pragma: no cover - optional voter
    _upstream_tag_move = None

from error_anatomy import classify as _ours_classify


def _upstream_tags(board, played, best_uci, pv_before, pv_after):
    if _upstream_tag_move is None:
        return None
    return list(_upstream_tag_move(board.copy(), played, best_uci,
                                   pv_before, pv_after, None, None))


def _ours_vote(board, played, best_uci, tags, pv_before, pv_after):
    move = {
        "fen": board.fen(),
        "color": "white" if board.turn == chess.WHITE else "black",
        "uci": played.uci(), "best_uci": best_uci,
        "san": board.san(played), "wp_before": 50.0, "wp_after": 20.0,
        "wp_loss": 30.0, "phase": "middlegame", "kind": "blunder",
        "move_number": board.fullmove_number, "url": "puzzle",
        "outcome": "unknown",
    }
    return _ours_classify(move, tags or [], pv_before, pv_after)

# Missed-side concepts: replay the puzzle from the solver's seat.
# Best move = solution move, played move = a deterministic quiet
# alternative (first legal non-capture, non-check, sorted by UCI), so
# the "costly move" failed to play the tactic the themes name. This
# validates Blunder Tutor best-move keys and saulochess move_misses_*
# classifiers, which the blunder-side replay cannot reach. Caveat:
# the played alternative is synthetic, not a real player's choice;
# detectors that inspect only (position, best, played) are unaffected,
# but base rates are even less transferable than blunder-side ones.
MISSED_CONCEPTS = {
    "missed_fork": "fork",
    "missed_pin": "pin",          # skewer counted too, below
    "missed_capture": "hangingPiece",
    "missed_mate": "mate",
    # proxy only: pattern_discovered -> missed_check vs the broader
    # discoveredAttack theme; read precision/recall as indicative.
    "missed_check": "discoveredAttack",
}

# concept -> (lichess theme, detector name)
CONCEPTS = {
    "allowed_fork": "fork",
    "allowed_pin_skewer": "pin",       # skewer counted separately below
    "hanging_piece": "hangingPiece",
    "allowed_discovered": "discoveredAttack",
    "trapped_piece": "trappedPiece",
    "allowed_mate": "mate",
    "removing_defender": "deflection",
}


def solver_detectors(board: chess.Board, blunder: chess.Move,
                     solver: chess.Move,
                     solution: list[str] | None = None) -> dict[str, bool]:
    """Does each detector see the tactic, on the move that plays it?"""
    after_blunder = board.copy()
    after_blunder.push(blunder)
    out = {}
    # chess-detect over a 2-move synthetic game from the puzzle FEN.
    game = chess.pgn.Game()
    game.setup(board)
    node = game.add_variation(blunder)
    node.add_variation(solver)
    themes = chess_detect_themes(str(game)).get(1, [])
    cd, _ = vocab.chess_detect_canonical(themes)
    for concept in CONCEPTS:
        out[f"chess_detect:{concept}"] = concept in cd
    # saulochess, solver side: creates fork / pins / captures free.
    try:
        from saulochess import chess_review as saulo
        out["saulochess:allowed_fork"] = bool(
            saulo.move_creates_fork(after_blunder.copy(), solver))
        out["saulochess:allowed_pin_skewer"] = bool(
            saulo.move_pins_opponent(after_blunder.copy(), solver))
        out["saulochess:hanging_piece"] = bool(
            saulo.move_captures_free_piece(after_blunder.copy(), solver))
        out["saulochess:trapped_piece"] = bool(
            saulo.move_traps_opponents_piece(after_blunder.copy(),
                                             solver))
        out["saulochess:allowed_discovered"] = bool(
            saulo.move_is_discovered_check(after_blunder.copy(), solver))
    except Exception:
        pass
    # saulochess, blunder side: hangs a piece / allows a fork.
    fired = saulochess_vote(board.fen(), blunder.uci())
    out["saulochess_blunder:hanging_piece"] = (
        "move_hangs_piece" in fired)
    out["saulochess_blunder:allowed_fork"] = (
        "move_allows_fork" in fired)
    # ours, blunder side: mate in one allowed / loose piece left.
    after = after_blunder
    mating = any(after.is_checkmate() for _ in [0]) or any(
        (after.push(r), after.is_checkmate(), after.pop())[1]
        for r in after.legal_moves)
    out["ours:allowed_mate"] = bool(mating)
    mover = board.turn
    loose = any(pc.color == mover and pc.piece_type != chess.KING
                and pc.piece_type != chess.PAWN
                and after.attackers(not mover, sq)
                and not after.attackers(mover, sq)
                for sq, pc in after.piece_map().items())
    out["ours:hanging_piece"] = bool(loose)
    # upstream tagger, blunder side (best/threat unknown).
    tags = _upstream_tags(board, blunder, None, [], solution or
                          [solver.uci()])
    if tags is not None:
        concepts, _ = vocab.upstream_canonical(tags)
        for concept in CONCEPTS:
            out[f"upstream:{concept}"] = concept in concepts
    # ours, exact classify() path with those tags (composite voter).
    try:
        classified = _ours_vote(board, blunder, None, tags, [],
                                solution or [solver.uci()])
        concepts, _ = vocab.ours_canonical(classified)
        for concept in CONCEPTS:
            out[f"ours_classify:{concept}"] = concept in concepts
    except Exception:
        pass
    # Blunder Tutor, blunder side only: its canonical blunder concepts
    # vs the same themes. material_loss_refuted / exposed_piece /
    # ignored_threat / bad_capture have no Lichess theme here, so they
    # are counted in the key distribution, not scored as detectors.
    if blunder_tutor_voter is not None and blunder_tutor_voter._GENERATE:
        bt = blunder_tutor_voter.vote(
            board.fen(), blunder.uci(), None, 300, None,
            solution or [solver.uci()])
        concepts, _ = vocab.blunder_tutor_canonical(bt)
        for concept in CONCEPTS:
            out[f"blunder_tutor:{concept}"] = concept in concepts
        key = (bt or {}).get("blunder_key", "silent")
        out[f"blunder_tutor_key:{key.rsplit('.', 1)[-1]}"] = True
    return out


def missed_detectors(board: chess.Board, blunder: chess.Move,
                     solver: chess.Move,
                     solution: list[str]) -> dict[str, bool]:
    """Detectors on a synthetic missed tactic, from the solver's seat."""
    pos = board.copy()
    pos.push(blunder)               # solver to move, tactic available
    alternatives = [m for m in sorted(pos.legal_moves, key=lambda m: m.uci())
                    if m != solver and not pos.is_capture(m)
                    and not pos.gives_check(m)]
    if not alternatives:
        return {}
    played = alternatives[0]
    out = {}
    # upstream tagger, missed side (pv_after unknown -> empty, so its
    # allowed_*/hanging rules cannot fire; missed_capture/check can).
    tags = _upstream_tags(pos, played, solver.uci(), solution, [])
    if tags is not None:
        concepts, _ = vocab.upstream_canonical(tags)
        for concept in MISSED_CONCEPTS:
            out[f"upstream_missed:{concept}"] = concept in concepts
    # ours, exact classify() path from the solver's seat.
    try:
        classified = _ours_vote(pos, played, solver.uci(), tags,
                                solution, [])
        concepts, _ = vocab.ours_canonical(classified)
        for concept in MISSED_CONCEPTS:
            out[f"ours_classify_missed:{concept}"] = concept in concepts
    except Exception:
        pass
    # saulochess missed-* classifiers on the played alternative.
    fired = saulochess_vote(pos.fen(), played.uci())
    saulo, _ = vocab.saulochess_canonical(fired)
    for concept in MISSED_CONCEPTS:
        out[f"saulochess_missed:{concept}"] = concept in saulo
    # Blunder Tutor with the real best move and its PV (solution line).
    if blunder_tutor_voter is not None and blunder_tutor_voter._GENERATE:
        bt = blunder_tutor_voter.vote(
            pos.fen(), played.uci(), solver.uci(), 300, solution, None)
        concepts, _ = vocab.blunder_tutor_canonical(bt)
        for concept in MISSED_CONCEPTS:
            out[f"blunder_tutor_best:{concept}"] = concept in concepts
        for key_name in ("best_key", "blunder_key"):
            key = (bt or {}).get(key_name, "silent")
            out[f"blunder_tutor_missed_{key_name}:"
                f"{key.rsplit('.', 1)[-1]}"] = True
    return out


def validate(path: str, limit: int = 2000, stride: int = 50) -> dict:
    import zstandard
    stats = collections.defaultdict(
        lambda: {"tp": 0, "fp": 0, "fn": 0, "tn": 0})
    theme_counts = collections.Counter()
    bt_key_counts = collections.Counter()
    seen = sampled = skipped = 0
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
                fired = solver_detectors(board, blunder, solver,
                                         moves[1:])
                fired.update(missed_detectors(board, blunder, solver,
                                              moves[1:]))
            except Exception:
                skipped += 1
                continue
            sampled += 1
            themes = set(row["Themes"].split())
            theme_counts.update(themes)
            truth = {c: (t in themes or (c in ("allowed_pin_skewer",
                                               "missed_pin")
                                         and "skewer" in themes))
                     for c, t in {**CONCEPTS, **MISSED_CONCEPTS}.items()}
            for name, did_fire in fired.items():
                if "_key:" in name:
                    if did_fire:
                        bt_key_counts[name] += 1
                    continue
                concept = name.split(":", 1)[1]
                if concept not in truth:
                    continue
                s = stats[name]
                if did_fire and truth[concept]:
                    s["tp"] += 1
                elif did_fire:
                    s["fp"] += 1
                elif truth[concept]:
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
        "skipped": skipped, "stride": stride,
        "theme_counts_in_sample": dict(theme_counts.most_common(15)),
        "blunder_tutor_available": bool(
            blunder_tutor_voter and blunder_tutor_voter._GENERATE),
        "blunder_tutor_key_counts": dict(bt_key_counts.most_common()),
        "detectors": detectors,
        "caveats": [
            "Lichess themes are not exhaustive: precision is a lower "
            "bound, a 'false positive' may be a real unlabelled tactic.",
            "Some detectors are narrower than the theme (discovered "
            "check vs discovered attack; mate-in-1 vs mate): recall "
            "is a lower bound for those.",
            "Puzzle positions are selected for a tactic existing; "
            "base rates here do not transfer to ordinary games.",
            "Missed-side detectors use a synthetic quiet alternative "
            "as the played move; missed_check is scored against the "
            "broader discoveredAttack theme as a proxy.",
            "Upstream/ours detectors get puzzle-derived PVs, not "
            "engine PVs, and unknown best/threat lines where noted; "
            "upstream missed_mate/ignored_threat are unscored here.",
        ],
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("corpus")
    ap.add_argument("--limit", type=int, default=2000)
    ap.add_argument("--stride", type=int, default=50)
    args = ap.parse_args()
    print(json.dumps(validate(args.corpus, args.limit, args.stride),
                     indent=1))
