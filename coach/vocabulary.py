"""Shared vocabulary across ensemble voters.

Each voter speaks its own dialect; agreement is only meaningful after
translation into canonical concepts. A canonical label encodes both the
concept and its direction relative to the costly move:

  allowed_*   the costly move let the opponent do this
  missed_*    the costly move failed to do this itself
  (bare)      property of the costly move / its refutation

Translation is many-to-one and lossy by design: the raw voter label is
always kept alongside, so a canonical match claims "same concept", not
"same explanation". Labels with no canonical equivalent map to None
(untranslated) and are counted, never silently dropped -- a rising
untranslated count means a voter grew a dialect we do not speak yet.
"""
from __future__ import annotations

CANONICAL = {
    "allowed_mate", "missed_mate", "allowed_fork", "missed_fork",
    "allowed_pin_skewer", "missed_pin", "allowed_discovered",
    "hanging_piece", "exposed_piece", "ignored_threat",
    "missed_capture", "missed_check", "bad_capture", "bad_trade",
    "trapped_piece", "removing_defender", "pinned_defender",
    "overloaded_defender", "material_loss_refuted", "quiet_positional",
    "pawn_structure", "endgame_technique", "king_safety",
    "conversion_collapse", "time_trouble", "calculation_or_plan",
    "capture_decision", "failed_to_punish", "walked_into_tactic",
    "generic_loss",
}

# --- error_anatomy (ours): primary / mechanism / decision / reason ---
OURS_PRIMARY = {
    "time_trouble": "time_trouble",
    "allowed_mate": "allowed_mate",
    "missed_mate": "missed_mate",
    "conversion_collapse": "conversion_collapse",
    "left_piece_en_prise": "hanging_piece",
    "walked_into_tactic": "walked_into_tactic",
    "failed_to_punish": "failed_to_punish",
    "endgame_technique": "endgame_technique",
    "capture_decision": "capture_decision",
    "pawn_structure": "pawn_structure",
    "king_safety": "king_safety",
    "calculation_or_plan": "calculation_or_plan",
}
OURS_MECHANISM = {
    "allowed_mate": "allowed_mate",
    "mate": "allowed_mate",
    "bad_trade": "bad_trade",
    "pinned_defender": "pinned_defender",
    "plain_capture": None,          # how, not why: no concept claimed
    "check": None,
    "named_motif": None,            # upstream tags carry the concept
    "forcing_sequence": "material_loss_refuted",
    "material_slide": "quiet_positional",
    "quiet_positional": "quiet_positional",
}
OURS_DECISION = {
    "bad_trade_or_simplification": "bad_trade",
    "greedy_capture_over_quiet": "bad_capture",
    "wrong_capture_choice": "bad_capture",
    "missed_capture_opportunity": "missed_capture",
    "missed_check_opportunity": "missed_check",
    "endgame_technique": "endgame_technique",
    "pawn_move_weakening_or_timing": "pawn_structure",
    "king_safety_or_activity": "king_safety",
    "plan_or_piece_activity": "calculation_or_plan",
}
OURS_CAPTURE_REASON = {
    "pinned_defender": "pinned_defender",
    "all_defenders_pinned": "pinned_defender",
    "undefended": "hanging_piece",
    "overloaded_defender": "overloaded_defender",
    "more_attackers_than_defenders": "exposed_piece",
    "cheaper_attacker_wins_exchange": "exposed_piece",
    "trapped_piece": "trapped_piece",
    # Fallback else-branch in classify(): assigned when no evidenced
    # reason matched, i.e. it claims a deflection/removal nobody
    # observed. On 5,000 puzzles it scored P0.014 vs deflection.
    # Like cp_loss, it claims no concept.
    "defender_deflected_or_removed": None,
}

# --- upstream chess-coach motif tags (observed in move_motif) ---
UPSTREAM = {
    "untagged": None,
    "ignored_threat": "ignored_threat",
    "missed_check": "missed_check",
    "missed_capture": "missed_capture",
    "left_piece_hanging": "hanging_piece",
    "moved_piece_hangs": "hanging_piece",
    "allowed_fork": "allowed_fork",
    "allowed_pin_or_skewer": "allowed_pin_skewer",
    "missed_mate": "missed_mate",
    "allowed_discovered_attack": "allowed_discovered",
}

# --- chess-detect themes (already anglicised in ensemble.THEME_MAP) ---
# These annotate a move, not a blunder: on the opponent's reply ply they
# describe the punishment, so translation assumes reply-ply context.
CHESS_DETECT_REPLY = {
    "fork": "allowed_fork",
    "pin": "allowed_pin_skewer",
    "skewer": "allowed_pin_skewer",
    "hanging_capture": "hanging_piece",
    "removing_defender": "removing_defender",
    "exploiting_pin": "pinned_defender",
    "trapped_piece": "trapped_piece",
    "discovered_check": "allowed_discovered",
}

# --- Blunder Tutor explanation keys (prefix stripped) ---
BLUNDER_TUTOR_BLUNDER = {
    "missed_mate": "missed_mate",
    "hanging_piece": "hanging_piece",
    "exposed_piece": "exposed_piece",
    "ignored_threat": "ignored_threat",
    "bad_capture": "bad_capture",
    "cp_loss": None,  # generic loss claims no concept
    "refuted_mate": "allowed_mate",
    "refuted_material": "material_loss_refuted",
}
# Best-move keys say what the right move did, i.e. what was missed.
BLUNDER_TUTOR_BEST = {
    "checkmate": "missed_mate",
    "pv_mate": "missed_mate",
    "threatens_mate": "missed_mate",
    "pattern_fork": "missed_fork",
    "pattern_skewer": "missed_pin",
    "pattern_discovered": "missed_check",
    "pattern_back_rank": "missed_mate",
    "pattern_hanging_piece": "missed_capture",
    "wins_piece": "missed_capture",
    # pv_wins_piece* say the best line wins material somewhere, not
    # that a hanging piece was there to take: on 5,000 puzzles they
    # fired 2,079 times for P0.045 against hangingPiece. Like cp_loss,
    # they claim no specific concept.
    "pv_wins_piece": None,
    "check_wins_hanging": "missed_capture",
    "capture_with_check": "missed_check",
    "threatens_capture_check": "missed_check",
    "saves_piece": "hanging_piece",
    # avoids_loss is the generic fallback when no specific best-move
    # explanation matched and cp_loss is significant: it says the
    # best move avoided losing, not that a piece was exposed. It was
    # the commonest source of blunder_tutor exposed_piece votes in
    # real games (39 of 43 rows in a small check set) while the measured
    # blunder-side exposed_piece key fired on 9. Like cp_loss, it
    # claims no concept.
    "avoids_loss": None,
    "attacks_piece": None,  # attacking is not yet winning material
    "creates_threat": None,
    "combination": None,
    "pattern_generic": None,
    "pv_wins_piece_via_combination": None,  # see pv_wins_piece above
    "pv_wins_piece_via_pattern": None,
    "check_with_pattern": None,
    "opens_king": "king_safety",
    "doubles_pawns": "pawn_structure",
    "trades_piece": None,
    "perpetual_check": "missed_check",
    "fallback": None,
}

# --- saulochess move classifiers (engine-free subset only) ---
# move_allows_mate / move_misses_mate need a Stockfish engine handle;
# excluded rather than silently approximated.
SAULOCHESS = {
    "move_hangs_piece": "hanging_piece",
    "move_allows_fork": "allowed_fork",
    "move_misses_fork": "missed_fork",
    "move_misses_free_piece": "missed_capture",
    "move_misses_pin": "missed_pin",
}

# --- Lichess puzzle themes (validation ground truth, solver's move) ---
LICHESS_THEME = {
    "fork": "allowed_fork",          # puzzle exists because blunder allowed it
    "pin": "allowed_pin_skewer",
    "skewer": "allowed_pin_skewer",
    "hangingPiece": "hanging_piece",
    "discoveredAttack": "allowed_discovered",
    "trappedPiece": "trapped_piece",
    "mate": "allowed_mate",
    "deflection": "removing_defender",
    "attraction": None,
    "clearance": None,
    "interference": None,
    "sacrifice": None,
    "quietMove": "quiet_positional",
    "endgame": "endgame_technique",
    "pawnEndgame": "endgame_technique",
}


def _translate(table: dict, labels) -> tuple[set[str], list[str]]:
    out, untranslated = set(), []
    for label in labels or []:
        if label is None:
            continue
        if label not in table:
            untranslated.append(label)
        elif table[label]:
            out.add(table[label])
    return out, untranslated


def ours_canonical(classified: dict) -> tuple[set[str], list[str]]:
    out, untr = set(), []
    for table, key in ((OURS_PRIMARY, "primary"),
                       (OURS_MECHANISM, "mechanism"),
                       (OURS_DECISION, "decision"),
                       (OURS_CAPTURE_REASON, "capture_reason")):
        got, missed = _translate(table, [classified.get(key)])
        out |= got
        untr += missed
    return out, untr


def upstream_canonical(tags) -> tuple[set[str], list[str]]:
    return _translate(UPSTREAM, tags)


def chess_detect_canonical(reply_themes) -> tuple[set[str], list[str]]:
    return _translate(CHESS_DETECT_REPLY, reply_themes)


def blunder_tutor_canonical(vote: dict | None) -> tuple[set[str], list[str]]:
    if not vote:
        return set(), []
    out, untr = set(), []
    for table, key in ((BLUNDER_TUTOR_BLUNDER, "blunder_key"),
                       (BLUNDER_TUTOR_BEST, "best_key")):
        raw = vote.get(key)
        if raw:
            got, missed = _translate(table, [raw.rsplit(".", 1)[-1]])
            out |= got
            untr += missed
    return out, untr


def saulochess_canonical(fired) -> tuple[set[str], list[str]]:
    return _translate(SAULOCHESS, fired)


def lichess_canonical(themes) -> tuple[set[str], list[str]]:
    return _translate(LICHESS_THEME, themes)


# Umbrella labels agree with their specialisations: our
# walked_into_tactic is confirmed by any allowed_* tactic, and
# failed_to_punish by any missed_* label. Without this, agreement
# punishes voters for differing only in granularity.
UMBRELLAS = {
    "walked_into_tactic": {"allowed_fork", "allowed_pin_skewer",
                           "allowed_discovered", "allowed_mate",
                           "trapped_piece", "removing_defender",
                           "pinned_defender"},
    "failed_to_punish": {"missed_mate", "missed_fork", "missed_pin",
                         "missed_capture", "missed_check"},
    "hanging_piece": {"exposed_piece"},
    "material_loss_refuted": {"hanging_piece", "exposed_piece",
                              "bad_capture", "trapped_piece"},
}


def concepts_agree(a: set[str], b: set[str]) -> set[str]:
    """Canonical concepts two voters agree on, umbrella-aware."""
    agreed = a & b
    for umbrella, children in UMBRELLAS.items():
        if umbrella in a and b & children:
            agreed.add(umbrella)
        if umbrella in b and a & children:
            agreed.add(umbrella)
    # generic_loss agrees with nothing: it claims no concept.
    return agreed - {"generic_loss"}


# Votes measured as low-precision on the Lichess puzzle corpus
# (validate_puzzles.py, 5,000 puzzles, 2026-12-25): saulochess
# move_hangs_piece precision 0.049 / recall 0.886 against the
# hangingPiece theme, move_allows_fork 0.240 / 0.802 against fork.
# They stay in the raw/canonical output but cannot create consensus:
# a weak vote only counts when a stronger voter says the same thing,
# which the 2-voter rule already requires of the other voter.
WEAK_VOTES = {("saulochess", "hanging_piece"),
              ("saulochess", "allowed_fork"),
              # chess-detect removing_defender vs Lichess deflection:
              # precision 0.022 -- a different concept in practice.
              ("chess_detect", "removing_defender"),
              # saulochess missed-* classifiers fire whenever any
              # alternative creates the pattern (move_misses_fork on
              # 4,986/4,995 puzzles): precision 0.11-0.14, recall ~1.
              ("saulochess", "missed_fork"),
              ("saulochess", "missed_capture"),
              ("saulochess", "missed_pin")}

# Per-(voter, concept) precision/recall measured on the Lichess
# puzzle corpus (validate_puzzles.py, stride sample; themes are not
# exhaustive so precision is a lower bound). Only entries where the
# validated detector is the same code path the ensemble voter uses
# are listed: e.g. validate_puzzles' loose-piece hanging detector is
# broader than error_anatomy's label, so it is not listed; the
# ("ours", "hanging_piece") entry below is the exact classify() path.
# (precision, recall, fires) -- fires = tp+fp, for sample-size sense.
MEASURED = {
    ("chess_detect", "allowed_fork"): (0.646, 0.702, 701),
    ("chess_detect", "allowed_discovered"): (0.600, 0.070, 30),
    ("chess_detect", "hanging_piece"): (0.474, 0.557, 196),
    ("chess_detect", "trapped_piece"): (0.452, 0.633, 84),
    ("chess_detect", "allowed_pin_skewer"): (0.307, 0.308, 404),
    ("chess_detect", "removing_defender"): (0.022, 0.037, 367),
    ("ours", "allowed_mate"): (0.993, 0.471, 755),
    ("saulochess", "hanging_piece"): (0.049, 0.886, 3000),
    ("saulochess", "allowed_fork"): (0.240, 0.802, 2151),
    # Blunder Tutor blunder keys, 5,000 puzzles 2026-12-25 (best move
    # unknown, refutation = solution line). Its other keys
    # (refuted_material 36%, cp_loss generic 17%, ignored_threat,
    # exposed_piece, bad_capture) have no Lichess theme to score
    # against, so they stay unvalidated.
    ("blunder_tutor", "allowed_mate"): (0.995, 0.830, 1328),
    ("blunder_tutor", "hanging_piece"): (0.434, 0.413, 159),
    # Missed-side replay (solver's seat, synthetic quiet alternative),
    # same 5,000 puzzles, 2026-12-25. Blunder Tutor best keys:
    # missed_mate is near-perfect; pattern_fork/skewer are rare and
    # narrow (recall ~0.01 -- the PV keys carry those positions).
    ("blunder_tutor", "missed_mate"): (0.982, 1.000, 1622),
    ("blunder_tutor", "missed_fork"): (0.211, 0.006, 19),
    ("blunder_tutor", "missed_pin"): (0.182, 0.010, 22),
    # After remapping pv_wins_piece* to no-concept (above):
    ("blunder_tutor", "missed_capture"): (0.277, 0.165, 101),
    ("saulochess", "missed_fork"): (0.139, 0.997, 4986),
    ("saulochess", "missed_capture"): (0.109, 1.000, 1553),
    ("saulochess", "missed_pin"): (0.107, 0.752, 2768),
    # Upstream tag_move run directly on puzzles (best/threat unknown
    # blunder-side, pv_after=solution), same 5,000 sample, 2026-12-25
    # 06:00 run. Upstream missed_capture/missed_check scored only
    # P0.171/P0.054, but against hangingPiece/discoveredAttack
    # proxies that do not measure their actual claim (best move wins
    # >=2 / best move checks), so they stay unvalidated, not weak.
    ("upstream", "hanging_piece"): (0.559, 0.725, 222),
    ("upstream", "allowed_fork"): (0.632, 0.577, 636),
    ("upstream", "allowed_discovered"): (0.547, 0.506, 214),
    ("upstream", "allowed_pin_skewer"): (0.342, 0.326, 377),
    # Ours, exact classify() path. On puzzles hanging scored
    # P0.297/R1.000 vs the narrower hangingPiece theme; on the T1
    # game corpus (below) the same vote scores P0.509 vs the
    # direct-profitable-capture truth. Game claims use the game
    # measurement; the puzzle figure is kept in this comment.
    ("ours", "hanging_piece"): (0.509, 0.756, 990),
    ("ours", "trapped_piece"): (0.010, 0.032, 192),
    # Engine-labelled threat validation (validate_threat.py, 2,000
    # puzzles, Stockfish depth 12 null-move PV gains >=2 pawns net
    # or mates), 2026-12-25 08:00 run. Blunder Tutor's static
    # ignored_threat rule is independent of that truth: validated.
    # Upstream ignored_threat scored P1.000/R0.347 on the same run
    # but is deliberately NOT listed: it receives the same engine
    # threat PV and swing definition as the truth, so its precision
    # is definitional, not evidence. It stays unvalidated until a
    # truth it does not consume exists.
    ("blunder_tutor", "ignored_threat"): (0.833, 0.093, 132),
    # Engine-labelled refutation validation (validate_refutation.py,
    # 2,000 puzzles, Stockfish depth-12 PV after the blunder),
    # 2026-12-25 10:00 run. Both are static rules consuming no engine
    # line: exposed_piece precision is exact-square (engine PV takes
    # the named piece, net >=1), recall vs the broader any-non-moved-
    # piece truth. Most false positives are real weaknesses the
    # engine punishes differently -- puzzle positions usually offer
    # something bigger. bad_capture is weak tier: barred from
    # consensus. refuted_material scored P0.882/R0.400 on the same
    # run but is deliberately NOT listed: in games it restates the
    # stored engine PV it is fed, so gating it would be circular
    # (cf. upstream ignored_threat above).
    ("blunder_tutor", "exposed_piece"): (0.383, 0.043, 128),
    ("blunder_tutor", "bad_capture"): (0.272, 0.131, 92),
    # Ours on the T1 engine-labelled game corpus (validate_primary.py,
    # 550 Lichess rapid games 1000-1500, 4,311 costly moves both
    # colours, depth-18 truth layer, GROUND-TRUTH.md definitions),
    # 2026-12-25. Exact ensemble vote path (ours_canonical union).
    # Weak (<0.30, barred from consensus): bad_trade,
    # missed_capture, missed_check,
    # material_loss_refuted -- the missed-opportunity and
    # capture-choice labels fire far more often than the material
    # truth holds. conversion_collapse/time_trouble are definitional
    # truths: precision reads as stability under deeper search /
    # clock parsing, not discovery. Descriptive buckets
    # (pawn_structure, endgame_technique, king_safety,
    # calculation_or_plan) are deliberately NOT here: they describe,
    # they do not explain, and a "validated" tier would invite
    # causal claims. Their corpus numbers are in PRIMARY_MEASURED.
    # allowed_mate: T1 corpus vote P1.000/R0.500 (56 fires) was
    # recall-capped by mate-in-1-only firing. Detector fixed
    # 2026-12-26 (opponent mate<=5 after the move, not before) and
    # re-measured ONLY on the disjoint held-out corpus (Lichess
    # 2025-02, 300 games, 2,495 costly moves): vote P1.000/R1.000
    # (78 fires), primary P1.000/R0.936 (73 fires; 5 masked by
    # time_trouble). Puzzle entry above stays for gating (larger n,
    # same precision); PRIMARY_MEASURED carries the held-out figure.
    ("ours", "missed_mate"): (0.722, 0.886, 54),
    ("ours", "walked_into_tactic"): (0.525, 0.478, 356),
    # failed_to_punish: T1 P0.229/R0.294 (747 fires), replicated
    # weak P0.218 on 2025-02. Detector gated 2026-12-26 on the T2
    # material thresholds applied to detector PVs (net swing_best
    # >= +2, played lets >= 2 go); re-measured ONLY on disjoint
    # 2025-03 corpus (300 games, 2,308 costly moves): P0.713/
    # R0.329 (143 fires). Validated tier; recall still capped by
    # hierarchy masking (conversion/en-prise take precedence).
    ("ours", "failed_to_punish"): (0.713, 0.329, 143),
    # capture_decision: T1 P0.246/R0.141 (248 fires), replicated
    # weak P0.271 on 2025-03. Detector gated 2026-12-26 on the T2
    # definition applied to detector PVs (played capture with net
    # swing >=2 worse than best line, or bad trade with material
    # level and wp loss >=15); re-measured ONLY on disjoint
    # 2025-04 corpus (300 games, 2,345 costly moves): P0.727/
    # R0.269 (88 fires). Validated tier; recall capped by hierarchy
    # masking (en-prise/conversion take precedence).
    ("ours", "capture_decision"): (0.727, 0.269, 88),
    ("ours", "bad_capture"): (0.436, 0.445, 443),
    ("ours", "bad_trade"): (0.261, 1.000, 322),
    ("ours", "missed_capture"): (0.252, 0.677, 807),
    ("ours", "missed_check"): (0.267, 0.463, 187),
    ("ours", "material_loss_refuted"): (0.249, 0.043, 249),
    ("ours", "conversion_collapse"): (0.915, 0.779, 281),
    ("ours", "time_trouble"): (1.000, 1.000, 40),
}

# Primary-label measurements on the same T1 corpus (validate_primary.py
# by_primary): primary -> (precision, recall, fires, note). Descriptive
# buckets carry their tactical-overlap error rate in the note instead
# of a causal claim. Concepts with no truth definition at all
# (pinned_defender 50 fires, overloaded_defender 304, exposed_piece
# 361, trapped_piece 171, quiet_positional 1487 on the corpus) stay
# unvalidated: no tier is invented for them.
PRIMARY_MEASURED = {
    "time_trouble": (1.000, 1.000, 40, "definitional (clock)"),
    "allowed_mate": (1.000, 0.936, 73,
                     "held-out 2025-02 corpus, post-fix"),
    "missed_mate": (0.722, 0.886, 54, ""),
    "conversion_collapse": (0.915, 0.779, 281,
                            "definitional thresholds, stability"),
    "left_piece_en_prise": (0.761, 0.643, 564, ""),
    "walked_into_tactic": (0.525, 0.478, 356, ""),
    "failed_to_punish": (0.713, 0.329, 143,
                        "held-out 2025-03 corpus, post-gate"),
    "capture_decision": (0.727, 0.269, 88,
                        "held-out 2025-04 corpus, post-gate"),
    "endgame_technique": (0.869, 0.656, 99,
                          "descriptive; tactical overlap 13.1%"),
    "pawn_structure": (0.844, 0.618, 571,
                       "descriptive; tactical overlap 15.6%"),
    "king_safety": (0.795, 0.513, 146,
                    "descriptive; tactical overlap 20.5%"),
    "calculation_or_plan": (0.790, 0.590, 1152,
                            "residual; tactical overlap 19.1%; "
                            "20.6% of corpus wp lost"),
}
DESCRIPTIVE_PRIMARIES = {"endgame_technique", "pawn_structure",
                         "king_safety", "calculation_or_plan"}


def primary_tier(primary: str) -> str:
    """Tier for a primary label in coaching output (T3/T4).

    strong/measured/corroboration_only/weak as trust_tier, from
    PRIMARY_MEASURED (F6: the old "validated" label started at 0.45,
    far below the ~0.80 bar originally planned, so it is retired);
    descriptive buckets return "descriptive" however high their
    precision, because they name where the move happened, not why
    it failed.
    """
    if primary in DESCRIPTIVE_PRIMARIES:
        return "descriptive"
    measured = PRIMARY_MEASURED.get(primary)
    if measured is None:
        return "unvalidated"
    if measured[0] >= 0.80:
        return "strong"
    if measured[0] >= 0.45:
        return "measured"
    if measured[0] >= 0.30:
        return "corroboration_only"
    return "weak"


def trust_tier(voter: str, concept: str) -> str:
    """How much a single vote may be trusted in coaching output.

    strong     measured precision >= 0.80
    measured   measured precision 0.45-0.80: real evidence, not proof;
               the retired "validated" label hid how far this is
               from the ~0.80 bar originally planned (F6)
    corroboration_only measured 0.30-0.45: may corroborate, never lead
    weak       measured < 0.30 or in WEAK_VOTES: never creates a claim
    unvalidated no corpus measurement for this voter/concept yet
    """
    if (voter, concept) in WEAK_VOTES:
        return "weak"
    measured = MEASURED.get((voter, concept))
    if measured is None:
        return "unvalidated"
    precision = measured[0]
    if precision >= 0.80:
        return "strong"
    if precision >= 0.45:
        return "measured"
    if precision >= 0.30:
        return "corroboration_only"
    return "weak"
