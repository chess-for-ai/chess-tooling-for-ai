"""Game-corpus builder tests: sampling filter, costly-ply definition,
schema parity with the player DB, and resume behaviour. No network, no engine:
the stages that need Stockfish are exercised by real corpus builds."""
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import build_game_corpus as corpus


def _headers(**over):
    h = {"Event": "Rated Rapid game", "Termination": "Normal",
         "WhiteElo": "1200", "BlackElo": "1350", "TimeControl": "600+0"}
    h.update(over)
    return h


def test_candidate_filter():
    assert corpus._candidate(_headers(), 1000, 1500)
    assert corpus._candidate(_headers(TimeControl="900+10"), 1000, 1500)
    # wrong time control class / band / termination / bot all rejected
    assert not corpus._candidate(_headers(Event="Rated Blitz game"),
                                 1000, 1500)
    assert not corpus._candidate(_headers(WhiteElo="1600"), 1000, 1500)
    assert not corpus._candidate(_headers(BlackElo="999"), 1000, 1500)
    assert not corpus._candidate(_headers(Termination="Time forfeit"),
                                 1000, 1500)
    assert not corpus._candidate(_headers(WhiteTitle="BOT"), 1000, 1500)
    assert not corpus._candidate(_headers(TimeControl="180+0"), 1000, 1500)
    assert not corpus._candidate(_headers(WhiteElo="?"), 1000, 1500)


def test_plies_parses_and_rejects():
    assert corpus._plies("1. e4 e5 2. Nf3 Nc6 *") == 4
    assert corpus._plies("1. e4 e5 2. Ke3 *") is None  # illegal move


def _synthetic_db():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    conn = corpus.connect(path)
    conn.execute(
        "INSERT INTO games VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        ("https://lichess.org/test", corpus.USERNAME, 0, "rapid", "600+0",
         "chess", 1, "white", 1200, 1200, "win", "1. e4 e5 *"))
    conn.execute(
        "INSERT INTO corpus_game VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        ("https://lichess.org/test", "a", "b", 1200, 1300, "2025.01.01",
         "C20", "King's Pawn", "1-0", "2025-01", 10))
    # ply0 white 0cp -> ply1 -300 (white blunder); ply1 black to move
    # -300 -> ply2 -280 (black fine); ply2 white -280 -> ply3 0 (white
    # gains, not costly: loss is floored at 0, never negative-costly)
    for ply, turn, cp in [(0, "white", 0), (1, "black", -300),
                          (2, "white", -280), (3, "black", 0)]:
        conn.execute(
            "INSERT INTO positions VALUES (?,?,?,?,?,?,?,?,?,?)",
            ("https://lichess.org/test", ply, "fen", turn, "opening",
             None, None, cp, None, 12))
    conn.commit()
    return conn


def test_costly_plies_both_colours_mistake_threshold():
    conn = _synthetic_db()
    assert corpus.costly_plies(conn, "https://lichess.org/test") == [0]


def test_schema_matches_player_db_tables_plus_truth():
    conn = _synthetic_db()
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    # every table the coaching/ensemble code reads from the player DB
    assert {"games", "positions", "position_detail", "game_analysis",
            "game_detail", "move_motif", "motif_game",
            "threat_probe"} <= tables
    # plus the independent truth layer and bookkeeping
    assert {"truth_position", "truth_game", "corpus_game",
            "corpus_failures", "corpus_meta"} <= tables


def test_sample_resume_no_network_when_target_met():
    conn = _synthetic_db()

    class Args:
        target = 1
        month = "2025-01"
        stride = 10
        rating_min = 1000
        rating_max = 1500
        player_cap = 3
        min_plies = 30
        max_seconds = None

    out = corpus.sample(conn, Args())
    assert out == {"sampled_now": 0, "corpus_games": 1,
                   "scanned": 0, "matched": 0}
