#!/usr/bin/env python3
"""Denominators and peer baseline: rates, not counts.

"13 collapses" is not coaching evidence until it is "13 collapses
out of how many winning positions reached, in how many games, and
how does that compare with peers?". This module computes, for the
player's analysed moves in scope:

- winning positions reached (win chance >= threshold): moves,
  games, outcomes of those games, conversion rate, collapse moves
  (winning -> below 50 in one move) per 100 winning moves and as
  a share of games that reached a winning position;
- the same collapse rate split by clock (under two minutes vs
  not), with unknown-clock moves counted, never silently dropped;
- losing positions (<= 100-threshold) and how often they were saved;
- rook endings reached, as a share of games, with outcomes;
- phase mix and costly-move rate per 100 moves by phase.

Baseline: the same rates over one or more Lichess corpus databases
(build_game_corpus.py output, both colours) when configured via
CHESS_COACH_BASELINE_DBS. Lichess and Chess.com ratings are NOT
aligned -- Lichess rapid ratings run higher -- so the baseline is
an indicative peer comparison, never a like-for-like benchmark.
Average ratings for both sides are returned so the gap is visible.

Read-only: callers pass read-only connections.
"""

from __future__ import annotations

import os
import sqlite3

import chess

WINNING = 75.0
COLLAPSE_BELOW = 50.0
COSTLY_WP_LOSS = 10.0  # upstream "mistake" threshold
LOW_CLOCK_SECONDS = 120.0


def _rate(numerator: int, denominator: int) -> float | None:
    if not denominator:
        return None
    return round(numerator / denominator, 4)


def _outcomes(game_outcomes: dict[str, str], urls) -> dict:
    out = {"W": 0, "D": 0, "L": 0}
    for url in urls:
        if game_outcomes.get(url) in out:
            out[game_outcomes[url]] += 1
    return out


def _is_rook_ending(fen: str) -> bool:
    """Only kings, rooks and pawns, with at least one rook each."""
    board = chess.Board(fen)
    rooks = {chess.WHITE: 0, chess.BLACK: 0}
    for piece in board.piece_map().values():
        if piece.piece_type not in (chess.KING, chess.ROOK, chess.PAWN):
            return False
        if piece.piece_type == chess.ROOK:
            rooks[piece.color] += 1
    return rooks[chess.WHITE] >= 1 and rooks[chess.BLACK] >= 1


def compute_rates(moves: list[dict], rook_ending_urls: set | None = None,
                  winning_threshold: float = WINNING) -> dict:
    """Pure rate computation over move dicts (upstream my_moves shape,
    win chances from the mover's point of view, outcome from the
    mover's point of view). Unit-testable without a database."""
    games: dict[str, str] = {}
    for m in moves:
        games.setdefault(m["url"], m.get("outcome"))
    n_games = len(games)

    winning = [m for m in moves
               if m.get("wp_before") is not None
               and m["wp_before"] >= winning_threshold]
    winning_games = {m["url"] for m in winning}
    collapses = [m for m in winning
                 if m.get("wp_after") is not None
                 and m["wp_after"] < COLLAPSE_BELOW]
    collapse_games = {m["url"] for m in collapses}
    win_outcomes = _outcomes(games, winning_games)

    def clock_split(rows):
        low = [m for m in rows if m.get("clock_before") is not None
               and m["clock_before"] < LOW_CLOCK_SECONDS]
        high = [m for m in rows if m.get("clock_before") is not None
                and m["clock_before"] >= LOW_CLOCK_SECONDS]
        unknown = [m for m in rows if m.get("clock_before") is None]
        def bucket(sub):
            col = [m for m in sub if m.get("wp_after") is not None
                   and m["wp_after"] < COLLAPSE_BELOW]
            return {"winning_moves": len(sub), "collapse_moves": len(col),
                    "collapses_per_100_winning_moves":
                        (round(100 * len(col) / len(sub), 2) if sub else None)}
        return {"under_2min": bucket(low), "2min_or_more": bucket(high),
                "clock_unknown_moves": len(unknown)}

    losing_threshold = 100.0 - winning_threshold
    losing = [m for m in moves
              if m.get("wp_before") is not None
              and m["wp_before"] <= losing_threshold]
    losing_games = {m["url"] for m in losing}
    lose_outcomes = _outcomes(games, losing_games)
    saved = lose_outcomes["W"] + lose_outcomes["D"]

    if rook_ending_urls is None:
        rook_ending_urls = {m["url"] for m in moves if _is_rook_ending(m["fen"])}
    rook_games = rook_ending_urls & set(games)

    phases = {}
    for phase in ("opening", "middlegame", "endgame"):
        rows = [m for m in moves if m.get("phase") == phase]
        costly = [m for m in rows
                  if (m.get("wp_loss") or 0) >= COSTLY_WP_LOSS]
        phases[phase] = {
            "moves": len(rows),
            "share_of_moves": _rate(len(rows), len(moves)),
            "costly_moves": len(costly),
            "costly_per_100_moves":
                (round(100 * len(costly) / len(rows), 2) if rows else None),
        }

    ratings = [m["my_rating"] for m in moves if m.get("my_rating")]
    return {
        "games": n_games,
        "moves": len(moves),
        "avg_mover_rating": (round(sum(ratings) / len(ratings), 1)
                             if ratings else None),
        "winning": {
            "threshold_wp": winning_threshold,
            "moves": len(winning),
            "games_reached": len(winning_games),
            "share_of_games_reached": _rate(len(winning_games), n_games),
            "game_outcomes": win_outcomes,
            "conversion_rate_won": _rate(win_outcomes["W"],
                                         len(winning_games)),
            "collapse_moves": len(collapses),
            "collapse_games": len(collapse_games),
            "collapses_per_100_winning_moves":
                (round(100 * len(collapses) / len(winning), 2)
                 if winning else None),
            "share_of_reached_games_with_collapse":
                _rate(len(collapse_games), len(winning_games)),
            "by_clock": clock_split(winning),
        },
        "losing": {
            "threshold_wp": losing_threshold,
            "moves": len(losing),
            "games_reached": len(losing_games),
            "share_of_games_reached": _rate(len(losing_games), n_games),
            "game_outcomes": lose_outcomes,
            "saved_rate_draw_or_win": _rate(saved, len(losing_games)),
        },
        "rook_endings": {
            "definition": "position with only kings, rooks and pawns, "
                          "at least one rook each",
            "games_reached": len(rook_games),
            "share_of_games": _rate(len(rook_games), n_games),
            "game_outcomes": _outcomes(games, rook_games),
        },
        "phases": phases,
        "note": ("Every count carries its denominator. Conversion is "
                 "games won out of games that reached the winning "
                 "threshold at any point, not a per-move rate."),
    }


def _rook_ending_urls(conn: sqlite3.Connection, urls: set) -> set:
    """Games (of urls) reaching a rook ending at ANY ply, from the
    stored positions -- not only on the player's moves."""
    found = set()
    if not urls:
        return found
    marks = ",".join("?" * len(urls))
    for url, fen in conn.execute(
            f"SELECT url, fen FROM positions WHERE url IN ({marks})",
            tuple(urls)):
        if url not in found and _is_rook_ending(fen):
            found.add(url)
    return found


def _invert(outcome):
    return {"W": "L", "L": "W"}.get(outcome, outcome)


def denominators(conn: sqlite3.Connection, username: str, *,
                 time_class: str = "rapid", last_n: int = 150,
                 baseline_dbs: list[str] | None = None) -> dict:
    """Player rates plus optional Lichess-corpus peer baseline."""
    from chess_coach.moves import my_moves

    moves = my_moves(conn, username, time_class=time_class, last_n=last_n)
    result = {
        "scope": {"username": username, "time_class": time_class,
                  "last_n_games": last_n},
        "player": compute_rates(
            moves, _rook_ending_urls(conn, {m["url"] for m in moves})),
    }
    if baseline_dbs is None:
        baseline_dbs = [p.strip() for p in
                        os.environ.get("CHESS_COACH_BASELINE_DBS", "").split(",")
                        if p.strip()]
    if not baseline_dbs:
        result["baseline"] = {
            "available": False,
            "detail": ("No baseline corpus configured. Set "
                       "CHESS_COACH_BASELINE_DBS to comma-separated "
                       "corpus database paths (build_game_corpus.py "
                       "output) to enable peer comparison."),
        }
        return result

    base_moves, base_rook, sources = [], set(), []
    for path in baseline_dbs:
        uri = "file:" + os.path.abspath(os.path.expanduser(path)) + "?mode=ro"
        bconn = sqlite3.connect(uri, uri=True, timeout=30)
        bconn.row_factory = sqlite3.Row
        bconn.execute("PRAGMA query_only = ON")
        try:
            usernames = [r[0] for r in bconn.execute(
                "SELECT DISTINCT username FROM games")]
            for name in usernames:
                rows = my_moves(bconn, name, time_class=time_class,
                                who="both")
                for m in rows:
                    # One game = two player-perspectives in the
                    # baseline; key them separately so outcomes and
                    # denominators are per player-game, not per game.
                    side = "mine" if m.get("mine", True) else "opponent"
                    m = {**m, "url": f"{m['url']}#{side}",
                         # my_rating is the stored player's rating;
                         # for opponent moves it would be the wrong
                         # person's, so drop it rather than average it.
                         "my_rating": (m.get("my_rating")
                                       if side == "mine" else None),
                         "outcome": (m.get("outcome") if side == "mine"
                                     else _invert(m.get("outcome")))}
                    base_moves.append(m)
            rook = _rook_ending_urls(
                bconn, {m["url"].split("#")[0] for m in base_moves})
            base_rook |= {f"{u}#{s}" for u in rook
                          for s in ("mine", "opponent")}
            sources.append(os.path.basename(path))
        finally:
            bconn.close()
    result["baseline"] = {
        "available": True,
        "sources": sources,
        "rates": compute_rates(base_moves, base_rook),
        "caveat": ("Lichess corpus, both colours, ratings NOT aligned "
                   "with Chess.com (Lichess rapid runs higher) and "
                   "time controls may differ, which matters most for "
                   "the clock split. Compare avg_mover_rating before "
                   "comparing rates; this is an indicative peer band, "
                   "not a benchmark."),
    }
    return result
