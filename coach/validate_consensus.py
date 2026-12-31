#!/usr/bin/env python3
"""F6: score the COMBINED consensus verdict on a held-out game corpus.

Per-voter precision was measured; the combined verdict coaching
actually relies on never was. This runs every voter (ours+upstream
counted as one independence group, F3) over costly moves in a
truth-labelled corpus and scores corroborated_measured concepts
against depth-18 truth (GROUND-TRUTH.md definitions).

Only concepts with a truth definition can be scored; others are
counted as unscored, never assumed correct. Definitional/circular
concepts (conversion_collapse, time_trouble, and the T7-T9
depth-agreement gates allowed_mate/failed_to_punish/
capture_decision) are reported separately from the headline pooled
precision, per F5 disclosure.
"""
from __future__ import annotations
import argparse, collections, json, os, sqlite3, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vocabulary as vocab
from ensemble import (chess_detect_themes, row_consensus,
                      saulochess_vote, _cp_loss)
import blunder_tutor_voter
from validate_primary import CONCEPT_TRUTH, load_rows

CIRCULAR = {"conversion_collapse", "time_trouble", "allowed_mate",
            "failed_to_punish", "capture_decision"}

def score_consensus(rows, pgns):
    themes = {u: chess_detect_themes(p) for u, p in pgns.items()}
    per_concept = collections.defaultdict(lambda: [0,0])  # tp, fires
    status_counts = collections.Counter()
    unscored = collections.Counter()
    for r in rows:
        m = r["move"]
        bt = blunder_tutor_voter.vote(m["fen"], m["uci"], m["best_uci"],
                                      _cp_loss(m), r["pv_before"],
                                      r["pv_after"]) \
            if blunder_tutor_voter else None
        ext_reply = themes.get(m["url"], {}).get(m["ply"] + 1, [])
        canonical = {}
        for voter, (concepts, _u) in {
            "ours": vocab.ours_canonical(r["classified"]),
            "upstream": vocab.upstream_canonical(
                [t for t in r["tags"] if t != "untagged"]),
            "chess_detect": vocab.chess_detect_canonical(ext_reply),
            "blunder_tutor": vocab.blunder_tutor_canonical(bt),
            "saulochess": vocab.saulochess_canonical(
                saulochess_vote(m["fen"], m["uci"])),
        }.items():
            canonical[voter] = sorted(concepts)
        rc = row_consensus({"canonical": canonical})
        status_counts[rc["status"]] += 1
        for concept in rc["measured_concepts"]:
            truth_key = CONCEPT_TRUTH.get(concept)
            if truth_key is None:
                unscored[concept] += 1
                continue
            per_concept[concept][1] += 1
            if r["truth"].get(truth_key):
                per_concept[concept][0] += 1
    def pooled(exclude):
        tp = sum(v[0] for k,v in per_concept.items() if k not in exclude)
        fires = sum(v[1] for k,v in per_concept.items() if k not in exclude)
        return {"tp": tp, "fires": fires,
                "precision": round(tp/fires,3) if fires else None}
    return {
        "costly_moves": len(rows),
        "status_counts": dict(status_counts),
        "per_concept": {k: {"tp":v[0],"fires":v[1],
                            "precision": round(v[0]/v[1],3) if v[1] else None,
                            "circular_or_definitional": k in CIRCULAR}
                        for k,v in sorted(per_concept.items())},
        "unscored_measured_concepts": dict(unscored),
        "pooled_all_scored": pooled(set()),
        "pooled_excluding_circular": pooled(CIRCULAR),
    }

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    args = ap.parse_args()
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    rows, coverage = load_rows(conn)
    pgns = {u:p for u,p in conn.execute("SELECT url,pgn FROM games")}
    result = score_consensus(rows, pgns)
    print(json.dumps({"coverage":coverage, **result}, indent=1))
    return 0
if __name__ == "__main__":
    sys.exit(main())
