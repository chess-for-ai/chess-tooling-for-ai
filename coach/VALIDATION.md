# How far to trust the labels

This is the record of how each label was tested and what it scored. You don't need it to set up or coach. Read it before you change `vocabulary.py`, `error_anatomy.py` or `ensemble.py`, or when you want to know why a label is treated as weak.

**Where it stands now**

- Every costly move gets one main label. In the last blind test, on 420 costly moves with a concrete cause, the main label was right 77% of the time when it named one, and it named one for 265 of them. Agreement between independent explainers was right 78% of the time, but spoke for only 167.
- An earlier test on 300 held-out games put agreement at 59 to 62%, with a stricter list of causes. So treat a label as probably right, never certain, and look at the position before repeating it to a player.
- Three labels (`allowed_mate`, `failed_to_punish`, `capture_decision`) use the same definition as the test that scored them, with a shallower search. Their high scores mostly show that the two depths agree.
- Forks, ignored threats, trapped pieces and discovered attacks have no independent test yet.

The definitions were fixed before testing and are in `GROUND-TRUTH.md`. Changing a threshold on the games that judge it makes the score meaningless, so test a change on a fresh month of games.

**Words that changed.** Up to 2.0.3 a "validated" label could have scored as low as 45%. From 2.1.0 the tiers are strong (80% or more), measured (45 to 80%), corroboration only (30 to 45%), weak (under 30%, never counted) and unvalidated. The figures for "135 costly moves" come from a small check set of real games, too few to rest a claim on.

## Five explainers
Motif tags alone label only about a third of costly moves, so v2
integrates external explanation systems as voters: Blunder Tutor
(PV-first explanations, AGPL, run as external process), chess-detect
(tactical themes), saulochess (hanging/fork/mate classifiers), plus
board-fact analysis (pinned/overloaded/undefended defenders, bad
trades, allowed mate). Agreement = confidence; disagreement is
reported as uncertainty. Validation runs on the Lichess puzzle
corpus (millions of labelled positions) measuring precision and
coverage per label before consensus labels are trusted in coaching.

### First measurements (25 December 2026)
Shared vocabulary and agreement matrix are built: all five voters'
labels translate into canonical allowed_*/missed_* concepts before
comparison, untranslated labels are counted rather than dropped, and
silence is never counted as disagreement. On 135 costly moves
coverage was: board-fact layer 100%, Blunder Tutor
90%, saulochess 100%, upstream motifs 27%, chess-detect 19% -- and
where both spoke, agreement with the board-fact layer ranged from
89% (upstream) down to 47-51% (external explainers). High coverage
is not high quality: validated against 5,000 Lichess puzzles,
saulochess's blunder-side hanging-piece vote had 5% precision (it
fires on most moves), so measured low-precision votes are reported
but barred from creating consensus. Best validated detectors:
chess-detect fork (65% precision / 70% recall), trapped piece
(45%/63%). Lesson: validate each voter per concept on
a public labelled corpus before letting agreement mean confidence,
and expect precision figures to be lower bounds because puzzle
themes are not exhaustive.

Update: Blunder Tutor's blunder keys are now puzzle-validated too
(best move unknown, refutation line = puzzle solution): its
refuted-mate label is 99.5% precision / 83% recall against the mate
theme, hanging-piece 43%/41%; its commonest key, refuted-material
(36% of puzzles), has no puzzle theme to score against and stays
unvalidated. Per-concept precision gating is in: every vote carries
a trust tier (validated / moderate / weak / unvalidated), weak
votes cannot create consensus, and a corroborated concept only
counts as coaching-grade with a validated supporter. Sobering
result on the same 135 moves: 78 have a corroborated concept, but
only 14 of those have a validated supporter -- of 885 votes cast,
746 are for voter/concept pairs with no corpus measurement yet.
Agreement among unvalidated voters is a hypothesis, not confidence.
Next validation target is the unvalidated bulk (upstream tags,
missed-opportunity labels), which needs an engine-labelled game
corpus rather than puzzles.

Update 2: missed-opportunity labels are now validated by replaying
each puzzle from the solver's seat (best = solution, played = a
quiet alternative). Blunder Tutor's missed-mate is 98% precision /
100% recall. Two traps found: its "PV wins a piece" keys fired on
44% of puzzles (5% precision against the hanging-piece theme) --
they mean the best line wins material, not that a hanging piece was
missed, so they now claim no concept; and saulochess's
move_misses_fork/free_piece/pin classifiers fire almost always
(11-14% precision), so they are barred from consensus like its
blunder-side votes. Gating those dropped corroborated moves on our
135-move sample from 78 to 62, with validated-supported still 14.
Lesson: a voter that nearly always says yes manufactures agreement;
measure fire rate as well as precision before trusting consensus.

Update 3: the upstream motif tagger turned out to be directly
validatable -- it is pure geometry given engine PVs, so the puzzle
solution line can stand in for the refutation PV. On 5,000 Lichess
puzzles its hanging-piece (56% precision / 73% recall), fork
(63%/58%) and discovered-attack (55%/51%) tags are validated-tier,
better than expected from its low coverage in real games: when it
speaks, it is usually right; it just rarely speaks. The same run
caught our own layer overclaiming: a fallback capture-reason label
("defender deflected or removed", assigned when no evidenced reason
matched) scored 1.4% precision and now claims no concept, and our
broad hanging label (30% precision, 100% recall) is barred from
creating consensus. Fixing the consensus filter to exclude every
weak-tier vote (not just a hand-maintained list) dropped
corroborated moves on our 135-move sample from 62 to 49, while
corroborated-with-a-validated-supporter rose from 14 to 24.
Lesson: validate the boring incumbent voter too, and audit your own
fallback labels -- a label assigned by elimination is not evidence.

Update 4: labels with no puzzle theme can still be validated if you
define an engine truth the detector does not consume. For
"ignored threat" we ran Stockfish on the pass (null-move) position
for 2,000 Lichess puzzles: truth = passing lets the opponent gain
>=2 pawns net or mate. Blunder Tutor's static ignored-threat rule
scored 83% precision / 9% recall and is now validated-tier. The
upstream tagger scored 100% precision on the same run and we
deliberately did not count it: it receives that same engine threat
line as input, so its precision is definitional, not evidence.
Lesson: before gating a voter as validated, ask whether the ground
truth is something the voter already ate -- circular validation
manufactures confidence exactly like an always-on voter does.

Update 5: the same engine-truth trick validated Blunder Tutor's
static exposed-piece and bad-capture keys (2,000 puzzles, Stockfish
refutation PV as truth, exact-square scoring for exposed piece):
38% and 27% precision -- moderate and weak tier respectively, so
bad-capture votes can no longer create consensus. Most false
positives were real weaknesses the engine punished differently;
in puzzle positions there is usually something bigger. Its
refuted-material key scored 88% but we deliberately did not gate
it: in real games it restates the stored engine PV it is fed, so
that precision would be circular. The run also caught a mapping
bug of ours: Blunder Tutor's generic best-move fallback
("avoids_loss", i.e. no specific explanation matched) had been
translated as "exposed piece" and supplied most of that voter's
exposed-piece votes in real games. It now claims no concept.
Blunder Tutor coverage on our 135-move sample fell 70% -> 57%,
corroborated moves 49 -> 47, validated-supported unchanged at 24.
Lesson: check which raw key actually supplies a canonical concept
in real games before gating it -- a fallback label wearing a
specific concept's clothes manufactures coverage.

Update 6: the coaching output now uses the ensemble, not raw
labels. A `coaching_report` tool returns precision-gated causes
(validated = corroborated with a corpus-validated supporter;
corroborated-but-unvalidated is a hypothesis; disagreement or a
single voter is unclear), each costly move's win-chance loss
attributed exactly once so cause tables sum to the total, narrative
recent games with turning point and game link, and cause trends as
win-chance lost per game over chronological blocks -- never shares
of a shrinking total, with opponent-strength context per block and
direction words withheld when either end block has too few moves.
Keep the 100%-coverage primary-label view alongside, labelled
unvalidated where it is: context labels like conversion collapse
overlap mechanism causes (a collapse can be caused by a hanging
piece) and must not be added to them. Two traps from building it:
the same cause can be validated on one move and unclear on another,
so one row per cause with a status breakdown -- splitting rows
silently corrupted our trend directions until a regression test
caught it. Blunder Tutor is AGPL: run it from its own
checkout (CHESS_BLUNDER_TUTOR_DIR) and report the voter as
unavailable when it is absent, never silently approximate it.

Update 8 (validating the primary labels): puzzle themes cannot
validate labels like failed-to-punish or conversion-collapse, and
hand-reviewing your own player's games proves nothing. So the
package now builds an engine-labelled game corpus:
`build_game_corpus.py` streams the Lichess open database, samples
rated rapid games (both players 1000-1500, every 10th match so the
sample spreads across the month, max 3 games per player), analyses
them with the same upstream code and depths as the player's games,
and stores a second, deeper truth layer (Stockfish depth 18, PV10)
at both ends of every costly move. Ground-truth definitions
(`GROUND-TRUTH.md`, `ground_truth.py`) were written before the
corpus finished building -- pre-registered thresholds, multi-label
truths, descriptive buckets scored by size and overlap with
tactical truths, and the residual calculation/plan share reported
as a headline, not hidden. Two traps already caught: material
swing must be net (mover minus opponent) or missed captures are
invisible, and a truth definition that re-reads the same engine
line the detector consumed measures consistency, not correctness.
The build is resumable per stage and quarantines bad games; at
~1.5 CPU cores 550 games take about two hours, mostly the truth
layer.

Update 9 (T3/T4 results): the corpus finished (550 games, 4,311
costly moves, zero failures) and every primary label now has a
measured tier (`validate_primary.py`, definitions pre-registered
in `GROUND-TRUTH.md`). Validated primaries: allowed_mate P1.00
(recall 0.47 -- the detector only fires on mate-in-1; quantified,
not silently fixed, because fixing then re-measuring on the same
corpus would be tuning on the test), missed_mate P0.72,
conversion_collapse P0.92 (definitional: read as stability under
deeper search), left_piece_en_prise P0.76, walked_into_tactic
P0.53. Weak, barred from consensus and shown as context only:
failed_to_punish P0.23 and capture_decision P0.25 -- both fire far
more often than the material truth holds, which is exactly the
kind of label that sounds like coaching and is not. The residual
calculation_or_plan bucket is 20.6% of corpus win-chance lost with
19.1% tactical overlap: still the largest single bucket, reported
as a description, never a cause. Descriptive buckets return a
"descriptive" tier however precise they look. One measurement
conflict to know about: our hanging_piece vote scored P0.297
against the narrow Lichess puzzle theme but P0.509 against the
game-corpus direct-capture truth on the exact vote path; game
claims use the game number, and both are recorded in
`vocabulary.py`. Effect on the small check set: consensus
fell 47 -> 40 corroborated as weak votes were barred, while
validated-supported rose 24 -> 33. Fewer claims, better backed.

Update 11 (2026-12-26, overnight, unreleased): allowed_mate detector
fix in progress under held-out discipline. The label previously
fired only on mate-in-1 (upstream mate_before_mover is never
negative, so the forced-mate branch was dead code); classify() now
uses the detector engine's mate score after the move (opponent
mates within 5, not already mating before it). A disjoint held-out
corpus (Lichess 2025-02, 300 games, same sampling as the 2025-01
validation corpus) is building; the allowed_mate tier will be
re-measured on that corpus only before any version bump. 42 tests
pass; audit 982 moves, no flags.

Update 12 (2026-12-26, v2.0.1): allowed_mate detector fix validated
on a disjoint held-out corpus (Lichess 2025-02, 300 rated rapid
games 1000-1500, 2,495 costly moves, depth-18 truth layer, same
sampling as the 2025-01 validation corpus). The label previously
fired only on mate-in-1; it now fires when the detector engine says
the opponent mates within 5 after the move and did not already.
Held-out: primary precision 1.000, recall 0.936 (73 fires; 5 truth
moves masked by time_trouble), ensemble vote P1.000/R1.000 —
against T1-corpus recall 0.473 before the fix. Other labels were
read for replication only and not re-tiered: failed_to_punish
replicates weak (P0.218), calculation_or_plan remains a 22.9%-wp
descriptive residual. VERSION is 2.0.1; 42/42 tests pass; audit
982 moves, no flags. Next detector fix (failed_to_punish precision)
will be pre-registered and measured on a fresh disjoint month.

Update 13 (2026-12-26, v2.0.2): failed_to_punish detector fix
validated on a disjoint held-out corpus (Lichess 2025-03, 300 rated
rapid games 1000-1500, 2,308 costly moves, depth-18 truth layer,
same sampling as the 2025-01/2025-02 corpora). The label previously
fired on any missed-capture/check tag or best-move type, with no
material check (precision 0.229 on T1, 0.218 replicated on 2025-02;
weak, barred from consensus). It now also requires the detector
line to show a real opportunity let go, using the pre-registered
ground-truth thresholds on detector PVs: net material swing of the
best line >= +2 and the played line at least 2 worse. Held-out:
precision 0.713, recall 0.329 (143 fires, 310 truth; recall capped
by hierarchy masking). Validated tier in vocabulary.py; the
missed_capture/missed_check decision votes remain weak. On the small
check set the label fell from 27 moves to 10: most of the others
had been noise. VERSION is 2.0.2; 45/45 tests pass; audit 982 moves,
no flags. Next detector fix candidate: capture_decision precision
(0.246 T1, 0.271 replication on 2025-03), same held-out discipline
on a fresh month.

Update 14 (2026-12-26, v2.0.3): capture_decision detector fix
validated on a disjoint held-out corpus (Lichess 2025-04, 300 rated
rapid games 1000-1500, 2,345 costly moves, depth-18 truth layer,
same sampling as earlier corpora). The label previously fired on any
played capture reaching its hierarchy point, with no material check,
and bad-trade captures could never take it (precision 0.246 on T1,
0.271 replicated on 2025-03; weak, barred from consensus). It now
requires the pre-registered ground-truth outcome on detector PVs:
net swing at least 2 worse than the best line, or a bad trade
(recapture, material level, wp loss >= 15). Held-out: precision
0.727, recall 0.269 (88 fires, 238 truth; recall capped by hierarchy
masking, mostly left_piece_en_prise). Validated tier in
vocabulary.py; the bad_capture decision vote stays moderate. On
the small check set the label falls from 7 moves to 3; consensus is
44 of 135 corroborated, 37 with a validated supporter. VERSION is 2.0.3; 49/49 tests pass;
audit 982 moves, no flags. Replication flag (no re-tiering):
walked_into_tactic precision 0.387 on 2025-04 vs 0.525 on T1 --
next detector-fix candidate under the same held-out discipline.

Update 15 (2026-12-26, v2.1.0) -- an outside review
found, and we confirmed:
- voter independence. error_anatomy consumes the upstream
  motif tags, so "ours" and "upstream" are not independent
  witnesses. Consensus now counts them as ONE group
  (ours_upstream); corroboration requires agreement across
  independent groups (at most four). On the small
  check set, corroborated falls 44 -> 37 and measured-supported
  37 -> 30 of 135 costly moves. Earlier counts overstated
  independent agreement.
- trend directions were mostly noise. Fixed thresholds called
  an unchanged player up/down most of the time in simulation.
  Direction words now require a permutation test on per-game
  values (p<0.05) plus material change; otherwise direction is
  withheld_within_noise (not "flat"). The previously reported
  "hanging pieces trending down" does not survive this test
  (p=0.21 on the reference sample) and is retracted.
- circularity disclosure. The later detector fixes
  (allowed_mate, failed_to_punish, capture_decision) apply the
  ground-truth definition to a shallower search (depth 12/16
  detector PVs vs depth-18 truth). Their held-out precision
  therefore largely shows depth agreement, not independent
  validation -- the same reason refuted_material was rejected
  earlier. Treat those three labels accordingly.
- precision bar. The old "validated" tier started at 0.45
  precision, far below the ~0.80 bar originally planned. Tiers
  are relabelled: strong (>=0.80), measured (0.45-0.80),
  corroboration_only (0.30-0.45), weak (<0.30, barred),
  unvalidated. The combined consensus verdict was scored for the
  first time (validate_consensus.py, held-out 2025-04 corpus,
  300 games / 2,345 costly moves): corroborated_measured
  precision 0.620 pooled over scored concepts, 0.592 excluding
  definitional/circular concepts (hanging_piece 0.566,
  walked_into_tactic 0.643, missed_mate 1.000). That -- roughly
  three in five -- is the honest reliability of a coaching-grade
  cause claim, not the near-certainty "validated" implied.
  Concepts with no truth definition (allowed_fork, ignored_threat,
  trapped_piece, allowed_discovered) remain unscored.
## Update 20: witness statements (v2.4.0)
Critical moments in get_game, analyse_pasted_game and
position_search now return witness statements: engine facts,
verified board facts (undefended pieces, pins, key-square
attackers/defenders with capture/recapture legality), and one
entry per classifier with label or "silent", measured precision
and what it was measured on (or "unmeasured"), and dependencies.
Near-always-firing labels are omitted. No consensus field is
returned by coach tools; ensemble_report and the coaching cause
table are removed, totals/trends use the single main label, and
consensus code remains for testing only.
Acceptance test (100 truth-labelled costly moves, pass mark fixed
before running): consensus precision 0.577 (answered 26/100),
coach+engine 0.460 (100/100), coach+witnesses 0.592 (98/100).
Pass mark required +10pts precision over consensus, so the
decision is: keep computed consensus; witness design is not
adopted as a replacement verdict on this evidence, despite far
higher answer coverage at similar precision.

## Update 21: v2.3.1 behaviour restored, witness bugs fixed (v2.4.1)
Consensus tools restored (ensemble_report + coaching cause table);
board_facts kept. Witness fixes: get_game/analyse_pasted_game pass
full move dicts to classify() (were KeyError san/phase, returning
no witnesses); chess_detect now run in all three tools, upstream
in pasted games says "not run" not "silent"; position_search
attaches mate fields; our main (primary) label marked main=true;
per-tool tests fail on witness_error/missing witnesses.
Retest pre-registered before running: fresh 2025-05 corpus, 420
costly moves with a concrete cause, concrete labels only, arms
main label / consensus / coach+engine / coach+witnesses, scoring
+1/-1/0 paired, adopt witnesses only if they beat both main and
engine coach with 95% CI above zero. Judging model named in report.
Retest result: main label mean +0.341 (P0.770, answered 265/420),
consensus +0.226 (P0.784, 167), coach+engine +0.081 (P0.543, 394),
coach+witnesses +0.355 (P0.700, 373). Witnesses vs main paired
diff +0.014, 95% CI [-0.036, 0.064]; vs engine +0.274,
CI [0.169, 0.374]. The judging model was blinded, with a separate one for each arm. Decision per pre-registration: keep consensus
behaviour; witnesses/board_facts remain as evidence, not verdict.
