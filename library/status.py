#!/usr/bin/env python3
"""Says what is in the library and how fresh it is, without changing it. Prints JSON.
usage: status.py [games.db]      or set CHESS_COACH_DB
exit code 1 if the library doesn't match the contract (CONTRACT.md) or can't be opened."""
import datetime, json, os, pathlib, sqlite3, sys

HERE = pathlib.Path(__file__).resolve().parent
when = lambda t: datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC") if t else None

def problems(conn):
    """Everything the contract promises that this library doesn't have."""
    want = json.loads((HERE / "contract.json").read_text()); out = []
    try: found = conn.execute("SELECT contract FROM library_info").fetchone()[0]
    except (sqlite3.OperationalError, TypeError): found = None
    if found is None: out.append("it doesn't say which contract it follows: run pipeline.py once")
    elif found != want["contract"]: out.append(f"it follows contract {found}, not {want['contract']}: run update.py")
    for table, columns in want["tables"].items():
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if missing := [c for c in columns if c not in have]: out.append(f"{table} has no " + ", ".join(missing) if have else f"there is no table called {table}")
    return out

def status(path):
    conn = sqlite3.connect(pathlib.Path(path).expanduser().resolve().as_uri() + "?mode=ro", uri=True); bad = problems(conn)
    one = lambda q: conn.execute(q).fetchone()[0]
    try:
        s = {"games": one("SELECT count(*) FROM games"), "analysed": one("SELECT count(*) FROM game_analysis"), "newest_game": when(one("SELECT max(end_time) FROM games")),
             "waiting": one("SELECT count(*) FROM games WHERE rules = 'chess' AND url NOT IN (SELECT url FROM game_analysis)"),
             "set_aside": one("SELECT count(*) FROM processing_failures WHERE quarantined = 1"), "players": [r[0] for r in conn.execute("SELECT DISTINCT username FROM games")]}
        poll = conn.execute("SELECT last_poll_at, last_poll_ok, last_error FROM sync_state").fetchone()
        s |= {"last_checked": when(poll[0]), "last_check_worked": bool(poll[1]), "last_error": poll[2]} if poll else {"last_checked": None}
    except sqlite3.OperationalError as e: s = {}; bad.append(str(e))
    return {**s, "contract_ok": not bad, "problems": bad}

if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("CHESS_COACH_DB", "")
    if not path or path in ("-h", "--help"): sys.exit(__doc__)
    if not pathlib.Path(path).expanduser().exists(): sys.exit(f"There is no library at {path} yet. Run pipeline.py first.")
    s = status(path); print(json.dumps(s, indent=1)); sys.exit(0 if s["contract_ok"] else 1)
