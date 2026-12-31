# The library contract

**Contract 1.** What is in `games.db`, what each field means, and what you can rely on. `contract.json` has the same tables for programs, and `test_library.py` tests these promises on every game in the sample.

## The rules

1. **Only `pipeline.py` writes.** Open the library read-only: `sqlite3.connect("file:games.db?mode=ro", uri=True)`.
2. **Check the number before you read.** `SELECT contract FROM library_info` has to give the number you were made for. If it doesn't, stop and say so. Don't guess. If the table isn't there, run `pipeline.py` once.
3. **The number goes up when something changes meaning or goes away.** New tables and columns can appear without it, so name the columns you want and don't use `SELECT *`.
4. **Use only what is listed here.** Other tables belong to the analysis and can change at any time.
5. **Keep your own data elsewhere.** What a player has practised, for example, doesn't go in here.

## The mistake everyone makes

**`cp` is from White's side, whoever the player is.** A score of 300 is good for the player if they had White and bad if they had Black. Turn it round first:

```python
sign = 1 if color == "white" else -1                       # color: the side the player had
win = 100 / (1 + math.exp(-0.00368208 * sign * cp))        # the player's win chance, 0 to 100
```

## Tables

### `games`: one row for each game

| Column | Meaning |
|---|---|
| `url` | The game's address on Chess.com. It is the key in every other table |
| `username` | The player, in lower case |
| `end_time` | When it ended, in seconds since 1970, UTC |
| `time_class` | `bullet`, `blitz`, `rapid` or `daily` |
| `time_control` | Seconds each, with any increment: `600`, `900+10`. Daily games look like `1/86400` |
| `rules` | `chess` is standard. Anything else is a variant, and isn't analysed |
| `rated` | 1 or 0 |
| `color` | The side the player had: `white` or `black` |
| `my_rating`, `opp_rating` | After the game. Can be empty |
| `result` | From the player's side. `win`; a loss: `checkmated`, `resigned`, `timeout`, `abandoned`, `lose`; or a draw: `agreed`, `repetition`, `stalemate`, `insufficient`, `50move`, `timevsinsufficient` |
| `pgn` | The whole game, with both names and usually the clock after each move |

### `positions`: one row for each position in an analysed game

| Column | Meaning |
|---|---|
| `url`, `ply` | The game, and how many moves have been played by either side, from 0 |
| `fen`, `turn`, `phase` | The position **before** the move, who is to move (`white` or `black`), and `opening`, `middlegame` or `endgame` |
| `move_san`, `move_uci` | The move that was played next. Empty in the last row |
| `cp` | Stockfish's score of this position in hundredths of a pawn, **from White's side**, kept between -1000 and 1000 |
| `best_uci` | The move Stockfish prefers here |
| `depth` | How far it looked: usually 12, and 16 near a costly move |

A move's cost is the difference between two rows: the player's win chance at `ply`, less their win chance at `ply + 1`. A game with 60 moves by either side has 61 rows.

### `position_detail`: more about the same positions

| Column | Meaning |
|---|---|
| `url`, `ply` | As in `positions` |
| `mate` | Moves to a forced mate if Stockfish saw one: above 0 for White, below 0 for Black, 0 if it is already checkmate. Otherwise empty |
| `pv` | The best line from here, up to five moves in UCI, starting with `best_uci` |

### Smaller tables

| Table | Use |
|---|---|
| `game_analysis` | Has a row once a game is analysed. A game in `games` but not here is still waiting |
| `motif_game` | Has a row once a game is tagged, which is the last step |
| `move_motif` | `tags` is a JSON list of what the upstream project calls a costly move, such as `["allowed_fork"]` or `["untagged"]`. Treat a tag as a hint, not a fact |
| `sync_state` | When games were last fetched, and whether it worked |
| `processing_failures` | Games that couldn't be analysed. `quarantined` is 1 when it has stopped trying |
| `library_info` | The contract number |

## Three things to know before you use the scores

- **A costly move is one that loses 10 points of win chance or more.** Hundredths of a pawn mislead: losing 200 when you are 900 ahead means nothing.
- **These scores are quick ones.** Look again, deeper, before you tell a player that a move was wrong. Every app here does.
- **There can be more than one good move.** `best_uci` is only the first. Never mark a move wrong because it isn't that one.

## An example

The invented game 107 in `sample/sample.db`. The player has White and is winning until ply 66, when Bc6 takes their win chance from 81% to 3%:

```sh
sqlite3 -header library/sample/sample.db "SELECT ply, turn, move_san, cp, best_uci FROM positions WHERE url LIKE '%/107' AND ply BETWEEN 64 AND 68"
```
