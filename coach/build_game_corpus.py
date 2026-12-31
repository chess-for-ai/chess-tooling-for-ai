#!/usr/bin/env python3
"""T1: build an engine-labelled game corpus for validating primary labels.

Why this exists: the ensemble's primary/context labels (failed_to_punish,
conversion_collapse, capture_decision, calculation_or_plan, ...) have no
Lichess-puzzle ground truth. Validating them on the player's own games would be
hand-review, which ruled out 2026-12-24. So: sample rated rapid games
from the Lichess open database (database.lichess.org, CC0), analyse them
exactly as the player's games are analysed, and store them in the same schema.

Two engine layers, deliberately different depths:

  detector layer  positions / position_detail / move_motif / threat_probe,
                  produced by the same upstream code and depths as the player's
                  DB (fast depth 12, deep refine 16, PV 5 plies, motif
                  threat probes depth 12). The classifiers under test
                  consume this layer, so corpus numbers are comparable to
                  the numbers coaching reports cite.

  truth layer     truth_position: Stockfish depth 18, PV 10 plies, for both
                  ends of every costly move (win-chance loss >= 10, either
                  colour). Ground-truth definitions (T2) must read this
                  layer, not the detector layer: a definition that re-reads
                  the same PV the detector consumed measures consistency,
                  not correctness (the upstream ignored_threat trap,
                  2026-12-25). Deeper search is not fully independent --
                  it is the same engine -- but it does not consume the
                  detector's stored line, and disagreements are real.

Sampling: rated rapid, both players in the rating band, normal
termination, at least 30 plies, every Nth match (stride, so the sample
spreads across the month instead of taking its first hours), at most
--player-cap games per player. Deterministic: re-running with a larger
--target re-scans from the start, ignores games already stored, and
continues past them.

Resumable: sampling, analysis, tagging and the truth layer are separate
stages, each skipping work already in the DB. One bad game is recorded in
corpus_failures and quarantined; it never blocks the batch. --max-seconds
stops starting new games in each stage; re-run to continue.

Schema notes: games.username is 'lichess-corpus' and games.color is
'white' for every row (the corpus has no single player; both colours'
costly moves are the validation universe, so T3 reads positions directly
rather than via upstream my_moves, which is single-player). games.result
is from White's point of view mapped to upstream outcome codes:
1-0 -> 'win', 1/2-1/2 -> 'agreed', 0-1 -> 'checkmated'. Real headers are
kept in corpus_game.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import io
import json
import os
import queue
import re
import shutil
import sqlite3
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import chess
import chess.engine
import chess.pgn

from chess_coach.analysis import analyse_game, default_engine_factory
from chess_coach.classify import classify, mover_win_pct
from chess_coach.motifs import MOTIF_VERSION, UNTAGGED
from chess_coach.tagging import _load as _load_tagging_game
from chess_coach.tagging import tag_game

USERNAME = "lichess-corpus"
ARCHIVE = "https://database.lichess.org/standard/lichess_db_standard_rated_{month}.pgn.zst"
MATE_CP = 1000          # same clip as upstream analysis
TRUTH_PV_PLIES = 10
COSTLY_WP = 10.0        # upstream "mistake" threshold; costly = mistake+blunder

SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
    url TEXT PRIMARY KEY, username TEXT NOT NULL, end_time INTEGER NOT NULL,
    time_class TEXT NOT NULL, time_control TEXT NOT NULL, rules TEXT NOT NULL,
    rated INTEGER NOT NULL, color TEXT NOT NULL, my_rating INTEGER,
    opp_rating INTEGER, result TEXT NOT NULL, pgn TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS positions (
    url TEXT NOT NULL, ply INTEGER NOT NULL, fen TEXT NOT NULL,
    turn TEXT NOT NULL, phase TEXT NOT NULL, move_san TEXT, move_uci TEXT,
    cp INTEGER NOT NULL, best_uci TEXT, depth INTEGER NOT NULL,
    PRIMARY KEY (url, ply));
CREATE TABLE IF NOT EXISTS game_analysis (
    url TEXT PRIMARY KEY, fast_depth INTEGER NOT NULL,
    deep_depth INTEGER NOT NULL, refined_plies INTEGER NOT NULL,
    seconds REAL NOT NULL, analyzed_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS position_detail (
    url TEXT NOT NULL, ply INTEGER NOT NULL, mate INTEGER, pv TEXT,
    PRIMARY KEY (url, ply));
CREATE TABLE IF NOT EXISTS game_detail (
    url TEXT PRIMARY KEY, engine TEXT, complete INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS move_motif (
    url TEXT NOT NULL, ply INTEGER NOT NULL, version INTEGER NOT NULL,
    tags TEXT NOT NULL, details TEXT NOT NULL, PRIMARY KEY (url, ply));
CREATE TABLE IF NOT EXISTS motif_game (
    url TEXT PRIMARY KEY, version INTEGER NOT NULL, tagged_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS threat_probe (
    url TEXT NOT NULL, ply INTEGER NOT NULL, depth INTEGER NOT NULL,
    cp INTEGER NOT NULL, mate INTEGER, pv TEXT NOT NULL,
    PRIMARY KEY (url, ply));
CREATE TABLE IF NOT EXISTS truth_position (
    url TEXT NOT NULL, ply INTEGER NOT NULL, depth INTEGER NOT NULL,
    cp INTEGER NOT NULL, mate INTEGER, pv TEXT NOT NULL,
    PRIMARY KEY (url, ply));
CREATE TABLE IF NOT EXISTS truth_game (
    url TEXT PRIMARY KEY, depth INTEGER NOT NULL,
    costly_plies INTEGER NOT NULL, seconds REAL NOT NULL);
CREATE TABLE IF NOT EXISTS corpus_game (
    url TEXT PRIMARY KEY, white TEXT, black TEXT, white_elo INTEGER,
    black_elo INTEGER, utc_date TEXT, eco TEXT, opening TEXT,
    result_raw TEXT, source_month TEXT, stride INTEGER);
CREATE TABLE IF NOT EXISTS corpus_failures (
    url TEXT NOT NULL, stage TEXT NOT NULL, error TEXT, at INTEGER,
    PRIMARY KEY (url, stage));
CREATE TABLE IF NOT EXISTS corpus_meta (key TEXT PRIMARY KEY, value TEXT);
"""

_HEADER = re.compile(r'\[(\w+) "([^"]*)"\]')


def stockfish_path(cli_value: str | None) -> str:
    for cand in (cli_value, os.environ.get("CHESS_COACH_STOCKFISH"),
                 shutil.which("stockfish"),
                 os.path.expanduser(
                     "~/workspace/.tools/stockfish/stockfish-ubuntu-x86-64")):
        if cand and os.path.exists(cand):
            return cand
    raise SystemExit("Stockfish not found: pass --stockfish or set "
                     "CHESS_COACH_STOCKFISH")


def connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


# ---------------------------------------------------------------- sampling

def _candidate(headers: dict, rating_min: int, rating_max: int) -> bool:
    if headers.get("Event") != "Rated Rapid game":
        return False
    if headers.get("Termination") != "Normal":
        return False
    if headers.get("WhiteTitle") == "BOT" or headers.get("BlackTitle") == "BOT":
        return False
    try:
        white_elo = int(headers["WhiteElo"])
        black_elo = int(headers["BlackElo"])
        base = int(headers["TimeControl"].split("+")[0])
    except (KeyError, ValueError):
        return False
    return (rating_min <= white_elo <= rating_max
            and rating_min <= black_elo <= rating_max
            and 600 <= base <= 900)


def _plies(pgn_text: str) -> int | None:
    """Mainline length if the PGN parses cleanly, else None."""
    try:
        game = chess.pgn.read_game(io.StringIO(pgn_text))
        if game is None or game.errors:
            return None
        board = game.board()
        n = 0
        for move in game.mainline_moves():
            if move not in board.legal_moves:
                return None
            board.push(move)
            n += 1
        return n
    except Exception:
        return None


def sample(conn: sqlite3.Connection, args) -> dict:
    """Stream the monthly archive, storing every stride-th match until the
    corpus holds --target games. Already-stored games count towards the
    target and are skipped, so a re-run continues where the last stopped."""
    have = conn.execute("SELECT COUNT(*) FROM corpus_game").fetchone()[0]
    if have >= args.target:
        return {"sampled_now": 0, "corpus_games": have, "scanned": 0,
                "matched": 0}
    try:
        import zstandard
    except ImportError:
        raise SystemExit("zstandard is required for sampling "
                         "(pinned in library/requirements.txt)")
    player_games = collections.Counter()
    for row in conn.execute("SELECT white, black FROM corpus_game"):
        player_games[row["white"]] += 1
        player_games[row["black"]] += 1
    known = {r[0] for r in conn.execute("SELECT url FROM corpus_game")}

    url = ARCHIVE.format(month=args.month)
    print(f"sampling {url} (have {have}, target {args.target}, "
          f"stride {args.stride})", flush=True)
    scanned = matched = stored = 0
    deadline = time.monotonic() + args.max_seconds if args.max_seconds else None
    request = urllib.request.Request(
        url, headers={"User-Agent": "chess-coach-corpus/1.0"})
    with urllib.request.urlopen(request) as response:
        reader = zstandard.ZstdDecompressor().stream_reader(response)
        text = io.TextIOWrapper(reader, encoding="utf-8", errors="replace")
        buf: list[str] = []

        def flush(lines: list[str]) -> bool:
            """Store one game if it qualifies. Returns True when done."""
            nonlocal scanned, matched, stored, have
            if not lines:
                return False
            scanned += 1
            headers = dict(_HEADER.findall("".join(lines[:30])))
            if not _candidate(headers, args.rating_min, args.rating_max):
                return False
            matched += 1
            if (matched - 1) % args.stride != 0:
                return False
            site = headers.get("Site", "")
            if not site or site in known:
                return have >= args.target
            if (player_games[headers.get("White")] >= args.player_cap
                    or player_games[headers.get("Black")] >= args.player_cap):
                return False
            pgn_text = "".join(lines)
            plies = _plies(pgn_text)
            if plies is None or plies < args.min_plies:
                return False
            result_raw = headers.get("Result", "*")
            result = {"1-0": "win", "1/2-1/2": "agreed",
                      "0-1": "checkmated"}.get(result_raw)
            if result is None:
                return False
            try:
                end_time = int(datetime.datetime.strptime(
                    headers["UTCDate"] + " " + headers["UTCTime"],
                    "%Y.%m.%d %H:%M:%S").replace(
                        tzinfo=datetime.timezone.utc).timestamp())
            except (KeyError, ValueError):
                end_time = 0
            conn.execute(
                "INSERT OR IGNORE INTO games VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (site, USERNAME, end_time, "rapid",
                 headers.get("TimeControl", ""), "chess", 1, "white",
                 int(headers["WhiteElo"]), int(headers["BlackElo"]),
                 result, pgn_text))
            conn.execute(
                "INSERT OR IGNORE INTO corpus_game VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (site, headers.get("White"), headers.get("Black"),
                 int(headers["WhiteElo"]), int(headers["BlackElo"]),
                 headers.get("UTCDate"), headers.get("ECO"),
                 headers.get("Opening"), result_raw, args.month,
                 args.stride))
            conn.commit()
            known.add(site)
            player_games[headers.get("White")] += 1
            player_games[headers.get("Black")] += 1
            stored += 1
            have += 1
            if stored % 50 == 0:
                print(f"  sampled {have}/{args.target} "
                      f"(scanned {scanned}, matched {matched})", flush=True)
            return have >= args.target

        done = False
        for line in text:
            if line.startswith("[Event ") and buf:
                done = flush(buf)
                buf = []
                if done or (deadline and time.monotonic() > deadline):
                    break
            buf.append(line)
        if not done and buf:
            flush(buf)
    return {"sampled_now": stored, "corpus_games": have,
            "scanned": scanned, "matched": matched}


# ------------------------------------------------------------------- stages

def _run_stage(conn, urls, job, save, stage, args) -> dict:
    """Run job(engine, url) over urls on a small engine pool; save(result)
    on this thread. A failing game is quarantined in corpus_failures and
    never blocks the rest. Stops starting games after --max-seconds."""
    deadline = time.monotonic() + args.max_seconds if args.max_seconds else None
    factory = default_engine_factory(args.stockfish, threads=1)
    engines: queue.Queue = queue.Queue()
    for _ in range(min(args.workers, max(1, len(urls)))):
        engines.put(factory())
    done = failed = 0

    def work(url):
        if deadline and time.monotonic() > deadline:
            return url, None, "deadline"
        engine = engines.get()
        try:
            return url, job(engine, url), None
        except Exception as exc:  # quarantine, keep going
            return url, None, f"{type(exc).__name__}: {exc}"
        finally:
            engines.put(engine)

    try:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for url, result, error in pool.map(work, urls):
                if error == "deadline":
                    continue
                if error:
                    conn.execute(
                        "INSERT OR REPLACE INTO corpus_failures VALUES (?,?,?,?)",
                        (url, stage, error, int(time.time())))
                    conn.commit()
                    failed += 1
                    print(f"  {stage} FAILED {url}: {error}", flush=True)
                    continue
                save(url, result)
                done += 1
                if done % 50 == 0:
                    print(f"  {stage} {done}/{len(urls)}", flush=True)
    finally:
        while not engines.empty():
            engines.get().quit()
    return {f"{stage}_now": done, f"{stage}_failed": failed}


def analyse(conn, args) -> dict:
    urls = [r[0] for r in conn.execute(
        """SELECT url FROM games WHERE username=?
           AND url NOT IN (SELECT url FROM game_analysis)
           AND url NOT IN (SELECT url FROM corpus_failures WHERE stage='analyse')
           ORDER BY end_time""", (USERNAME,))]
    pgns = {r["url"]: r["pgn"] for r in conn.execute(
        "SELECT url, pgn FROM games WHERE username=?", (USERNAME,))}

    def job(engine, url):
        t0 = time.monotonic()
        positions, refined = analyse_game(
            engine, pgns[url], args.fast_depth, args.deep_depth)
        return positions, refined, time.monotonic() - t0, \
            getattr(engine, "id", {}).get("name")

    def save(url, result):
        positions, refined, seconds, engine_name = result
        conn.executemany(
            """INSERT OR REPLACE INTO positions
               (url, ply, fen, turn, phase, move_san, move_uci, cp, best_uci, depth)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            [(url, i, p["fen"], p["turn"], p["phase"], p["move_san"],
              p["move_uci"], p["cp"], p["best_uci"], p["depth"])
             for i, p in enumerate(positions)])
        conn.executemany(
            "INSERT OR REPLACE INTO position_detail (url, ply, mate, pv) "
            "VALUES (?,?,?,?)",
            [(url, i, p["mate"], " ".join(p["pv"]))
             for i, p in enumerate(positions)])
        conn.execute("INSERT OR REPLACE INTO game_detail VALUES (?,?,1)",
                     (url, engine_name))
        conn.execute(
            "INSERT OR REPLACE INTO game_analysis VALUES (?,?,?,?,?,?)",
            (url, args.fast_depth, args.deep_depth, refined,
             round(seconds, 2), int(time.time())))
        conn.commit()

    return _run_stage(conn, urls, job, save, "analyse", args)


def tag(conn, args) -> dict:
    urls = [r[0] for r in conn.execute(
        """SELECT url FROM games WHERE username=?
           AND url IN (SELECT url FROM game_analysis)
           AND url NOT IN (SELECT url FROM motif_game WHERE version=?)
           AND url NOT IN (SELECT url FROM corpus_failures WHERE stage='tag')
           ORDER BY end_time""", (USERNAME, MOTIF_VERSION))]
    loaded = {url: _load_tagging_game(conn, url) for url in urls}

    def job(engine, url):
        return tag_game(engine, loaded[url])

    def save(url, result):
        conn.execute("DELETE FROM move_motif WHERE url=?", (url,))
        conn.executemany(
            "INSERT INTO move_motif (url, ply, version, tags, details) "
            "VALUES (?,?,?,?,?)",
            [(url, ply, MOTIF_VERSION, json.dumps(tags), json.dumps(details))
             for ply, tags, details in result["rows"]])
        conn.executemany(
            """INSERT INTO position_detail (url, ply, mate, pv) VALUES (?,?,?,?)
               ON CONFLICT(url, ply) DO UPDATE SET pv = excluded.pv""",
            [(url, ply, mate, pv) for ply, mate, pv in result["fills"]])
        conn.executemany(
            "INSERT OR REPLACE INTO threat_probe (url, ply, depth, cp, mate, pv) "
            "VALUES (?,?,?,?,?,?)",
            [(url, *probe) for probe in result["probes"]])
        conn.execute("INSERT OR REPLACE INTO motif_game VALUES (?,?,?)",
                     (url, MOTIF_VERSION, int(time.time())))
        conn.commit()

    return _run_stage(conn, urls, job, save, "tag", args)


def costly_plies(conn, url: str) -> list[int]:
    rows = conn.execute(
        "SELECT ply, turn, cp FROM positions WHERE url=? ORDER BY ply",
        (url,)).fetchall()
    out = []
    for a, b in zip(rows, rows[1:]):
        loss = max(0.0, mover_win_pct(a["cp"], a["turn"])
                   - mover_win_pct(b["cp"], a["turn"]))
        if classify(loss) in ("mistake", "blunder"):
            out.append(a["ply"])
    return out


def truth(conn, args) -> dict:
    urls = [r[0] for r in conn.execute(
        """SELECT url FROM games WHERE username=?
           AND url IN (SELECT url FROM game_analysis)
           AND url NOT IN (SELECT url FROM truth_game)
           AND url NOT IN (SELECT url FROM corpus_failures WHERE stage='truth')
           ORDER BY end_time""", (USERNAME,))]
    wanted = {}
    for url in urls:
        plies = set()
        for ply in costly_plies(conn, url):
            plies.update((ply, ply + 1))
        fens = {r["ply"]: r["fen"] for r in conn.execute(
            "SELECT ply, fen FROM positions WHERE url=?", (url,))}
        wanted[url] = [(ply, fens[ply]) for ply in sorted(plies)
                       if ply in fens]

    def job(engine, url):
        t0 = time.monotonic()
        rows = []
        for ply, fen in wanted[url]:
            board = chess.Board(fen)
            if board.is_game_over():
                cp = (-MATE_CP if board.turn == chess.WHITE else MATE_CP) \
                    if board.is_checkmate() else 0
                rows.append((ply, cp, 0 if board.is_checkmate() else None, ""))
                continue
            info = engine.analyse(
                board, chess.engine.Limit(depth=args.truth_depth))
            score = info["score"].white()
            pv = " ".join(m.uci() for m in info.get("pv", [])[:TRUTH_PV_PLIES])
            rows.append((ply,
                         max(-MATE_CP, min(MATE_CP,
                                           score.score(mate_score=MATE_CP))),
                         score.mate(), pv))
        return rows, time.monotonic() - t0

    def save(url, result):
        rows, seconds = result
        conn.executemany(
            "INSERT OR REPLACE INTO truth_position VALUES (?,?,?,?,?,?)",
            [(url, ply, args.truth_depth, cp, mate, pv)
             for ply, cp, mate, pv in rows])
        conn.execute("INSERT OR REPLACE INTO truth_game VALUES (?,?,?,?)",
                     (url, args.truth_depth,
                      len(costly_plies(conn, url)), round(seconds, 2)))
        conn.commit()

    return _run_stage(conn, urls, job, save, "truth", args)


def status(conn) -> dict:
    def count(sql, *a):
        return conn.execute(sql, a).fetchone()[0]
    costly = 0
    for (url,) in conn.execute(
            "SELECT url FROM game_analysis"):
        costly += len(costly_plies(conn, url))
    return {
        "corpus_games": count("SELECT COUNT(*) FROM corpus_game"),
        "analysed": count("SELECT COUNT(*) FROM game_analysis"),
        "tagged": count("SELECT COUNT(*) FROM motif_game WHERE version=?",
                        MOTIF_VERSION),
        "truth_done": count("SELECT COUNT(*) FROM truth_game"),
        "positions": count("SELECT COUNT(*) FROM positions"),
        "truth_positions": count("SELECT COUNT(*) FROM truth_position"),
        "costly_moves_both_colours": costly,
        "failures": count("SELECT COUNT(*) FROM corpus_failures"),
        "rating_range": conn.execute(
            "SELECT MIN(MIN(white_elo, black_elo)), "
            "MAX(MAX(white_elo, black_elo)) FROM corpus_game").fetchone(),
        "months": [r[0] for r in conn.execute(
            "SELECT DISTINCT source_month FROM corpus_game")],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default=os.path.expanduser(
        "~/workspace/chess-coach/game-corpus.db"))
    ap.add_argument("--month", default="2025-01",
                    help="Lichess archive month, YYYY-MM")
    ap.add_argument("--target", type=int, default=550)
    ap.add_argument("--stride", type=int, default=10)
    ap.add_argument("--rating-min", type=int, default=1000)
    ap.add_argument("--rating-max", type=int, default=1500)
    ap.add_argument("--player-cap", type=int, default=3)
    ap.add_argument("--min-plies", type=int, default=30)
    ap.add_argument("--fast-depth", type=int, default=12)
    ap.add_argument("--deep-depth", type=int, default=16)
    ap.add_argument("--truth-depth", type=int, default=18)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--stockfish", default=None)
    ap.add_argument("--max-seconds", type=float, default=None,
                    help="per-stage budget; re-run to continue")
    ap.add_argument("--skip-sample", action="store_true")
    ap.add_argument("--status-only", action="store_true")
    args = ap.parse_args()
    args.stockfish = stockfish_path(args.stockfish)

    conn = connect(args.db)
    if args.status_only:
        print(json.dumps(status(conn), indent=1, default=list))
        return 0
    summary = {}
    if not args.skip_sample:
        summary.update(sample(conn, args))
    for stage in (analyse, tag, truth):
        print(f"stage {stage.__name__} ...", flush=True)
        t0 = time.monotonic()
        summary.update(stage(conn, args))
        summary[f"{stage.__name__}_seconds"] = round(time.monotonic() - t0, 1)
        print(json.dumps(summary, default=list), flush=True)
    for key, value in {
            "source": "database.lichess.org standard rated archive (CC0)",
            "detector_depths": f"fast {args.fast_depth} deep {args.deep_depth}",
            "truth_depth": str(args.truth_depth),
            "rating_band": f"{args.rating_min}-{args.rating_max} both players",
            "built_by": "build_game_corpus.py"}.items():
        conn.execute("INSERT OR REPLACE INTO corpus_meta VALUES (?,?)",
                     (key, value))
    conn.commit()
    print(json.dumps({**summary, **status(conn)}, indent=1, default=list))
    return 0


if __name__ == "__main__":
    sys.exit(main())
