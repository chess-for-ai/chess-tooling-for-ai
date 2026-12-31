#!/usr/bin/env python3
"""Acceptance test: witness statements vs computed consensus.

PASS MARK (fixed before running, 2026-12-26): adopt witness design
iff C (coach + engine + board facts + witnesses) precision beats
A (computed consensus) by >=10 points at unclear rate <= A+20pts.
If B (coach + engine/position only) precision is within 5pts of C,
drop the witnesses. Otherwise keep computed consensus.

100 costly moves from a truth-labelled corpus, only moves with at
least one truth-defined concept true. Answers hidden from B/C
packets. A answers = row_consensus measured concepts (first by
precision) or unclear. B/C answers = one label from ALLOWED or
"unclear", judged blind (subagent/LLM or human) from packet files.
Precision = correct / answered; unclear rate reported separately.
"""
from __future__ import annotations
import argparse, collections, json, os, random, sqlite3, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chess
import vocabulary as vocab
from ensemble import chess_detect_themes, row_consensus, saulochess_vote, _cp_loss
import blunder_tutor_voter
from validate_primary import CONCEPT_TRUTH, load_rows
from witnesses import witness_statement, INSTRUCTION

ALLOWED = sorted(CONCEPT_TRUTH)
PASS_MARK = {"c_beats_a_precision_pts": 10,
             "c_unclear_max_excess_pts": 20,
             "b_within_c_pts_drop_witnesses": 5}


def _san_line(fen, pv):
    b, out = chess.Board(fen), []
    for uci in (pv or [])[:6]:
        try:
            m = chess.Move.from_uci(uci); out.append(b.san(m)); b.push(m)
        except Exception:
            break
    return out


def build_packets(db, n=100, seed=20261226):
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rows, coverage = load_rows(conn)
    pgns = {u: p for u, p in conn.execute("SELECT url,pgn FROM games")}
    eligible = [r for r in rows if any(
        r["truth"].get(tk) for tk in CONCEPT_TRUTH.values())]
    rng = random.Random(seed)
    sample = rng.sample(eligible, min(n, len(eligible)))
    themes = {}
    packets_b, packets_c, answers_a, truth = [], [], [], []
    for i, r in enumerate(sample):
        m = r["move"]
        if m["url"] not in themes:
            themes[m["url"]] = chess_detect_themes(pgns.get(m["url"], ""))
        ext_reply = themes[m["url"]].get(m["ply"] + 1, [])
        bt = blunder_tutor_voter.vote(
            m["fen"], m["uci"], m["best_uci"], _cp_loss(m),
            r["pv_before"], r["pv_after"]) if blunder_tutor_voter else None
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
        measured = [c for c in rc["measured_concepts"]
                    if c in CONCEPT_TRUTH]
        answers_a.append(measured[0] if measured else "unclear")
        truth.append({c: bool(r["truth"].get(tk))
                      for c, tk in CONCEPT_TRUTH.items()})
        board = chess.Board(m["fen"])
        best_san = board.san(chess.Move.from_uci(m["best_uci"])) \
            if m.get("best_uci") else None
        engine = {"position_fen": m["fen"], "color": m["color"],
                  "move_played": m["san"], "played_uci": m["uci"],
                  "best_move": best_san,
                  "best_line": _san_line(m["fen"], r["pv_before"]),
                  "wp_before": round(m["wp_before"], 1),
                  "wp_after": round(m["wp_after"], 1),
                  "clock_seconds": m.get("clock_before")}
        packets_b.append({"id": i, "engine": engine,
                          "allowed_labels": ALLOWED})
        stmt = witness_statement(
            fen=m["fen"], played_san=m["san"], played_uci=m["uci"],
            best_san=best_san, best_line_san=engine["best_line"],
            wp_before=engine["wp_before"], wp_after=engine["wp_after"],
            clock_seconds=engine["clock_seconds"], canonical=canonical,
            reply_uci=(r["pv_after"] or [None])[0], color=m["color"])
        packets_c.append({"id": i, **stmt, "allowed_labels": ALLOWED})
    return {"coverage": coverage, "eligible": len(eligible),
            "pass_mark": PASS_MARK, "instruction": INSTRUCTION,
            "packets_b": packets_b, "packets_c": packets_c,
            "answers_a": answers_a, "truth": truth}


def score(answers, truth):
    answered = [i for i, a in enumerate(answers) if a != "unclear"]
    correct = sum(1 for i in answered if truth[i].get(answers[i]))
    return {"n": len(answers), "answered": len(answered),
            "unclear": len(answers) - len(answered),
            "unclear_rate": round((len(answers) - len(answered))
                                  / len(answers), 3) if answers else None,
            "correct": correct,
            "precision": round(correct / len(answered), 3)
                         if answered else None}


def decide(a, b, c):
    if a["precision"] is None or c["precision"] is None:
        return "inconclusive: an arm answered nothing"
    if (b["precision"] is not None
            and abs(b["precision"] - c["precision"]) * 100
            <= PASS_MARK["b_within_c_pts_drop_witnesses"]
            and c["precision"] - a["precision"] >= 0.10):
        return "drop witnesses (B matches C); coach+engine suffices"
    if ((c["precision"] - a["precision"]) * 100
            >= PASS_MARK["c_beats_a_precision_pts"]
            and (c["unclear_rate"] - a["unclear_rate"]) * 100
            <= PASS_MARK["c_unclear_max_excess_pts"]):
        return "adopt witness design (C beats A by pass mark)"
    return "keep computed consensus (pass mark not met)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--answers-b")
    ap.add_argument("--answers-c")
    args = ap.parse_args()
    data = build_packets(args.db)
    with open(args.out, "w") as f:
        json.dump(data, f)
    result = {"pass_mark": PASS_MARK, "eligible": data["eligible"],
              "A_consensus": score(data["answers_a"], data["truth"])}
    if args.answers_b and args.answers_c:
        b = json.load(open(args.answers_b))
        c = json.load(open(args.answers_c))
        # accept list or {id: label}
        def norm(x):
            if isinstance(x, dict):
                return [x.get(str(i), x.get(i, "unclear"))
                        for i in range(len(data["truth"]))]
            return x
        result["B_engine_only"] = score(norm(b), data["truth"])
        result["C_witnesses"] = score(norm(c), data["truth"])
        result["decision"] = decide(result["A_consensus"],
                                    result["B_engine_only"],
                                    result["C_witnesses"])
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
