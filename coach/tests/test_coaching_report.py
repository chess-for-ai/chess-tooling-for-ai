"""Coaching-output tests: gating, attribution, trends, narrative."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from coaching_report import (_primary_table, cause_trends, narrative_games)
from ensemble import agreement_matrix, row_consensus


def row(url, wp, canonical, primary="calculation_or_plan", **kw):
    r = {"url": url, "wp_loss": wp, "canonical": canonical,
         "ours_primary": primary, "move_number": kw.get("move", 20),
         "san": kw.get("san", "Qh5"), "best_san": "Nf3",
         "wp_before": kw.get("wp_before", 60.0),
         "wp_after": kw.get("wp_before", 60.0) - wp,
         "explanation": "fact-only explanation",
         "context": kw.get("context", [])}
    r["consensus"] = row_consensus(r)
    return r


def canon(**kw):
    base = {v: [] for v in ("ours", "upstream", "chess_detect",
                            "blunder_tutor", "saulochess")}
    base.update(kw)
    return base


def test_row_consensus_matches_matrix_counts():
    rows = [
        row("g1", 30, canon(ours=["walked_into_tactic"],
                            chess_detect=["allowed_fork"])),
        row("g1", 20, canon(ours=["calculation_or_plan"],
                            blunder_tutor=["calculation_or_plan"])),
        row("g2", 10, canon(ours=["hanging_piece"],
                            saulochess=["hanging_piece"])),
    ]
    m = agreement_matrix(rows)
    assert rows[0]["consensus"]["status"] == "corroborated_measured"
    assert rows[1]["consensus"]["status"] == \
        "corroborated_unmeasured_only"
    # Saulochess hanging is weak-tier: one group only, no consensus.
    assert rows[2]["consensus"]["supported_concepts"] == []
    assert m["consensus"]["corroborated_with_measured_supporter"] == 1
    assert m["consensus"]["corroborated_unmeasured_only"] == 1


def test_primary_table_counts_each_move_once():
    rows=[row("g1",30,canon(),primary="walked_into_tactic"),
          row("g1",20,canon(),primary="calculation_or_plan"),
          row("g2",10,canon(),primary="endgame_technique")]
    table=_primary_table(rows,games=2)
    assert sum(t["wp_loss"] for t in table)==60
    assert {t["primary"] for t in table}=={"walked_into_tactic","calculation_or_plan","endgame_technique"}

def test_trends_denominator_includes_quiet_games():
    games = [{"url": f"g{i}", "end_time": 1700000000 + i * 86400,
              "color": "white", "outcome": "L",
              "opening": "Test Opening"} for i in range(20)]
    rows = [row(f"g{i % 10}", 30, canon(ours=["walked_into_tactic"],
                                chess_detect=["allowed_fork"]))
            for i in range(20)]
    rows += [row(f"g{10 + i % 10}", 6, canon(ours=["walked_into_tactic"],
                                chess_detect=["allowed_fork"]))
             for i in range(20)]
    trends = cause_trends(rows, games, n_blocks=2)
    first, last = trends["blocks"]
    assert first["games"] == last["games"] == 10
    # 600 wp over 10 games, not per costly move.
    assert first["wp_loss_per_game"] == 60.0
    assert last["wp_loss_per_game"] == 12.0
    fork = [d for d in trends["primary_directions"]
            if d["primary"] == "calculation_or_plan"][0]
    assert fork["direction"] == "down"
    assert fork["delta_wp_loss_per_game"] == -48.0
    assert fork["permutation_p"] < 0.05


def test_trend_direction_needs_moves_in_both_blocks():
    games = [{"url": f"g{i}", "end_time": 1700000000 + i * 86400,
              "color": "black", "outcome": "W",
              "opening": "Test"} for i in range(4)]
    rows = [row("g3", 40, canon(ours=["allowed_mate"],
                                blunder_tutor=["allowed_mate"]),
                primary="allowed_mate")]
    trends = cause_trends(rows, games, n_blocks=2)
    mate = trends["primary_directions"][0]
    assert mate["direction"] == "too_few_moves_to_call"


def test_same_primary_not_split():
    rows=[row("g1",30,canon(),primary="walked_into_tactic"),
          row("g1",10,canon(),primary="walked_into_tactic")]
    table=_primary_table(rows,games=1)
    assert len(table)==1 and table[0]["moves"]==2 and table[0]["wp_loss"]==40

def test_narrative_turning_point_and_link():
    games = [{"url": "https://example.test/game/1",
              "end_time": 1700000000, "color": "white",
              "outcome": "L", "opening": "French Defense"}]
    rows = [
        row("https://example.test/game/1", 12,
            canon(ours=["calculation_or_plan"]), move=18, san="Bd3"),
        row("https://example.test/game/1", 45,
            canon(ours=["walked_into_tactic"],
                  chess_detect=["allowed_fork"]),
            move=24, san="Qh5", wp_before=80.0,
            context=["conversion_collapse"]),
    ]
    [game] = narrative_games(rows, games)
    assert game["turning_point"]["move_number"] == 24
    assert game["conversion_collapse"] is True
    assert "cause" in game["narrative"] or "unclear" in game["narrative"]  # v2.3.1 consensus phrase
    assert "board_facts" in game["turning_point"]
    assert "collapsed a winning position" in game["narrative"]
    assert game["url"].endswith("/1")


def test_narrative_quiet_game():
    games = [{"url": "g1", "end_time": 1700000000, "color": "black",
              "outcome": "W", "opening": "Caro-Kann"}]
    [game] = narrative_games([], games)
    assert game["turning_point"] is None
    assert "No costly moves" in game["narrative"]

def test_trend_direction_withheld_within_noise():
    # F4: identical per-game distributions -> no direction word.
    games = [{"url": f"g{i}", "end_time": 1700000000 + i * 86400,
              "color": "white", "outcome": "L", "opening": "T"}
             for i in range(20)]
    rows = []
    for i in range(20):
        for wp in (30, 5):
            rows.append(row(f"g{i}", wp,
                            canon(ours=["hanging_piece"],
                                  chess_detect=["hanging_piece"])))
    trends = cause_trends(rows, games, n_blocks=2)
    d = [x for x in trends["primary_directions"]
         if x["primary"] == "calculation_or_plan"][0]
    assert d["direction"] == "withheld_within_noise"
    assert d["permutation_p"] >= 0.05
