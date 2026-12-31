#!/usr/bin/env python3
"""v2 coaching output: precision-gated, narrative, trend-aware.

Coaching output that uses the v2 ensemble instead of raw labels. Three rules, enforced in
code rather than in prose:

1. Precision gating. A cause is coaching-grade only when independent
   voter groups corroborate it and at least one supporter is
   corpus-measured (ensemble.row_consensus; ours+upstream count as
   one group, F3). Corroboration by unmeasured voters is
   reported as a hypothesis; disagreement/single-voter moves are
   "unclear", with our board-fact primary label shown but never
   dressed up as confirmed.
2. No double counting. Each costly move's win-chance loss is
   attributed once: to its measured concept if it has one, else to
   its corroborated concept, else to our primary label. Concept
   tables therefore sum to the total win chance lost.
3. Trends are win-chance lost per game by cause over chronological
   blocks (denominator = all games in the block, including games
   with no costly move), never shares of a shrinking total. A
   direction word is only used when a permutation test on per-game
   values puts the change beyond the noise band (F4: fixed thresholds
   called unchanged players up/down most of the time); otherwise
   direction is withheld and the numbers stand alone.

The report is evidence, not coaching judgement: it states what
happened, how well each cause is measured, and which causes are
going down or not. Focus/practice decisions stay in the chat.

Usage: coaching_report.py <db> <username> [last_n] [trend_n]
"""
from __future__ import annotations

import collections
import datetime
import random
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import vocabulary as vocab

# Umbrella concepts agree with their specialisations; for attribution
# the specific child is the more useful cause name.
_UMBRELLAS = {"walked_into_tactic", "failed_to_punish",
              "material_loss_refuted", "hanging_piece"}


def _attributed_concept(row: dict) -> tuple[str, str]:
    """(cause, evidence_status) attributing this move exactly once."""
    consensus = row["consensus"]
    validated = consensus["measured_concepts"]
    if validated:
        def best_precision(concept):
            return max(
                (vocab.MEASURED.get((s["voter"], concept), (0,))[0]
                 for s in consensus["supporters"].get(concept, [])
                 if s["tier"] in ("strong", "measured")),
                default=0)
        # Highest measured precision wins; specific beats umbrella;
        # alphabetical last so the choice is deterministic.
        cause = sorted(
            validated,
            key=lambda c: (-best_precision(c), c in _UMBRELLAS, c))[0]
        return cause, "corroborated_measured"
    supported = consensus["supported_concepts"]
    if supported:
        cause = sorted(supported,
                       key=lambda c: (c in _UMBRELLAS, c))[0]
        return cause, "corroborated_unmeasured_only"
    return row["ours_primary"], "unclear"


def _cause_table(rows: list[dict], games: int) -> list[dict]:
    """Attributed causes over `rows`, wp/game against `games`.

    One row per cause, with the evidence-status breakdown inside it:
    the same cause can be validated on one move and unclear on
    another, and splitting it into two rows would both confuse the
    reader and corrupt trend directions keyed by cause name.
    """
    groups: dict[str, list[tuple[str, dict]]] = \
        collections.defaultdict(list)
    for row in rows:
        cause, status = _attributed_concept(row)
        groups[cause].append((status, row))
    table = []
    for cause, members in groups.items():
        wp = sum(r["wp_loss"] for _, r in members)
        by_status = {}
        for status in ("corroborated_measured",
                       "corroborated_unmeasured_only",
                       "unclear"):
            subset = [r for s, r in members if s == status]
            if subset:
                by_status[status] = {
                    "moves": len(subset),
                    "wp_loss": round(sum(r["wp_loss"] for r in subset), 1),
                }
        examples = sorted(members, key=lambda m: -m[1]["wp_loss"])[:3]
        table.append({
            "cause": cause,
            "by_status": by_status,
            "moves": len(members),
            "games_affected": len({r["url"] for _, r in members}),
            "wp_loss": round(wp, 1),
            "wp_loss_per_game": round(wp / games, 2) if games else None,
            "examples": [{
                "url": r["url"], "move_number": r["move_number"],
                "san": r["san"], "wp_loss": r["wp_loss"],
                "evidence_status": status,
                "supporters": r["consensus"]["supporters"].get(cause, []),
            } for status, r in examples],
        })
    return sorted(table, key=lambda t: -t["wp_loss"])


def _primary_table(rows: list[dict], games: int) -> list[dict]:
    """Our 100%-coverage primary labels, each with its trust tier.

    Kept alongside the gated table because gated concepts cover only
    part of the loss; the tier column stops an unvalidated primary
    label reading as a confirmed cause.
    """
    groups: dict[str, list[dict]] = collections.defaultdict(list)
    for row in rows:
        groups[row["ours_primary"]].append(row)
    table = []
    for primary, members in groups.items():
        wp = sum(r["wp_loss"] for r in members)
        measured = vocab.PRIMARY_MEASURED.get(primary)
        table.append({
            "primary": primary,
            "trust_tier": vocab.primary_tier(primary),
            "corpus_precision": measured[0] if measured else None,
            "tier_note": measured[3] if measured else "",
            "moves": len(members),
            "wp_loss": round(wp, 1),
            "wp_loss_per_game": round(wp / games, 2) if games else None,
        })
    return sorted(table, key=lambda t: -t["wp_loss"])


def _blocks(games: list[dict], n_blocks: int) -> list[list[dict]]:
    """Chronological blocks as equal in game count as possible."""
    if not games or n_blocks < 1:
        return []
    n_blocks = min(n_blocks, len(games))
    base, extra = divmod(len(games), n_blocks)
    blocks, start = [], 0
    for i in range(n_blocks):
        size = base + (1 if i < extra else 0)
        blocks.append(games[start:start + size])
        start += size
    return blocks


def _date(end_time) -> str | None:
    if not end_time:
        return None
    return datetime.datetime.fromtimestamp(
        end_time, datetime.timezone.utc).date().isoformat()


def cause_trends(rows: list[dict], games: list[dict],
                 n_blocks: int = 3) -> dict:
    """Win-chance lost per game by cause, block by block.

    `games` is chronological and includes games with no costly move:
    they are part of the denominator, or a block with fewer blunders
    would look worse per blunder instead of better per game.
    """
    by_url = collections.defaultdict(list)
    for row in rows:
        by_url[row["url"]].append(row)
    blocks = []
    for block_games in _blocks(games, n_blocks):
        block_rows = [r for g in block_games for r in by_url[g["url"]]]
        n = len(block_games)
        def _avg(field):
            values = [g[field] for g in block_games if g.get(field)]
            return round(sum(values) / len(values)) if values else None
        blocks.append({
            "games": n,
            "from": _date(block_games[0]["end_time"]),
            "to": _date(block_games[-1]["end_time"]),
            # Confounder context: a trend against weaker opposition
            # is not the same evidence as one against stronger.
            "avg_my_rating": _avg("my_rating"),
            "avg_opp_rating": _avg("opp_rating"),
            "results": dict(collections.Counter(
                g.get("outcome") for g in block_games)),
            "costly_moves": len(block_rows),
            "costly_moves_per_game": round(len(block_rows) / n, 2),
            "wp_loss_per_game": round(
                sum(r["wp_loss"] for r in block_rows) / n, 2),
            "by_cause": _cause_table(block_rows, n),
            "by_primary": _primary_table(block_rows, n),
        })

    # Per-game wp by cause/primary in the end blocks, for F4
    # permutation testing. Games with no such move contribute 0.
    def per_game(block_games, key):
        vals = collections.defaultdict(
            lambda: [0.0] * len(block_games))
        index = {g["url"]: i for i, g in enumerate(block_games)}
        for g in block_games:
            for row in by_url[g["url"]]:
                name = (_attributed_concept(row)[0]
                        if key == "by_cause" else row["ours_primary"])
                vals[name][index[g["url"]]] += row["wp_loss"]
        return vals

    def permutation_p(first_vals, last_vals, n_perm=2000):
        """Two-sided permutation p for difference of means.

        F4: fixed move-count/delta thresholds labelled an unchanged
        player up/down 77-93% of the time in external simulation.
        Direction is now withheld unless the observed change is
        beyond what reshuffling the same games produces (p<0.05).
        Deterministic seed: same data, same verdict.
        """
        pooled = list(first_vals) + list(last_vals)
        n1 = len(first_vals)
        observed = abs(sum(last_vals) / len(last_vals)
                       - sum(first_vals) / n1)
        rng = random.Random(20261226)
        extreme = 0
        for _ in range(n_perm):
            rng.shuffle(pooled)
            diff = abs(sum(pooled[n1:]) / (len(pooled) - n1)
                       - sum(pooled[:n1]) / n1)
            if diff >= observed:
                extreme += 1
        return (extreme + 1) / (n_perm + 1)

    def directions(key, name_field):
        """First-vs-last block direction per cause, noise-gated (F4)."""
        if len(blocks) < 2:
            return []
        first = {t[name_field]: t for t in blocks[0][key]}
        last = {t[name_field]: t for t in blocks[-1][key]}
        block_games = _blocks(games, n_blocks)
        first_vals = per_game(block_games[0], key)
        last_vals = per_game(block_games[-1], key)
        out = []
        for name in sorted(set(first) | set(last)):
            f = first.get(name, {"moves": 0, "wp_loss_per_game": 0.0})
            l = last.get(name, {"moves": 0, "wp_loss_per_game": 0.0})
            delta = round(l["wp_loss_per_game"]
                          - f["wp_loss_per_game"], 2)
            p_value = None
            if f["moves"] >= 5 and l["moves"] >= 5:
                p_value = round(permutation_p(
                    first_vals.get(name, [0.0] * len(block_games[0])),
                    last_vals.get(name, [0.0] * len(block_games[-1]))), 4)
                if abs(delta) >= 0.5 and p_value < 0.05:
                    direction = "down" if delta < 0 else "up"
                else:
                    # Not "flat": absence of evidence is not evidence
                    # of no change. Withhold the direction word.
                    direction = "withheld_within_noise"
            else:
                direction = "too_few_moves_to_call"
            out.append({
                name_field: name,
                "first_wp_loss_per_game": f["wp_loss_per_game"],
                "last_wp_loss_per_game": l["wp_loss_per_game"],
                "delta_wp_loss_per_game": delta,
                "first_moves": f["moves"], "last_moves": l["moves"],
                "permutation_p": p_value,
                "direction": direction,
            })
        return sorted(out, key=lambda d: -abs(
            d["delta_wp_loss_per_game"]))

    return {
        "blocks": blocks,
        "cause_directions": directions("by_cause", "cause"),
        "primary_directions": directions("by_primary", "primary"),
        "note": "Win-chance points lost per game (all games in the "
                "block are the denominator), not shares of a total. "
                "Direction words require >=5 moves in both end "
                "blocks, >=0.5 wp/game change, and permutation "
                "p<0.05 on per-game values; otherwise withheld "
                "as within noise (not 'flat').",
    }


_OUTCOME_WORD = {"W": "won", "L": "lost", "D": "drew"}


def _consensus_phrase(row: dict) -> str:
    consensus = row["consensus"]
    if consensus["status"] == "corroborated_measured":
        return ("measured cause: "
                + ", ".join(consensus["measured_concepts"]))
    if consensus["status"] == "corroborated_unmeasured_only":
        return ("corroborated but not corpus-measured: "
                + ", ".join(consensus["supported_concepts"]))
    if consensus["status"] == "voters_speak_no_agreement":
        return "voters disagree; cause unclear"
    if consensus["status"] == "only_one_voter_speaks":
        return "only one voter speaks; cause unclear"
    return "no voter speaks; cause unclear"


def narrative_games(rows: list[dict], games: list[dict],
                    n_games: int = 10) -> list[dict]:
    """How the most recent games unfolded, turning point first-class.

    Every sentence is generated from stored facts (opening, outcome,
    evaluations, consensus status); nothing is inferred about intent
    or plans the data cannot see.
    """
    by_url = collections.defaultdict(list)
    for row in rows:
        by_url[row["url"]].append(row)
    narratives = []
    for game in reversed(games[-n_games:]):
        costly = sorted(by_url.get(game["url"], []),
                        key=lambda r: r["move_number"])
        turning = max(costly, key=lambda r: r["wp_loss"], default=None)
        total_wp = round(sum(r["wp_loss"] for r in costly), 1)
        collapse = any("conversion_collapse" in r.get("context", [])
                       for r in costly)
        opening = game.get("opening") or "unknown opening"
        outcome = _OUTCOME_WORD.get(game.get("outcome"),
                                    game.get("outcome") or "unknown")
        text = (f"As {game['color']} in the {opening}, {outcome}. ")
        if not costly:
            text += "No costly moves (mistake/blunder) recorded."
        else:
            text += (f"{len(costly)} costly move(s) totalling "
                     f"{total_wp} win-chance points; the turning "
                     f"point was {turning['move_number']}. "
                     f"{turning['san']} ({turning['wp_before']:.0f}% "
                     f"-> {turning['wp_after']:.0f}%, best was "
                     f"{turning['best_san'] or 'unknown'}) — "
                     f"{_consensus_phrase(turning)}.")
            if collapse:
                text += (" A costly move collapsed a winning "
                         "position (>=75% to <50%).")
        narratives.append({
            "url": game["url"], "date": _date(game["end_time"]),
            "color": game["color"], "opening": opening,
            "outcome": game.get("outcome"),
            "costly_moves": len(costly), "wp_loss": total_wp,
            "conversion_collapse": collapse,
            "turning_point": None if turning is None else {
                "move_number": turning["move_number"],
                "san": turning["san"], "best_san": turning["best_san"],
                "wp_before": turning["wp_before"],
                "wp_after": turning["wp_after"],
                "wp_loss": turning["wp_loss"],
                "explanation": turning["explanation"],
                "board_facts": turning.get("board_facts"),
                "witness_statement": turning.get("witness_statement"),
                "consensus": turning["consensus"],
            },
            "narrative": text,
        })
    return narratives


def _games_chronological(conn, username: str, trend_n: int) -> list[dict]:
    """Analysed rapid games, oldest first, mirroring my_moves' set."""
    from chess_coach.moves import opening_names, outcome
    rows = conn.execute(
        """SELECT g.url, g.end_time, g.color, g.result, g.pgn,
                  g.my_rating, g.opp_rating
           FROM games g JOIN game_analysis a ON a.url = g.url
           WHERE g.username = ? AND g.time_class = 'rapid'
           ORDER BY g.end_time DESC LIMIT ?""",
        (username.lower(), trend_n)).fetchall()
    games = []
    for url, end_time, color, result, pgn, my_rating, opp_rating in rows:
        games.append({
            "url": url, "end_time": end_time, "color": color,
            "outcome": outcome(result),
            "opening": opening_names(pgn)[1],
            "my_rating": my_rating, "opp_rating": opp_rating,
        })
    return list(reversed(games))


def coaching_report(db, username: str, last_n: int = 50,
                    trend_n: int = 150, n_blocks: int = 3,
                    n_narrative_games: int = 10) -> dict:
    """Gated summary (last_n games) + trends/narratives (trend_n).

    One ensemble pass over trend_n games feeds everything; the
    summary window is the most recent last_n of those games.
    """
    from ensemble import agreement_matrix, ensemble_report

    trend_n = max(trend_n, last_n)
    if isinstance(db, (str, os.PathLike)):
        import sqlite3
        from pathlib import Path
        uri = Path(db).expanduser().resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=30)
        conn.row_factory = sqlite3.Row
    else:
        conn = db
    games = _games_chronological(conn, username, trend_n)
    ensemble = ensemble_report(conn, username, last_n=trend_n)
    rows = ensemble["rows"]
    summary_urls = {g["url"] for g in games[-last_n:]}
    summary_rows = [r for r in rows if r["url"] in summary_urls]
    summary_games = min(last_n, len(games))

    status_counts = collections.Counter(
        r["consensus"]["status"] for r in summary_rows)
    status_wp = collections.Counter()
    for r in summary_rows:
        status_wp[r["consensus"]["status"]] += r["wp_loss"]

    return {
        "username": username,
        "summary_window_games": summary_games,
        "trend_window_games": len(games),
        "costly_moves_in_summary": len(summary_rows),
        "voters_available": ensemble["voters_available"],
        "untranslated_labels": ensemble["untranslated_labels"],
        "gating": {
            "by_status_moves": dict(status_counts),
            "by_status_wp_loss": {k: round(v, 1)
                                  for k, v in status_wp.items()},
            "matrix": agreement_matrix(summary_rows),
            "note": "Only 'corroborated_measured' causes are "
                    "coaching-grade. Corroborated-unmeasured is a "
                    "hypothesis; "
                    "disagreement/single-voter is unclear.",
        },
        "causes": _cause_table(summary_rows, summary_games),
        "primary_labels": _primary_table(summary_rows, summary_games),
        "trends": cause_trends(rows, games, n_blocks=n_blocks),
        "recent_games": narrative_games(rows, games,
                                        n_games=n_narrative_games),
    }


def render_markdown(report: dict) -> str:
    lines = [
        f"# Coaching report — {report['username']}",
        "",
        f"Last {report['summary_window_games']} rapid games, "
        f"{report['costly_moves_in_summary']} costly moves; trends "
        f"over {report['trend_window_games']} games. Causes are "
        "precision-gated: only **corroborated_measured** "
        "(independent voter groups agree, at least one supporter "
        "corpus-measured) is coaching-grade. Ours+upstream count "
        "as one group.",
        "",
        "## Causes (win-chance lost, attributed once per move)",
        "",
        "| Cause | Evidence | Moves | wp lost | wp/game |",
        "|---|---|---:|---:|---:|",
    ]
    for cause in report["causes"]:
        evidence = ", ".join(
            f"{status} {stats['moves']}"
            for status, stats in cause["by_status"].items())
        lines.append(
            f"| {cause['cause']} | {evidence} | "
            f"{cause['moves']} | {cause['wp_loss']} | "
            f"{cause['wp_loss_per_game']} |")
    lines += ["", "Examples (costliest per cause):", ""]
    for cause in report["causes"]:
        for ex in cause["examples"][:1]:
            lines.append(
                f"- {cause['cause']} ({ex['evidence_status']}): "
                f"move {ex['move_number']} {ex['san']}, "
                f"-{ex['wp_loss']} wp — {ex['url']}")
    lines += [
        "", "## Primary labels (100% coverage, corpus-measured tiers)",
        "",
        "Context/mechanism view from the board-fact layer. This "
        "overlaps the cause table above (e.g. a conversion collapse "
        "can be caused by a hanging piece) and must not be added to "
        "it. Tiers measured on engine-labelled game corpora (T1 "
        "550 games / 4,311 costly moves, plus held-out re-measurement "
        "for allowed_mate, failed_to_punish and capture_decision): "
        "measured primaries may be asserted; descriptive buckets "
        "are context, not confirmed causes.",
        "",
        "| Primary | Tier | Moves | wp lost | wp/game |",
        "|---|---|---:|---:|---:|",
    ]
    for primary in report["primary_labels"]:
        lines.append(
            f"| {primary['primary']} | {primary['trust_tier']} | "
            f"{primary['moves']} | {primary['wp_loss']} | "
            f"{primary['wp_loss_per_game']} |")
    lines += ["", "## Cause trends (wp lost per game, by block)", ""]
    for i, block in enumerate(report["trends"]["blocks"], 1):
        lines.append(
            f"- Block {i} ({block['from']} to {block['to']}, "
            f"{block['games']} games, avg opp rating "
            f"{block['avg_opp_rating']}, results "
            f"{block['results']}): {block['costly_moves_per_game']}"
            f" costly moves/game, {block['wp_loss_per_game']} wp "
            "lost/game")
    lines.append("")
    for d in report["trends"]["cause_directions"]:
        lines.append(
            f"- {d['cause']}: {d['first_wp_loss_per_game']} -> "
            f"{d['last_wp_loss_per_game']} wp/game "
            f"({d['direction']}; {d['first_moves']} -> "
            f"{d['last_moves']} moves"
            + (f", permutation p={d['permutation_p']}"
               if d.get("permutation_p") is not None else "")
            + ")")
    lines += ["", "Primary-label trends (stable taxonomy; "
              "weak/descriptive labels are context only):", ""]
    for d in report["trends"]["primary_directions"]:
        lines.append(
            f"- {d['primary']}: {d['first_wp_loss_per_game']} -> "
            f"{d['last_wp_loss_per_game']} wp/game "
            f"({d['direction']}; {d['first_moves']} -> "
            f"{d['last_moves']} moves"
            + (f", permutation p={d['permutation_p']}"
               if d.get("permutation_p") is not None else "")
            + ")")
    lines += ["", "## Recent games", ""]
    for game in report["recent_games"]:
        lines.append(f"- {game['date']} {game['narrative']} "
                     f"{game['url']}")
    lines += ["", report["gating"]["note"], ""]
    return "\n".join(lines)


if __name__ == "__main__":
    db_path, user = sys.argv[1], sys.argv[2]
    last = int(sys.argv[3]) if len(sys.argv) > 3 else 50
    trend = int(sys.argv[4]) if len(sys.argv) > 4 else 150
    print(render_markdown(coaching_report(db_path, user, last, trend)))
