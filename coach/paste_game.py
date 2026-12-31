#!/usr/bin/env python3
"""Paste-a-game: analyse a PGN now, no publishing delay.

Chess.com's public endpoints refresh at most every 12 hours, so
"where did that game turn?" cannot wait for the sync. The coach
pastes the PGN, this module analyses it immediately with Stockfish
in a separate process (evidence.py runs `python3 paste_game.py
--json`), and returns a default reply (`reply_text`, built by
`format_reply`) with exactly six sections: 1 game facts, 2 opening,
3 whole game on one line (White win chance + clock per move),
4 critical moments for both players (up to six), 5 phase/time
summary, 6 conversion -- plus the structured fields behind them.

Nothing is stored: the database is never opened, let alone
written. When the game later arrives via sync it is analysed
again through the normal pipeline; this is a preview, labelled
as such.

Caps: PGN <= 200 KB, <= 300 plies, depth <= 18,
<= 500 ms per position, total wall clock <= CHESS_COACH_PASTE_MAX_SECONDS
(default 90). If the total cap is hit, analysis stops and the
result is marked partial with plies_analysed stated.
"""

from __future__ import annotations

import io
import json
import math
import os
import re
import sys
import time

import chess
import chess.pgn

MAX_PGN_BYTES = 200_000
MAX_PLIES = 300
MAX_DEPTH = 18
MAX_MS_PER_POSITION = 500
COSTLY_WP_LOSS = 10.0
BLUNDER_WP_LOSS = 15.0
_CLK = re.compile(r"\[%clk\s+(\d+):(\d+):(\d+(?:\.\d+)?)\]")


def _wp(cp: int | None, mate: int | None,
        board: chess.Board | None = None) -> float:
    # "Mate in 0" does not say who was mated: on a checkmated
    # board the side to move has lost, so use board.turn.
    # (mate == 0 from Stockfish on the final position previously
    # scored a White mating move 100% -> 0%, a phantom blunder.)
    if board is not None and board.is_checkmate():
        return 0.0 if board.turn == chess.WHITE else 100.0
    if board is not None and board.is_stalemate():
        return 50.0
    if mate is not None:
        return 100.0 if mate > 0 else 0.0
    if cp is None:
        return 50.0
    return round(50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1), 1)


def _clock_seconds(comment: str) -> float | None:
    m = _CLK.search(comment or "")
    if not m:
        return None
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))

_PIECE_VALUES = ((chess.QUEEN, 9), (chess.ROOK, 5),
                 (chess.BISHOP, 3), (chess.KNIGHT, 3))


def phase_of(board: chess.Board) -> str:
    """Same definition as the synced pipeline (upstream phase_of):
    opening = first 10 full moves; endgame = non-pawn material
    <= 14; else middlegame."""
    if board.fullmove_number <= 10:
        return "opening"
    material = sum(len(board.pieces(pt, color)) * value
                   for pt, value in _PIECE_VALUES
                   for color in (chess.WHITE, chess.BLACK))
    return "endgame" if material <= 14 else "middlegame"


def _time_control(headers) -> tuple[str | None, float | None, float]:
    """(display, base_seconds, increment_seconds) from TimeControl."""
    raw = (headers.get("TimeControl") or "").strip()
    if not raw or raw in {"-", "?"}:
        return None, None, 0.0
    base, _, inc = raw.partition("+")
    try:
        return raw, float(base), float(inc) if inc else 0.0
    except ValueError:
        return raw, None, 0.0


def _opening(headers) -> tuple[str | None, str | None]:
    """(name, ECO code). Name from Opening header, else the
    ECOUrl slug de-hyphenated (Chess.com style)."""
    code = (headers.get("ECO") or "").strip() or None
    name = (headers.get("Opening") or "").strip() or None
    if not name:
        url = headers.get("ECOUrl") or ""
        slug = url.rstrip("/").rsplit("/", 1)[-1]
        slug = re.sub(r"-\d+\.\.\..*$", "", slug)
        if slug and slug.lower() not in {"openings", "opening"}:
            name = slug.replace("-", " ")
    return name, code


def _how_ended(game, board) -> str | None:
    term = (game.headers.get("Termination") or "").strip()
    if term:
        return term
    if board.is_checkmate():
        return "checkmate"
    if board.is_stalemate():
        return "stalemate"
    if board.is_insufficient_material():
        return "draw, insufficient material"
    if board.is_repetition(3):
        return "draw by repetition"
    return None


def parse_pgn(pgn: str):
    if len(pgn.encode("utf-8", "ignore")) > MAX_PGN_BYTES:
        raise ValueError("PGN too large (200 KB cap)")
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None:
        raise ValueError("could not parse PGN")
    moves = list(game.mainline())
    if not moves:
        raise ValueError("PGN contains no moves")
    if len(moves) > MAX_PLIES:
        raise ValueError(f"PGN too long ({len(moves)} plies, cap {MAX_PLIES})")
    return game, moves


def player_color(game, color: str | None, username: str | None):
    """(chess.Color, how decided). Explicit colour wins; else match
    the username against the White/Black headers; else White,
    stated as an assumption in the result."""
    if color:
        value = color.strip().lower()
        if value not in {"white", "black"}:
            raise ValueError("color must be white or black")
        return (chess.WHITE if value == "white" else chess.BLACK), "given"
    if username:
        for side, header in ((chess.WHITE, "White"), (chess.BLACK, "Black")):
            if game.headers.get(header, "").strip().lower() == username.lower():
                return side, "username matched PGN header"
    return chess.WHITE, "assumed White (no colour given, username not in headers)"


def analyse_pgn(pgn: str, color: str | None = None,
                username: str | None = None, depth: int = 14,
                time_ms_per_move: int = 200, analyser=None,
                max_seconds: float | None = None) -> dict:
    """Analyse a pasted game from the player's point of view.

    analyser(board) -> (cp_white, mate_white, pv_moves) is
    injectable for tests; by default a Stockfish subprocess (via
    live_engine.stockfish_path) is used for the whole game.
    """
    game, nodes = parse_pgn(pgn)
    side, decided = player_color(game, color, username)
    depth = max(1, min(int(depth), MAX_DEPTH))
    per_ms = max(10, min(int(time_ms_per_move), MAX_MS_PER_POSITION))
    if max_seconds is None:
        try:
            max_seconds = float(os.environ.get(
                "CHESS_COACH_PASTE_MAX_SECONDS", "90"))
        except ValueError:
            max_seconds = 90.0
    max_seconds = max(1.0, min(max_seconds, 300.0))

    engine = None
    if analyser is None:
        import chess.engine as _engine_mod
        from live_engine import stockfish_path
        path = stockfish_path()
        if not path:
            raise RuntimeError(
                "Stockfish not found: set CHESS_COACH_STOCKFISH")
        engine = _engine_mod.SimpleEngine.popen_uci(path)

        def analyser(board):  # noqa: F811
            info = engine.analyse(
                board,
                _engine_mod.Limit(time=per_ms / 1000, depth=depth))
            score = info["score"].white()
            return score.score(), score.mate(), info.get("pv") or []

    started = time.monotonic()
    board = game.board()
    positions = []  # (fen, wp_white, best_pv) before each ply + final
    partial = False
    try:
        for node in nodes:
            if time.monotonic() - started > max_seconds:
                partial = True
                break
            cp, mate, pv = analyser(board)
            positions.append((board.fen(), _wp(cp, mate, board), pv))
            board.push(node.move)
        else:
            cp, mate, pv = analyser(board)
            positions.append((board.fen(), _wp(cp, mate, board), pv))
    finally:
        if engine is not None:
            try:
                engine.quit()
            except Exception:
                engine.close()

    def wp_player(wp_white: float) -> float:
        return wp_white if side == chess.WHITE else round(100 - wp_white, 1)

    tc_display, base_seconds, increment = _time_control(game.headers)
    board = game.board()
    player_moves, curve, all_moves = [], [], []
    prev_clock = {chess.WHITE: base_seconds, chess.BLACK: base_seconds}
    for i, node in enumerate(nodes):
        if i + 1 >= len(positions):
            break
        fen, wp_w_before, pv = positions[i]
        _, wp_w_after, pv_after_moves = positions[i + 1]
        mover = board.turn
        san = board.san(node.move)
        phase = phase_of(board)
        clock_after = _clock_seconds(node.comment)
        spent = None
        if clock_after is not None and prev_clock[mover] is not None:
            spent = round(max(0.0, prev_clock[mover] + increment
                              - clock_after), 1)
        if clock_after is not None:
            prev_clock[mover] = clock_after
        before_m = wp_w_before if mover == chess.WHITE else round(100 - wp_w_before, 1)
        after_m = wp_w_after if mover == chess.WHITE else round(100 - wp_w_after, 1)
        loss = round(max(0.0, before_m - after_m), 1)
        best_line = []
        if pv:
            b = board.copy()
            for mv in pv[:6]:
                try:
                    best_line.append(b.san(mv))
                    b.push(mv)
                except Exception:
                    break
        move_rec = {
            "ply": i, "move_number": i // 2 + 1,
            "color": "white" if mover == chess.WHITE else "black",
            "is_player": mover == side, "phase": phase, "fen": fen,
            "played_san": san, "played_uci": node.move.uci(),
            "best_uci": pv[0].uci() if pv else None,
            "pv_before_uci": [m.uci() for m in pv[:6]],
            "pv_after_uci": [m.uci() for m in pv_after_moves[:6]],
            "best_san": best_line[0] if best_line else None,
            "best_line_san": best_line,
            "wp_white_before": wp_w_before, "wp_white_after": wp_w_after,
            "wp_before": before_m, "wp_after": after_m,
            "wp_loss": loss,
            "kind": ("blunder" if loss >= BLUNDER_WP_LOSS else
                     "mistake" if loss >= COSTLY_WP_LOSS else "ok"),
            "clock_after_seconds": clock_after,
            "time_spent_seconds": spent,
            "lichess_analysis_url":
                "https://lichess.org/analysis/standard/"
                + fen.replace(" ", "_"),
        }
        all_moves.append(move_rec)
        if mover == side:
            player_moves.append(move_rec)
            curve.append(before_m)
        board.push(node.move)

    costly = [m for m in player_moves if m["wp_loss"] >= COSTLY_WP_LOSS]
    turning = max(player_moves, key=lambda m: m["wp_loss"], default=None)
    critical = sorted(
        (m for m in all_moves if m["wp_loss"] >= COSTLY_WP_LOSS),
        key=lambda m: -m["wp_loss"])[:6]
    critical.sort(key=lambda m: m["ply"])
    # Witness statements (same format as get_game/position_search).
    try:
        from witnesses import canonical_for_move, witness_statement, INSTRUCTION
        from ensemble import chess_detect_themes
        themes = chess_detect_themes(pgn)
        for m in critical:
            # Full move dict for classify() (partial dicts KeyError phase)
            mv = {"fen": m["fen"], "uci": m["played_uci"],
                  "best_uci": m.get("best_uci"), "color": m["color"],
                  "san": m["played_san"], "phase": m["phase"],
                  "wp_loss": m["wp_loss"], "wp_before": m["wp_before"],
                  "wp_after": m["wp_after"],
                  "clock_before": (m["clock_after_seconds"]
                                   + (m["time_spent_seconds"] or 0)
                                   if m.get("clock_after_seconds") is not None
                                   else None),
                  "base_time": base_seconds,
                  "time_spent": m.get("time_spent_seconds"),
                  "kind": m["kind"], "move_number": m["move_number"],
                  "url": game.headers.get("Link") or game.headers.get("Site") or "pasted",
                  "outcome": None, "ply": m["ply"]}
            # upstream motif tags are not computed for pasted games:
            # tags=None => upstream witness says "not run", not silent.
            canonical, _o = canonical_for_move(
                mv, None, m.get("pv_before_uci") or [],
                m.get("pv_after_uci") or [],
                ext_reply_themes=themes.get(m["ply"] + 1, []))
            m["witness_statement"] = witness_statement(
                fen=m["fen"], played_san=m["played_san"],
                played_uci=m["played_uci"], best_san=m.get("best_san"),
                best_line_san=m.get("best_line_san") or [],
                wp_before=m["wp_before"], wp_after=m["wp_after"],
                clock_seconds=m.get("clock_after_seconds"),
                canonical=canonical, main_label=_o.get("primary"),
                not_run=tuple(_o.get("_not_run", ())),
                reply_uci=(m.get("pv_after_uci") or [None])[0],
                move_number=m["move_number"], color=m["color"])
        witness_instruction = INSTRUCTION
    except Exception as exc:
        witness_instruction = f"witnesses unavailable: {exc}"

    opening_name, eco = _opening(game.headers)
    opening_moves = [m for m in all_moves if m["phase"] == "opening"]
    opening_exit = None
    if opening_moves:
        last = opening_moves[-1]
        opening_exit = {
            "after_move": f"{last['move_number']}"
                          f"{'.' if last['color'] == 'white' else '...'}"
                          f"{last['played_san']}",
            "wp_white": last["wp_white_after"],
            "wp_player": wp_player(last["wp_white_after"]),
            "game_ended_in_opening": len(opening_moves) == len(all_moves),
        }

    phases = {}
    for phase in ("opening", "middlegame", "endgame"):
        rows = [m for m in player_moves if m["phase"] == phase]
        times = [m["time_spent_seconds"] for m in rows
                 if m["time_spent_seconds"] is not None]
        phases[phase] = {
            "moves": len(rows),
            "wp_lost": round(sum(m["wp_loss"] for m in rows), 1),
            "time_spent_seconds": round(sum(times), 1) if times else None,
            "moves_with_clock": len(times),
        }

    # Conversion: best player win chance over positions reached
    # (start + after each analysed ply), when first reached.
    best_wp, best_at = -1.0, "start"
    for i, (_, wp_w, _) in enumerate(positions):
        wp = wp_player(wp_w)
        if wp > best_wp:
            best_wp = wp
            if i == 0:
                best_at = "start"
            else:
                m = all_moves[i - 1] if i - 1 < len(all_moves) else None
                best_at = (f"after {m['move_number']}"
                           f"{'.' if m['color'] == 'white' else '...'}"
                           f"{m['played_san']}") if m else f"ply {i}"
    result = (game.headers.get("Result") or "*").strip()
    player_won = result == ("1-0" if side == chess.WHITE else "0-1")
    drawn = result == "1/2-1/2"
    if best_wp < 60:
        conversion_verdict = "never clearly winning"
    elif player_won:
        conversion_verdict = "held"
    elif drawn:
        conversion_verdict = "not held (drawn)"
    elif result == "*":
        conversion_verdict = "unfinished"
    else:
        conversion_verdict = "not held (lost)"

    final_board = game.end().board()
    link = (game.headers.get("Link") or "").strip() or None
    if not link:
        site = (game.headers.get("Site") or "").strip()
        link = site if site.startswith("http") else None
    facts = {
        "player_color": "white" if side == chess.WHITE else "black",
        "player_name": game.headers.get(
            "White" if side == chess.WHITE else "Black"),
        "opponent_name": game.headers.get(
            "Black" if side == chess.WHITE else "White"),
        "result": result,
        "how_ended": _how_ended(game, final_board),
        "white_rating": game.headers.get("WhiteElo"),
        "black_rating": game.headers.get("BlackElo"),
        "player_rating": game.headers.get(
            "WhiteElo" if side == chess.WHITE else "BlackElo"),
        "opponent_rating": game.headers.get(
            "BlackElo" if side == chess.WHITE else "WhiteElo"),
        "time_control": tc_display,
        "link": link,
    }
    out = {
        "headers": {k: game.headers.get(k) for k in
                    ("White", "Black", "Result", "Date", "Event",
                     "WhiteElo", "BlackElo", "TimeControl", "ECO",
                     "Opening", "Termination", "Link")
                    if game.headers.get(k)},
        "game_facts": facts,
        "opening": {"name": opening_name, "eco": eco,
                    "exit": opening_exit},
        "player_color": facts["player_color"],
        "player_color_decided_by": decided,
        "plies": len(nodes),
        "plies_analysed": min(len(nodes), max(0, len(positions) - 1)),
        "partial": partial,
        "depth": depth,
        "time_ms_per_position": per_ms,
        "elapsed_seconds": round(time.monotonic() - started, 1),
        "moves": all_moves,
        "player_moves": player_moves,
        "critical_moments": critical,
        "witness_instruction": witness_instruction,
        "phase_summary": phases,
        "conversion": {"best_wp_player": best_wp, "reached": best_at,
                       "verdict": conversion_verdict,
                       "result": result},
        "costly_moves": len(costly),
        "blunders": sum(1 for m in player_moves
                        if m["wp_loss"] >= BLUNDER_WP_LOSS),
        "turning_point": turning,
        "wp_curve_player": curve,
        "note": ("Preview analysis of a pasted PGN; nothing was "
                 "stored. The synced pipeline will analyse this "
                 "game again when Chess.com publishes it."),
    }
    out["reply_text"] = format_reply(out)
    return out


def _fmt_clock(seconds) -> str:
    return "?" if seconds is None else f"{seconds:.0f}s"


def format_reply(r: dict) -> str:
    """The default reply: exactly the six sections, in order.
    Win chances are percentages; section 3 is White win chance
    after each move with the mover's clock after the move."""
    f = r["game_facts"]
    lines = []
    facts = (f"1. Game facts: you were {f['player_color']}"
             f" ({f['player_name'] or '?'}, {f['player_rating'] or '?'})"
             f" vs {f['opponent_name'] or '?'}"
             f" ({f['opponent_rating'] or '?'}); result {f['result']}")
    if f["how_ended"]:
        facts += f", {f['how_ended']}"
    facts += f"; time control {f['time_control'] or 'unknown'}"
    if f["link"]:
        facts += f"; {f['link']}"
    lines.append(facts)

    o = r["opening"]
    opening = f"2. Opening: {o['name'] or 'unknown'}"
    if o["eco"]:
        opening += f" ({o['eco']})"
    if o["exit"]:
        e = o["exit"]
        opening += (f"; your win chance when the opening phase "
                    f"finished (after {e['after_move']}): "
                    f"{e['wp_player']:.0f}%")
        if e["game_ended_in_opening"]:
            opening += " (game ended in the opening)"
    lines.append(opening)

    parts = []
    for m in r["moves"]:
        token = (f"{m['played_san']}"
                 f"({m['wp_white_after']:.0f},"
                 f"{_fmt_clock(m['clock_after_seconds'])})")
        if m["color"] == "white":
            parts.append(f"{m['move_number']}.{token}")
        else:
            parts.append(token)
    lines.append("3. Game (White win chance %, clock after move): "
                 + " ".join(parts))

    lines.append("4. Critical moments (both players, largest "
                 "win-chance losses; win chance is the mover's):")
    if not r["critical_moments"]:
        lines.append("   none (no move lost 10+ win-chance points)")
    for m in r["critical_moments"]:
        who = "you" if m["is_player"] else "opponent"
        best = " ".join(m["best_line_san"]) or "?"
        lines.append(
            f"   {m['move_number']}"
            f"{'.' if m['color'] == 'white' else '...'}"
            f"{m['played_san']} ({who}, {m['color']}): "
            f"{m['wp_before']:.0f}% -> {m['wp_after']:.0f}%, "
            f"clock {_fmt_clock(m['clock_after_seconds'])}; "
            f"best: {best}; position: {m['fen']}")

    lines.append("5. Phase and time summary (your moves):")
    for phase in ("opening", "middlegame", "endgame"):
        p = r["phase_summary"][phase]
        spent = (f"{p['time_spent_seconds']:.0f}s"
                 if p["time_spent_seconds"] is not None else "unknown")
        lines.append(f"   {phase}: {p['wp_lost']:.1f} win-chance "
                     f"points lost over {p['moves']} moves, "
                     f"{spent} spent")

    c = r["conversion"]
    lines.append(f"6. Conversion: best win chance "
                 f"{c['best_wp_player']:.0f}%, reached {c['reached']}; "
                 f"{c['verdict']} (result {c['result']})")
    if r["partial"]:
        lines.append(f"(Partial analysis: {r['plies_analysed']} of "
                     f"{r['plies']} plies analysed.)")
    return "\n".join(lines)

def main() -> int:
    if "--json" not in sys.argv:
        print(__doc__)
        return 2
    payload = json.load(sys.stdin)
    try:
        result = analyse_pgn(
            payload["pgn"], color=payload.get("color"),
            username=payload.get("username"),
            depth=payload.get("depth", 14),
            time_ms_per_move=payload.get("time_ms_per_move", 200))
    except (ValueError, RuntimeError, KeyError) as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
