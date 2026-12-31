#!/usr/bin/env python3
"""Corpus replay audit: classify every costly move in analysed games
and flag label/fact inconsistencies. Run after every classifier change.

Usage: audit_corpus.py <db> <username> [last_n]
"""
import collections
import json
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from chess_coach.moves import my_moves
from error_anatomy import attach_mate_fields, classify


def main():
    db, username = sys.argv[1], sys.argv[2]
    last_n = int(sys.argv[3]) if len(sys.argv) > 3 else None
    # Read-only: upstream connect() executes schema (a write), and an
    # audit must never mutate the database it is checking.
    uri = Path(db).expanduser().resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    moves = [m for m in my_moves(conn, username, time_class="rapid",
                                 last_n=last_n)
             if m["kind"] in ("mistake", "blunder")]
    attach_mate_fields(conn, moves)
    tags = {(u, p): json.loads(t) for u, p, t in
            conn.execute("SELECT url, ply, tags FROM move_motif")}
    pvs = {(u, p): (pv.split() if pv else []) for u, p, pv in
           conn.execute("SELECT url, ply, pv FROM position_detail")}
    flags = collections.Counter()
    mechanisms = collections.Counter()
    reasons = collections.Counter()
    flagged = []
    for m in moves:
        c = classify(m, tags.get((m["url"], m["ply"]), []),
                     pvs.get((m["url"], m["ply"]), []),
                     pvs.get((m["url"], m["ply"] + 1), []))
        mechanisms[c["mechanism"]] += 1
        if c["capture_reason"]:
            reasons[c["capture_reason"]] += 1
        # Explanation verifier: no unsupported tactical claims.
        text = c["explanation"].lower()
        if "pinned to the king" in text and not c["board_facts"].get("pinned_defenders"):
            c["audit_flags"].append("explanation_claims_pin_without_fact")
        if "loose" in text and not c["board_facts"].get("loose_pieces_after_move"):
            c["audit_flags"].append("explanation_claims_loose_without_fact")
        flags.update(c["audit_flags"])
        if c["audit_flags"]:
            flagged.append((m["url"], m["move_number"], m["san"],
                            c["audit_flags"]))
    print(f"costly moves audited: {len(moves)}")
    print("mechanisms:", dict(mechanisms.most_common()))
    print("capture reasons:", dict(reasons.most_common()))
    print("audit flags:", dict(flags) if flags else "none")
    for row in flagged[:20]:
        print("FLAGGED", row)
    return 1 if flags else 0


if __name__ == "__main__":
    raise SystemExit(main())
