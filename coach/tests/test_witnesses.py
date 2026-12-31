import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from witnesses import witness_statement, board_facts, INSTRUCTION
from validate_witnesses import score, decide, PASS_MARK

def test_no_consensus_and_silent_and_near_always():
    s = witness_statement(
        fen="rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
        played_uci="d1h5",
        canonical={"ours": ["hanging_piece"],
                   "saulochess": ["missed_fork"]})
    blob = json.dumps(s).lower()
    assert "consensus" not in blob and "validated" not in blob
    assert s["instruction"] == INSTRUCTION
    by = {w["witness"]: w for w in s["witnesses"]}
    assert by["upstream"]["label"] == "silent"
    assert by["saulochess"]["label"] == "silent"
    assert by["saulochess"]["omitted_near_always_labels"] == ["missed_fork"]
    assert by["ours"]["label"][0]["precision"] == 0.509
    assert "linked" in by["ours"]["dependency"]

def test_board_facts_undefended_pin_recapture():
    # Bishop f5 defended only by e6 pawn pinned by Re1 to Ke8.
    fen = "4k3/8/4p3/5b2/6B1/8/8/4R1K1 w - - 0 1"
    facts = board_facts(fen, "g4f5", reply_uci="e6f5")
    attackers = facts["key_square"]["attackers"]
    assert any(d["square"] == "e6" and d["pinned"]
               and d["capture_legal"] is False for d in attackers)
    assert facts["undefended_pieces"]

def test_pass_mark_decision():
    a = {"precision": 0.59, "unclear_rate": 0.74}
    b = {"precision": 0.60, "unclear_rate": 0.10}
    c = {"precision": 0.75, "unclear_rate": 0.10}
    assert "adopt" in decide(a, b, c)
    assert "keep" in decide(a, b, {"precision": 0.65, "unclear_rate": 0.1})
    assert score(["unclear", "x"], [{"x": True}, {"x": True}])["precision"] == 1.0

def test_retest_scoring_paired_ci():
    from validate_witnesses2 import per_move_scores, summarise, paired_ci, CONCRETE
    truth = [{"hanging_piece": True}, {"hanging_piece": False}]
    assert per_move_scores(["hanging_piece", "unclear"], truth) == [1, 0]
    assert per_move_scores(["hanging_piece", "hanging_piece"], truth) == [1, -1]
    assert summarise(["hanging_piece", "unclear"], truth)["mean_score"] == 0.5
    ci = paired_ci([1]*50, [-1]*50)
    assert ci["mean_diff"] == 2.0 and ci["ci95"][0] > 0
    assert "calculation_or_plan" not in CONCRETE
    assert "conversion_collapse" not in CONCRETE
