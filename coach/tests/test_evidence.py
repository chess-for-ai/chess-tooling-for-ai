"""evidence.py: the commands, their options, and that none can write."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from test_witness_tools import URL, make_db


def run(*args, db=None, stdin=None, script="evidence.py"):
    env = dict(os.environ, CHESS_COACH_USERNAME="testuser", CHESS_COACH_DB=db or "")
    r = subprocess.run([sys.executable, os.path.join(ROOT, script), *args], env=env, input=stdin, capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr


def library():
    path = os.path.join(tempfile.mkdtemp(), "t.db")
    make_db(path).close()
    return path


def test_lists_commands_and_options():
    code, out, _ = run()
    assert code == 0 and "coaching_report" in out and "get_game" in out and "refresh" not in out
    code, out, _ = run("position_search", "--help")
    assert code == 0 and "--max-clock-seconds" in out


def test_answers_in_json_and_leaves_the_database_alone():
    db = library()
    before = open(db, "rb").read()
    code, out, err = run("get_game", URL, db=db)
    assert code == 0, err
    assert json.loads(out)["critical_moments"]
    code, out, err = run("position_search", "--limit", "3", db=db)
    assert code == 0 and "positions" in json.loads(out), err
    assert open(db, "rb").read() == before


def test_connection_cannot_write():
    os.environ["CHESS_COACH_USERNAME"] = "testuser"
    import evidence
    evidence.USERNAME, evidence.DB_PATH = "testuser", library()
    try:
        evidence.connect_ro().execute("DELETE FROM games")
    except sqlite3.OperationalError:
        return
    raise AssertionError("a report was able to write")


def test_mistakes_are_explained():
    code, out, _ = run("get_game", "12345", db=library())
    assert code == 1 and "pipeline.py" in json.loads(out)["error"]
    code, out, _ = run("weakness_report", "--time-class", "fast", db=library())
    assert code == 1 and "time_class" in json.loads(out)["error"]
    code, _, err = run("weakness_report")
    assert code != 0 and "CHESS_COACH_DB" in err


def test_stops_on_a_library_it_was_not_made_for():
    db = library()
    conn = sqlite3.connect(db); conn.execute("UPDATE library_info SET contract = 2"); conn.commit(); conn.close()
    code, _, err = run("analysis_status", db=db)
    assert code != 0 and "contract 2" in err, err
