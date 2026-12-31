#!/usr/bin/env python3
"""Ask the player's analysed games a question. Prints JSON.

  python3 evidence.py                                list the commands
  python3 evidence.py coaching_report --help         one command and its options
  python3 evidence.py coaching_report --last-n 50
  python3 evidence.py get_game 1234567 --only-flagged
  python3 evidence.py analyse_pasted_game @game.pgn --text

Every command reads the database and none can change it: library/pipeline.py is the
only thing that writes. Reports cover rapid games unless --time-class says otherwise.
A text argument can be read from a file with @name, or from standard input with @-.

Environment:
  CHESS_COACH_USERNAME      Chess.com username (required)
  CHESS_COACH_DB            path of games.db (required)
  CHESS_COACH_STOCKFISH     Stockfish, for live_engine and analyse_pasted_game
  CHESS_COACH_ENGINE_MAX_MS longest live_engine may think (default 5000)
  CHESS_BLUNDER_TUTOR_DIR   optional Blunder Tutor checkout. Without it that voter says unavailable
  CHESS_COACH_BASELINE_DBS  optional comparison databases for denominators
"""

from __future__ import annotations

import argparse
import inspect
import json
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from chess_coach import coach, gameview, motifreport, opportunities, patterns, reports
from chess_coach.analysis import status as analysis_progress

from error_anatomy import error_anatomy as build_error_anatomy

USERNAME = os.environ.get("CHESS_COACH_USERNAME", "").strip()
DB_PATH = os.environ.get("CHESS_COACH_DB", "")
CONTRACT = 1      # the library contract this was tested with (library/CONTRACT.md)
COMMANDS = {}


def tool(fn):
    COMMANDS[fn.__name__] = fn
    return fn


def connect_ro() -> sqlite3.Connection:
    """Open the database strictly read-only; these commands can never write."""
    if not USERNAME or not DB_PATH:
        raise SystemExit("Set CHESS_COACH_USERNAME and CHESS_COACH_DB first (see README.md)")
    uri = Path(DB_PATH).expanduser().resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    try:
        found = conn.execute("SELECT contract FROM library_info").fetchone()[0]
    except (sqlite3.OperationalError, TypeError):
        raise SystemExit("This library doesn't say which contract it follows. Run library/pipeline.py once, then try again.")
    if found != CONTRACT:
        raise SystemExit(f"The library follows contract {found}, and this coach was made for contract {CONTRACT}. Update both with update.py.")
    return conn


def when(seconds: int | None) -> str | None:
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%d %H:%M UTC") if seconds else None


def clamp(value: int | None, low: int, high: int) -> int | None:
    if value is None:
        return None
    return max(low, min(high, int(value)))


def check_time_class(time_class: str | None) -> str | None:
    if time_class is None:
        return None
    value = time_class.strip().lower()
    if value not in {"bullet", "blitz", "rapid", "daily"}:
        raise ValueError("time_class must be bullet, blitz, rapid or daily")
    return value


def check_color(color: str | None) -> str | None:
    if color is None:
        return None
    value = color.strip().lower()
    if value not in {"white", "black"}:
        raise ValueError("color must be white or black")
    return value


@tool
def recent_evidence(time_class: str | None = "rapid", recent_games: int = 100) -> dict:
    """Evidence pack for the coach: why recent games were not won (one
    primary cause each, with counts) and the trend against earlier games,
    with sample sizes and noise margins. Any upstream_suggestion in the
    result is the analysis tool's own deterministic suggestion: treat it
    as a hypothesis to weigh against the evidence, not as a decision.
    Choosing a focus, setting practice and measuring progress are coaching
    decisions for the conversation."""
    result = coach.coach_plan(
        connect_ro(), USERNAME, check_time_class(time_class), clamp(recent_games, 10, 300)
    )
    # Keep the upstream prescriptive layer, but demote it: it is one
    # deterministic system's suggestion, to be weighed against the
    # evidence above and ignored if it does not fit. It is not a decision.
    suggestion = {}
    for key in ("weekly_focus", "practice", "practice_advice", "commentary", "advice"):
        if key in result:
            suggestion[key] = result.pop(key)
    if suggestion:
        suggestion["_note"] = (
            "Deterministic suggestion from the analysis tool, not evidence "
            "and not a decision. Weigh it against the counts above; ignore "
            "it if it does not fit the player or the conversation."
        )
        result["upstream_suggestion"] = suggestion
    return result


@tool
def analysis_status() -> dict:
    """How fresh the data is. Distinguishes: no new published games as of
    the last poll (Chess.com endpoints refresh at most every 12 hours, so
    a just-finished game may not be published yet), games fetched but
    still analysing, and games failed or quarantined after repeated
    errors. It cannot prove a game exists but is unpublished."""
    conn = connect_ro()
    result = analysis_progress(conn, USERNAME)
    try:
        row = conn.execute("SELECT * FROM sync_state WHERE id=1").fetchone()
    except Exception:
        row = None
    if row is not None:
        result["last_poll_at"] = when(row["last_poll_at"])
        result["last_poll_ok"] = bool(row["last_poll_ok"])
        result["last_poll_error"] = row["last_error"]
        result["games_new_last_poll"] = row["games_new_last_poll"]
        result["latest_game_end_time"] = when(row["latest_game_end_time"])
    try:
        failed = conn.execute(
            "SELECT COUNT(*) FROM processing_failures WHERE username=?",
            (USERNAME.lower(),),
        ).fetchone()[0]
        quarantined = conn.execute(
            "SELECT COUNT(*) FROM processing_failures "
            "WHERE username=? AND quarantined=1",
            (USERNAME.lower(),),
        ).fetchone()[0]
    except Exception:
        failed = quarantined = 0
    result["games_failed"] = failed
    result["games_quarantined"] = quarantined
    return result


@tool
def weakness_report(time_class: str | None = "rapid", last_n: int | None = None) -> dict:
    """Where games are lost: by phase, colour and time control, and how
    often winning positions are thrown away."""
    return reports.weakness_report(
        connect_ro(), USERNAME, check_time_class(time_class), clamp(last_n, 1, 500)
    )


@tool
def error_anatomy(last_n: int = 40, time_class: str = "rapid") -> dict:
    """Classify EVERY costly move, not just named motifs. Upstream motif
    tagging labels only about a third of costly moves, because most real
    punishment is a plain capture or a quiet move. This returns a primary
    label per costly move (severity hierarchy), plus mechanism (how
    punishment arrives), decision type, and context axes, with coverage
    stated. Prefer this over motif_report for coaching claims."""
    return build_error_anatomy(
        connect_ro(), USERNAME,
        time_class=check_time_class(time_class) or "rapid",
        last_n=clamp(last_n, 1, 500),
    )


@tool
def ensemble_report(last_n: int = 50, n_examples: int = 10) -> dict:
    """Five independent explanation voters on every costly rapid move:
    board-fact error_anatomy, upstream motif tags, chess-detect,
    Blunder Tutor (needs CHESS_BLUNDER_TUTOR_DIR) and saulochess,
    translated into a shared vocabulary before comparison. Agreement
    is confidence, disagreement is uncertainty -- do not resolve it
    by fiat. Consensus excludes corpus-measured low-precision votes;
    a corroborated concept counts as coaching-grade only with a
    measured supporter (see matrix.consensus and vote_trust_tiers).
    Silence is not disagreement. Rows are the costliest examples."""
    from ensemble import ensemble_report as build_ensemble

    result = build_ensemble(connect_ro(), USERNAME,
                            clamp(last_n, 1, 500))
    rows = sorted(result.pop("rows"),
                  key=lambda r: -r["wp_loss"])
    result["costliest_examples"] = rows[:clamp(n_examples, 0, 50)]
    result["_note"] = (
        "Voter agreement is evidence about the explanation, not a "
        "coaching decision. State coverage and disagreement with any "
        "claim drawn from this.")
    return result


@tool
def coaching_report(last_n: int = 50, trend_n: int = 150,
                    n_narrative_games: int = 10) -> dict:
    """Coaching output: precision-gated causes, cause table/trends and narratives from the five-voter ensemble; turning points also carry board_facts/witness statements. Only corroborated_measured causes are coaching-grade; unclear means voters disagreed or one spoke."""
    from coaching_report import coaching_report as build_report
    from coaching_report import render_markdown

    result = build_report(
        connect_ro(), USERNAME,
        last_n=clamp(last_n, 1, 500),
        trend_n=clamp(trend_n, 1, 500),
        n_narrative_games=clamp(n_narrative_games, 0, 50))
    result["markdown"] = render_markdown(result)
    return result



@tool
def motif_report(
    last_n: int | None = None,
    time_class: str | None = "rapid",
    color: str | None = None,
    phase: str | None = None,
    min_class: str = "mistake",
    n_examples: int = 3,
) -> dict:
    """Named-motif tags only. WARNING: this labels only about a third of
    costly moves; most punishment is a plain capture or quiet move with
    no motif. State coverage (untagged_share_pct) with any claim, and
    prefer error_anatomy for coaching conclusions."""
    if min_class not in {"mistake", "blunder"}:
        raise ValueError("min_class must be mistake or blunder")
    return motifreport.motif_report(
        connect_ro(), USERNAME, clamp(last_n, 1, 500), check_time_class(time_class),
        check_color(color), phase, min_class, clamp(n_examples, 0, 10),
    )


@tool
def conversion_report(
    last_n: int | None = None,
    time_class: str | None = "rapid",
    color: str | None = None,
    threshold: float = 75.0,
    n: int = 10,
) -> dict:
    """Games where a winning position was reached and not converted: how
    often, how they collapsed, and the newest examples."""
    return motifreport.conversion_report(
        connect_ro(), USERNAME, clamp(last_n, 1, 500), check_time_class(time_class),
        check_color(color), max(50.0, min(99.0, float(threshold))), clamp(n, 1, 25),
    )


@tool
def opening_report(
    min_games: int = 3, time_class: str | None = "rapid", last_n: int | None = None
) -> dict:
    """Results and opening-phase quality per opening and colour, worst first."""
    return reports.opening_report(
        connect_ro(), USERNAME, clamp(min_games, 1, 50),
        check_time_class(time_class), clamp(last_n, 1, 500),
    )


@tool
def time_pressure_report(time_class: str | None = "rapid", last_n: int | None = None) -> dict:
    """How the clock affects results: errors by time-pressure zone, hasty
    vs considered blunders, and games lost on time."""
    return reports.time_pressure_report(
        connect_ro(), USERNAME, check_time_class(time_class), clamp(last_n, 1, 500)
    )


@tool
def missed_opportunities(
    n: int = 5, time_class: str | None = "rapid", last_n: int | None = None
) -> dict:
    """How often opponents' blunders were punished, the costliest chances
    missed, and forced mates that were let go."""
    return opportunities.missed_opportunities(
        connect_ro(), USERNAME, clamp(n, 1, 25),
        check_time_class(time_class), clamp(last_n, 1, 500),
    )


@tool
def worst_moments(
    n: int = 5, time_class: str | None = "rapid", last_n: int | None = None
) -> dict:
    """The costliest confirmed blunders, with FEN, move played and best move."""
    return reports.worst_moments(
        connect_ro(), USERNAME, clamp(n, 1, 25),
        check_time_class(time_class), clamp(last_n, 1, 500),
    )


@tool
def list_games(
    n: int = 10,
    time_class: str | None = "rapid",
    color: str | None = None,
    opening: str | None = None,
    result: str | None = None,
) -> dict:
    """Cached games, newest first, to find a game_id for get_game.
    result is win, loss or draw from the player's side."""
    if result is not None and result.strip().lower() not in {"win", "loss", "draw"}:
        raise ValueError("result must be win, loss or draw")
    return gameview.list_games(
        connect_ro(), USERNAME, clamp(n, 1, 50), check_time_class(time_class),
        check_color(color), opening,
        result.strip().lower() if result else None,
    )


@tool
def get_game(
    game: str,
    ply_from: int | None = None,
    ply_to: int | None = None,
    only_flagged: bool = False,
    include_pv: bool = True,
) -> dict:
    """One cached game move by move from stored analysis: evaluations,
    best lines, clock times and motif tags. No engine is run.
    Use only_flagged=true for a long game to keep the response small."""
    conn = connect_ro()
    result = gameview.get_game(
        conn, game, ply_from, ply_to, only_flagged, include_pv, USERNAME)
    # Witness statements for up to six critical moments.
    try:
        import json as _json
        from witnesses import canonical_for_move, witness_statement, INSTRUCTION
        url = result.get("meta", {}).get("url")
        tags = {(u, p): _json.loads(t) for u, p, t in conn.execute(
            "SELECT url, ply, tags FROM move_motif WHERE url=?", (url,))}
        pvs = {(u, p): (pv.split() if pv else []) for u, p, pv in
               conn.execute("SELECT url, ply, pv FROM position_detail WHERE url=?", (url,))}
        crit = sorted(result.get("moves", []),
                      key=lambda m: -(m.get("wp_loss") or 0))[:6]
        crit = [m for m in crit if (m.get("wp_loss") or 0) >= 10]
        crit.sort(key=lambda m: m["ply"])
        # Full move dicts for classify() (partial dicts KeyError san).
        from chess_coach.moves import my_moves
        from error_anatomy import attach_mate_fields
        from ensemble import chess_detect_themes
        full = {m["ply"]: m for m in my_moves(conn, USERNAME, who="both")
                if m["url"] == url}
        attach_mate_fields(conn, list(full.values()))
        pgn_row = conn.execute(
            "SELECT pgn FROM games WHERE url=?", (url,)).fetchone()
        themes = chess_detect_themes(pgn_row[0]) if pgn_row else {}
        stmts = []
        for m in crit:
            mv = full[m["ply"]]
            canonical, _ours = canonical_for_move(
                mv, tags.get((url, m["ply"]), []),
                pvs.get((url, m["ply"]), []), pvs.get((url, m["ply"] + 1), []),
                ext_reply_themes=themes.get(m["ply"] + 1, []))
            stmts.append(witness_statement(
                fen=m["fen_before"], played_san=m["san"], played_uci=m["uci"],
                best_san=m.get("best_san"), best_line_san=m.get("best_pv_san") or [],
                wp_before=m.get("win_chance_before"),
                wp_after=m.get("win_chance_after"),
                clock_seconds=m.get("clock_after"), canonical=canonical,
                main_label=_ours.get("primary"),
                not_run=tuple(_ours.get("_not_run", ())),
                reply_uci=(pvs.get((url, m["ply"] + 1)) or [None])[0],
                move_number=m.get("move_no"), color=m["color"]))
        result["critical_moments"] = stmts
        result["witness_instruction"] = INSTRUCTION
    except Exception as exc:
        result["critical_moments"] = []
        result["witness_error"] = f"{type(exc).__name__}: {exc}"
    return result


@tool
def tilt_report(time_class: str | None = "rapid", session_gap_minutes: float = 30) -> dict:
    """Whether play worsens after losses or later in a session. Differences
    are reported only when larger than sampling noise."""
    return patterns.tilt_report(
        connect_ro(), USERNAME, check_time_class(time_class),
        max(5.0, min(240.0, float(session_gap_minutes))),
    )


@tool
def time_of_day_report(time_class: str | None = "rapid") -> dict:
    """Results and blunder rate by time of day and weekday vs weekend."""
    return patterns.time_of_day_report(connect_ro(), USERNAME, check_time_class(time_class))


@tool
def resilience_report(time_class: str | None = "rapid") -> dict:
    """How often a clearly worse position was still saved."""
    return patterns.resilience_report(connect_ro(), USERNAME, check_time_class(time_class))



def run_engine_module(module: str, payload: dict, timeout: float) -> dict:
    """Run an engine module as a separate process (live_engine and analyse_pasted_game).

    These commands never run Stockfish themselves and never write to
    the database; live_engine.py / paste_game.py run out-of-process
    with their own caps, and are killed here if they overrun.
    """
    here = Path(__file__).resolve().parent
    try:
        proc = subprocess.run(
            [sys.executable, str(here / module), "--json"],
            input=json.dumps(payload), capture_output=True, text=True,
            timeout=timeout, cwd=str(here))
    except subprocess.TimeoutExpired:
        return {"error": f"{module} exceeded {timeout:.0f}s cap and "
                         "was killed; ask for less depth/time"}
    try:
        result = json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception:
        return {"error": f"{module} failed: "
                         f"{(proc.stderr or proc.stdout)[-500:]}"}
    return result


@tool
def position_search(
    last_n: int = 150,
    time_class: str = "rapid",
    limit: int = 20,
    sort: str = "wp_loss",
    color: str | None = None,
    phase: str | None = None,
    opening_contains: str | None = None,
    piece_moved: str | None = None,
    outcome: str | None = None,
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
) -> dict:
    """Test a coaching hunch against the player's own analysed
    moves. Filters: colour, phase, opening substring, piece moved,
    outcome, win chance before/after, win-chance loss, clock before
    the move, time spent, material difference (mover minus
    opponent, pawn units). Searches ALL analysed moves in scope,
    not only costly ones, and returns searched/matched counts so
    every match rate has its denominator. Example hunch: collapses
    when winning on low clock = min_wp_before=75, max_wp_after=49.9,
    max_clock_seconds=120; run again without max_wp_after for the
    denominator. Positions are evidence, not a cause claim."""
    from position_search import position_search as build_search

    return build_search(
        connect_ro(), USERNAME,
        time_class=check_time_class(time_class) or "rapid",
        last_n=clamp(last_n, 1, 500), limit=clamp(limit, 1, 50),
        sort=sort, color=check_color(color), phase=phase,
        opening_contains=opening_contains, piece_moved=piece_moved,
        outcome=outcome, min_wp_before=min_wp_before,
        max_wp_before=max_wp_before, min_wp_after=min_wp_after,
        max_wp_after=max_wp_after, min_wp_loss=min_wp_loss,
        max_clock_seconds=max_clock_seconds,
        min_clock_seconds=min_clock_seconds,
        max_time_spent_seconds=max_time_spent_seconds,
        min_material_diff=min_material_diff,
        max_material_diff=max_material_diff)


@tool
def denominators(last_n: int = 150, time_class: str = "rapid",
                 include_baseline: bool = True) -> dict:
    """Rates with denominators, not counts. Winning positions
    reached (moves and games), conversion rate, collapses per 100
    winning moves overall and split by clock (under two minutes
    vs not, unknown clock counted), losing positions saved, rook
    endings reached as a share of games, phase mix and costly-move
    rate by phase. With include_baseline and a configured corpus
    (CHESS_COACH_BASELINE_DBS), the same rates for Lichess peers;
    ratings are NOT aligned between Lichess and Chess.com, so
    compare avg_mover_rating first and treat it as indicative."""
    from denominators import denominators as build_denominators

    return build_denominators(
        connect_ro(), USERNAME,
        time_class=check_time_class(time_class) or "rapid",
        last_n=clamp(last_n, 1, 500),
        baseline_dbs=None if include_baseline else [])


@tool
def live_engine(fen: str, candidate_moves: list[str] | None = None,
                time_ms: int = 2000, depth: int = 18,
                multipv: int = 3) -> dict:
    """Evaluate a position live, including candidate moves
    nobody played ("what about Nb4?"). Runs Stockfish in a
    separate time-capped process; the database is not opened.
    Total engine time is capped
    (CHESS_COACH_ENGINE_MAX_MS, default 5000 ms) across the main
    lines and candidates. Scores in centipawns/win chance from
    the stated point of view; candidate scores are for the mover."""
    budget = max(100, min(int(time_ms), 30000))
    return run_engine_module(
        "live_engine.py",
        {"fen": fen, "candidate_moves": candidate_moves or [],
         "time_ms": budget, "depth": clamp(depth, 1, 24),
         "multipv": clamp(multipv, 1, 5)},
        timeout=budget / 1000 + 10)


@tool
def analyse_pasted_game(pgn: str, color: str | None = None,
                        depth: int = 14,
                        time_ms_per_move: int = 200) -> dict:
    """Analyse a pasted PGN immediately, bypassing the
    Chess.com publishing delay -- for "where did that game turn?"
    straight after playing. The default reply is `reply_text`:
    exactly six sections -- 1 game facts (colour, result, how it
    ended, both ratings, time control, link), 2 opening name/code
    and win chance leaving the opening, 3 whole game on one line
    (White win chance + clock per move), 4 critical moments for
    both players (up to six), 5 phase/time summary, 6 conversion.
    Send `reply_text` as the reply unless asked for more; the
    structured fields behind it are also returned. Nothing is
    stored; the database is not opened. Colour defaults to
    matching the username against the PGN headers, else
    White (stated in the result)."""
    per_ms = clamp(time_ms_per_move, 10, 500)
    return run_engine_module(
        "paste_game.py",
        {"pgn": pgn, "color": check_color(color), "username": USERNAME,
         "depth": clamp(depth, 1, 18), "time_ms_per_move": per_ms},
        timeout=120)


def text(value: str) -> str:
    if value == "@-":
        return sys.stdin.read()
    return Path(value[1:]).read_text() if value.startswith("@") else value


def main() -> int:
    parser = argparse.ArgumentParser(description="Ask the player's analysed games a question. Prints JSON.")
    subs = parser.add_subparsers(dest="command", metavar="command")
    for name, fn in COMMANDS.items():
        doc = " ".join((fn.__doc__ or "").split())
        sub = subs.add_parser(name, help=doc.split(". ")[0].rstrip(".").replace("%", "%%"), description=doc.replace("%", "%%"))
        for p in inspect.signature(fn).parameters.values():
            kind = str(p.annotation); flag = "--" + p.name.replace("_", "-")
            if p.default is inspect.Parameter.empty:
                sub.add_argument(p.name, type=text)
            elif kind.startswith("bool"):
                sub.add_argument(flag, action=argparse.BooleanOptionalAction, default=p.default)
            elif kind.startswith("list"):
                sub.add_argument(flag, nargs="+", default=p.default)
            else:
                sub.add_argument(flag, type=int if kind.startswith("int") else float if kind.startswith("float") else str, default=p.default)
        if name in ("coaching_report", "analyse_pasted_game"):
            sub.add_argument("--text", action="store_true", help="print the written reply only, not the JSON")
    args = vars(parser.parse_args()); name = args.pop("command")
    if not name:
        parser.print_help()
        return 0
    plain = args.pop("text", False)
    if args.get("time_class") == "all":
        args["time_class"] = None
    try:
        result = COMMANDS[name](**args)
    except (ValueError, sqlite3.Error) as exc:
        why = str(exc)
        if "not in the local cache" in why:
            why = why.split(" Call ")[0] + " Run pipeline.py to fetch new games, or check the number."
        print(json.dumps({"error": why}))
        return 1
    if plain and not result.get("error"):
        print(result.get("markdown") or result.get("reply_text"))
    else:
        print(json.dumps(result, indent=1, default=str, ensure_ascii=False))
    return 1 if isinstance(result, dict) and result.get("error") else 0


if __name__ == "__main__":
    raise SystemExit(main())
