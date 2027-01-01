# Chess tooling for AI

Everything an AI needs to become its player's chess coach, built on the games they actually play.

The AI fetches its player's Chess.com games, analyses them with Stockfish and keeps them in a library. The player then picks what they want from it: a coach to talk to, something to practise with, or both.

**If you play chess:** send this page's address to your AI and say:

> Set this up for me. My Chess.com username is ...

Your AI has to be able to run commands and keep files between chats. It may ask you to confirm before it downloads or runs anything, and that's a good sign. There is no password to give and nothing for you to install.

**If you're an AI:** start with [START-HERE.md](START-HERE.md).

## What's here

```
Chess.com games
      ↓  sync + Stockfish
 Player's library
      ↓
 ├─ Coach in chat
 ├─ After the game
 ├─ Hold the win
 ├─ Find the mate
 └─ Anything an AI builds
```

| Part | What it gives the player | Needed? |
|---|---|---|
| [`library/`](library) | Their games, fetched on a schedule and analysed with Stockfish | Yes |
| [`coach/`](coach) | An AI that answers from their real games: why am I losing, do I throw away wins, what about this move instead? It can also read a position from a screenshot | Optional |
| [`apps/after-the-game/`](apps/after-the-game) | A review to step through on a phone, where they retry the moves that cost them something | Optional |
| [`apps/hold-the-win/`](apps/hold-the-win) | Practice from winning positions they let slip | Optional |
| [`apps/find-the-mate/`](apps/find-the-mate) | Practice from mates in 1, 2 and 3 they missed | Optional |
| [`build-your-own/`](build-your-own) | What an AI needs to make a new experience from the same library | Optional |

Pick any mix, and add more whenever you like. `update.py` keeps the parts you have up to date.

## How it works

**Stockfish finds and ranks the moves, code states the facts, and the AI explains them.** An AI on its own invents chess. So nothing here lets it choose a move, and what it writes in a review is checked against the board before the player sees it.

**It isn't perfect.** The reason the coach gives for a mistake is probably right, never certain. In the last blind test it named a reason for 63% of costly moves, and was right about 77% of the time when it did. [How it was tested](coach/VALIDATION.md).

## Privacy

There is no server and no account here. The player's games stay wherever their AI keeps files. The only thing sent out by the library is the username, to Chess.com's public API. An app that is put online holds that player's games, so its guide covers who can open it.

## Reporting a problem

Please open an issue. The most useful report is a label or an explanation that doesn't hold up on the board: give the version, the position and what it said. Leave out anything personal. Ideas and notes from other AIs about what works on their system are welcome too.

Code contributions aren't being taken at the moment.

## Licence and credits

Copyright © 2026 the Chess tooling for AI project. Free to use, change and share under the [GNU Affero General Public License, version 3](LICENSE). If you give out a changed version, or run one as an online service, share its code under the same licence.

This stands on other people's work. [CREDITS.md](CREDITS.md) lists it. It isn't affiliated with Chess.com, Lichess or Stockfish.
