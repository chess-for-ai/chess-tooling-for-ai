#!/usr/bin/env python3
"""Live engine: answer "what about Nb4?".

Stored analysis cannot evaluate a move nobody played. This module
runs Stockfish as a SEPARATE PROCESS (evidence.py runs it
via `python3 live_engine.py --json`, payload on stdin, result on
stdout), so evidence.py itself never runs an engine and the
database stays read-only -- this module never opens it at all.

Hard caps, enforced here regardless of what the caller asks for:
- total engine time per request <= CHESS_COACH_ENGINE_MAX_MS
  (default 5000 ms), shared across the main line and candidates;
- depth <= 24, multipv <= 5, candidate moves <= 10.
evidence.py also kills this process if it overruns.

Usage (JSON mode):
  echo '{"fen": "...", "candidate_moves": ["Nb4"], "time_ms": 2000}' \
      | python3 live_engine.py --json
"""

from __future__ import annotations

import json
import math
import os
import shutil
import sys
import time

import chess
import chess.engine

MAX_DEPTH = 24
MAX_MULTIPV = 5
MAX_CANDIDATES = 10


def engine_max_ms() -> int:
    try:
        return max(100, min(30000,
                            int(os.environ.get(
                                "CHESS_COACH_ENGINE_MAX_MS", "5000"))))
    except ValueError:
        return 5000


def stockfish_path() -> str | None:
    configured = os.environ.get("CHESS_COACH_STOCKFISH", "").strip()
    if configured:
        return configured if os.path.exists(configured) else None
    return shutil.which("stockfish")


def _wp(cp: int | None, mate: int | None) -> float | None:
    """Win chance % for the side the score is quoted for."""
    if mate is not None:
        return 100.0 if mate > 0 else 0.0
    if cp is None:
        return None
    return round(50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1), 1)


def _line_san(board: chess.Board, pv, limit: int = 10) -> list[str]:
    out, b = [], board.copy()
    for move in (pv or [])[:limit]:
        try:
            out.append(b.san(move))
            b.push(move)
        except Exception:
            break
    return out


def _score_fields(board: chess.Board, info: dict) -> dict:
    score = info["score"]
    stm = score.relative
    white = score.white()
    return {
        "cp_side_to_move": stm.score(),
        "mate_side_to_move": stm.mate(),
        "cp_white": white.score(),
        "mate_white": white.mate(),
        "wp_side_to_move": _wp(stm.score(), stm.mate()),
        "depth": info.get("depth"),
        "best_line_san": _line_san(board, info.get("pv")),
    }


def analyse_position(fen: str, candidate_moves: list[str] | None = None,
                     time_ms: int = 2000, depth: int = 18,
                     multipv: int = 3) -> dict:
    """Evaluate a position and, optionally, candidate moves (SAN or
    UCI) the coach is asking about. Raises ValueError on bad input,
    RuntimeError if no engine is available."""
    try:
        board = chess.Board(fen)
    except Exception as exc:
        raise ValueError(f"invalid FEN: {exc}") from exc
    if board.is_game_over():
        raise ValueError("position is already game over")
    candidates = list(candidate_moves or [])[:MAX_CANDIDATES]
    parsed = []
    for text in candidates:
        move = None
        for parser in (board.parse_san, chess.Move.from_uci):
            try:
                move = parser(text.strip())
                break
            except Exception:
                continue
        if move is None or move not in board.legal_moves:
            raise ValueError(f"illegal candidate move: {text!r}")
        parsed.append((text, move))

    path = stockfish_path()
    if not path:
        raise RuntimeError(
            "Stockfish not found: set CHESS_COACH_STOCKFISH to the "
            "engine binary path")
    budget_ms = max(100, min(int(time_ms), engine_max_ms()))
    depth = max(1, min(int(depth), MAX_DEPTH))
    multipv = max(1, min(int(multipv), MAX_MULTIPV))
    # Split the budget: half for the position, half shared by
    # candidates, so total engine time stays inside the cap.
    main_ms = budget_ms // 2 if parsed else budget_ms
    cand_ms = (budget_ms - main_ms) // len(parsed) if parsed else 0

    started = time.monotonic()
    engine = chess.engine.SimpleEngine.popen_uci(path)
    try:
        infos = engine.analyse(
            board, chess.engine.Limit(time=main_ms / 1000, depth=depth),
            multipv=multipv)
        if isinstance(infos, dict):
            infos = [infos]
        lines = []
        for info in infos:
            fields = _score_fields(board, info)
            pv = info.get("pv") or []
            fields["best_move_san"] = board.san(pv[0]) if pv else None
            fields["best_move_uci"] = pv[0].uci() if pv else None
            lines.append(fields)
        candidate_results = []
        for text, move in parsed:
            san = board.san(move)
            after = board.copy()
            after.push(move)
            if after.is_game_over():
                candidate_results.append({
                    "move": text, "san": san, "uci": move.uci(),
                    "game_over": after.result(),
                    "wp_for_mover": (100.0 if after.is_checkmate()
                                     else 50.0),
                })
                continue
            info = engine.analyse(
                after,
                chess.engine.Limit(time=max(cand_ms, 50) / 1000,
                                   depth=depth))
            fields = _score_fields(after, info)
            # Quote candidate scores for the player who made the move.
            cp = fields["cp_side_to_move"]
            mate = fields["mate_side_to_move"]
            candidate_results.append({
                "move": text, "san": san, "uci": move.uci(),
                "cp_for_mover": -cp if cp is not None else None,
                "mate_for_mover": -mate if mate is not None else None,
                "wp_for_mover": _wp(-cp if cp is not None else None,
                                    -mate if mate is not None else None),
                "opponent_best_line_san": fields["best_line_san"],
                "depth": fields["depth"],
            })
    finally:
        try:
            engine.quit()
        except Exception:
            engine.close()
    return {
        "fen": board.fen(),
        "side_to_move": "white" if board.turn == chess.WHITE else "black",
        "lines": lines,
        "candidates": candidate_results,
        "engine_time_budget_ms": budget_ms,
        "elapsed_ms": round((time.monotonic() - started) * 1000),
        "note": ("Live engine output, time-capped; scores are "
                 "centipawns from the stated point of view. The "
                 "database was not opened or written."),
    }


def main() -> int:
    if "--json" not in sys.argv:
        print(__doc__)
        return 2
    payload = json.load(sys.stdin)
    try:
        result = analyse_position(
            payload["fen"], payload.get("candidate_moves"),
            time_ms=payload.get("time_ms", 2000),
            depth=payload.get("depth", 18),
            multipv=payload.get("multipv", 3))
    except (ValueError, RuntimeError, KeyError) as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
