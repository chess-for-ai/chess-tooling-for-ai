#!/usr/bin/env python3
"""Witness retest (planned on 2026-12-26, before running).

Fresh month corpus, 420 costly moves with a concrete cause, only
concrete labels allowed. Arms: main label, consensus, coach+engine,
coach+witnesses (judging model: Muse Spark subagents, blinded,
separate judges per arm). Scoring +1 right / -1 wrong / 0 unclear,
paired move-by-move; adopt witnesses only if they beat BOTH main
label and coach+engine with bootstrap 95% CI lower bound > 0.
"""
from __future__ import annotations
import argparse, json, os, random, sqlite3, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chess
import vocabulary as vocab
from ensemble import chess_detect_themes, row_consensus, saulochess_vote, _cp_loss
import blunder_tutor_voter
from validate_primary import CONCEPT_TRUTH, load_rows
from witnesses import witness_statement, INSTRUCTION

CONCRETE = ["allowed_mate", "missed_mate", "hanging_piece",
            "walked_into_tactic", "failed_to_punish", "capture_decision",
            "bad_trade", "missed_capture", "missed_check",
            "material_loss_refuted"]
JUDGING_MODEL = "Muse Spark subagents (blinded, separate per arm)"
N = 420
SEED = 20261226


def _san_line(fen, pv):
    b, out = chess.Board(fen), []
    for uci in (pv or [])[:6]:
        try:
            m = chess.Move.from_uci(uci); out.append(b.san(m)); b.push(m)
        except Exception:
            break
    return out


def build(db, n=N, seed=SEED):
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rows, coverage = load_rows(conn)
    pgns = {u: p for u, p in conn.execute("SELECT url,pgn FROM games")}
    eligible = [r for r in rows if any(
        r["truth"].get(CONCEPT_TRUTH[c]) for c in CONCRETE)]
    rng = random.Random(seed)
    sample = rng.sample(eligible, min(n, len(eligible)))
    themes, packets_b, packets_c = {}, [], []
    ans_main, ans_cons, truth = [], [], []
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
        main = vocab.OURS_PRIMARY.get(r["classified"]["primary"])
        ans_main.append(main if main in CONCRETE else "unclear")
        rc = row_consensus({"canonical": canonical})
        measured = [c for c in rc["measured_concepts"] if c in CONCRETE]
        ans_cons.append(measured[0] if measured else "unclear")
        truth.append({c: bool(r["truth"].get(CONCEPT_TRUTH[c]))
                      for c in CONCRETE})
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
                          "allowed_labels": CONCRETE})
        not_run = (("blunder_tutor",) if bt is None and getattr(
            blunder_tutor_voter, "_GENERATE", None) is None else ())
        stmt = witness_statement(
            fen=m["fen"], played_san=m["san"], played_uci=m["uci"],
            best_san=best_san, best_line_san=engine["best_line"],
            wp_before=engine["wp_before"], wp_after=engine["wp_after"],
            clock_seconds=engine["clock_seconds"], canonical=canonical,
            reply_uci=(r["pv_after"] or [None])[0], color=m["color"],
            main_label=r["classified"]["primary"], not_run=not_run)
        packets_c.append({"id": i, **stmt, "allowed_labels": CONCRETE})
    return {"coverage": coverage, "eligible": len(eligible),
            "n": len(sample), "concrete_labels": CONCRETE,
            "judging_model": JUDGING_MODEL, "instruction": INSTRUCTION,
            "packets_engine": packets_b, "packets_witnesses": packets_c,
            "answers_main": ans_main, "answers_consensus": ans_cons,
            "truth": truth}


def per_move_scores(answers, truth):
    return [0 if a == "unclear" else (1 if t.get(a) else -1)
            for a, t in zip(answers, truth)]


def summarise(answers, truth):
    s = per_move_scores(answers, truth)
    answered = sum(1 for a in answers if a != "unclear")
    correct = sum(1 for x in s if x == 1)
    return {"n": len(s), "answered": answered,
            "unclear": len(s) - answered, "correct": correct,
            "wrong": answered - correct,
            "precision": round(correct / answered, 3) if answered else None,
            "mean_score": round(sum(s) / len(s), 4) if s else None,
            "total_score": sum(s)}


def paired_ci(a_scores, b_scores, seed=SEED, resamples=10000):
    """Bootstrap 95% CI for mean(a-b), paired move by move."""
    diffs = [a - b for a, b in zip(a_scores, b_scores)]
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(sum(rng.choices(diffs, k=n)) / n
                   for _ in range(resamples))
    return {"mean_diff": round(sum(diffs) / n, 4),
            "ci95": [round(means[int(0.025 * resamples)], 4),
                     round(means[int(0.975 * resamples) - 1], 4)]}


def decide(scores_by_arm, truth):
    wit = per_move_scores(scores_by_arm["witnesses"], truth)
    vs_main = paired_ci(wit, per_move_scores(scores_by_arm["main"], truth))
    vs_engine = paired_ci(wit, per_move_scores(scores_by_arm["engine"], truth))
    adopt = vs_main["ci95"][0] > 0 and vs_engine["ci95"][0] > 0
    return {"witnesses_vs_main": vs_main,
            "witnesses_vs_engine": vs_engine,
            "decision": ("adopt witnesses" if adopt else
                         "keep v2.3.1 consensus behaviour "
                         "(witnesses did not beat both with CI>0)")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--answers-engine")
    ap.add_argument("--answers-witnesses")
    args = ap.parse_args()
    data = build(args.db)
    with open(args.out, "w") as f:
        json.dump(data, f)
    result = {"eligible": data["eligible"], "n": data["n"],
              "judging_model": JUDGING_MODEL,
              "main": summarise(data["answers_main"], data["truth"]),
              "consensus": summarise(data["answers_consensus"],
                                     data["truth"])}
    if args.answers_engine and args.answers_witnesses:
        def norm(path):
            x = json.load(open(path))
            if isinstance(x, dict):
                return [x.get(str(i), x.get(i, "unclear"))
                        for i in range(data["n"])]
            return x
        eng, wit = norm(args.answers_engine), norm(args.answers_witnesses)
        result["engine"] = summarise(eng, data["truth"])
        result["witnesses"] = summarise(wit, data["truth"])
        result.update(decide(
            {"main": data["answers_main"], "engine": eng,
             "witnesses": wit}, data["truth"]))
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
