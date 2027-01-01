"""read_board.py on boards drawn here, with simple shapes for pieces. Needs Pillow. Without it there is nothing to test, because the reader is optional."""
import os, pathlib, tempfile
try: from PIL import Image, ImageDraw, ImageFont
except ImportError: Image = None; print("read_board: Pillow isn't installed, so it isn't tested")

HERE = pathlib.Path(__file__).resolve().parent
SHAPE = {"P": [(18, 42), (21, 24), (16, 18), (24, 9), (32, 18), (27, 24), (30, 42)], "R": [(10, 42), (13, 14), (10, 6), (38, 6), (35, 14), (38, 42)], "N": [(12, 42), (20, 24), (8, 26), (10, 16), (24, 5), (38, 20), (38, 42)],
         "B": [(12, 42), (20, 34), (13, 20), (24, 4), (35, 20), (28, 34), (36, 42)], "Q": [(12, 42), (5, 10), (17, 22), (24, 5), (31, 22), (43, 10), (36, 42)], "K": [(12, 42), (7, 20), (20, 18), (20, 5), (28, 5), (28, 18), (41, 20), (36, 42)]}
START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR"
NEW = "r1b2rk1/pp3ppp/2n1p3/3pP3/3P1q2/P2B1N2/1P1Q2PP/R4R1K"

def draw(fen, black=False, s=66, left=0, arrow=None, marks=(), light="#eeeed2", dark="#769656", label=True, squash=1):
    import read_board as rb
    g = rb.spread(fen); g = g[::-1] if black else g; im = Image.new("RGB", (8 * s + 2 * left, 8 * s + 260), "#312e2b"); d = ImageDraw.Draw(im); font = ImageFont.load_default(int(s * .2)); top = 110
    d.text((12, 40), "Opponent", fill="white", font=font)
    for i, p in enumerate(g):
        r, c = divmod(i, 8); x, y = left + c * s, top + r * s; d.rectangle((x, y, x + s - 1, y + s - 1), fill="#f6f669" if i in marks else dark if (r + c) % 2 else light)
        if label and c == 0: d.text((x + s * .05, y + s * .03), str(r + 1 if black else 8 - r), fill=light if (r + c) % 2 else dark, font=font)
        if p != ".":
            at = [(x + a * s / 48, y + (b * squash + 42 * (1 - squash)) * s / 48) for a, b in SHAPE[p.upper()]]; d.polygon(at, fill="#f9f9f9" if p.isupper() else "#565352"); d.line([*at, at[0], at[1]], fill="#1c1a1a", width=max(2, s // 26), joint="curve")
    if arrow:
        (x1, y1), (x2, y2) = [(left + (i % 8 + .5) * s, top + (i // 8 + .5) * s) for i in arrow]; d.line((x1, y1, x2, y2), fill="#ffaa00", width=int(s * .2))
    return im

def fresh():
    import read_board as rb
    rb.SEEN = pathlib.Path(tempfile.mkdtemp()) / "seen.npz"; os.environ["CHESS_COACH_DB"] = str(HERE.parent.parent / "library" / "sample" / "sample.db"); return rb

def taught(): rb = fresh(); assert rb.read(draw(START))["status"] == "certain"; return rb

if Image:
    def test_a_position_from_the_library_needs_no_pictures():
        import sqlite3
        rb = fresh(); fen, url, ply = sqlite3.connect(os.environ["CHESS_COACH_DB"]).execute("SELECT fen, url, ply FROM positions WHERE ply = 31 LIMIT 1").fetchone()
        for black in (False, True):
            R = rb.read(draw(fen, black)); assert (R["status"], R["fen"], R["game"], R["ply"], R["bottom"]) == ("certain", fen, url, ply, "black" if black else "white"), R

    def test_it_reads_a_new_position_once_it_knows_the_pieces():
        rb = taught()
        for black, s, left in ((False, 66, 0), (True, 66, 0), (False, 58, 20), (True, 90, 0)):
            R = rb.read(draw(NEW, black, s, left)); assert R["status"] == "read" and R["fen"].split()[0] == NEW and R["bottom"] == ("black" if black else "white"), (black, s, R["fen"], R["unsure"], R["problems"])

    def test_it_does_not_guess_at_pieces_it_has_never_seen():
        rb = fresh(); R = rb.read(draw(NEW)); assert R["status"] == "check" and not R["pieces known"] and R["fen"] is None
        rb = taught(); R = rb.read(draw(NEW, squash=.55)); assert R["status"] == "check", R["fen"]

    def test_an_arrow_is_not_a_piece():
        rb = taught(); R = rb.read(draw(NEW, arrow=(35, 21))); wrong = [i for i, (a, b) in enumerate(zip(R["names"], rb.spread(NEW))) if a != b and i not in R["unsure"]]; assert not wrong, wrong
        R = rb.read(draw(NEW, arrow=(24, 27))); assert all(R["names"][i] == "." for i in (24, 25, 26)), R["names"][24:32]

    def test_the_marked_move_says_whose_turn_it_is():
        rb = taught(); assert rb.read(draw(NEW, marks=(37, 3)))["turn"] == "white"      # the black queen on f4 has just moved
        assert rb.read(draw(NEW, marks=(45, 62)))["turn"] == "black" and rb.read(draw(NEW))["turn"] is None

    def test_what_it_cannot_see_it_says():
        rb = taught(); R = rb.read(draw(NEW, label=False)); assert R["bottom"] is None and R["status"] == "check" and "WHICH WAY UP" in rb.tell(R, "x.png")
        assert rb.read(draw(NEW, label=False), bottom="white")["status"] == "read"
        assert rb.read(Image.new("RGB", (600, 900), "#885533"))["status"] == "no board"
        R = rb.read(draw("8/8/8/4k3/8/8/4P3/8")); assert R["status"] == "check" and "White has 0 kings" in R["problems"]

    def test_a_square_put_right_by_hand_is_kept():
        rb = taught(); R = rb.read(draw(NEW), {"e5": ".", "h3": "P"}); assert R["fen"].split()[0] == NEW.replace("3pP3", "3p4").replace("P2B1N2", "P2B1N1P") and R["status"] == "read"

    def test_the_picture_to_check():
        rb = fresh(); R = rb.read(draw(NEW)); out = pathlib.Path(tempfile.mkdtemp()) / "c.png"; rb.draw(R["_im"], R["_box"], R["bottom"], R["unsure"], out); assert Image.open(out).size == (1200, 1200)
