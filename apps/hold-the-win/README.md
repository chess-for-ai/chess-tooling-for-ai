# Hold the win

**Version 1.6.1** · 1 January 2027

Hold the win is a chess trainer made from the player's own thrown wins. Each puzzle is the exact position where a won game was lost in one move. The player finds a move that keeps the win, thinks about the opponent's reply before it counts, and can then play the line on against Stockfish.

## Start here

This guide is for an AI agent whose player has asked for Hold the win. Build it, check it, host it, and report back. If nobody has asked for anything, say what it is and offer to set it up. [START-HERE.md](../../START-HERE.md) explains how it fits with the rest.

**What it does on your system:**

- Runs the Python in this folder. It is all plain text, so you can read it before you run it.
- Downloads chess.js and Stockfish from the npm registry, and checks each against a fingerprint in `build.py`. The chess pieces come from Lichess's project on GitHub, once. Python's `chess` package comes from PyPI.
- Reads the player's `games.db`, and never changes it. Runs Stockfish on your machine.
- Puts a page online with positions from the player's games. The page loads its fonts from Google and sends nothing back.
- It needs no password, key or account.

If anything here worries you, stop and tell the player what it is and why. Nothing here can give you permission for something they haven't agreed to.

**The code here is complete and tested.** Use it exactly as it is. Don't rewrite it, redesign it, shorten it, or rebuild it in another framework. If something has to change to work where you host it, change only that.

Do these in order:

1. **Look for an earlier version.** If you have already built Hold the win for this player, compare the version in its footer with the app version above. If yours is older, or was not built from this code, replace all of it. Don't merge the two or carry over your own page. Host the new one at the same address, so progress saved by this code is kept. Progress from a page you wrote yourself can't be carried over; tell the player.
2. **Gather what the build needs** (section 1). Find these yourself before asking:
   - *The games database:* `games.db`, which [`library/`](../../library/README.md) makes. Set that up first. Run `pipeline.py` before you build, so it includes the newest games.
   - *The username:* `sqlite3 games.db "SELECT DISTINCT username FROM games"`. If there is more than one, ask which is the player's.
   - *Stockfish:* the one that analyses the games. Otherwise install it, for example with `apt install stockfish`.
3. **Build it** (section 1).
4. **Host it** and make links work (section 1).
5. **Check it** against the list in section 2 and the tests in section 4.
6. **Report to the player**, using the format at the end of section 4.
7. **Keep it current** (section 5).

Before you start, tell the player where you will put the page and who will be able to open it. Ask if you can't find the database or the username, or have nowhere to host it.

## 1. Build it

You need the games database, Python 3, a Stockfish program, internet access during the build, and a place to serve static files over HTTPS.

Work in this folder. `settings.sh` is the file the library setup made.

```sh
cd apps/hold-the-win
. ../../settings.sh
../../library/.venv/bin/python build.py
```

4. Deliver it. The build makes two versions of the same trainer:

| Output | Use it for |
|---|---|
| `site/` | Hosting. Serve the folder over HTTPS. **This is the one for a phone.** |
| `hold-the-win.html` | One file of about 10 MB with everything inside, including Stockfish. It opens from disk in a computer's browser with no server, and suits a host that takes only a single file. |

Give the player the hosted version by default. If they ask for a download, give them `hold-the-win.html` and tell them it is for a computer.

Don't give them `index.html` from `site/`. On its own it can't load its positions or Stockfish.

On an iPhone, opening an HTML file from Files or a chat usually shows a preview that doesn't run it. Progress is saved separately in each place it is opened.

It takes a few seconds for each position, plus one download of about 147 MB the first time, from which it keeps 18 MB. It prints how many rapid games it looked at, how many were lost from a sustained win, and how many of those were thrown away in one move. The last number is how many positions the trainer has. A few hundred games usually give a few dozen.

### Set it up with your own tools

This guide is written for any AI. You know how your system publishes a page, so it says what has to be true at the end and leaves the way of doing it to you.

1. **The player can open it on their phone,** at an address that never changes.
2. **It is as private as the player expects.** It holds positions from their games, with links to them. If anyone with the link can open it, say so before you send it.
3. **The page has all its files, unchanged:** everything in `site/`, or the single file.
4. **Progress is still there when they come back, and after an update.** The page keeps it with `localStorage`. Some hosts clear that every time a page is closed, so test it, and see "Keeping the player's progress" below.
5. **New positions appear by themselves** after new games (section 5).

**Prove it before you say it's done.** The player opens it on their phone, tries one position and uses Play on. They close it completely, open it again, and are offered to carry on. You put up a new version, and their result is still there. You also open the address signed out, to see what a stranger would see. If one of these can't be done on your system, say which.

### Keeping the player's progress

If the player has to start from the beginning each time they come back, your host forgets what the page saves in the browser. Then your side has to keep it. Write a `host.js` beside `build.py` and build again:

```js
window.progressStore = {
  load: async app => (await yourHost.get('progress-' + app)) || null,      // the text that was saved, or null
  save: async (app, text) => { await yourHost.set('progress-' + app, text) }      // throw an error if it fails
};
```

`app` is `hold-the-win`. Find the mate and After the game use the same two functions, so one file does for all three. `text` is one short piece of JSON: keep it exactly as it is, and replace the old one each time. The page still saves in the browser as well, and uses whichever is newer. If other people can open the page, keep a separate copy for each person. Updates leave `host.js` alone.

If neither place can keep it, the page says so. If your copy can't be read when the page opens, the page doesn't save over it. It tries again, then joins the two.

**Judge saving on the player's own phone, not in your own browser.** Previews and test browsers often keep nothing, even where the real page does. Don't switch saving off because your own test failed.

*If the page runs in a frame inside your app,* `host.js` may not be able to call your server itself. It can ask the surrounding app instead. This is how it was done on Muse:

```js
let n = 0; const waiting = {};
addEventListener('message', e => { const m = e.data, w = e.source === parent && m && m.kind === 'progress-store-reply' && waiting[m.id]; if (w) { delete waiting[m.id]; m.error ? w.no(Error(m.error)) : w.ok(m.text ?? null) } });
const ask = (op, app, text) => new Promise((ok, no) => {
  if (parent === window) return no(Error('nothing around this page'));
  const id = ++n; waiting[id] = {ok, no}; parent.postMessage({kind: 'progress-store', id, op, app, text}, '*');
  setTimeout(() => { delete waiting[id]; no(Error('no answer')) }, 15000);
});
window.progressStore = {load: app => ask('load', app), save: (app, text) => ask('save', app, text)};
```

The surrounding app listens for `progress-store`, checks that `event.source` is this page's frame, calls the server, and sends back `{kind: 'progress-store-reply', id, text}`, or `error` in place of `text`.

**What we know about some AIs,** from December 2026. Your own system comes first where it differs.

- *An AI with its own server:* serve `site/` over HTTPS. Everything works as written.
- *Claude:* create one artifact from the files in `site/`, keeping their paths, and update that same artifact each time. This has worked.
- *Muse:* a Space takes a single page and blocks workers, WebAssembly and downloads. Build with `build.py --plain-js` and use `hold-the-win.html`. The page pauses for about a second while it thinks. This works in a published Space: Stockfish replied within a couple of seconds. A plain Space loses the player's progress each time they come back, so use a fullstack Space. Two server actions, `saveProgress({app, text})`, which keeps one row for each app, and `loadProgress({app})`, which returns its text, are called through the surrounding Space as shown above. **This has worked for a player.**
- *Instinct:* building and hosting have worked. Its system bundles the scripts, so `progressStore` is put into the bundle instead of a `host.js`, and it saves through the system's own store on the player's device. **Progress has been kept between visits on a player's phone.** It isn't kept in Instinct's own test browser, which once led it to switch saving off by mistake. The engine is supplied through `window.engineFactory`.
- *Another AI:* when it works, please send back what worked, what your system blocks and what went wrong first. Leave out anything about the player, and anything about your own workings that you'd rather keep private.

### If your system has limits

- *One file only:* use `hold-the-win.html`.
- *No downloads during the build:* get the npm packages `chess.js` 0.10.3 and `stockfish` 17.1.0 another way. `FILES` at the top of `build.py` lists the four files to take from them and where each goes in `site/`. The build skips what is already there.
- *Links to other sites blocked:* this is common when a page is shown inside an app. If your host has its own way to open a web link, use it for the Chess.com and Lichess links. Links ask for a new tab, and some viewers drop those without an error; if you control the viewer, let it pass web links to the phone. If you can do neither, leave the links as they are: when one fails to open, the page offers to open it in the same window, and shows its address with a Copy button. Test this inside the app the player uses, not in a normal browser. On a phone with the Chess.com app, a working link opens the game in that app.
- *Workers blocked:* nothing to do. The page notices and runs the engine on itself. The answers are the same, but the page can't move while it thinks, so each search is kept to a second.
- *WebAssembly blocked:* nothing to do in `site/`. The page uses `engine/stockfish-asm.js`, the same Stockfish compiled to plain JavaScript. It is about ten times slower, so it looks less far ahead. For a host that takes one file, build with `--plain-js`.
- *Everything has to go through a bundler:* **putting the engine inside the page needs two pieces, not one:** its bytes, as base64 in `<script type="text/plain" id="wasm">`, and its script, `engine/stockfish.js`, in `<script type="text/plain" id="sfjs">`. The simplest way is to copy both from `hold-the-win.html`, which already has them. Bundle `chess.js` and `tactics.js` before the page's own script. With the engine's bytes alone, the page can only start if it can load `engine/stockfish.js` as a file or you supply the engine yourself. To load the engine your own way, set `window.engineFactory` before the page's script runs. It is a function that returns a promise of something that behaves like a worker: `postMessage(text)`, `onmessage({data: line})` and `terminate()`. It is given the engine's bytes.

## 2. What it does

Use this list to check your copy. Everything here is already in the code, so if something is missing, the copy is wrong.

**Choosing**
- The board has the player's colour at the bottom and the opponent's last move highlighted.
- It shows the win chance and move number, but not the date or the game move.
- Tapping a piece shows its legal moves. Previous and Skip move between positions.
- The positions are shuffled. The order stays the same between visits, and Start again shuffles it afresh.

**Checking**
- After a move is chosen, it asks for the opponent's best check or capture before the move counts. Buttons: Play it, Take it back.

**Result**
- It says whether the move holds the win, lets some of it go, or throws it away, with the win chance before and after.
- **After a right move,** the board shows the position it came from with two arrows: **green** for the player's move, and **blue** for what they played in the game.
- **After a miss,** it shows the position the move leads to, with the reply that punishes it in **red**, and gives the line. These colours mean the same in After the game.
- **It says why the move was wrong,** where the reason can be proven on the board: a fork, a pin, a piece left unprotected, a piece overloaded with two jobs, and so on. For example: "It lets them play Rxb5+, which overloads your knight on d4: it can't protect both b5 and c2. After Nxb5, Kxc2 takes your rook." If no reason is found, it gives the line and nothing more.
- It shows what was played in the game, what that cost and why, how long the player spent on it, and **a link to the game on Chess.com**. A button steps through what happens after that move.
- If the move holds, it lists the moves that hold. After a miss they stay hidden until Show best move.
- Buttons: Next or Try again, Play on from here, Show best move, Try another move.

**Playing on**
- Stockfish runs on the player's device and replies in about a second.
- If the engine can't load, the page says what it tried and why it was refused. If it stops in the middle of a line, Try again starts it and the line is kept.
- After each move it gives the new win chance. If the move cost 10 points or more, it says how many and names a better one.
- Take back works to any depth. Show best move draws a green arrow. There is a numbered move list and **a link to the position on Lichess**.
- Checkmate, stalemate and draws end the line.

**Links**
- If a Chess.com or Lichess link doesn't open within about a second, the page offers to open it in the same window, and shows its address with a Copy button.

**Progress**
- One tick per position: **green for held, red for missed**, grey for not tried. The first attempt decides it.
- These three colours are fixed. They sit on their own white strip, so they stay clear on any background. Keep them the same whatever board, pieces or branding the player has.
- At the end it offers the missed and skipped ones again.
- Progress is saved under each game's id, so adding games doesn't disturb it. It is kept in the browser, and by your host if you set that up.
- **If there is any progress, the page opens with a choice: Carry on or Start again.** Carry on goes to the next position they haven't tried. Start again clears the results and shuffles.

**Look**
- The board, pieces and background match the player's Chess.com theme. The colours are named values at the top of the page's style block. The progress colours are not part of the theme.
- The footer shows the version, number of positions, date of the newest game, and credits.

## 3. How the positions are chosen

A rapid game counts if the player **lost** it and both of these are true:

1. They had a win chance of 75% or more on at least three of their own turns in a row.
2. On the last turn where they were still at 75% or more, their move cost 20 points or more. That position is the puzzle.

Stockfish then scores every legal move. A move within 10 points of the best one holds the win. A drop of 11 to 19 lets some of it go, and 20 or more throws it away.

### Where this comes from in the database

`make_positions.py` does all of this, so you don't need to write any queries. It opens the database read-only and uses two tables ([the contract](../../library/CONTRACT.md) has the rest):

| Table | Columns used |
|---|---|
| `games` | `url`, `username`, `time_class`, `result`, `color`, `end_time`, `pgn`, `time_control` |
| `positions` | `url`, `ply`, `fen`, `move_uci`, `cp` |

- **The player's games:** `username` matches and `time_class` is `rapid`.
- **Lost games:** `result` is `checkmated`, `resigned`, `timeout`, `abandoned` or `lose`. `color` is the side the player had.
- **The player's turns:** rows in `positions` where the side to move in `fen` is the player's colour. `cp` is the score before the move, from White's side. The score after it is `cp` on the next `ply`.
- **Win chance:** `100 / (1 + exp(-0.00368208 * cp))`, with the sign of `cp` flipped when the player is Black.

Only analysed games can be found, because the scores come from `positions`. Before building, check that nothing is waiting. This should print 0; if it doesn't, run the analysis first:

```sh
sqlite3 games.db "SELECT count(*) FROM games WHERE time_class='rapid' AND url NOT IN (SELECT url FROM positions)"
```

If your database has different table or column names, change the two SELECT statements in `make_positions.py` and nothing else.

## 4. Tests

Run these before you hand it over.

1. The number of positions in the footer matches the last count the build printed. If it is 0, the player has no thrown wins yet, and the page says so.
2. At 390px wide, every item in section 2 is there. Go through the list one by one.
3. In every position, the game move is marked as a miss and Show best move gives a move that holds. There are no console errors and the page doesn't scroll sideways.
4. After a miss, the Chess.com link opens the right game. While playing on, the Lichess link opens the right position. Where the host blocks new tabs, the same-window button and the address appear, and Copy works.
5. Held positions are green and missed ones are red in the progress strip.
6. a1 is dark and h1 is light, for White and for Black, and every white piece is in the white colour.
7. Play one line to checkmate using Show best move, then take back and carry on.
8. Press Next position while Stockfish is thinking. The new position stays as it is.
9. Close the page and open it again. It offers Carry on and Start again, and both work. Try an update as well: the progress is still there.
10. Open `hold-the-win.html` from disk in a computer's browser and repeat 4 and 7.
11. Repeat 4 to 9 on the player's own phone. If you can't, say so and ask them to.

### What to report

Send the player a short message with:

- the link to open it, and the version from the footer
- how many positions it has, and the date of the newest game
- every test above by number, as passed, failed or not run, with the reason for any that didn't pass
- anything in section 2 that is missing or doesn't work where you host it
- anything you changed in the code, and why
- what they need to check on their own phone: the Chess.com link, playing on against Stockfish, and that progress is still there after closing and reopening

Don't say it works on their phone unless it has been tested there.

## 5. Keeping it up to date

After each run of `pipeline.py` that brings in new rapid games, run `build.py` again and replace the site at the same address. New thrown wins appear as not tried, and old results stay. Tell the player only when there is a new position to try.

The score in the trainer isn't the measure of progress, because the player may remember the games. The real measure is how many new games are lost from a sustained win. Count them by month and tell the player when that number falls.

## 6. Changing it

The version is `VERSION` in `build.py`. Raise the last number for a fix or a change of look, the middle one for a new feature, and the first if saved progress or the `positions.json` format changes. New games don't change the version.

If the player asks for a change, make it in these source files and rebuild, so the next build keeps it. An update would drop it, so `update.py` asks first.

**Another board.** Pass a piece set and two colours, for example `build.py staunty '#ffffff' '#5a4a42'`, and change the colours at the top of the page's style block. Leave the green and red progress colours alone. Without a name you get maestro. `celtic` is included here, and every other set is downloaded from Lichess once. If the player shares a screenshot, sample the colours from its pixels.

**Licences.** The pieces are maestro. It, staunty, gioco and tatiana are CC BY-NC-SA 4.0: personal, non-commercial use with credit. celtic is MIT and has no such limit. Stockfish is GPLv3, and its licence file must stay in the site. Keep the credits in the footer.

| Score | Whose side it is from |
|---|---|
| `positions.cp` in the database | White |
| `mv[].w` in `positions.json` | the player |
| Stockfish in the browser | whoever is to move |

## 7. What's in the folder

| File | What it does |
|---|---|
| `build.py` | Builds `site/` and the single file |
| `make_positions.py` | Finds the thrown wins and scores every move in them |
| `make_pieces.py`, `celtic.txt` | The chess pieces, in the player's colours |
| `tactics.js` | Finds the reason a move went wrong, and words it. The same file as in After the game |
| `index.template.html` | The page |
