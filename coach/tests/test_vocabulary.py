"""Shared-vocabulary translation and agreement tests."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import vocabulary as vocab
from ensemble import agreement_matrix


def test_every_mapped_label_is_canonical_or_none():
    for table in (vocab.OURS_PRIMARY, vocab.OURS_MECHANISM,
                  vocab.OURS_DECISION, vocab.OURS_CAPTURE_REASON,
                  vocab.UPSTREAM, vocab.CHESS_DETECT_REPLY,
                  vocab.BLUNDER_TUTOR_BLUNDER, vocab.BLUNDER_TUTOR_BEST,
                  vocab.SAULOCHESS, vocab.LICHESS_THEME):
        for label, concept in table.items():
            assert concept is None or concept in vocab.CANONICAL, (
                label, concept)


def test_untranslated_labels_are_reported_not_dropped():
    concepts, untr = vocab.upstream_canonical(
        ["allowed_fork", "some_future_tag"])
    assert concepts == {"allowed_fork"}
    assert untr == ["some_future_tag"]


def test_blunder_tutor_full_keys_stripped():
    concepts, untr = vocab.blunder_tutor_canonical({
        "blunder_key": "explanation.blunder.hanging_piece",
        "best_key": "explanation.best.pattern_fork"})
    assert concepts == {"hanging_piece", "missed_fork"}
    assert not untr


def test_umbrella_agreement_and_generic_loss():
    assert vocab.concepts_agree({"walked_into_tactic"},
                                {"allowed_fork"})
    assert vocab.concepts_agree({"failed_to_punish"}, {"missed_capture"})
    assert not vocab.concepts_agree({"generic_loss"}, {"generic_loss"})
    assert not vocab.concepts_agree({"allowed_fork"}, {"missed_fork"})


def test_agreement_matrix_counts_silence_separately():
    rows = [
        {"canonical": {"ours": ["allowed_fork"],
                       "upstream": ["allowed_fork"],
                       "chess_detect": [], "blunder_tutor": [],
                       "saulochess": ["hanging_piece"]}},
        {"canonical": {"ours": ["calculation_or_plan"],
                       "upstream": [], "chess_detect": [],
                       "blunder_tutor": ["generic_loss"],
                       "saulochess": []}},
    ]
    m = agreement_matrix(rows)
    assert m["coverage"]["ours"]["coverage_pct"] == 100.0
    assert m["pairs"]["ours vs upstream"]["agree"] == 1
    assert m["pairs"]["ours vs chess_detect"]["both_speak"] == 0
    assert m["pairs"]["ours vs chess_detect"][
        "agree_pct_of_both_speak"] is None
    assert m["consensus"].get("at_least_one_concept_2plus_groups",0) == 0  # F3: ours+upstream = one group


def test_trust_tiers_and_precision_gating():
    assert vocab.trust_tier("chess_detect", "allowed_fork") == "measured"
    assert vocab.trust_tier("chess_detect",
                            "removing_defender") == "weak"
    assert vocab.trust_tier("saulochess", "hanging_piece") == "weak"
    assert vocab.trust_tier("blunder_tutor", "allowed_mate") == "strong"
    assert vocab.trust_tier("blunder_tutor",
                            "hanging_piece") == "corroboration_only"
    # No corpus measurement for this detector/concept: say so.
    assert vocab.trust_tier("ours", "calculation_or_plan") == "unvalidated"
    rows = [
        # Corroborated, with a validated supporter (chess-detect fork).
        {"canonical": {"ours": ["allowed_fork"], "upstream": [],
                       "chess_detect": ["allowed_fork"],
                       "blunder_tutor": [], "saulochess": []}},
        # Corroborated only by unmeasured voters (independent groups).
        {"canonical": {"ours": ["calculation_or_plan"],
                       "upstream": [],
                       "chess_detect": [], "blunder_tutor": ["calculation_or_plan"],
                       "saulochess": []}},
        # Weak votes alone cannot create consensus.
        {"canonical": {"ours": [], "upstream": [],
                       "chess_detect": ["removing_defender"],
                       "blunder_tutor": [],
                       "saulochess": ["hanging_piece"]}},
    ]
    m = agreement_matrix(rows)
    assert m["consensus"]["at_least_one_concept_2plus_groups"] == 2
    assert m["consensus"]["corroborated_with_measured_supporter"] == 1
    assert m["consensus"]["corroborated_unmeasured_only"] == 1
    assert m["vote_trust_tiers"]["weak"] == 2


def test_blunder_tutor_pv_converted_to_san():
    import blunder_tutor_voter as bt
    fen = ("rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/"
           "RNBQKBNR b KQkq - 0 1")
    assert bt._pv_to_san(fen, ["e7e5", "g1f3"]) == ["e5", "Nf3"]
    # Refutation PV starts after the played move.
    assert bt._pv_to_san(fen, ["g1f3"], played_uci="e7e5") == ["Nf3"]
    # Non-UCI input passes through rather than truncating.
    assert bt._pv_to_san(fen, ["e5", "Nf3"]) == ["e5", "Nf3"]
    assert bt._pv_to_san(fen, []) is None


def test_missed_side_gating_and_pv_wins_piece_no_concept():
    # pv_wins_piece* claim no specific concept (P0.045 on puzzles).
    concepts, _ = vocab.blunder_tutor_canonical(
        {"best_key": "explanation.best.pv_wins_piece"})
    assert concepts == set()
    concepts, _ = vocab.blunder_tutor_canonical(
        {"best_key": "explanation.best.pattern_hanging_piece"})
    assert concepts == {"missed_capture"}
    # saulochess missed-* fire almost always: weak, cannot corroborate.
    for concept in ("missed_fork", "missed_capture", "missed_pin"):
        assert vocab.trust_tier("saulochess", concept) == "weak"
    assert vocab.trust_tier("blunder_tutor", "missed_mate") == "strong"


def test_upstream_measured_and_fallback_reason_no_concept():
    # Upstream tagger measured on 5,000 puzzles (2026-12-25).
    assert vocab.trust_tier("upstream", "hanging_piece") == "measured"
    assert vocab.trust_tier("upstream", "allowed_fork") == "measured"
    assert vocab.trust_tier("upstream", "allowed_pin_skewer") == "corroboration_only"
    # Ours hanging: weak vs puzzle theme (P0.297) but validated on
    # the T1 game corpus vote path (P0.509); game claims use that.
    assert vocab.trust_tier("ours", "hanging_piece") == "measured"
    # Fallback capture reason claims no concept (P0.014 on puzzles).
    concepts, untr = vocab.ours_canonical(
        {"capture_reason": "defender_deflected_or_removed"})
    assert concepts == set() and not untr
    # Any weak-tier vote is barred from consensus, not just WEAK_VOTES.
    # Ours missed_capture is corpus-weak (P0.252).
    rows = [{"canonical": {"ours": ["missed_capture"], "upstream": [],
                           "chess_detect": [],
                           "blunder_tutor": ["missed_capture"],
                           "saulochess": []}}]
    m = agreement_matrix(rows)
    assert m["consensus"].get("at_least_one_concept_2plus_groups", 0) == 0


def test_primary_tiers_from_game_corpus():
    # T3: every primary measured on 550 games / 4,311 costly moves.
    assert vocab.primary_tier("left_piece_en_prise") == "measured"
    assert vocab.primary_tier("conversion_collapse") == "strong"
    # failed_to_punish gated on T2 material thresholds, held-out
    # 2025-03 P0.713: validated (was weak P0.229 pre-gate).
    assert vocab.primary_tier("failed_to_punish") == "measured"
    assert vocab.trust_tier("ours", "failed_to_punish") == "measured"
    # capture_decision gated on T2 material outcome, held-out
    # 2025-04 P0.727: validated (was weak P0.246 pre-gate).
    assert vocab.primary_tier("capture_decision") == "measured"
    assert vocab.trust_tier("ours", "capture_decision") == "measured"
    # Descriptive buckets never read as validated causes.
    assert vocab.primary_tier("calculation_or_plan") == "descriptive"
    assert vocab.primary_tier("pawn_structure") == "descriptive"
    assert len(vocab.PRIMARY_MEASURED) == 12
    # Missed-opportunity ensemble concepts are corpus-weak too.
    assert vocab.trust_tier("ours", "missed_capture") == "weak"
    assert vocab.trust_tier("ours", "bad_capture") == "corroboration_only"


def test_ignored_threat_gating_not_circular():
    # BT static rule validated against engine threat truth.
    assert vocab.trust_tier("blunder_tutor", "ignored_threat") == "strong"
    # Upstream consumes the threat PV itself: P1.0 there is
    # definitional, so it must remain unvalidated, not validated.
    assert vocab.trust_tier("upstream", "ignored_threat") == "unvalidated"


def test_refutation_gating_and_avoids_loss_no_concept():
    # avoids_loss is a generic cp-loss fallback, not exposed_piece.
    concepts, untr = vocab.blunder_tutor_canonical(
        {"best_key": "explanation.best.avoids_loss"})
    assert concepts == set() and not untr
    # Static keys measured against engine refutation truth.
    assert vocab.trust_tier("blunder_tutor", "exposed_piece") == "corroboration_only"
    assert vocab.trust_tier("blunder_tutor", "bad_capture") == "weak"
    # refuted_material restates the engine PV it is fed in games:
    # its puzzle-analogue score must not gate it as validated.
    assert vocab.trust_tier(
        "blunder_tutor", "material_loss_refuted") == "unvalidated"

def test_ours_upstream_one_group_cannot_corroborate():
    # F3 regression: adding an upstream tag must not flip one voter
    # to corroborated -- error_anatomy consumes upstream tags.
    from ensemble import row_consensus
    row = {"canonical": {"ours": ["allowed_fork"],
                         "upstream": ["allowed_fork"],
                         "chess_detect": [], "blunder_tutor": [],
                         "saulochess": []}}
    rc = row_consensus(row)
    assert rc["supported_concepts"] == []
    assert rc["status"] == "only_one_voter_speaks"
    assert rc["speaking_groups"] == ["ours_upstream"]
