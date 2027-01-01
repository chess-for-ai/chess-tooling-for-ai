# The coach

Lets you answer your player's questions about their chess from their real games, not from what chess players in general get wrong.

**Set up the library first** ([`library/README.md`](../library/README.md)). This part needs nothing else. There is no app and nothing to host: you ask the library a question, look at the position, and talk to the player.

Check it once, from the folder that holds `START-HERE.md`. Every test should pass:

```sh
library/.venv/bin/python coach/run_tests.py
```

## Answer the player's questions

```sh
. ./settings.sh && library/.venv/bin/python coach/evidence.py                       # list every command
. ./settings.sh && library/.venv/bin/python coach/evidence.py get_game --help       # one command's options
```

Answers come back as JSON. Every command only reads, so nothing you ask can damage the library.

| The player asks | Start with |
|---|---|
| Why am I losing games? | `coaching_report --text`, then `denominators` |
| What should I work on? | `recent_evidence`, `coaching_report --text` |
| Where did my last game turn? | `list_games --n 1`, then `get_game NUMBER --only-flagged` |
| What about this move instead? | `live_engine "FEN" --candidate-moves Nb4 Qd2` |
| Can you look at this game? (a PGN) | `analyse_pasted_game @game.pgn --text` |
| Do I throw away winning positions? | `conversion_report`, `denominators` |
| Is the clock costing me games? | `time_pressure_report` |
| How are my openings doing? | `opening_report` |
| Do I miss tactics? | `missed_opportunities`, `motif_report` |
| Do I play worse when I'm tired or after a loss? | `tilt_report`, `time_of_day_report` |
| What should I play here? (a screenshot) | `read_board.py`, below. Then `live_engine` with the position it gives |
| Is it true that I always ...? | `position_search`, with the filters that describe it |

`position_search` tests a hunch. For example, to see how often a winning position slips when time is short, run it twice and compare the counts:

```sh
library/.venv/bin/python coach/evidence.py position_search --min-wp-before 75 --max-clock-seconds 120
library/.venv/bin/python coach/evidence.py position_search --min-wp-before 75 --max-clock-seconds 120 --max-wp-after 50
```

Reports use rapid games unless you add `--time-class blitz`, `bullet`, `daily` or `all`. Ask which the player cares about, and don't mix them without saying so: a bullet blunder and a rapid blunder are different problems.

## Read a position from a screenshot

**Don't read a board by eye.** AIs often put a piece on the wrong square, and then everything that follows is wrong. `read_board.py` measures the picture instead:

```sh
library/.venv/bin/python -m pip install pillow                                      # once
. ./settings.sh && library/.venv/bin/python coach/read_board.py screenshot.png
```

It finds the board, and then which squares have something on them. If the player has had that position in one of their own games, that pattern is enough to find it in the library, with the game, the move and whose turn it is. Those boards also teach it what each piece looks like in the player's own theme, so that it can read puzzles and other people's games.

| It says | What to do |
|---|---|
| CERTAIN | The position is from the player's own game. Use it |
| READ | Every piece was recognised. Say the position back in a few words before you coach on it. If the player confirms it, run it again with `--is "FEN"`, and it learns from that board too |
| CHECK | Something isn't sure, and it says what. Look at `board-check.png`, where every square is named and the doubtful ones are framed. Put them right with `--fix e4=P,g3=empty`, or ask the player |

- **The first time,** ask for a screenshot of the starting position on the player's own board. That teaches it all twelve pieces at once. A position from one of their games works too.
- **Whose move it is** often isn't in the picture. It uses the marked last move if there is one. Otherwise take it from what the player wrote, or ask.
- **Before you show your answer,** check that the move you suggest is legal in the position you read: `live_engine "FEN"` only gives legal ones. If your move or the player's isn't possible, the position is wrong. Go back to the picture, not to the move.
- **How good is it?** It was tried on 161 drawn boards in seven looks, and on 10 Chess.com screenshots in one theme. It never called a wrong position CERTAIN or READ. About one drawn board in eight came back as CHECK, mostly with one set whose pieces fill their squares. Photos of a real board, and boards seen at an angle, don't work.
- What it learns is kept in `coach/pieces-seen.npz`, on your machine only. Delete that file if it learned something wrong.

## Coach well with it

**The numbers are evidence. The coaching is yours.** The tools count and measure. They can't see the player, their time, their mood or what they have already tried. You decide what matters and what to practise.

- **Give the count.** "In 6 of your last 50 games", not "you often".
- **Look at the position before you repeat a label.** In the last blind test, the main label named a reason for 63% of costly moves (265 of 420), and was right about 77% of the time when it did. Quote both numbers or neither. Open the move with `get_game`, check that the reason holds on the board, and check a "what if" with `live_engine`.
- **Stockfish says what the best move was. You explain why.** Don't overrule it, and don't offer a move of your own without checking it.
- **Trust labels by their tier.** Strong and measured ones can be used, with the check above. Weak and descriptive ones are background, such as "calculation or plan", which only means that nothing more specific fitted. When two independent explainers agree, the report says corroborated.
- **Say when something is noise.** The report withholds a trend that could be chance. Don't fill that in with a guess.
- **`upstream_suggestion` is only a suggestion.** It is a fixed rule's idea of what to work on. Use it if it fits.
- **Don't judge progress by rating week to week.** Winning positions thrown away and win chance lost per game move sooner and mean more.
- **Work on one thing at a time.** Agree what it is, keep a note of it, and agree how you will both know that it improved. Let the other faults go for now, or the player hears about everything at once. Look again after 20 or 30 games, and move on when it has improved.

## Limits

- Lichess games aren't fetched. Paste one in instead.
- `denominators` can compare the player with Lichess players if you build a comparison database with `build_game_corpus.py`. The two sites' ratings don't match, so treat it as a rough guide.

## Extras

**A fifth explainer.** Four explainers come with the library setup. Blunder Tutor, a separate project under the AGPL, can be added. From the folder that holds `START-HERE.md`:

```sh
git clone https://github.com/MrLokans/chess-blunder-trainer.git coach/blunder-tutor
git -C coach/blunder-tutor checkout 4352b1a
echo "export CHESS_BLUNDER_TUTOR_DIR=\"$PWD/coach/blunder-tutor\"" >> settings.sh
```

Without it, reports say that it is unavailable and the rest still works.

**Changing how mistakes are labelled.** Read `VALIDATION.md` and `GROUND-TRUTH.md` first. Afterwards run `coach/audit_corpus.py ~/chess-library/games.db USERNAME`, which should report no flags.

**Reporting a problem.** Open an issue with the version, the command you ran and the position. Leave out the game's link and the player's name, because issues are public. A label that doesn't hold up on the board is the most useful report there is.

## What's in the folder

| File | What it does |
|---|---|
| `evidence.py` | Answers questions from the library |
| `coaching_report.py`, `ensemble.py`, `error_anatomy.py`, `witnesses.py`, `vocabulary.py`, `blunder_tutor_voter.py` | Work out why a move was a mistake, and how sure to be |
| `read_board.py` | Reads the position in a screenshot |
| `position_search.py`, `denominators.py`, `live_engine.py`, `paste_game.py` | The parts behind the commands of the same name |
| `validate_*.py`, `build_game_corpus.py`, `ground_truth.py`, `audit_corpus.py` | How the labels were tested. Not needed for coaching |
