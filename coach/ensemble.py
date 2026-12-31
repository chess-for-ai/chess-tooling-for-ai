#!/usr/bin/env python3
"""Ensemble agreement: classifiers vote on costly moves.

Independence (F3, external review 2026-12-26): error_anatomy takes
the upstream motif tags as an input, so "ours" and "upstream" are
NOT independent witnesses. Consensus counts them as ONE voter group
(ours_upstream); corroboration requires agreement across groups.
There are therefore at most four independent groups, not five voters.

Voters (each optional except ours; absence is reported, not hidden):
  1. error_anatomy (ours, board-fact based)
  2. upstream chess-coach motif tags
  3. chess-detect (external tactical themes on the punishment reply)
  4. Blunder Tutor (external, via blunder_tutor_voter.py and
     CHESS_BLUNDER_TUTOR_DIR; AGPL, run from its own checkout)
  5. saulochess (external move classifiers, engine-free subset)

All labels are translated through vocabulary.py into canonical
concepts before comparison. Agreement is confidence; disagreement is
reported, not resolved by fiat. Validate on large public corpora
(validate_puzzles.py) before trusting on one player.
"""
import collections
import io
import itertools
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import chess
import chess.pgn

from error_anatomy import attach_mate_fields, classify
from witnesses import witness_statement
import vocabulary as vocab

# A voter that fails to import must say why: "unavailable" alone hid
# saulochess's undeclared IPython dependency on a fresh install.
VOTER_IMPORT_ERRORS = {}

try:
    from chess_detect import ChessDetector
except Exception as exc:  # pragma: no cover - optional voter
    ChessDetector = None
    VOTER_IMPORT_ERRORS["chess_detect"] = f"{type(exc).__name__}: {exc}"

try:
    import blunder_tutor_voter
except Exception as exc:  # pragma: no cover
    blunder_tutor_voter = None
    VOTER_IMPORT_ERRORS["blunder_tutor"] = f"{type(exc).__name__}: {exc}"

try:
    from saulochess import chess_review as _saulo
except Exception as exc:  # pragma: no cover
    _saulo = None
    VOTER_IMPORT_ERRORS["saulochess"] = f"{type(exc).__name__}: {exc}"

THEME_MAP = {
    "Вилка": "fork", "Связка": "pin", "Копьё": "skewer",
    "Взятие висящей фигуры": "hanging_capture",
    "Уничтожение защитника": "removing_defender",
    "Использование связки": "exploiting_pin",
    "Пойманная фигура": "trapped_piece",
    "Вскрытый шах": "discovered_check",
}

VOTERS = ("ours", "upstream", "chess_detect", "blunder_tutor",
          "saulochess")


def chess_detect_themes(pgn: str) -> dict[int, list[str]]:
    """Map ply -> external themes for moves in one game."""
    if ChessDetector is None:
        return {}
    out = ChessDetector().analyze(pgn)
    game = chess.pgn.read_game(io.StringIO(out))
    themes = {}
    node, ply = game, 0
    while node.variations:
        node = node.variations[0]
        comment = re.sub(r"\[%[^\]]+\]", "", node.comment or "").strip(" ,")
        found = [THEME_MAP[k] for k in THEME_MAP if k in comment]
        if found:
            themes[ply] = found
        ply += 1
    return themes


def saulochess_vote(fen: str, uci: str) -> list[str]:
    """Names of saulochess classifiers that fire on the costly move."""
    if _saulo is None:
        return []
    board = chess.Board(fen)
    move = chess.Move.from_uci(uci)
    fired = []
    for name in vocab.SAULOCHESS:
        try:
            if getattr(_saulo, name)(board.copy(), move):
                fired.append(name)
        except Exception:
            continue
    return fired


def _cp_loss(move: dict) -> int:
    before, after = move.get("cp_before"), move.get("cp_after")
    if before is None or after is None:
        return int(move.get("wp_loss", 0) * 10)
    sign = 1 if move["color"] == "white" else -1
    return max(0, int(sign * (before - after)))


# Independence groups: voters in one group share inputs and count once.
VOTER_GROUPS = {
    "ours_upstream": ("ours", "upstream"),
    "chess_detect": ("chess_detect",),
    "blunder_tutor": ("blunder_tutor",),
    "saulochess": ("saulochess",),
}
_MEASURED_TIERS = ("strong", "measured")


def row_consensus(row: dict) -> dict:
    """Precision-gated consensus for one costly move.

    Single definition shared by agreement_matrix (counts) and the
    coaching report (per-move claims), so the two can never drift.
    Weak-tier votes (measured precision <0.30, incl. WEAK_VOTES) are
    removed before counting supporters, whoever cast them.
    Corroboration requires support from at least two INDEPENDENT
    voter groups (F3): ours+upstream agreeing is one witness, since
    error_anatomy consumes the upstream tags. A corroborated concept
    is coaching-grade ("corroborated_measured") only if at least one
    exact supporter is corpus-measured (strong/measured tier, F6)
    for that concept; corroboration by corroboration-only/unmeasured
    voters alone is a hypothesis, never upgraded by agreement count.
    """
    per_voter = {v: {c for c in row["canonical"].get(v, [])
                     if vocab.trust_tier(v, c) != "weak"}
                 for v in VOTERS}
    per_group = {g: set().union(*(per_voter[v] for v in members))
                 for g, members in VOTER_GROUPS.items()}
    group_sets = [s for s in per_group.values() if s]
    supported = {c for s in group_sets for c in s
                 if sum(bool(vocab.concepts_agree({c}, t))
                        for t in group_sets) >= 2}
    supporters = {}
    for concept in sorted(supported):
        supporters[concept] = [
            {"voter": v, "tier": vocab.trust_tier(v, concept),
             "group": g}
            for g, members in VOTER_GROUPS.items() for v in members
            if concept in per_voter[v]]
    measured = sorted(
        c for c in supported
        if any(s["tier"] in _MEASURED_TIERS for s in supporters[c]))
    if measured:
        status = "corroborated_measured"
    elif supported:
        status = "corroborated_unmeasured_only"
    elif len(group_sets) >= 2:
        status = "voters_speak_no_agreement"
    elif len(group_sets) == 1:
        status = "only_one_voter_speaks"
    else:
        status = "no_voter_speaks"
    return {
        "status": status,
        "supported_concepts": sorted(supported),
        "measured_concepts": measured,
        # Back-compat alias; "validated" wording retired (F6).
        "validated_concepts": measured,
        "supporters": supporters,
        "speaking_voters": sorted(v for v, s in per_voter.items() if s),
        "speaking_groups": sorted(g for g, s in per_group.items() if s),
    }


def agreement_matrix(rows: list[dict]) -> dict:
    """Pairwise voter agreement over canonical concept sets.

    For each pair: both_speak (both non-empty), agree (share a concept,
    umbrella-aware), agree_rate_of_both_speak, and coverage per voter.
    Silence is not disagreement and is never counted as such.
    """
    n = len(rows) or 1
    coverage = {
        v: {"speaks": sum(bool(r["canonical"][v]) for r in rows),
            "coverage_pct": round(
                100 * sum(bool(r["canonical"][v]) for r in rows) / n, 1)}
        for v in VOTERS
    }
    pairs = {}
    for a, b in itertools.combinations(VOTERS, 2):
        both = agree = 0
        concepts = collections.Counter()
        for r in rows:
            sa, sb = set(r["canonical"][a]), set(r["canonical"][b])
            if sa and sb:
                both += 1
                shared = vocab.concepts_agree(sa, sb)
                if shared:
                    agree += 1
                    concepts.update(shared)
        pairs[f"{a} vs {b}"] = {
            "both_speak": both,
            "agree": agree,
            "agree_pct_of_both_speak": round(100 * agree / both, 1)
            if both else None,
            "agreed_concepts": dict(concepts.most_common()),
        }
    consensus = collections.Counter()
    for r in rows:
        rc = row_consensus(r)
        if rc["supported_concepts"]:
            consensus["at_least_one_concept_2plus_groups"] += 1
            consensus["corroborated_with_measured_supporter"
                      if rc["status"] == "corroborated_measured" else
                      "corroborated_unmeasured_only"] += 1
        if rc["status"] in ("voters_speak_no_agreement",
                            "only_one_voter_speaks",
                            "no_voter_speaks"):
            consensus[rc["status"]] += 1
    trust = collections.Counter(
        vocab.trust_tier(v, c)
        for r in rows for v in VOTERS for c in r["canonical"][v])
    return {"coverage": coverage, "pairs": pairs,
            "consensus": dict(consensus),
            "vote_trust_tiers": dict(trust)}


def ensemble_report(db, username: str, last_n: int = 40) -> dict:
    """db: path (opened read-only) or an existing sqlite3 connection.

    Read-only matters: a report must never write, and upstream
    chess_coach.db.connect() executes its schema. A path is opened
    mode=ro here instead.
    """
    from chess_coach.moves import my_moves

    if isinstance(db, (str, os.PathLike)):
        import sqlite3
        from pathlib import Path
        uri = Path(db).expanduser().resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=30)
        conn.row_factory = sqlite3.Row
    else:
        conn = db
    moves = [m for m in my_moves(conn, username, time_class="rapid",
                                 last_n=last_n)
             if m["kind"] in ("mistake", "blunder")]
    attach_mate_fields(conn, moves)
    tags = {(u, p): json.loads(t) for u, p, t in
            conn.execute("SELECT url, ply, tags FROM move_motif")}
    pvs = {(u, p): (pv.split() if pv else []) for u, p, pv in
           conn.execute("SELECT url, ply, pv FROM position_detail")}
    pgns = {u: p for u, p in conn.execute(
        "SELECT url, pgn FROM games WHERE username=?",
        (username.lower(),))}
    external = {}
    for url in {m["url"] for m in moves}:
        if url in pgns:
            external[url] = chess_detect_themes(pgns[url])

    rows, agreement = [], collections.Counter()
    untranslated = collections.Counter()
    for m in moves:
        pv_before = pvs.get((m["url"], m["ply"]), [])
        pv_after = pvs.get((m["url"], m["ply"] + 1), [])
        ours = classify(m, tags.get((m["url"], m["ply"]), []),
                        pv_before, pv_after)
        upstream = [t for t in tags.get((m["url"], m["ply"]), [])
                    if t != "untagged"]
        ext = external.get(m["url"], {}).get(m["ply"], [])
        # External themes annotate the played move; punishment themes
        # often appear on opponent's reply ply.
        ext_reply = external.get(m["url"], {}).get(m["ply"] + 1, [])
        bt = (blunder_tutor_voter.vote(
            m["fen"], m["uci"], m["best_uci"], _cp_loss(m),
            pv_before, pv_after) if blunder_tutor_voter else None)
        saulo = saulochess_vote(m["fen"], m["uci"])

        canonical, raw = {}, {}
        for voter, (concepts, untr) in {
            "ours": vocab.ours_canonical(ours),
            "upstream": vocab.upstream_canonical(upstream),
            "chess_detect": vocab.chess_detect_canonical(ext_reply),
            "blunder_tutor": vocab.blunder_tutor_canonical(bt),
            "saulochess": vocab.saulochess_canonical(saulo),
        }.items():
            canonical[voter] = sorted(concepts)
            untranslated.update(f"{voter}:{u}" for u in untr)
        raw = {"upstream_tags": upstream, "external_themes": ext,
               "external_reply_themes": ext_reply,
               "blunder_tutor": bt, "saulochess_fired": saulo}

        pin_agree = ("pinned_defender" in (ours["mechanism"],
                                           ours["capture_reason"])
                     and "exploiting_pin" in ext_reply)
        hang_agree = (ours["capture_reason"] == "undefended"
                      and "hanging_capture" in ext_reply)
        if pin_agree or hang_agree:
            agreement["external_confirms_ours"] += 1
        elif ext or ext_reply:
            agreement["external_theme_no_match"] += 1
        else:
            agreement["external_silent"] += 1
        row = {
            "url": m["url"], "move_number": m["move_number"],
            "san": m["san"], "wp_loss": round(m["wp_loss"], 1),
            "wp_before": round(m["wp_before"], 1),
            "wp_after": round(m["wp_after"], 1),
            "best_san": ours["best_san"],
            "explanation": ours["explanation"],
            "end_time": m["end_time"], "opening": m["opening"],
            "outcome": m["outcome"], "color": m["color"],
            "phase": ours["phase"], "context": ours["context"],
            "time_spent": ours["time_spent"],
            "ours_primary": ours["primary"],
            "ours_mechanism": ours["mechanism"],
            "ours_decision": ours["decision"],
            "ours_reason": ours["capture_reason"],
            "canonical": canonical, **raw,
        }
        row["consensus"] = row_consensus(row)
        row["board_facts"] = ours.get("board_facts")
        # board_facts kept alongside consensus (useful either design)
        row["witness_statement"] = witness_statement(
            fen=m["fen"], played_san=m["san"], played_uci=m["uci"],
            best_san=ours["best_san"],
            best_line_san=[], wp_before=row["wp_before"],
            wp_after=row["wp_after"], clock_seconds=m.get("clock_before"),
            canonical=canonical, main_label=ours.get("primary"),
            not_run=(("blunder_tutor",) if bt is None and getattr(blunder_tutor_voter, "_GENERATE", None) is None else ()),
            reply_uci=pv_after[0] if pv_after else None,
            move_number=m["move_number"], color=m["color"])
        rows.append(row)
    return {
        "costly_moves": len(rows),
        "agreement": dict(agreement),  # legacy chess-detect summary
        "voters_available": {
            "ours": True, "upstream": True,
            "chess_detect": ChessDetector is not None,
            "blunder_tutor": bool(
                blunder_tutor_voter and blunder_tutor_voter._GENERATE),
            "saulochess": _saulo is not None,
        },
        "voters_unavailable_reasons": {
            **VOTER_IMPORT_ERRORS,
            **({"blunder_tutor": "CHESS_BLUNDER_TUTOR_DIR not set "
                "or checkout did not import"}
               if not (blunder_tutor_voter
                       and blunder_tutor_voter._GENERATE)
               and "blunder_tutor" not in VOTER_IMPORT_ERRORS
               else {}),
        },
        "untranslated_labels": dict(untranslated),
        "matrix": agreement_matrix(rows),
        "rows": rows,
    }


if __name__ == "__main__":
    r = ensemble_report(sys.argv[1], sys.argv[2],
                        int(sys.argv[3]) if len(sys.argv) > 3 else 40)
    print("costly moves:", r["costly_moves"])
    print("voters available:", r["voters_available"])
    print("untranslated:", r["untranslated_labels"])
    print("coverage:", json.dumps(r["matrix"]["coverage"], indent=1))
    print("consensus:", r["matrix"]["consensus"])
    for pair, stats in r["matrix"]["pairs"].items():
        print(pair, stats)
    for row in sorted(r["rows"], key=lambda x: -x["wp_loss"])[:5]:
        print(row)
