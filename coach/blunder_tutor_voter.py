"""Adapter: Blunder Tutor explanation engine as ensemble voter.

Runs the AGPL project as an external library from its own checkout
(CHESS_BLUNDER_TUTOR_DIR), never copied into this package.
"""
from __future__ import annotations

import builtins
import os
import sys


def _load():
    path = os.environ.get("CHESS_BLUNDER_TUTOR_DIR")
    if not path or not os.path.isdir(path):
        return None
    if path not in sys.path:
        sys.path.insert(0, path)
    if not hasattr(builtins, "frozendict"):
        class frozendict(dict):
            def __setitem__(self, k, v):
                raise TypeError("immutable")
        builtins.frozendict = frozendict
    try:
        from blunder_tutor.analysis.explanation import generate_explanation
        return generate_explanation
    except Exception:
        return None


_GENERATE = _load()


def _pv_to_san(fen, pv, played_uci=None):
    """Convert a UCI principal variation to SAN.

    Blunder Tutor's explanation engine parses PVs with parse_san /
    push_san. python-chess currently accepts UCI there as a fallback,
    but that is undocumented leniency: convert explicitly so a
    python-chess or upstream tightening cannot silently turn every
    refutation into a truncated line. best_pv starts at `fen`;
    refutation_pv starts after the played move. A PV that does not
    replay as UCI is passed through unchanged (it may already be SAN).
    """
    if not pv:
        return None
    try:
        import chess
        board = chess.Board(fen)
        if played_uci:
            board.push_uci(played_uci)
        san = []
        for uci in pv:
            move = chess.Move.from_uci(uci)
            if move not in board.legal_moves:
                return list(pv)
            san.append(board.san(move))
            board.push(move)
        return san
    except Exception:
        return list(pv)


def vote(fen, played_uci, best_uci, cp_loss, best_pv, refutation_pv):
    """Return explanation keys or None if voter unavailable/silent."""
    if _GENERATE is None:
        return None
    try:
        e = _GENERATE(fen, played_uci, best_uci, int(cp_loss or 0),
                      _pv_to_san(fen, best_pv),
                      _pv_to_san(fen, refutation_pv, played_uci))
    except Exception:
        return None
    out = {}
    if e.blunder:
        out["blunder_key"] = e.blunder.key
        out["blunder_params"] = dict(e.blunder.params)
    if e.best_move:
        out["best_key"] = e.best_move.key
        out["best_params"] = dict(e.best_move.params)
    return out or None
