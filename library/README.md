# The library

One database, `games.db`, that holds the player's Chess.com games with Stockfish's view of every position. The coach and the apps all read it. Only `pipeline.py` writes to it.

## What you need

- A place where you can run commands and keep files between sessions.
- Python 3.11 or later (check with `python3 -V`, because 3.10 won't work), git and Stockfish. Use Stockfish 17 or later: much older versions score on a different scale.
- Access to `api.chess.com`, `github.com` and `pypi.org`. If the player's settings block one, tell them which to allow.

[START-HERE.md](../START-HERE.md) lists everything this downloads, writes and contacts. Read that first.

## Set it up

Run this in the folder that holds `START-HERE.md`:

```sh
git clone https://github.com/m-allakov/chess-coach.git library/upstream
git -C library/upstream checkout 8331d85
python3 -m venv library/.venv
library/.venv/bin/pip install -e library/upstream -r library/requirements.txt
library/.venv/bin/python library/test_library.py
```

Every line of the test should say pass. Then save the settings, so each later command can load them:

```sh
mkdir -p ~/chess-library
cat > settings.sh <<EOF
export CHESS_COACH_USERNAME=their-username
export CHESS_COACH_DB="$HOME/chess-library/games.db"
export CHESS_COACH_STOCKFISH="$(command -v stockfish)"
EOF
```

The database has a folder of its own, so nothing done to this folder can touch it. If your home folder doesn't last between sessions, choose one that does. If the player already has a `games.db` from an earlier version, put its path there instead.

If Stockfish isn't installed, use your system's package (`apt-get install stockfish`, `brew install stockfish`) or a download from stockfishchess.org, and put its full path in the last line.

Then fetch the games:

```sh
. ./settings.sh && library/.venv/bin/python library/pipeline.py --months 3
```

A game takes from a few seconds to a minute, depending on your machine. Three months is a good start. Go further back later with `--months 12`. If your session has a time limit, add `--minutes 20` and run it again until nothing is left. The newest games go first, so the rest can start before it finishes.

Check it, then tell the player how many games you have and the date of the latest one:

```sh
. ./settings.sh && library/.venv/bin/python library/status.py
```

## Keep it fresh

New games need fetching regularly. Agree with the player how often, then schedule this from the same folder:

```sh
. ./settings.sh && library/.venv/bin/python library/pipeline.py --minutes 20
```

- **How often:** every two hours in the player's daytime works well. Every six hours is enough for someone who doesn't want a review straight after playing.
- **Before you answer a question about a recent game,** run it again first. A run with nothing new takes seconds.
- **If a game isn't there yet,** Chess.com probably hasn't published it. That can take hours. Say that you can't see it yet, not that it wasn't played.
- **Message the player when there is something new,** not after every run.
- **If it looks as if the player has stopped playing,** check `status.py` first. It gives the last time you looked and the newest game. The usual cause is that your schedule stopped.
- Two runs can't collide: the second stops by itself. A game that fails three times is set aside, and `status.py` counts it.
- **Treat `games.db` as the player's, not yours.** Keep a copy somewhere that lasts, and never delete it to fix a problem. If it is ever lost, `pipeline.py --months 12` builds it again.

## Fit it to your own system

Use your own way of keeping files and running a schedule. What has to be true:

1. `games.db` is still there next week.
2. `pipeline.py` runs by itself, and you know when it last worked.
3. You look at the library before you answer a question about the player's chess, not at what you remember.

Prove the first two before you say it's done: let one scheduled run happen by itself, then check that `status.py` shows its time.

Notes from December 2026:

- **Instinct:** installing, scheduled fetching and the tests have all worked.
- **Muse:** it has kept a library up to date with an earlier version, checking every two hours in the daytime. It asks its player to confirm before it runs downloaded code, sets up a schedule or publishes a page.
- **Claude:** installing and fetching have worked. The player first has to allow `api.chess.com` in Settings, under Capabilities. Files in a chat don't last for ever, and a scheduled task starts without them, so keep a copy of `games.db` somewhere that lasts or expect to rebuild it.

## What's in the folder

| File | What it does |
|---|---|
| `pipeline.py` | Fetches and analyses new games. The only thing that writes to the library |
| `status.py` | How many games, how fresh, and whether the library matches the contract |
| [`CONTRACT.md`](CONTRACT.md), `contract.json` | What every table and column means, and what is promised not to change |
| `sample/sample.db` | 40 invented games, analysed like real ones, for trying things out |
| `test_library.py` | Checks the code, and that the sample keeps every promise in the contract. Give it a path to check a real library as well |

**Limits.** Chess.com doesn't share puzzle history, so nothing here can see it. Only standard chess is analysed, not variants. Lichess games aren't fetched.

Fetching, analysis and motif tags come from [chess-coach by Muhammetaly Allakov](https://github.com/m-allakov/chess-coach) (MIT licence), fixed at commit `8331d85`. The setup installs it, and it isn't copied here.
