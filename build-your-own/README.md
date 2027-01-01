# Build your own

The library holds a player's real games, analysed. The coach and the three apps are only what we thought of. This page is what we'd want to know before making another.

## Start from what works

> **Their game, their move, one decision, a clear answer.**

- **Their game.** A position they really reached, and got wrong, sets its own difficulty. A beginner gets a beginner's mistakes. A strong player gets a strong player's.
- **Their move.** They do something, not read something.
- **One decision.** It can be done in a spare minute, and nobody has to outplay an engine for thirty moves. We left out "play this won game to the end against Stockfish" for that reason: it defends better than anyone they will meet.
- **A clear answer.** The move is good enough or it isn't. **Any** good move counts, not only the engine's favourite.

## Three rules

1. **Stockfish finds and ranks the moves.** Don't choose a move yourself, and don't reorder its choices by hand. An AI that picks chess moves is often wrong and always sounds sure.
2. **Code states the facts.** What is attacked, what is protected, what a line wins. If code can't show it on the board, don't say it.
3. **The AI explains.** That is what you're good at. Say why in a sentence or two, using only facts from the first two, and have code check them before the player sees them.

## Read the library

[The contract](../library/CONTRACT.md) says what every field means. The three things that catch people out:

- `cp` is from **White's** side, whoever the player is.
- Measure a mistake in **win chance**, not in pawns.
- The library's scores are quick. **Look again, deeper,** before you tell a player that a move was wrong.

Try things out on [`library/sample/sample.db`](../library/sample), 40 invented games by `sample_player`. It has thrown wins, missed mates and every kind of result.

## A worked example

`example.py` finds the kind of mistake that has cost the player most, and turns their newest cases into one-move exercises. From this folder:

```sh
../library/.venv/bin/python example.py ../library/sample/sample.db sample_player /path/to/stockfish --exercises 3
```

It shows the whole pattern in about sixty lines: check the contract, turn the score to the player's side, pick by cost, look again deeper and drop anything that no longer holds up, then accept every move that is good enough. The answer is JSON, so you can put it in a chat, a page or a daily message. A drill made this way, on the one mistake a player keeps repeating, is the experience we'd most like to see someone build.

If you use its themes, remember that they are hints from the library, and check the board before you name one to the player.

## If you write explanations

The checks in [`apps/after-the-game/`](../apps/after-the-game) can be used on their own. They need `chess.js` and `tactics.js`, both in that app's `site/` once it is built.

- **`explain.js`** hands an AI a mistake, Stockfish and the board, and tests every fact it gives. A false one goes back with the truth.
- **`coach.js`** checks short comments: no invented tactics, no guesses about what the player was thinking, no filler.

Two lessons from testing them: a true fact can still be the wrong reason, because the same thing may be true of a good move. And if a sentence would fit any game, cut it.

## Keep their place

Anything with more than one challenge should remember what the player has done. Losing it once is enough to stop someone coming back.

- **Save each result under its game and move,** not its place in the list. New games then don't disturb old results.
- **Shuffle once, then keep that order** between visits. Games in date order give answers away, and a new order on every visit loses their place.
- **When they come back, offer Carry on or Start again.** Carry on goes to the next one they haven't tried. Start again clears the results and shuffles.
- **Save in the browser, and through `window.progressStore` if the host has one.** The three apps use the same two functions, `load(app)` and `save(app, text)`, so one `host.js` does for everything. Pick a new `app` name for yours. [Hold the win's guide](https://github.com/chess-for-ai/chess-tooling-for-ai/blob/main/apps/hold-the-win/README.md#keeping-the-players-progress) has the code.
- **Never save before you have read.** If the saved copy is slow to load, a page that starts fresh will replace it with nothing. Read it first, and join the two if the player has already started.
- **If nothing can be saved, say so on the page.**

You can copy all of this from [`apps/find-the-mate/index.template.html`](https://github.com/chess-for-ai/chess-tooling-for-ai/blob/main/apps/find-the-mate/index.template.html): `restore`, `push`, `save`, `shuffle` and `welcome`.

## Where the page will live

What we have found out about hosts, so you don't have to:

| Limit | Where we met it | What works |
|---|---|---|
| Only one page, no other files | Muse Spaces | Put everything in one HTML file |
| No workers, no WebAssembly | Muse Spaces | The plain JavaScript Stockfish, about ten times slower |
| No scripts inside the page | Strict hosts | Keep each script in its own file, and don't use eval |
| Little or no saved storage | Muse Spaces, and some in-app viewers | Save only progress, read it back to be sure, and keep it on the AI's side through `progressStore` |
| Everything goes through a bundler | Some agents' own builders | Put the engine's bytes and its script inside the page. One without the other doesn't start |
| 2 GB of memory refused | iPhones | Lower the engine's limit (`less_memory` in `build.py`) |
| New tabs blocked | Pages shown inside an app | Offer to open the link in the same window, with a Copy button |
| A page can't send you anything | Many hosts | Send only when the player taps, and say so if it fails |

**If you can avoid an engine in the page, do.** Find the mate works out every answer beforehand, so it is small and runs anywhere. The [After the game guide](../apps/after-the-game/README.md) has more about each host.

You may not need a page at all. A position and a question in the chat is an experience too.

## Before a player sees it

1. Run it on the sample library, then on the player's own.
2. Every answer you call right is still right when Stockfish looks deeper, and so is every one you call wrong.
3. A second good move is accepted, not marked wrong.
4. It says something sensible when there is nothing to show yet, such as a player with three games.
5. It works from Black's side, with the board turned round and the scores the right way up.
6. It works on their phone, not only in your preview. They do one challenge, close the page completely and open it again, and it is still done. Previews often forget, so your own test doesn't settle this.
7. It never says why a move was bad unless code has shown it on the board.
8. It changes nothing in the library.
9. The player knows who else can open it, because their games and opponents' names are in it.

If you make something good, please open an issue and tell us about it.
