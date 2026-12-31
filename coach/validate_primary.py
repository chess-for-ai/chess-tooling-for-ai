#!/usr/bin/env python3
"""T3: validate error_anatomy primary labels on the T1 game corpus.

Detector = error_anatomy.classify on the detector layer (depth 12/16,
PV5, motif tags), exactly as coaching reports run it. Truth =
ground_truth.truth_labels on the depth-18 truth layer (see
GROUND-TRUTH.md, pre-registered before corpus results). Universe =
costly moves (win-chance loss >= 10, detector layer), both colours,
in games that are analysed, tagged and truth-done. Precision/recall
are only meaningful inside that universe; quote them that way.

Primary is a severity hierarchy, so recall for lower labels is partly
masking by higher ones: for each truth label we also report which
primary took precedence on the misses. Axis-level scores (context,
decision, mechanism) are reported alongside for the same reason.
Descriptive buckets (endgame_technique, pawn_structure, king_safety,
calculation_or_plan) are scored by size, win-chance share and overlap
with a tactical truth, per GROUND-TRUTH.md.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sqlite3
import sys

PRIMARY_LABELS = [
    "time_trouble", "allowed_mate", "missed_mate", "conversion_collapse",
    "left_piece_en_prise", "walked_into_tactic", "failed_to_punish",
    "endgame_technique", "capture_decision", "pawn_structure",
    "king_safety", "calculation_or_plan",
]
DESCRIPTIVE = {"endgame_technique", "pawn_structure", "king_safety",
               "calculation_or_plan"}
# Axis detectors scored against a (sub-)truth: name -> (row predicate key
# in the classified dict, truth key). Predicates are resolved in
# axis_fires() so the classified dict stays the single source.
# Ours ensemble vote (vocabulary.ours_canonical: union of primary /
# mechanism / decision / capture_reason) scored concept-by-concept --
# this is the exact path vocabulary.MEASURED tiers gate, so T3 tiers
# come from here, not from the primary alone (e.g. hanging_piece also
# fires via capture_reason=undefended). Concepts with no truth
# definition are reported with fires only: pinned_defender,
# overloaded_defender, exposed_piece, trapped_piece, quiet_positional.
CONCEPT_TRUTH = {
    "allowed_mate": "allowed_mate",
    "missed_mate": "missed_mate",
    "hanging_piece": "left_piece_en_prise",
    "walked_into_tactic": "walked_into_tactic",
    "failed_to_punish": "failed_to_punish",
    "capture_decision": "capture_decision",
    "bad_capture": "capture_decision",
    "bad_trade": "bad_trade_truth",
    "missed_capture": "missed_capture_truth",
    "missed_check": "missed_check_truth",
    "material_loss_refuted": "material_loss_refuted",
    "conversion_collapse": "conversion_collapse",
    "time_trouble": "time_trouble",
    "pawn_structure": "pawn_structure",
    "endgame_technique": "endgame_technique",
    "king_safety": "king_safety",
    "calculation_or_plan": "calculation_or_plan",
}
CONCEPTS_NO_TRUTH = ["pinned_defender", "overloaded_defender",
                     "exposed_piece", "trapped_piece", "quiet_positional"]
AXIS_SCORES = [
    ("context_conversion_collapse", "conversion_collapse"),
    ("context_time_trouble", "time_trouble"),
    ("decision_missed_capture", "missed_capture_truth"),
    ("decision_missed_check", "missed_check_truth"),
    ("mechanism_bad_trade", "bad_trade_truth"),
    ("decision_capture_choice", "capture_decision"),
    ("mechanism_forcing_sequence", "material_loss_refuted"),
]


def axis_fires(name: str, classified: dict) -> bool:
    if name == "context_conversion_collapse":
        return "conversion_collapse" in classified["context"]
    if name == "context_time_trouble":
        return "time_trouble" in classified["context"]
    if name == "decision_missed_capture":
        return classified["decision"] == "missed_capture_opportunity"
    if name == "decision_missed_check":
        return classified["decision"] == "missed_check_opportunity"
    if name == "mechanism_bad_trade":
        return classified["mechanism"] == "bad_trade"
    if name == "decision_capture_choice":
        return classified["decision"] in ("greedy_capture_over_quiet",
                                          "wrong_capture_choice")
    if name == "mechanism_forcing_sequence":
        return classified["mechanism"] == "forcing_sequence"
    raise KeyError(name)


def _pr(tp: int, fires: int, truth_n: int) -> dict:
    return {
        "fires": fires, "truth_n": truth_n, "tp": tp,
        "precision": round(tp / fires, 3) if fires else None,
        "recall": round(tp / truth_n, 3) if truth_n else None,
    }


def score(rows: list[dict]) -> dict:
    """rows: {classified, truth, wp_loss, url, ply, san}. Pure; tested."""
    total = len(rows)
    total_wp = sum(r["wp_loss"] for r in rows) or 1.0
    by_primary = {}
    for label in PRIMARY_LABELS:
        fired = [r for r in rows if r["classified"]["primary"] == label]
        truth_rows = [r for r in rows if r["truth"].get(label)]
        tp = sum(1 for r in fired if r["truth"].get(label))
        entry = _pr(tp, len(fired), len(truth_rows))
        entry["wp_share_pct"] = round(
            100 * sum(r["wp_loss"] for r in fired) / total_wp, 1)
        # Masking: truth held but a different primary took precedence.
        masked = collections.Counter(
            r["classified"]["primary"] for r in truth_rows
            if r["classified"]["primary"] != label)
        entry["masked_by"] = dict(masked.most_common())
        if label in DESCRIPTIVE:
            entry["tactical_overlap"] = sum(
                1 for r in fired if r["truth"]["_facts"]["any_tactical"])
            entry["tactical_overlap_pct"] = round(
                100 * entry["tactical_overlap"] / len(fired), 1) if fired else None
        entry["false_positive_examples"] = [
            {"url": r["url"], "ply": r["ply"], "san": r["san"],
             "wp_loss": round(r["wp_loss"], 1)}
            for r in sorted((r for r in fired if not r["truth"].get(label)),
                            key=lambda r: -r["wp_loss"])[:3]]
        by_primary[label] = entry

    axis = {}
    for name, truth_key in AXIS_SCORES:
        fired = [r for r in rows if axis_fires(name, r["classified"])]
        truth_n = sum(1 for r in rows if r["truth"].get(truth_key))
        tp = sum(1 for r in fired if r["truth"].get(truth_key))
        axis[name] = {**_pr(tp, len(fired), truth_n), "truth": truth_key}

    import vocabulary as vocab
    concept_votes = [vocab.ours_canonical(r["classified"])[0]
                     for r in rows]
    ours_concepts = {}
    for concept, truth_key in CONCEPT_TRUTH.items():
        fired = [i for i, v in enumerate(concept_votes)
                 if concept in v]
        truth_n = sum(1 for r in rows if r["truth"].get(truth_key))
        tp = sum(1 for i in fired if rows[i]["truth"].get(truth_key))
        ours_concepts[concept] = {**_pr(tp, len(fired), truth_n),
                                  "truth": truth_key}
    for concept in CONCEPTS_NO_TRUTH:
        ours_concepts[concept] = {
            "fires": sum(1 for v in concept_votes if concept in v),
            "truth": None, "precision": None, "recall": None}

    conversion = {k: sum(1 for r in rows if r["truth"].get(k))
                  for k in ("conversion_collapse", "conversion_70_50",
                            "conversion_80_50", "conversion_75_40")}
    truth_counts = {label: sum(1 for r in rows if r["truth"].get(label))
                    for label in PRIMARY_LABELS}
    return {
        "costly_moves": total,
        "total_wp_loss": round(total_wp, 1),
        "by_primary": by_primary,
        "axis": axis,
        "ours_concepts": ours_concepts,
        "truth_counts": truth_counts,
        "conversion_sensitivity": conversion,
        "any_tactical_truth": sum(
            1 for r in rows if r["truth"]["_facts"]["any_tactical"]),
        "residual_calculation_or_plan": by_primary["calculation_or_plan"],
    }


def load_rows(conn: sqlite3.Connection) -> tuple[list[dict], dict]:
    """Classify every costly move (both colours) that has tags + truth.

    my_moves(who='both') returns game colour in 'color' (the corpus
    stores white for every game); the mover is 'white' when mine else
    'black'. classify() and truth_labels() both need mover colour, so
    override before either sees the move.
    """
    from chess_coach.moves import my_moves
    from error_anatomy import attach_mate_fields, classify
    from ground_truth import truth_labels

    conn.row_factory = sqlite3.Row
    tagged = {r[0] for r in conn.execute("SELECT url FROM motif_game")}
    truth_done = {r[0] for r in conn.execute("SELECT url FROM truth_game")}
    analysed = {r[0] for r in conn.execute("SELECT url FROM game_analysis")}
    usable = analysed & tagged & truth_done
    tags = {(u, p): json.loads(t) for u, p, t in
            conn.execute("SELECT url, ply, tags FROM move_motif")}
    pvs = {(u, p): (pv.split() if pv else []) for u, p, pv in
           conn.execute("SELECT url, ply, pv FROM position_detail")}
    truth = {(u, p): {"cp": cp, "mate": mate,
                      "pv": pv.split() if pv else []}
             for u, p, cp, mate, pv in conn.execute(
                 "SELECT url, ply, cp, mate, pv FROM truth_position")}

    costly = []
    for move in my_moves(conn, "lichess-corpus", time_class="rapid",
                         who="both"):
        if move["url"] not in usable or move["kind"] not in ("mistake",
                                                            "blunder"):
            continue
        move = dict(move)
        move["color"] = "white" if move["mine"] else "black"
        costly.append(move)
    # Detector-layer mate fields (position_detail), never truth layer.
    attach_mate_fields(conn, costly)

    rows, skipped_no_truth = [], 0
    for move in costly:
        before = truth.get((move["url"], move["ply"]))
        after = truth.get((move["url"], move["ply"] + 1))
        if before is None or after is None:
            skipped_no_truth += 1
            continue
        classified = classify(move, tags.get((move["url"], move["ply"]), []),
                              pvs.get((move["url"], move["ply"]), []),
                              pvs.get((move["url"], move["ply"] + 1), []))
        rows.append({
            "classified": classified,
            "truth": truth_labels(move, before, after),
            "wp_loss": move["wp_loss"], "url": move["url"],
            "ply": move["ply"], "san": move["san"],
            # For validate_consensus.py (F6): full voter inputs.
            "move": move,
            "tags": tags.get((move["url"], move["ply"]), []),
            "pv_before": pvs.get((move["url"], move["ply"]), []),
            "pv_after": pvs.get((move["url"], move["ply"] + 1), []),
        })
    coverage = {
        "corpus_games": conn.execute(
            "SELECT COUNT(*) FROM corpus_game").fetchone()[0],
        "analysed": len(analysed), "tagged": len(tagged),
        "truth_done": len(truth_done), "usable_games": len(usable),
        "costly_scored": len(rows),
        "costly_skipped_no_truth": skipped_no_truth,
    }
    return rows, coverage


def render_md(result: dict, coverage: dict) -> str:
    lines = [
        "# T3 — primary-label validation on the T1 game corpus",
        "",
        f"Coverage: {coverage['usable_games']} usable games "
        f"(analysed {coverage['analysed']}, tagged {coverage['tagged']}, "
        f"truth {coverage['truth_done']} of {coverage['corpus_games']} "
        f"sampled); {result['costly_moves']} costly moves scored, "
        f"{coverage['costly_skipped_no_truth']} skipped (no truth row). "
        "Universe: costly moves only, both colours. Truth: depth-18 "
        "layer, GROUND-TRUTH.md definitions.",
        "",
        "| primary | fires | truth_n | precision | recall | wp share % |",
        "|---|---|---|---|---|---|",
    ]
    for label in PRIMARY_LABELS:
        e = result["by_primary"][label]
        lines.append(
            f"| {label} | {e['fires']} | {e['truth_n']} | "
            f"{e['precision']} | {e['recall']} | {e['wp_share_pct']} |")
    lines += ["", "Masking (truth held, other primary took precedence):"]
    for label in PRIMARY_LABELS:
        masked = result["by_primary"][label]["masked_by"]
        if masked:
            lines.append(f"- {label}: {masked}")
    lines += ["", "Descriptive buckets (tactical-truth overlap = error):"]
    for label in sorted(DESCRIPTIVE):
        e = result["by_primary"][label]
        lines.append(
            f"- {label}: {e['fires']} fires, {e['wp_share_pct']}% of wp, "
            f"tactical overlap {e['tactical_overlap']} "
            f"({e['tactical_overlap_pct']}%)")
    lines += ["", "Axis scores:"]
    for name, e in result["axis"].items():
        lines.append(
            f"- {name} vs {e['truth']}: P{e['precision']} "
            f"R{e['recall']} (fires {e['fires']}, truth {e['truth_n']})")
    lines += ["", "Ours ensemble-vote concepts (exact gated path):"]
    for concept, e in result["ours_concepts"].items():
        if e["truth"] is None:
            lines.append(f"- {concept}: fires {e['fires']}, "
                         "no truth definition (unvalidatable here)")
        else:
            lines.append(
                f"- {concept} vs {e['truth']}: P{e['precision']} "
                f"R{e['recall']} (fires {e['fires']}, "
                f"truth {e['truth_n']})")
    lines += ["",
              f"Conversion sensitivity (truth counts): "
              f"{result['conversion_sensitivity']}",
              f"Any tactical truth: {result['any_tactical_truth']} / "
              f"{result['costly_moves']} costly moves."]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default=os.path.expanduser(
        "~/workspace/chess-coach/game-corpus.db"))
    ap.add_argument("--out", default=None, help="write markdown report here")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    rows, coverage = load_rows(conn)
    if not rows:
        print(json.dumps({"coverage": coverage,
                          "error": "no usable costly moves yet"}, indent=1))
        return 1
    result = score(rows)
    if args.out:
        with open(args.out, "w") as fh:
            fh.write(render_md(result, coverage))
    if args.json:
        print(json.dumps({"coverage": coverage, **result}, indent=1))
    else:
        print(render_md(result, coverage))
    return 0


if __name__ == "__main__":
    sys.exit(main())
