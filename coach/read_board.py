#!/usr/bin/env python3
"""Reads the chess position in a screenshot by measuring the picture, so that nobody has to recognise pieces by eye.
usage: read_board.py PICTURE                       the position, how sure it is, and what to do next
       read_board.py PICTURE --fix e4=P,g3=empty   the same, with squares you or the player have looked at put right
       read_board.py PICTURE --is "FEN"            the player confirmed this position: learn what their pieces look like
       read_board.py PICTURE --bottom black        say which side is at the bottom, if the picture doesn't show it
       options: --json   --out FILE.png            the picture it draws for you to check. Normally board-check.png
needs: pip install pillow

How it works. It finds the board, then the squares with something on them. If the player has had that position in one of
their own games, the pattern of squares is enough to find it in the library, and nothing has to be recognised at all.
Those boards also teach it what each piece looks like in the player's own theme, which is how it reads everything else.
What it learns is kept in pieces-seen.npz, beside this file. It stays on this machine."""
import json, os, pathlib, re, sqlite3, sys
import chess, numpy as np
try: from PIL import Image, ImageDraw, ImageFont
except ImportError: sys.exit("This needs Pillow, which isn't installed: library/.venv/bin/python -m pip install pillow")

HERE = pathlib.Path(__file__).resolve().parent
SEEN = pathlib.Path(os.environ.get("CHESS_PIECES_SEEN") or HERE / "pieces-seen.npz")
N = 48                                       # every square is looked at as a picture this wide
KEEP = 10                                    # pictures kept of each piece in each theme
FAR, RATIO = 26.0, 1.35                      # further than this from every known picture, or no closer than this to one piece than to the next: not sure
SQUARES = [(r, c) for r in range(8) for c in range(8)]
DARK = np.add.outer(np.arange(8), np.arange(8)) % 2 == 1

# ---------------------------------------------------------------- finding the board

def _corners(a, x0, y0, s):
    """The colour near the four corners of every square, where pieces don't reach."""
    k = np.arange(8)[:, None] * s; out = []
    for inset in (.045, .075):
        c = k + np.array([inset * s, (1 - inset) * s])
        ys = np.clip((y0 + c).round().astype(int), 0, a.shape[0] - 1); xs = np.clip((x0 + c).round().astype(int), 0, a.shape[1] - 1)
        out.append(a[ys[:, :, None, None], xs[None, None, :, :]].transpose(0, 2, 1, 3, 4).reshape(8, 8, 4, 3))
    return np.concatenate(out, 2)

def _score(a, x0, y0, s):
    """How well light and dark squares alternate here, from 0 to 1."""
    v = _corners(a, x0, y0, s); L, D = v[~DARK].reshape(-1, 3), v[DARK].reshape(-1, 3); l, d = np.median(L, 0), np.median(D, 0); gap = np.abs(l - d).sum()
    if gap < 12: return 0.0
    near = lambda q, m: (np.abs(q - m).sum(1) < gap * .35).mean()
    return float(near(L, l) * near(D, d))

def _coarse(a, s, step):
    """A quick look for boards with squares of size s, best first. Compares the sums of light and dark corners everywhere at once."""
    a = np.concatenate([a, (a ** 2).sum(-1, keepdims=True)], -1); H, W = a.shape[:2]; ys, xs = np.arange(0, max(H - 8 * s, 0) + 1, step), np.arange(0, max(W - 8 * s, 0) + 1, step); at = lambda v, k, top: np.clip((v + k * s).round().astype(int), 0, top - 1)
    rows = [sum(a[at(ys, r + d, H)] for r in range(p, 8, 2) for d in (.07, .93)) for p in (0, 1)]
    both = [[sum(rows[p][:, at(xs, c + d, W)] for c in range(q, 8, 2) for d in (.07, .93)) / 64 for q in (0, 1)] for p in (0, 1)]
    m = [(both[0][0] + both[1][1]) / 2, (both[0][1] + both[1][0]) / 2]; var = sum(np.maximum(v[..., 3] - (v[..., :3] ** 2).sum(-1), 0) for v in m); q = ((m[0] - m[1])[..., :3] ** 2).sum(-1) / (var + 60)
    return [(q[i, j], xs[j], ys[i], s) for i, j in (np.unravel_index(n, q.shape) for n in np.argsort(-q, axis=None)[:3])]

def _line_up(a, x0, y0, s):
    """Move the edges onto the lines between the squares, where the colour changes."""
    found, steps = {}, {}
    for axis, start in ((1, x0), (0, y0)):
        lo, hi = (max(int(y0), 0), int(y0 + 8 * s)) if axis else (max(int(x0), 0), int(x0 + 8 * s))
        b = a[lo:hi] if axis else a[:, lo:hi]; step = np.minimum(np.abs(np.diff(b, axis=axis)).sum(2), 90).mean(1 - axis); line = np.arange(len(step)) + 1.0
        steps[axis] = step; w = max(2, round(s * .025)); k = np.r_[1:w + 1, w - 1:0:-1] / w; step = np.convolve(step, k, 'same')        # screens round each square to whole pixels, so the lines aren't quite evenly spaced
        for ds in np.arange(-.03, .0301, .0015) * s:
            t = s + ds; first = np.arange(-.05 * s, .05 * s, .25) + start - 4 * ds; v = np.interp(first[:, None] + np.arange(1, 8) * t, line, step).mean(1); top = v > v.max() * .995
            found[axis, round(ds, 5)] = v.max(), first[top].mean(), t
    pairs = np.array([(found[1, d][0] + found[0, d][0], found[1, d][1], found[0, d][1], found[1, d][2]) for ax, d in found if ax]); pairs = pairs[pairs[:, 0] > pairs[:, 0].max() * .99]
    x0, y0, s = pairs[:, 1:].mean(0); fits_ = []
    for axis, start in ((1, x0), (0, y0)):   # then each line on its own, and the best straight fit through them
        step = steps[axis]; at, r = [], max(2, int(s * .05))
        for k in range(1, 8):
            c = int(round(start + k * s)) - 1; w = step[max(c - r, 0):c + r + 1]
            if len(w) and w.max() > 6: at.append((k, max(c - r, 0) + 1 + np.nonzero(w > w.max() * .9)[0].mean()))
        at = np.array(at)
        if len(at) < 5: return x0, y0, s
        m = np.polyfit(at[:, 0], at[:, 1], 1); off = np.abs(np.polyval(m, at[:, 0]) - at[:, 1]); at = at[off <= max(1.5, np.median(off) * 2.5)]; fits_.append(np.polyfit(at[:, 0], at[:, 1], 1) if len(at) > 3 else m)
    return float(fits_[0][1]), float(fits_[1][1]), float((fits_[0][0] + fits_[1][0]) / 2)

def find_board(im):
    """Left, top and the size of a square, in pixels. None if there is no board."""
    full = np.asarray(im).astype(float)
    def small(w): return np.asarray(im.resize((w, max(8, round(im.height * w / im.width))), Image.BOX)).astype(float), w / im.width
    def best_of(tries, f):                   # a board one square out also alternates, so its neighbours are tried too
        out = (0, None)
        for _, x, y, z in tries:
            for dx, dy in ((0, 0), (0, 1), (0, -1), (1, 0), (-1, 0)):
                at = (x + dx * z) / f, (y + dy * z) / f
                if min(at) < -.3 * z / f or at[0] + 7.7 * z / f > im.width or at[1] + 7.7 * z / f > im.height or _score(full, *at, z / f) < .3: continue
                box = _line_up(full, *at, z / f); q = _score(full, *box) * (1 + .3 * box[2] * 8 / im.width)
                if q > out[0] + .01: out = (q, box)
        return out
    a, f = small(320); s = 40.0              # first a board as wide as the picture, as on a phone
    if a.shape[0] >= 8 * s * .97:
        q, box = best_of(sorted(_coarse(a, s, 2), reverse=True)[:2], f)
        if q > .62 * 1.3: return box
    a, f = small(200); H, W = a.shape[:2]; tries = [t for s in np.arange(min(W, H) / 8, W / 24, -.35) for t in _coarse(a, s, max(1, round(s / 12)))]
    q, box = best_of(sorted(tries, reverse=True)[:10], f); return box if q > .55 else None

# ---------------------------------------------------------------- looking at one square

def _ring(a, k): return np.concatenate([a[:k].reshape(-1, *a.shape[2:]), a[-k:].reshape(-1, *a.shape[2:]), a[k:-k, :k].reshape(-1, *a.shape[2:]), a[k:-k, -k:].reshape(-1, *a.shape[2:])])

class Square:
    """What is on one square, with arrows, move dots and badges set aside."""
    def __init__(self, pic):
        self.pic = pic; edge = np.concatenate([pic[1:4, 3:-3].reshape(-1, 3), pic[-4:-1, 3:-3].reshape(-1, 3), pic[3:-3, 1:4].reshape(-1, 3), pic[3:-3, -4:-1].reshape(-1, 3)])
        self.back = np.median(edge, 0); noise = np.median(np.abs(edge - self.back).sum(1)); self.mask = np.abs(pic - self.back).sum(2) > 55 + 2.5 * min(noise, 30)
        self.crossed, self.clean = False, self.mask; self._set_aside()
        self.full = self._share(self.clean) > .10 and not self._dot()
        self.unclear = self.crossed or .04 < self._share(self.clean) < .16
    @staticmethod
    def _share(m): return m[N // 5:-N // 8, N // 5:-N // 5].mean()
    def _set_aside(self):
        """An arrow runs off the edge of its square and a piece doesn't. Take away what has the colour found at the edge."""
        rim = np.zeros((N, N), bool); rim[:2] = rim[-2:] = True; rim[:, :2] = rim[:, -2:] = True; hit = rim & self.mask
        def longest(v):                      # the widest stretch of one edge that is covered
            n = best = 0
            for x in v: n = n + 1 if x else 0; best = max(best, n)
            return best
        runs = [longest(e) for e in (self.mask[0], self.mask[-1], self.mask[:, 0], self.mask[:, -1])]
        if max(runs) < 6 and sum(sorted(runs)[-2:]) < 9: return       # a wide piece only grazes the edge
        self.crossed, m, left = True, self.mask.copy(), self.pic[hit]
        for _ in range(3):
            if len(left) < 8: break
            near = np.abs(left[:, None] - left[None, ::max(1, len(left) // 60)]).sum(2) < 45; c = np.median(left[near[:, near.sum(0).argmax()]], 0)
            m &= np.abs(self.pic - c).sum(2) > 60; left = left[np.abs(left - c).sum(1) > 60]
        p = np.pad(m, 1).astype(int); around = sum(np.roll(np.roll(p, i, 0), j, 1) for i in (-1, 0, 1) for j in (-1, 0, 1))[1:-1, 1:-1]; self.clean = m & (around >= 6)      # and the thin outline an arrow leaves behind
    def _dot(self):
        """The dot that shows where a picked-up piece can go."""
        ys, xs = np.nonzero(self.clean[4:-4, 4:-4])
        if not len(ys): return False
        h, w = np.ptp(ys) + 1, np.ptp(xs) + 1; return h < N * .42 and w < N * .42 and abs(h - w) < 4 and abs(ys.mean() + 4 - N / 2) < 3 and abs(xs.mean() + 4 - N / 2) < 3
    def _alone(self, m):
        """The piece on plain grey. Everything its outline encloses keeps its colour, even where that matches the square."""
        q = Image.fromarray(np.pad(m * 255, 1).astype(np.uint8)).copy(); ImageDraw.floodfill(q, (0, 0), 128); inside = np.asarray(q)[1:-1, 1:-1] != 128
        return np.where(inside[..., None], self.pic, 128.)[2:-2, 2:-2][::1], inside
    def looks(self):
        """One picture of the piece, or two if something crosses the square."""
        return [self._alone(m)[0].astype(np.int16) for m in ([self.clean, self.mask] if self.crossed else [self.mask])]
    def light(self):
        i = self._alone(self.clean)[1]; return float(np.median(self.pic[i].mean(1))) if i.any() else 0.0

def squares(im, box):
    x, y, s = box; e = .03; return [Square(np.asarray(im.resize((N, N), Image.BILINEAR, box=[min(max(v, 0), m) for v, m in zip((x + (c + e) * s, y + (r + e) * s, x + (c + 1 - e) * s, y + (r + 1 - e) * s), (im.width, im.height) * 2)])).astype(float)) for r, c in SQUARES]

def bottom_side(im, box):
    """Which side is at the bottom, from the numbers down the left: an 8 has holes in it and a 1 doesn't."""
    x, y, s = box; seen = []
    for r in (0, 7):
        a = np.asarray(im.resize((40, 72), Image.BICUBIC, box=(max(x + .015 * s, 0), max(y + (r + .02) * s, 0), x + .18 * s, y + (r + .31) * s))).astype(float); m = np.abs(a - np.median(a.reshape(-1, 3), 0)).sum(2)
        if m.max() < 36: return None
        m = m > m.max() * .5; rows, cols = np.nonzero(m.any(1))[0], np.nonzero(m.any(0))[0]; h, w = np.ptp(rows) + 1, np.ptp(cols) + 1
        if not 14 <= h <= 60 or not 4 <= w <= 34 or h < w * .9: return None          # no number there, or a piece is in the way
        q = Image.fromarray(np.pad(m * 255, 1).astype(np.uint8)).copy(); ImageDraw.floodfill(q, (0, 0), 128); seen.append((int((np.asarray(q) == 0).sum()), h))
    (top, h1), (low, h2) = seen
    if abs(h1 - h2) > max(h1, h2) * .25: return None
    return "white" if top > 12 and low < 4 else "black" if low > 12 and top < 4 else None

def last_move(S):
    """The two squares of the last move, if the picture marks them: (from, to). Their background isn't the board's own."""
    back = np.array([q.back for q in S]); dark = DARK.reshape(-1); base = np.array([np.median(back[dark == bool(d)], 0) for d in (0, 1)]); far = np.abs(back - base[dark.astype(int)]).sum(1); lit = [i for i in range(64) if far[i] > 40]
    if len(lit) != 2 or S[lit[0]].full == S[lit[1]].full: return None
    return tuple(sorted(lit, key=lambda i: S[i].full))

# ---------------------------------------------------------------- the pictures it has learned

def known():
    if not SEEN.exists(): return []
    z = np.load(SEEN, allow_pickle=False); return list(zip(z["names"].tolist(), z["pictures"]))

def _apart(p, many):
    """How different one picture is from each of many, allowing for being a pixel or two out of place."""
    a = p[4:-4:2, 4:-4:2]; best = np.full(len(many), 1e9)
    for dy in range(-2, 3):
        for dx in range(-2, 3): best = np.minimum(best, np.abs(many[:, 4 + dy:many.shape[1] - 4 + dy:2, 4 + dx:many.shape[2] - 4 + dx:2] - a).mean((1, 2, 3)))
    return best

def learn(S, names, clear=False):
    """Keep pictures of these pieces, unless they are already well known. Returns how many were new. clear: there are no arrows on this board."""
    have, new = known(), 0
    for q, p in zip(S, names):
        if p == "." or (q.crossed and not clear): continue
        look = q.looks()[-1]; same = [t for n, t in have if n == p]; d = _apart(look, np.array(same)) if same else np.array([99.])
        if d.min() < 4 or (d < FAR).sum() >= KEEP: continue
        have.append((p, look)); new += 1
    if new:
        tmp = SEEN.with_name(SEEN.name + ".tmp.npz"); np.savez_compressed(tmp, names=np.array([n for n, _ in have]), pictures=np.array([t for _, t in have], np.int16)); os.replace(tmp, SEEN)
    return new

def recognise(S, have):
    """The best name for every square, and the squares it isn't sure of with the names it is torn between."""
    names, unsure = ["."] * 64, {}; labels = np.array([n for n, _ in have]); pics = np.array([t for _, t in have]) if have else None
    for i, q in enumerate(S):
        if not q.full and not q.crossed:
            if q.unclear: unsure[i] = ["empty"]
            continue
        if not have:
            if q.full: names[i], unsure[i] = "?", []
            continue
        d = np.min([_apart(k, pics) for k in q.looks()], 0); each = sorted((d[labels == n].min(), n) for n in set(labels.tolist())); near, name = each[0]; other = each[1] if len(each) > 1 else (1e9, "?")
        sure = near < FAR and other[0] > max(near, 3) * RATIO
        if not q.full:                       # only an arrow, unless a piece shows clearly under it
            if near < 16 and sure and (near < 9 or q.clean.sum() > 60):
                names[i] = str(name)
                if near > 9: unsure[i] = [str(name), "empty"]
            elif near < 16 and sure: unsure[i] = ["empty", str(name)]
            continue
        names[i] = str(name)
        if not sure or (q.crossed and near > FAR * .8): unsure[i] = [str(name), str(other[1])] + (["empty"] if q.crossed else [])
    return names, unsure

# ---------------------------------------------------------------- the player's own games

def spread(fen):
    return [p for row in fen.split()[0].split("/") for ch in row for p in (["."] * int(ch) if ch.isdigit() else [ch])]

def _pattern(names): return sum(1 << i for i, p in enumerate(names) if p != ".")

def library():
    """Every position in the player's games, both ways up, with the pattern of squares that are taken."""
    path = os.environ.get("CHESS_COACH_DB"); rows = [(chess.STARTING_FEN, None, 0)]
    if path and pathlib.Path(path).exists():
        d = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            mine = json.loads((HERE.parent / "library" / "contract.json").read_text())["contract"]; theirs = d.execute("SELECT contract FROM library_info").fetchone()[0]
            if mine != theirs: sys.exit(f"The library follows contract {theirs} and this needs {mine}. Update the library and this part together.")
        except (sqlite3.Error, TypeError): sys.exit("This library doesn't say which contract it follows. Run library/pipeline.py once.")
        rows += d.execute("SELECT p.fen, p.url, p.ply FROM positions p JOIN games g ON g.url = p.url ORDER BY g.end_time DESC, p.ply").fetchall()
    out = []
    for f, u, p in rows:
        g = spread(f); out += [(f, u, p, "white", g), (f, u, p, "black", g[::-1])]
    return out, np.array([_pattern(x[4]) for x in out], np.uint64)

def fits(S, g):
    """Could these squares hold this position? White pieces have to be lighter than black ones, and pieces that are the same have to look the same."""
    at = [i for i in range(64) if g[i] != "." and S[i].full and not S[i].crossed]; light = {i: S[i].light() for i in at}; w, b = [light[i] for i in at if g[i].isupper()], [light[i] for i in at if g[i].islower()]
    if w and b and sum(x > y for x in w for y in b) < .97 * len(w) * len(b): return False
    if len(at) < 4: return True
    pics = np.array([S[i].looks()[0] for i in at]); pairs = wrong = 0
    for k, i in enumerate(at):
        same = [j for j in range(len(at)) if j != k and g[at[j]] == g[i]]; other = [j for j in range(len(at)) if g[at[j]] != g[i]]
        if same and other: d = _apart(pics[k], pics); pairs += 1; wrong += d[same].min() > d[other].min()
    return wrong <= pairs * .12

def in_library(S, have, side):
    """The positions from the player's games that this could be, newest first."""
    if sum(q.crossed for q in S) > 16: return []
    rows, pats = library(); taken = sum(1 << i for i, q in enumerate(S) if q.full); vague = sum(1 << i for i, q in enumerate(S) if q.unclear); hits = np.nonzero(pats == np.uint64(taken))[0]
    if not len(hits) and vague: hits = np.nonzero(((pats ^ np.uint64(taken)) & ~np.uint64(vague)) == 0)[0]
    names, unsure = recognise(S, have) if have else (None, {}); good, tried = [], {}
    for h in hits:
        f, u, p, s, g = rows[h]; key = "".join(g)
        if side and s != side and f.split()[0] != chess.STARTING_FEN.split()[0]: continue
        if key not in tried:
            tried[key] = fits(S, g)
            if tried[key] and names:         # what it recognises for certain has to agree
                known_ones = [i for i in range(64) if g[i] != "." and i not in unsure]; tried[key] = sum(names[i] != g[i] for i in known_ones) <= len(known_ones) * .1
        if tried[key]: good.append((f, u, p, s, g))
    return good

# ---------------------------------------------------------------- putting it together

def name_of(i, side): r, c = divmod(i, 8); return "abcdefgh"[c] + str(8 - r) if side != "black" else "abcdefgh"[7 - c] + str(r + 1)

def problems(names, side, turn):
    """What can't be right about this position."""
    g = names if side != "black" else names[::-1]
    if "?" in g: return ["some pieces aren't known yet"]
    b = chess.Board(None); [b.set_piece_at(chess.square(i % 8, 7 - i // 8), chess.Piece.from_symbol(p)) for i, p in enumerate(g) if p != "."]; out = []
    for c, n in ((True, "White"), (False, "Black")):
        k = len(b.pieces(chess.KING, c)); out += [f"{n} has {k} kings"] if k != 1 else []; out += [f"{n} has {len(b.pieces(chess.PAWN, c))} pawns"] if len(b.pieces(chess.PAWN, c)) > 8 else []
    if chess.BB_BACKRANKS & b.pawns: out.append("a pawn is on the first or last rank")
    if not out:
        checked = [c for c in (True, False) if b.is_attacked_by(not c, b.king(c))]
        if len(checked) == 2: out.append("both kings are in check")
        elif turn and checked and checked[0] != (turn == "white"): out.append(f"{'White' if checked[0] else 'Black'} is in check, so it can't be the other side's move")
    return out

def fen_of(names, side, turn):
    g = names if side != "black" else names[::-1]; rows = ["".join(g[r * 8:r * 8 + 8]) for r in range(8)]; board = "/".join(re.sub(r"\.+", lambda m: str(len(m[0])), r) for r in rows)
    at = lambda sq: g[(8 - int(sq[1])) * 8 + "abcdefgh".index(sq[0])]; rights = "".join(k for k, a, b in (("K", "e1", "h1"), ("Q", "e1", "a1"), ("k", "e8", "h8"), ("q", "e8", "a8")) if at(a) == ("K" if k.isupper() else "k") and at(b) == ("R" if k.isupper() else "r"))
    return f"{board} {(turn or 'white')[0]} {rights or '-'} - 0 1"

def draw(im, box, side, unsure, out):
    """The board with every square named, for someone to check by eye. Squares to look at have a frame."""
    x, y, s = box; z = 1200 / (8 * s); b = im.crop((round(x), round(y), round(x + 8 * s), round(y + 8 * s))).resize((1200, 1200), Image.LANCZOS); d = ImageDraw.Draw(b)
    try: font = ImageFont.load_default(26)
    except TypeError: font = ImageFont.load_default()
    for i, (r, c) in enumerate(SQUARES):
        at = (c * 150 + 104, r * 150 + 4); t = name_of(i, side); d.rectangle((at[0] - 2, at[1], at[0] + 42, at[1] + 30), fill="#ffffff"); d.text(at, t, fill="#b00020" if i in unsure else "#303030", font=font)
        if i in unsure: d.rectangle((c * 150 + 2, r * 150 + 2, c * 150 + 147, r * 150 + 147), outline="#b00020", width=5)
    b.save(out)

def read(im, fix=None, bottom=None, use_library=True):
    im = im.convert("RGB"); box = find_board(im)
    if not box: return {"status": "no board", "say": "No chess board found. Ask for a screenshot that shows the whole board."}
    S = squares(im, box); have = known(); seen_side = bottom_side(im, box); side = bottom or seen_side; found = in_library(S, have, side) if use_library and sum(q.full for q in S) >= 3 else []; whole = {(f.split()[0], s) for f, _, _, s, _ in found}
    R = {"_im": im, "_box": box, "_S": S}
    if len(whole) == 1 and not fix:
        f, url, ply, s, g = found[0]; turns = {x[0].split()[1] for x in found}; R |= {"status": "certain", "fen": f, "bottom": s, "names": g, "unsure": {}, "turn": {"w": "white", "b": "black"}[f.split()[1]], "learned": learn(S, g, clear=not url)}
        if url: R |= {"game": url, "ply": int(ply), "say": f"This is from the player's own game, after {ply} half-moves. In the library, that is ply {ply} of the game below."}
        else: R["say"] = "This is the starting position."
        if len(turns) > 1: R |= {"status": "check", "say": "This position came up more than once, with a different side to move. Ask whose move it is."}
        return R
    names, unsure = recognise(S, have); full = sum(q.full for q in S); strange = bool(have) and full > 3 and sum(names[i] != "." for i in unsure) > .5 * full
    if strange: names, unsure = ["?" if q.full else "." for q in S], {i: [] for i, q in enumerate(S) if q.full}      # a set it has never seen: no guessing
    mark = last_move(S); turn = None
    side = side or None; put = side or "white"
    for sq, p in (fix or {}).items(): i = next(i for i in range(64) if name_of(i, put) == sq); names[i] = p; unsure.pop(i, None)
    if mark and names[mark[1]] not in ".?" and mark[1] not in unsure: turn = "black" if names[mark[1]].isupper() else "white"
    wrong = problems(names, put, turn)
    if turn and any("other side's move" in w for w in wrong): turn, wrong = None, []
    if sum(q.crossed for q in S) > 16: wrong = ["too much is drawn over the board to be sure of it", *wrong]
    R |= {"names": names, "unsure": unsure, "bottom": side, "turn": turn, "status": "check" if unsure or wrong or not side else "read", "problems": wrong, "fen": None if "?" in names else fen_of(names, put, turn), "pieces known": bool(have) and not strange, "library fits": sorted({f for f, *_ in found})[:5] if len(whole) > 1 else []}
    return R

def tell(R, out):
    if R["status"] == "no board": return R["say"]
    put = R["bottom"] or "white"; g = R["names"] if put == "white" else R["names"][::-1]; T = [{"certain": "CERTAIN: matched to the library.", "read": "READ: every piece was recognised.", "check": "CHECK: don't use this yet."}[R["status"]]]
    if R.get("say"): T.append(R["say"])
    if R.get("game"): T.append(f"game: {R['game']}")
    T += ["", *(f"  {8 - r}  " + " ".join(g[r * 8:r * 8 + 8]) for r in range(8)), "     a b c d e f g h", "", f"FEN: {R['fen'] or 'not complete'}"]
    if R["status"] != "certain":
        T.append(f"To move: {R['turn']}, going by the marked last move." if R["turn"] else "To move: the picture doesn't show it. The FEN says White only because it has to say something. Use the player's words, or ask.")
        T.append("Castling rights in the FEN are a guess from where the kings and rooks stand.")
        if not R["bottom"]: T.append("WHICH WAY UP isn't clear. The squares above assume White is at the bottom. If not, run it again with --bottom black.")
        if R["problems"]: T.append("CAN'T BE RIGHT: " + "; ".join(R["problems"]) + "." + (" The top or bottom of the board may be cut off, so check that all 64 squares show." if not R["bottom"] and any("kings" in w for w in R["problems"]) else ""))
        if R["library fits"]: T.append("It fits more than one position in the library: " + " | ".join(R["library fits"]))
        if not R["pieces known"]: T.append("It hasn't seen pieces like these before. Easiest: ask for one screenshot of the starting position, or of any position from their own games, with the same board, and read that first.")
        if R["unsure"] and R["pieces known"]:
            word = lambda p: "empty" if p == "empty" else chess.Piece.from_symbol(p).symbol() if p != "?" else "?"
            T.append("Look at these squares: " + ", ".join(name_of(i, put) + (" (" + " or ".join(map(word, dict.fromkeys(o))) + ")" if o else "") for i, o in sorted(R["unsure"].items())))
        if R["status"] == "check": T.append(f"Look at {out}, where every square is named and the doubtful ones are framed. Then run this again with --fix e4=P,g3=empty (capitals are White). If you can't tell, ask the player.")
        else: T.append("Before you coach on it, say the position back in a few words. If the player confirms it, run this again with --is \"FEN\" and it will know these pieces better.")
    elif R.get("learned"): T.append(f"Learned {R['learned']} new pictures of the player's pieces.")
    return "\n".join(T)

def main(a):
    if not a or a[0] in ("-h", "--help"): print(__doc__); return 0
    def opt(k):
        if k not in a: return None
        i = a.index(k); v = a[i + 1] if i + 1 < len(a) else sys.exit(f"{k} needs a value"); del a[i:i + 2]; return v
    fix, is_, bottom, out = opt("--fix"), opt("--is"), opt("--bottom"), opt("--out") or "board-check.png"; as_json = "--json" in a; a = [x for x in a if x != "--json"]
    if bottom not in (None, "white", "black"): sys.exit("--bottom is white or black")
    if len(a) != 1: sys.exit(__doc__)
    try: im = Image.open(a[0]).convert("RGB")
    except (OSError, ValueError) as e: sys.exit(f"Can't open that picture: {e}")
    todo = {}
    for part in filter(None, (fix or "").replace(" ", "").split(",")):
        m = re.fullmatch(r"([a-h][1-8])=(empty|[KQRBNPkqrbnp])", part)
        if not m: sys.exit(f"{part}: write it as e4=P or e4=empty. Capitals are White: K Q R B N P")
        todo[m[1]] = "." if m[2] == "empty" else m[2]
    if is_:
        try: chess.Board(is_ if " " in is_.strip() else is_ + " w - - 0 1")
        except ValueError as e: sys.exit(f"That isn't a FEN: {e}")
        box = find_board(im) or sys.exit("No chess board found."); S = squares(im, box); g = spread(is_); ways = [(sum((p != ".") != q.full for p, q in zip(h, S) if not q.crossed), n, h) for n, h in (("white", g), ("black", g[::-1])) if fits(S, h) and bottom in (None, n)]
        if not ways or min(ways)[0]: sys.exit("That position doesn't match the picture, so nothing was learned. Check the FEN and which way up the board is.")
        print(f"Learned {learn(S, min(ways)[2])} new pictures. It will know these pieces next time."); return 0
    R = read(im, todo, bottom)
    if R["status"] == "check": draw(R["_im"], R["_box"], R["bottom"], R["unsure"], out)
    if as_json: print(json.dumps({k: v for k, v in R.items() if k[0] != "_" and k not in ("names", "unsure")} | {"look at": {name_of(i, R["bottom"]): o for i, o in R.get("unsure", {}).items()}, "picture": out if R["status"] == "check" else None}, indent=1))
    else: print(tell(R, out))
    return 0 if R["status"] in ("certain", "read") else 2

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
