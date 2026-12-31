# T2 — Ground-truth definitions for primary labels

Written 2026-12-25, before the T1 corpus finished building and before any
corpus-wide label results were seen. Thresholds below are pre-registered:
if T3 numbers look bad, the label or the detector changes, not the
definition. Bug fixes to the implementation are allowed and must be noted
here; threshold changes after seeing results would need a fresh corpus
(or a held-out split) to mean anything.

## Universe and scoring (T3)

- Universe: costly moves in the T1 corpus — win-chance loss >= 10 points
  (upstream mistake+blunder) on the detector layer, both colours.
  Labels are only ever assigned to costly moves, so precision/recall are
  measured inside that universe and must be quoted that way.
- Detector: `error_anatomy.classify` primary label (one per move,
  severity hierarchy), plus its context/decision/mechanism axes.
- Truth: multi-label. Several truths can hold for one move (a conversion
  collapse can also be an en-prise piece). Precision for label L =
  P(truth_L | primary = L). Recall = P(primary = L | truth_L). Because
  the primary is a hierarchy, recall for lower labels is partly masked by
  higher ones; T3 must also report, for truth_L moves the detector
  labelled otherwise, which label took precedence. Axis-level scores
  (context conversion_collapse, decision capture choices) are reported
  alongside primary-level scores for the same reason.
- Truth inputs: the depth-18 truth layer (`truth_position`, PV 10) at
  both ends of the move, board geometry, and PGN clocks. Never the
  detector layer's PV, best move, motif tags or evals. Same engine at
  greater depth is not full independence, but the truth does not consume
  the line the detector consumed; where a truth is definitional on the
  same quantity the detector used (time_trouble, conversion thresholds),
  that is stated and the measurement is read as label stability under
  deeper search, not as discovery.

## Shared quantities (from truth layer)

- `wp_before`, `wp_after`: mover win chance from truth cp (Lichess
  logistic, same formula as upstream classify).
- `swing_best`: net material change (mover minus opponent) along truth
  PV at ply (<= 6 plies). Net, not own-material: capturing a hanging
  queen does not change your own material, and a definition that missed
  that would call every missed capture a non-event.
- `swing_played`: net material change along played move + truth PV at
  ply+1 (<= 6 plies total).
- `reply`: first move of truth PV at ply+1 (opponent's best answer).
- Mate truths use truth `mate` (white POV, moves to mate) converted to
  mover POV; "mate in <= 5" is the clear-mate bound upstream uses.

## Label truths

Tactical / falsifiable labels:

- `allowed_mate`: after the move the opponent has a forced mate in
  <= 5, and before the move they did not (no mate against the mover in
  <= 5). Note the detector's primary only fires on mate-in-1 replies
  (its mechanism `mate` branch checks `mate_before_mover < 0`, which
  upstream mate_fields never returns — a detector bug T3 should
  quantify, not silently fix first).
- `missed_mate`: before the move the mover had mate in <= 5; after it,
  the mate is gone or lengthened beyond N-1.
- `left_piece_en_prise`: truth reply is a capture of a piece worth
  >= 3 and `swing_played <= -2`. Direct profitable capture of a piece.
- `walked_into_tactic`: truth reply is forcing (check or capture),
  `swing_played <= -2`, and not `left_piece_en_prise`. Forcing
  punishment that is not a direct piece grab (fork, discovered attack,
  mate net, deflection into material, ...). This is a forcing-line
  definition, not a named-motif definition; named motifs are already
  puzzle-validated separately.
- `failed_to_punish`: `swing_best >= +2` or mover mate in <= 5 before
  the move, and `swing_played <= swing_best - 2` (the material/mate
  opportunity was actually let go). Sub-truths: `missed_capture_truth`
  (truth best move is a capture), `missed_check_truth` (truth best move
  gives check and played does not).
- `capture_decision`: played move is a capture and either
  `swing_played <= swing_best - 2` (a better line existed by material)
  or the bad-trade sub-truth holds. `bad_trade_truth`: played capture,
  truth reply recaptures on the same square, material roughly level
  after the exchange (`|swing_played| <= 1`) yet truth win chance fell
  >= 15 points — the simplification itself was the error.
- `material_loss_refuted` (ensemble concept, not a primary):
  `swing_played <= -2`.

Context labels (definitional, stability-measured):

- `conversion_collapse`: truth `wp_before >= 75` and `wp_after < 50`.
  Sensitivity: T3 also reports counts at (70, 50), (80, 50), (75, 40)
  so the threshold choice is visible, not hidden.
- `time_trouble`: clock before the move < 10% of base time, from PGN
  clocks. A fact, not an inference; only clock parsing can be wrong.

Descriptive buckets (precision by construction; what matters is size
and overlap with tactical truths):

- `endgame_technique`: phase endgame (upstream material rule), played
  king/pawn/rook, and no tactical truth above holds.
- `pawn_structure`: played pawn move, no tactical truth holds.
- `king_safety`: played king move, no tactical truth holds.
- `calculation_or_plan`: residual — costly move where no tactical
  truth holds and none of the descriptive conditions apply. Its share
  of costly moves and of win-chance lost is the headline: a large
  residual means the taxonomy is missing the real causes. Aim: shrink
  it by finding real labels, never by redefining it away.

For descriptive buckets T3 reports: share of costly moves, share of
win-chance lost, and how often a tactical truth also held (that overlap
is the bucket's real error rate — e.g. a "pawn_structure" move that was
actually en prise is a detector miss the hierarchy hid).

## What would change our minds

- A tactical label with precision < 0.45 on the corpus is weak tier in
  vocabulary.py (barred from consensus) until the detector is fixed and
  re-measured on games not used to fix it.
- If `calculation_or_plan` + descriptive buckets carry most win-chance
  lost, coaching claims stay limited to the validated tactical causes
  and the report says so, as v2 already does.
