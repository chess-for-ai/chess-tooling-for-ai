#!/usr/bin/env python3
"""Fetch new games from Chess.com and process them one at a time, with error recovery.

  python3 pipeline.py                 a normal run: the last 2 months, all of what is new
  python3 pipeline.py --months 12     fetch further back
  python3 pipeline.py --minutes 20    stop cleanly after about 20 minutes. The next run carries on

Safe to run on a schedule, to stop at any point and to run again. Newest games go first.
If another run is still going, this one says so and leaves it to finish.

The unit of work is one game: fetch (sync), analyse, tag. Upstream
chess-coach commits after each stage and its stages resume safely, so
this script adds the missing piece: per-game failure bookkeeping.
One unreadable game must never stop the batch or fail identically on
every run; after MAX_ATTEMPTS it is quarantined and reported.

State tables (created here, read by status.py and the coach):
  library_info         which contract this library follows (CONTRACT.md)
  processing_failures  url, attempts, last_error, retry times, quarantine
  sync_state           last poll time/result, latest game seen
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import time

from chess_coach import tagging
from chess_coach.analysis import (
    DEEP_DEPTH,
    FAST_DEPTH,
    _engine_name,
    _save as save_analysis,
    analyse_game,
    default_engine_factory,
    status as analysis_status,
)
from chess_coach.chesscom import ChessComClient
from chess_coach.config import stockfish_path
from chess_coach.db import connect
from chess_coach.sync import sync_games

USERNAME = os.environ.get("CHESS_COACH_USERNAME", "").strip()
MONTHS = int(os.environ.get("CHESS_COACH_SYNC_MONTHS", "2"))
CONTRACT = 1      # what the tables and columns mean, see CONTRACT.md. Raise it only when something changes meaning or goes away
MAX_ATTEMPTS = int(os.environ.get("CHESS_COACH_MAX_ATTEMPTS", "3"))
BACKOFF_SECONDS = int(os.environ.get("CHESS_COACH_RETRY_BACKOFF", "3600"))
THREADS = int(os.environ.get("CHESS_COACH_STOCKFISH_THREADS", "2"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS library_info (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    contract INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS processing_failures (
    url TEXT PRIMARY KEY,
    username TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    last_attempt_at INTEGER,
    next_retry_at INTEGER NOT NULL DEFAULT 0,
    quarantined INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sync_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    last_poll_at INTEGER,
    last_poll_ok INTEGER,
    last_error TEXT,
    games_new_last_poll INTEGER,
    latest_game_end_time INTEGER
);
"""


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    found = conn.execute("SELECT contract FROM library_info").fetchone()
    if found and found[0] > CONTRACT:
        raise SystemExit(f"This library follows contract {found[0]}, and this pipeline only knows contract {CONTRACT}. Update it with update.py.")
    if not found or found[0] < CONTRACT:
        conn.execute("INSERT OR REPLACE INTO library_info VALUES (1, ?)", (CONTRACT,))
    conn.commit()


def record_poll(conn, ok: bool, error: str | None, games_new: int | None) -> None:
    latest = conn.execute(
        "SELECT MAX(end_time) FROM games WHERE username=?", (USERNAME.lower(),)
    ).fetchone()[0]
    conn.execute(
        """INSERT INTO sync_state VALUES (1, ?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET
             last_poll_at=excluded.last_poll_at,
             last_poll_ok=excluded.last_poll_ok,
             last_error=excluded.last_error,
             games_new_last_poll=excluded.games_new_last_poll,
             latest_game_end_time=excluded.latest_game_end_time""",
        (int(time.time()), int(ok), error, games_new, latest),
    )
    conn.commit()


def pending_urls(conn) -> list[str]:
    """Games not fully processed (analysed + tagged), newest first,
    excluding quarantined games and those in retry backoff."""
    now = int(time.time())
    rows = conn.execute(
        """SELECT g.url FROM games g
           WHERE g.username=? AND g.rules='chess'
             AND (g.url NOT IN (SELECT url FROM game_analysis)
                  OR g.url NOT IN (SELECT url FROM motif_game WHERE version=?))
             AND g.url NOT IN (SELECT url FROM processing_failures
                               WHERE quarantined=1 OR next_retry_at > ?)
           ORDER BY g.end_time DESC""",
        (USERNAME.lower(), tagging.MOTIF_VERSION, now),
    ).fetchall()
    return [r["url"] for r in rows]


def process_one(conn, engine, url: str) -> None:
    """Analyse (if needed) and tag one game. Raises on failure."""
    row = conn.execute("SELECT pgn FROM games WHERE url=?", (url,)).fetchone()
    if row is None:
        raise ValueError(f"game not in cache: {url}")
    analysed = conn.execute(
        "SELECT 1 FROM game_analysis WHERE url=?", (url,)
    ).fetchone()
    if not analysed:
        t0 = time.monotonic()
        positions, refined = analyse_game(engine, row["pgn"], FAST_DEPTH, DEEP_DEPTH)
        if len(positions) <= 1:
            raise ValueError("game has no moves to analyse")
        save_analysis(
            conn, url, positions, refined, time.monotonic() - t0,
            FAST_DEPTH, DEEP_DEPTH, _engine_name(engine),
        )
    tagged = conn.execute(
        "SELECT 1 FROM motif_game WHERE url=? AND version=?",
        (url, tagging.MOTIF_VERSION),
    ).fetchone()
    if not tagged:
        result = tagging.tag_game(engine, tagging._load(conn, url))
        tagging._save(conn, result)


def record_failure(conn, url: str, error: Exception) -> bool:
    """Record a failure; return True if the game is now quarantined."""
    now = int(time.time())
    conn.execute(
        """INSERT INTO processing_failures
             (url, username, attempts, last_error, last_attempt_at, next_retry_at)
           VALUES (?, ?, 1, ?, ?, ?)
           ON CONFLICT(url) DO UPDATE SET
             attempts=attempts+1,
             last_error=excluded.last_error,
             last_attempt_at=excluded.last_attempt_at,
             next_retry_at=excluded.next_retry_at""",
        (url, USERNAME.lower(), f"{type(error).__name__}: {error}"[:500],
         now, now + BACKOFF_SECONDS),
    )
    attempts = conn.execute(
        "SELECT attempts FROM processing_failures WHERE url=?", (url,)
    ).fetchone()[0]
    quarantined = attempts >= MAX_ATTEMPTS
    if quarantined:
        conn.execute(
            "UPDATE processing_failures SET quarantined=1 WHERE url=?", (url,)
        )
    conn.commit()
    return quarantined


def clear_failure(conn, url: str) -> None:
    conn.execute("DELETE FROM processing_failures WHERE url=?", (url,))
    conn.commit()


def only_one(db_path: str):
    """Hold a lock while running, so a slow run and the next scheduled one don't collide."""
    try:
        import fcntl
    except ImportError:      # Windows: no lock, and the worst case is a game analysed twice
        return True
    handle = open(db_path + ".lock", "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return None
    return handle


def main() -> int:
    ap = argparse.ArgumentParser(description="Fetch and process new Chess.com games.")
    ap.add_argument("--months", type=int, default=MONTHS, help="how many months back to fetch (default %(default)s)")
    ap.add_argument("--minutes", type=float, default=0, help="stop after about this long; 0 means no limit")
    args = ap.parse_args()
    started = time.monotonic()
    if not USERNAME:
        print("CHESS_COACH_USERNAME is required", file=sys.stderr)
        return 2
    db_path = os.environ.get("CHESS_COACH_DB", "").strip()
    if not db_path:
        print("CHESS_COACH_DB is required", file=sys.stderr)
        return 2
    lock = only_one(db_path)
    if lock is None:
        print("another run is still going, so this one did nothing", flush=True)
        return 0
    conn = connect()
    ensure_schema(conn)

    client = None
    try:
        client = ChessComClient()
        result = sync_games(conn, client, USERNAME, args.months)
        record_poll(conn, True, None, result.get("games_new"))
        print(f"poll ok: {result}", flush=True)
    except Exception as exc:  # Chess.com down/rate-limited: retry next poll
        record_poll(conn, False, f"{type(exc).__name__}: {exc}"[:500], None)
        print(f"poll failed, will retry next run: {exc}", file=sys.stderr, flush=True)
    finally:
        if client is not None:
            client.close()

    urls = pending_urls(conn)
    print(f"{len(urls)} game(s) to process", flush=True)
    if not urls:
        print(analysis_status(conn, USERNAME), flush=True)
        return 0

    engine = default_engine_factory(stockfish_path(), threads=THREADS)()
    done = failed = quarantined = 0
    left = 0
    try:
        for n, url in enumerate(urls):
            if args.minutes and time.monotonic() - started > args.minutes * 60:
                left = len(urls) - n
                break
            try:
                process_one(conn, engine, url)
                clear_failure(conn, url)
                done += 1
            except Exception as exc:
                failed += 1
                if record_failure(conn, url, exc):
                    quarantined += 1
                    print(f"quarantined {url}: {exc}", file=sys.stderr, flush=True)
                else:
                    print(f"failed, will retry {url}: {exc}",
                          file=sys.stderr, flush=True)
                # A crashed engine must not poison the rest of the batch.
                try:
                    engine.ping()
                except Exception:
                    try:
                        engine.quit()
                    except Exception:
                        pass
                    engine = default_engine_factory(
                        stockfish_path(), threads=THREADS)()
    finally:
        try:
            engine.quit()
        except Exception:
            pass

    print(f"processed {done}, failed {failed}, quarantined {quarantined}"
          + (f", {left} left for the next run" if left else ""), flush=True)
    print(analysis_status(conn, USERNAME), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
