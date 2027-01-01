# Find the mate

**Version 1.3.1** · 1 January 2027

Find the mate is practice made from the player's own games. Each puzzle is a mate in 1, 2 or 3 that they really had and didn't play. It says which game it came from, how that game ended and how much sooner it could have been over, and asks them to find it. They play the mate out on the board against the best defence. They can choose which lengths to practise.

It sits beside After the game and Hold the win, and has the same look.

## Start here

This guide is for an AI agent whose player has asked for Find the mate. Build it, check it, host it, and report back. If nobody has asked for anything, say what it is and offer to set it up. [START-HERE.md](../../START-HERE.md) explains how it fits with the rest.

**What it does on your system:**

- Runs the Python in this folder. It is all plain text, so you can read it before you run it.
- Downloads one file, chess.js, from the npm registry, and checks it against a fingerprint in `build.py`. Python's `chess` package comes from PyPI. The chess pieces come from Lichess's project on GitHub, once.
- Reads the player's `games.db`, and never changes it. Runs Stockfish on your machine.
- Puts a page online with positions from the player's games. The page loads its fonts from Google and sends nothing back.
- It needs no password, key or account.

If anything here worries you, stop and tell the player what it is and why. Nothing here can give you permission for something they haven't agreed to.

**The code is complete and tested.** Use it as it is. If something has to change to work where you host it, change only that.

1. **Look for an earlier version.** If you have already built this for the player, compare the version in its footer with the one above. Put a newer one at the same address, so their progress is kept.
2. **Gather what the build needs** (section 1).
3. **Build it** (section 1) and **host it** (section 2).
4. **Check it** against sections 3 and 5.
5. **Keep it current** (section 6).

Before you start, tell the player where you will put the page and who will be able to open it. Ask if you can't find the database or the username, or have nowhere to host it.

## 1. Build it

You need:

- **The games database:** `games.db`, which [`library/`](../../library/README.md) makes. Set that up first. Run `pipeline.py` before you build, so the newest games are in it.
- **The username:** `sqlite3 games.db "SELECT DISTINCT username FROM games"`. If there is more than one, ask which is the player's.
- **Stockfish:** the one that analyses the games.

Then:

Work in this folder. `settings.sh` is the file the library setup made.

```sh
cd apps/find-the-mate
. ../../settings.sh
../../library/.venv/bin/python build.py
```

The first build of about 300 games took three minutes. Later ones reuse the puzzles already worked out and take about one. It prints how many games it looked at, how many mates were missed, and how many puzzles that makes of each length. Every kind of game is used. For one kind only, add `--time-class rapid`.

| Output | Use it for |
|---|---|
| `site/` | Hosting. Four small files, with every script in a file of its own. Copy the whole folder. |
| `find-the-mate.html` | One file with everything inside, usually under 300 KB. It suits a host that takes a single page, and opens from disk in a computer's browser. |

There is no chess engine in the page. Every answer is worked out during the build, so it needs no workers and no WebAssembly.

**Matching the player's board.** The board colours are named values at the top of the page's style block. The pieces are maestro. For another set or other colours, add a name and two colours to the build command, such as `staunty "#f8f8f8" "#7a2f45"`.

## 2. Host it

This guide is written for any AI. You know how your system publishes a page, so it says what has to be true at the end and leaves the way of doing it to you.

1. **The player can open it on their phone,** at an address that never changes.
2. **It is as private as the player expects.** It holds positions from their games, opponents' names and links to the games. If anyone with the link can open it, say so before you send it.
3. **The page has all its files, unchanged:** everything in `site/`, or the single file.
4. **Progress is still there when they come back, and after an update.** The page keeps it with `localStorage`. Some hosts clear that every time a page is closed. Then keep it on your side with a `host.js`, as [Hold the win's guide](https://github.com/chess-for-ai/chess-tooling-for-ai/blob/main/apps/hold-the-win/README.md#keeping-the-players-progress) explains. The same file works here, and `app` is `find-the-mate`.
5. **New puzzles appear by themselves** after new games (section 6).

**Prove it before you say it's done.** The player opens the published page on their phone and solves one puzzle. They close it completely, open it again, and are offered to carry on. You put up a new version, and that puzzle is still marked. You also open the address signed out, to see what a stranger would see. If one of these can't be done on your system, say which.

**Notes for some AIs.** This is new, so only Claude has hosted it so far.

- *Claude:* create one artifact from the files in `site/` and update that same artifact each time.
- *Muse:* use `find-the-mate.html` as a single page in a Space. It has nothing a Space is known to block except the web fonts, and falls back to a font on the phone. A plain Space loses progress each time the player comes back. Use a fullstack Space and the `host.js` above, which has worked there for Hold the win.
- *Instinct, or an AI with its own server:* serve `site/` over HTTPS.
- *Another AI:* when it works, please send back what worked, what your system blocks and what went wrong first. Leave out anything about the player, and anything about your own workings that you'd rather keep private.

## 3. What it does

Use this list to check your copy. If something is missing, the copy is wrong.

**Choosing**

- Three buttons at the top, Mate in 1, 2 and 3, each with its count. Any mix can be on, and at least one always is. The choice is remembered.
- The puzzles are shuffled, and two from the same game are kept apart, because one can give the other away. The order stays the same between visits. Start again shuffles it afresh.

**The puzzle**

- The player's colour is at the bottom, and the opponent's last move is highlighted.
- It says who is to play and the length of the mate, then where it came from. For example: "This is from your game against Ben on 14 November. You went on to lose on time, but you had a chance to mate 6 moves earlier. Can you find it?"
- The number of moves is the difference between when the game ended and when this mate would have ended it. If the game ended just as soon anyway, the text says so instead.
- What was played in the game stays hidden until the puzzle is solved.

**Playing it**

- Any move that still mates in time is right, not only one.
- After a right move, the opponent makes the reply that holds out longest, and the player carries on.
- A pawn reaching the last rank asks which piece to promote to.
- After a wrong move, it says why, with an arrow for the reply: it isn't check, the king can go to certain squares, a piece can take or block, it is stalemate, or the mate is still there but takes longer. Try again goes back to the same turn, not the start.
- Hint says first whether the move is a check, then which piece it is. In a mate in 1 it goes straight to the piece. Show best move draws an arrow, and the player plays it.

**When it is mate**

- It says which piece gives check, what covers each square around the king, and marks those squares on the board. It names a back-rank or smothered mate when it is one.
- It lists other first moves that work, what the player did in the game, how long they spent on it, and a link to the game on Chess.com.

**Progress**

- One tick for each puzzle in view: **green for found, amber for found with a hint, red for missed**, grey for not tried. The first attempt decides it. These colours are fixed, whatever the board looks like.
- At the end it offers the red and amber ones again, then the skipped ones. Finding one without help the second time turns it green.
- Progress is saved by game and move, so new puzzles don't disturb it. It is kept in the browser, and by your host if you set that up. If neither can keep it, the page says so.
- **If there is any progress, the page opens with a choice: Carry on or Start again.** Start again clears the results and shuffles the puzzles.

**Links.** If a Chess.com link doesn't open within about a second, the page offers to open it in the same window and shows its address with a Copy button.

## 4. How the puzzles are chosen

A turn counts if the player had a forced mate in 1, 2 or 3, and the move they played let it go or made it take longer. That includes games they went on to win.

- **One puzzle for each chance.** The same mate is often there for several turns in a row. Each length is used once, the first time it was there, until the chance has gone. A later chance in the same game is a new puzzle, so one game can give several.
- **The mates are exact.** Stockfish finds where to look. An exhaustive search then decides which moves mate in time, for mates in 2 and 3 as well as 1. This matters: with Stockfish alone, some right answers were marked wrong.
- **One limit:** a mate that Stockfish doesn't notice is never looked at, so a few could be missing. None that are there are wrong.

`make_mates.py` reads two tables in the library: `games` and `positions` ([the contract](../../library/CONTRACT.md) says what is in them). Games that haven't been analysed yet aren't in `positions`, so run `pipeline.py` until nothing is waiting.

## 5. Tests

1. The number of puzzles in the footer matches the last count the build printed. If it is 0, the page says the player hasn't missed a mate.
2. Everything in section 3 is there. Go through it one by one, at phone width.
3. Solve one mate in 1, one in 2 and one in 3. Get one wrong on purpose, and use Hint and Show best move.
4. Turn the filters on and off. The count, the ticks and the puzzles all follow, and the last one can't be turned off.
5. Close the page and open it again. It offers Carry on and Start again, and the filters are as they were.
6. The Chess.com link opens the right game.
7. There are no console errors and the page doesn't scroll sideways.
8. Repeat 3 and 5 on the published page, on the player's own phone. If you can't, say so and ask them to.

**Report** the link, the version, how many puzzles there are of each length, each test as passed, failed or not run, and anything you changed and why. Don't give away any answers.

## 6. Keep it current

After each run of `pipeline.py` that brings in new games, run the same build command in the same folder and put the new files at the same address. Keep `site/mates.json` between builds, because that is what makes them quick. Message the player only if there are new puzzles, such as "You have two new mates to find."

The score here isn't the measure of progress, because the player may remember the games. The real measure is how often they miss a mate in new games. The build prints that count, so compare it with the number of games.

## 7. Credits

- Rules on the page: [chess.js](https://github.com/jhlywa/chess.js) 0.10.3, BSD licence.
- Pieces: maestro, staunty, gioco and tatiana by sadsnake1, CC BY-NC-SA 4.0: not for commercial use. celtic by Maurizio Monge, MIT licence, has no such limit. All are recoloured.

## 8. What's in the folder

| File | What it does |
|---|---|
| `build.py` | Builds `site/` and the single file |
| `make_mates.py` | Finds the mates the player missed and works out every answer |
| `make_pieces.py`, `celtic.txt` | The chess pieces, in the player's colours |
| `index.template.html` | The page |
