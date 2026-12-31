"""T3 scoring: precision/recall, masking, descriptive overlap, axis."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from validate_primary import axis_fires, score  # noqa: E402


def row(primary, truth_labels, wp=20.0, context=(), decision="plan_or_piece_activity",
        mechanism="quiet_positional", ply=10):
    truth = {k: True for k in truth_labels}
    truth["_facts"] = {"any_tactical": bool(
        set(truth_labels) & {"allowed_mate", "missed_mate",
                             "left_piece_en_prise", "walked_into_tactic",
                             "failed_to_punish", "capture_decision"})}
    return {
        "classified": {"primary": primary, "context": list(context),
                       "decision": decision, "mechanism": mechanism},
        "truth": truth, "wp_loss": wp,
        "url": "https://lichess.org/x", "ply": ply, "san": "Qh5",
    }


def test_precision_recall_and_masking():
    rows = [
        row("left_piece_en_prise", ["left_piece_en_prise"]),
        row("left_piece_en_prise", []),                      # FP
        row("conversion_collapse", ["left_piece_en_prise",
                                    "conversion_collapse"],
            context=["conversion_collapse"]),                # masked
        row("calculation_or_plan", []),
    ]
    r = score(rows)
    e = r["by_primary"]["left_piece_en_prise"]
    assert e["fires"] == 2 and e["truth_n"] == 2 and e["tp"] == 1
    assert e["precision"] == 0.5 and e["recall"] == 0.5
    assert e["masked_by"] == {"conversion_collapse": 1}
    assert len(e["false_positive_examples"]) == 1
    # Axis sees through the hierarchy masking.
    axis = r["axis"]["context_conversion_collapse"]
    assert axis["precision"] == 1.0 and axis["recall"] == 1.0


def test_descriptive_overlap_and_residual():
    rows = [
        row("pawn_structure", ["left_piece_en_prise"]),  # bucket hid tactic
        row("pawn_structure", ["pawn_structure"]),
        row("calculation_or_plan", ["calculation_or_plan"], wp=60.0),
    ]
    r = score(rows)
    pawn = r["by_primary"]["pawn_structure"]
    assert pawn["tactical_overlap"] == 1
    assert pawn["tactical_overlap_pct"] == 50.0
    assert r["residual_calculation_or_plan"]["wp_share_pct"] == 60.0
    assert r["any_tactical_truth"] == 1


def test_ours_concept_vote_scoring():
    rows = [
        # hanging via primary; truth holds
        row("left_piece_en_prise", ["left_piece_en_prise"]),
        # hanging via capture_reason only; no truth -> FP for the vote
        {**row("calculation_or_plan", []),
         "classified": {"primary": "calculation_or_plan", "context": [],
                        "decision": "plan_or_piece_activity",
                        "mechanism": "plain_capture",
                        "capture_reason": "undefended"}},
    ]
    r = score(rows)
    hang = r["ours_concepts"]["hanging_piece"]
    assert hang["fires"] == 2 and hang["tp"] == 1
    assert hang["precision"] == 0.5
    assert r["ours_concepts"]["pinned_defender"]["truth"] is None


def test_axis_fires():
    c = {"context": ["time_trouble"], "decision": "missed_capture_opportunity",
         "mechanism": "bad_trade"}
    assert axis_fires("context_time_trouble", c)
    assert axis_fires("decision_missed_capture", c)
    assert axis_fires("mechanism_bad_trade", c)
    assert not axis_fires("decision_capture_choice", c)
