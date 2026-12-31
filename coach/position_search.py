#!/usr/bin/env python3
"""Position search: test a coaching hunch against the player's
own analysed moves.

Aggregate reports answer the questions they were built for. A coach
with a new hunch -- "do I collapse when winning as Black in the
endgame on low clock?" -- needs to filter positions directly and see
both the matches and the denominator they came from. This module
searches ALL analysed moves by the player (not only costly ones, so
rates have a denominator), applies the caller's filters, and returns
the matching positions with played/best moves, best line, clock and
game link, plus how many moves were searched and matched.

Evidence only: no label, cause or advice is attached. Win chances are
from the mover's point of view, as stored by upstream my_moves.
Read-only: the caller passes a read-only connection.
"""

from __future__ import annotations

import sqlite3

import chess

VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3,
          chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}
PIECE_NAMES = {"pawn", "knight", "bishop", "rook", "queen", "king"}
PHASES = {"opening", "middlegame", "endgame"}


def _material_diff(board: chess.Board, color: chess.Color) -> int:
    """Mover material minus opponent material, in pawn units."""
    total = 0
    for pc in board.piece_map().values():
        total += VALUES[pc.piece_type] if pc.color == color else -VALUES[pc.piece_type]
    return total


def _best_line_san(board: chess.Board, pv_uci: list[str], limit: int = 6) -> list[str]:
    out, b = [], board.copy()
    for uci in pv_uci[:limit]:
        try:
            move = chess.Move.from_uci(uci)
            out.append(b.san(move))
            b.push(move)
        except Exception:
            break
    return out


def search_moves(moves: list[dict], pv_before: dict | None = None, *,
                 color: str | None = None, phase: str | None = None,
                 opening_contains: str | None = None,
                 piece_moved: str | None = None,
                 min_wp_before: float | None = None,
                 max_wp_before: float | None = None,
                 min_wp_after: float | None = None,
                 max_wp_after: float | None = None,
                 min_wp_loss: float | None = None,
                 max_clock_seconds: float | None = None,
                 min_clock_seconds: float | None = None,
                 max_time_spent_seconds: float | None = None,
                 min_material_diff: int | None = None,
                 max_material_diff: int | None = None,
                 outcome: str | None = None,
                 sort: str = "wp_loss", limit: int = 20) -> dict:
    """Filter move dicts (upstream my_moves shape). Pure; unit-testable.

    Unknown values never match a filter that needs them (e.g. a move
    with no clock does not match max_clock_seconds) and are counted in
    excluded_unknown so a silent denominator shrink is visible.
    """
    if phase is not None and phase not in PHASES:
        raise ValueError(f"phase must be one of {sorted(PHASES)}")
    if piece_moved is not None and piece_moved.lower() not in PIECE_NAMES:
        raise ValueError(f"piece_moved must be one of {sorted(PIECE_NAMES)}")
    if color is not None and color not in {"white", "black"}:
        raise ValueError("color must be white or black")
    if outcome is not None and outcome not in {"W", "D", "L"}:
        raise ValueError("outcome must be W, D or L")
    if sort not in {"wp_loss", "recent", "clock"}:
        raise ValueError("sort must be wp_loss, recent or clock")
    pv_before = pv_before or {}

    matches, excluded_unknown = [], 0
    for m in moves:
        board = chess.Board(m["fen"])
        mover = chess.WHITE if m["color"] == "white" else chess.BLACK
        played = chess.Move.from_uci(m["uci"]) if m.get("uci") else None
        piece = board.piece_at(played.from_square) if played else None
        facts = {
            "color": m["color"], "phase": m.get("phase"),
            "opening": m.get("opening"), "outcome": m.get("outcome"),
            "piece_moved": chess.piece_name(piece.piece_type) if piece else None,
            "wp_before": m.get("wp_before"), "wp_after": m.get("wp_after"),
            "wp_loss": m.get("wp_loss"), "clock_before": m.get("clock_before"),
            "time_spent": m.get("time_spent"),
            "material_diff": _material_diff(board, mover),
        }
        checks = [
            (color, facts["color"], lambda v, f: f == v),
            (phase, facts["phase"], lambda v, f: f == v),
            (opening_contains, facts["opening"],
             lambda v, f: v.lower() in f.lower()),
            (piece_moved.lower() if piece_moved else None,
             facts["piece_moved"], lambda v, f: f == v),
            (outcome, facts["outcome"], lambda v, f: f == v),
            (min_wp_before, facts["wp_before"], lambda v, f: f >= v),
            (max_wp_before, facts["wp_before"], lambda v, f: f <= v),
            (min_wp_after, facts["wp_after"], lambda v, f: f >= v),
            (max_wp_after, facts["wp_after"], lambda v, f: f <= v),
            (min_wp_loss, facts["wp_loss"], lambda v, f: f >= v),
            (max_clock_seconds, facts["clock_before"], lambda v, f: f <= v),
            (min_clock_seconds, facts["clock_before"], lambda v, f: f >= v),
            (max_time_spent_seconds, facts["time_spent"], lambda v, f: f <= v),
            (min_material_diff, facts["material_diff"], lambda v, f: f >= v),
            (max_material_diff, facts["material_diff"], lambda v, f: f <= v),
        ]
        ok, unknown = True, False
        for wanted, fact, test in checks:
            if wanted is None:
                continue
            if fact is None:
                ok, unknown = False, True
                break
            if not test(wanted, fact):
                ok = False
                break
        if not ok:
            excluded_unknown += 1 if unknown else 0
            continue
        best_san = None
        if m.get("best_uci"):
            try:
                best_san = board.san(chess.Move.from_uci(m["best_uci"]))
            except Exception:
                best_san = None
        matches.append({
            "game_url": m["url"], "end_time": m.get("end_time"),
            "color": m["color"], "outcome": m.get("outcome"),
            "opening": m.get("opening"), "phase": m.get("phase"),
            "move_number": m.get("move_number"), "fen": m["fen"],
            "played_san": m.get("san"), "played_uci": m.get("uci"),
            "piece_moved": facts["piece_moved"],
            "best_san": best_san, "best_uci": m.get("best_uci"),
            "best_line_san": _best_line_san(
                board, pv_before.get((m["url"], m["ply"]), [])),
            "wp_before": round(m["wp_before"], 1) if m.get("wp_before") is not None else None,
            "wp_after": round(m["wp_after"], 1) if m.get("wp_after") is not None else None,
            "wp_loss": round(m["wp_loss"], 1) if m.get("wp_loss") is not None else None,
            "material_diff": facts["material_diff"],
            "clock_before_seconds": m.get("clock_before"),
            "time_spent_seconds": (round(m["time_spent"], 1)
                                   if m.get("time_spent") is not None else None),
            "lichess_analysis_url": "https://lichess.org/analysis/standard/"
                                    + m["fen"].replace(" ", "_"),
        })

    if sort == "wp_loss":
        matches.sort(key=lambda r: -(r["wp_loss"] or 0))
    elif sort == "recent":
        matches.sort(key=lambda r: -(r["end_time"] or 0))
    else:  # clock: lowest clock first, unknown last
        matches.sort(key=lambda r: (r["clock_before_seconds"] is None,
                                    r["clock_before_seconds"] or 0))
    return {
        "searched_moves": len(moves),
        "matched_moves": len(matches),
        "matched_games": len({r["game_url"] for r in matches}),
        "excluded_unknown_value": excluded_unknown,
        "returned": min(limit, len(matches)),
        "note": ("Denominator is searched_moves (all analysed moves by "
                 "the player in scope, not only costly ones). Matches "
                 "are positions, not a cause claim."),
        "positions": matches[:limit],
    }


def position_search(conn: sqlite3.Connection, username: str, *,
                    time_class: str = "rapid", last_n: int = 150,
                    limit: int = 20, **filters) -> dict:
    """DB entry point: load the player's moves + stored best lines."""
    from chess_coach.moves import my_moves

    moves = my_moves(conn, username, time_class=time_class, last_n=last_n)
    # Mate fields for allowed_mate detection (point 4: without this
    # position_search witnesses missed most allowed mates).
    from error_anatomy import attach_mate_fields
    attach_mate_fields(conn, moves)
    pv_before: dict[tuple[str, int], list[str]] = {}
    urls = {m["url"] for m in moves}
    if urls:
        marks = ",".join("?" * len(urls))
        for url, ply, pv in conn.execute(
                f"SELECT url, ply, pv FROM position_detail "
                f"WHERE pv IS NOT NULL AND url IN ({marks})", tuple(urls)):
            pv_before[(url, ply)] = pv.split()
    result = search_moves(moves, pv_before, limit=limit, **filters)
    # Witness statements for first six returned positions (same format).
    try:
        import json as _json
        from witnesses import canonical_for_move, witness_statement, INSTRUCTION
        from ensemble import chess_detect_themes
        by_key = {(m["url"], m["ply"]): m for m in moves}
        # positions lack ply; match by url+fen+uci
        by_pos = {(m["url"], m["fen"], m.get("uci")): m for m in moves}
        tags = {}
        pv_after = {}
        urls2 = {pos["game_url"] for pos in result["positions"][:6]}
        for u in urls2:
            for url_, ply_, t in conn.execute(
                    "SELECT url, ply, tags FROM move_motif WHERE url=?", (u,)):
                tags[(url_, ply_)] = _json.loads(t)
            for url_, ply_, pv in conn.execute(
                    "SELECT url, ply, pv FROM position_detail WHERE url=?", (u,)):
                pv_after[(url_, ply_)] = pv.split() if pv else []
        themes_by_url = {}
        for pos in result["positions"][:6]:
            m = by_pos.get((pos["game_url"], pos["fen"], pos.get("played_uci")))
            if not m:
                continue
            if m["url"] not in themes_by_url:
                row = conn.execute("SELECT pgn FROM games WHERE url=?",
                                   (m["url"],)).fetchone()
                themes_by_url[m["url"]] = chess_detect_themes(row[0]) if row else {}
            canonical, _o = canonical_for_move(
                m, tags.get((m["url"], m["ply"]), []),
                pv_before.get((m["url"], m["ply"]), []),
                pv_after.get((m["url"], m["ply"] + 1), []),
                ext_reply_themes=themes_by_url[m["url"]].get(m["ply"] + 1, []))
            pos["witness_statement"] = witness_statement(
                fen=pos["fen"], played_san=pos.get("played_san"),
                played_uci=pos.get("played_uci"), best_san=pos.get("best_san"),
                best_line_san=pos.get("best_line_san") or [],
                wp_before=pos.get("wp_before"), wp_after=pos.get("wp_after"),
                clock_seconds=pos.get("clock_before_seconds"),
                canonical=canonical, main_label=_o.get("primary"),
                not_run=tuple(_o.get("_not_run", ())),
                reply_uci=(pv_after.get((m["url"], m["ply"] + 1)) or [None])[0],
                move_number=pos.get("move_number"), color=pos.get("color"))
        result["witness_instruction"] = INSTRUCTION
    except Exception as exc:
        result["witness_error"] = f"{type(exc).__name__}: {exc}"
    result["scope"] = {"username": username, "time_class": time_class,
                       "last_n_games": last_n}
    result["filters"] = {k: v for k, v in filters.items() if v is not None}
    return result
