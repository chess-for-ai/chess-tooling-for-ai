#!/usr/bin/env python3
"""Checks a running copy of After the game against positions.json and the rules that have broken before.
usage: test_positions.py http://127.0.0.1:8000/     needs: pip install playwright && playwright install chromium
It drives the page as a player would. Engine lines vary a little, so it looks for the idea, not exact scores."""
import json, math, re, sys
from playwright.sync_api import sync_playwright

TURNED_DOWN = """[White "Anna"]
[Black "Ben"]
[Result "0-1"]

1. e4 e5 2. Nf3 Nc6 3. Bc4 Nd4 4. Nxe5 Qg5 5. Nxf7 Qxg2 6. Rf1 Qxe4+ 7. Be2 Nf3# 0-1"""
MOMENT = {"id": "1", "played": "f4", "best": "Ra1", "bestLine": "40. Ra1 Ra3 41. Kg3 Kc7 42. Kf4", "theirBestLine": "40... Rb1", "winBefore": 50, "winAfter": 12,
          "onTheBoard": [{"tactic": "fork", "engineUsesIt": False}]}
FACTS = {"game": {"youPlayed": "White", "result": "You lost by resignation"}, "phases": [{"from": 50, "to": 12}], "moments": [MOMENT], "theirBlunders": []}
# a label is about the board now: a queen nobody attacks yet isn't "attacked"
B8, A8 = "r2kq1nr/1pp3pp/p2p4/2b1nb2/6P1/2NP4/PPP1B2P/R1BKQ1NR b - - 0 8", "r2kq1nr/1pp3pp/p2p4/2b2b2/6n1/2NP4/PPP1B2P/R1BKQ1NR w - - 0 9"
TAGS = [("set up", [A8.replace(" w ", " b "), "g4f2 e1f2 c5f2 c1g5 g8f6 d1b1"], B8, A8, "Fork set up"),      # they give up the queen for the knight, and it is still a fork
        ("set up", ["1kr5/8/p4p1p/2p5/3N4/1P6/bK3PPP/4R3 w - - 1 26", "d4f5 a2b3 b2b3 b8c7 b3c4 a6a5"], "1kr5/8/p4p1p/2p5/3N4/1P6/b4PPP/2K1R3 w - - 0 26", "1kr5/8/p4p1p/2p5/3N4/1P6/bK3PPP/4R3 b - - 1 26", "Threat: Nf5"),
        ("stopped", [B8.replace(" b ", " w "), "g4f5 d8b8 g1f3"], B8, A8, "Bishop saved")]
WRONG_WAY = "Ra1 loses. You should have played f4."
COACH = [("moments", t, True) for t in ["Ra1 holds.", "f4 lets Rb1 cut your rook off.", "There was a fork on the board, but it was not the point.", "After Ra1, Black can try Ra3.", "Play Ra1, then play Kg3."]]
COACH += [("moments", t, False) for t in [WRONG_WAY, "Ra1 would be a mistake.", "Play h4 instead.", "Play Bh6.", "Play Ra3.", "Play Kc7 instead.", "After Ra1, play Ra3.", "Kg3 was better.", "The fork wins.",
          "You missed the danger.", "f4 took you from 12% to 50%."]]
COACH += [("story", t, True) for t in ["The rook ending decided the game.", "You went from 50% to 12% when you pushed the pawn.", "f4 lost the game."]]
COACH += [("story", t, False) for t in [WRONG_WAY, "You went from 12% to 50%.", "You should have played Ra1.", "f4 was right."]]
COACH += [("title", t, True) for t in ["Level until the rook ending", "The pawn race that got away", "You lost a close one", "You won a piece, then the clock won"]]
COACH += [("title", t, False) for t in ["You won after a long fight", "You won a wild one", "How Ra1 would have held", "Everything turned on d4", "From 50% to 12%", "The fork that decided it", "You panicked at the end", "x" * 80]]
COACH += [("lesson", "Before pushing a pawn, check whether your rook can still reach the promotion square.", True), ("lesson", WRONG_WAY, False), ("lesson", "Look for Ra1.", False)]
# fixed lines, so the names can be checked without an engine: position, best line, played line, the move before, what they had just taken, must say, must not say
PRIZES = [
    ("a fork, a lost rook and a new queen", "4r3/1p6/p4p2/P7/1kp3Pp/7P/1NPKR3/8 b - - 0 41", "c4c3 d2d1 c3b2 e2e8 b2b1q d1d2 b4b5", "e8e2 d2e2 b4b5 e2e3 c4c3 b2d1",
     {"fen": "4r3/1p6/p4p2/P7/1kp3Pp/7P/1NPKp3/4R3 w - - 8 41", "u": "e1e2"}, 1, ["material to win", "You take a knight and get a new queen, and they take a rook", "c3+ attacks"], ["a rook to win"]),
    ("a rook that really is won", "3r4/5ppk/7p/8/8/8/5PPP/3R2K1 w - - 0 1", "d1d8 h7g6 g1f1 g6f6 f1e2 f6e7", "g1f1 d8d1 f1e2 d1c1 e2d2 c1a1", None, 0, ["a rook to win"], ["material"]),
    ("a rook lost for a pawn", "3r4/5ppk/7p/8/3p4/8/5PPP/3R2K1 w - - 0 1", "g1f1 h7g6 f1e2 g6f6 e2d3 f6e6", "d1d4 d8d4 g1f1 h7g6 f1e2 g6f6", None, 0, ["loses material", "You take a pawn, and they take a rook"], ["a piece"]),
]
bad, passed, opened = [], 0, 0

def check(name, ok, detail=""):
    global passed
    passed += bool(ok)
    print("pass" if ok else "FAIL", name, "" if ok else "| " + str(detail)[:400])
    if not ok: bad.append(name)

with sync_playwright() as p:
    browser = p.chromium.launch()
    # the tests bring their own games. What this site holds for its player, and how it is connected to its host, must not reach them
    def alone(new=browser.new_context):
        def make(**k):
            c = new(**k); c.set_default_timeout(90000); c.route(re.compile(r"/(ready|games|library|example)\.json"), lambda r: r.fulfill(status=404)); c.route("**/host.js", lambda r: r.fulfill(content_type="text/javascript", body="")); return c
        return make
    browser.new_context = alone(); page = browser.new_context(viewport={"width": 390, "height": 844}).new_page()
    errors = []; page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(sys.argv[1]); page.wait_for_selector("#home:not([hidden]), #over:not([hidden])")
    say, head, following = (lambda: page.inner_text("#say")), (lambda: page.inner_text("#say h2")), (lambda: page.inner_text("#next"))
    tap = lambda *squares: [page.click(f"[data-s={s}]") for s in squares]
    settled = lambda: page.wait_for_function("!/^(Checking|Loading)/.test(document.querySelector('#say h2').textContent)")

    def review(pgn, side):
        while page.is_hidden("#home"): page.click("#top")
        page.evaluate("document.querySelector('#paste').open = true"); page.fill("#pgn", pgn); page.click("#as" + side[0]); page.wait_for_selector("#over:not([hidden])", timeout=300000)

    def stop_at(move):
        page.click("button:has-text('Step through')")
        while not (head().startswith(move) and following() == "Skip puzzle"):
            if following() == "Finish": raise SystemExit("never stopped at " + move)
            page.wait_for_timeout(420); page.click("#next")

    for c in json.load(open("positions.json")):
        review(c["pgn"], c["side"]); stop_at(c["move"])
        first = say(); page.wait_for_timeout(450)
        if c["title"] == "Knight promotion":
            pick = lambda piece: page.click(f"#acts button:has-text('{piece}')")
            tap("c7", "c8"); check("promotion asks which piece", page.locator("#acts button").all_inner_texts() == ["Queen", "Rook", "Bishop", "Knight", "Cancel"])
            pick("Cancel"); check("cancel goes back to the puzzle", say() == first and page.locator("[data-s=c7] svg").count() == 1)
            tap("c7", "c8"); pick("Queen"); settled(); check("the original queen move isn't a solution", "is what you played" in say() and following() == "Skip puzzle", say())
            page.click("#acts button:has-text('Try again')"); tap("c7", "c8"); pick("Knight"); settled(); check("the knight solves it", "checkmate" in say() and following() == "Continue", say())
            page.click("#prev"); page.wait_for_timeout(450)
        if c["title"] == "Bishop on h5":
            tap("f3", "h5"); settled(); check("replaying the original never fixes it", "is what you played" in say() and following() == "Skip puzzle", say())
            page.click("#prev"); page.wait_for_timeout(450)
        if c["title"] == "Bishop on h5": check("the answers use one scale", not re.search("holds up|doesn.t hold", say()))
        page.click("#next"); text = say()
        check(c["title"], all(x in text for x in c["says"]) and not any(x in text for x in c["never"]), text)

    # two moves are nearly equal here, so about one run in seven the engine prefers the other one and no trade was turned down
    for _ in range(6):
        review(TURNED_DOWN, "white")
        if page.locator("#over button:has-text('4. Nxe5')").count(): break
    card = lambda: page.locator("#over button:has-text('4. Nxe5')").first.inner_text()
    was = card(); page.locator("#over button:has-text('4. Nxe5')").first.click(); page.click("#prev"); check("looking at a puzzle doesn't reveal it", card() == was, card())
    page.locator("#over button:has-text('4. Nxe5')").first.click(); page.evaluate("document.querySelector('#next').click()"); check("a fast second tap doesn't skip a stop", following() == "Skip puzzle", say())
    page.wait_for_timeout(450); page.click("#next"); check("a slower tap does", "Nxd4" in say(), say())
    page.wait_for_timeout(400); state = lambda: page.evaluate("() => ['board','prev','next','acts','say','more'].map(i => document.getElementById(i).innerText + document.getElementById(i).hidden).join('|') + document.querySelector('#arrow').innerHTML + document.querySelectorAll('#board svg').length")
    was, lines = state(), page.locator("#say .mv"); opened = lines.count(); check("moves in the text can be tapped", lines.count() > 0, say())
    for n in range(lines.count()):
        name = lines.nth(n).inner_text(); lines.nth(n).click(); page.wait_for_timeout(250); steps = page.locator("#walk .line button")
        ok = page.inner_text("#walk .line .on") == steps.first.inner_text() and "play" in page.inner_text("#walk p")
        for _ in range(steps.count() - 1): ok = ok and following() == "Next in line"; page.click("#next"); page.wait_for_timeout(230)
        ok = ok and following() == "Back to the review"; page.click("#next"); page.wait_for_timeout(400); check(f"line {name}: opens, steps through, and comes back to the same place", ok and state() == was, state()[:200])
    lines.first.click(); page.wait_for_timeout(100); page.click("#top"); page.wait_for_selector("#over:not([hidden])"); check("leaving in the middle of a line leaves nothing behind", page.is_hidden("#walk"))
    page.locator("#over button:has-text('4. Nxe5')").first.click(); check("no lines to tap while a puzzle is open", page.locator("#say .mv").count() == 0 or following() != "Skip puzzle", say())
    page.click("#top"); stop_at("7. Be2"); page.wait_for_timeout(450); page.click("#next"); text = [x for x in say().split("\n") if x.startswith("It lets")]
    check("a mate they are given comes first", bool(text) and "Nf3#, which is checkmate" in text[0], say())
    for name, fen, best, played, before, owed, says, never in PRIZES:
        got = page.evaluate("a => leads(...a)", [fen, best.split(), played.split(), before, owed]) or {}; text = got.get("hint", "") + " " + got.get("full", "")
        check("prize: " + name, all(x in text for x in says) and not any(x in text for x in never), text)
    broke = page.evaluate("() => fault(Error('engine stopped'))"); check("an engine that stops isn't called one that didn't load", "stopped" in broke[0], str(broke))
    for what, step_line, before, after, want in TAGS:
        got = page.evaluate("([w, l, b, a]) => tag({what: w, t: Tactics.find(l[0], l[1].split(' '))}, true, b, a)", [what, step_line, before, after]); check("label: " + want, got == want, got)
    for field, text, ok in COACH:
        got = page.evaluate("""([field, text, facts]) => { const a = {title: "", story: "", lesson: "", moments: {}}; if (field === "moments") a.moments["1"] = text; else a[field] = text;
            const o = Coach.accept(a, facts); return (field === "moments" ? o.moments["1"] : o[field]) === text }""", [field, text, FACTS])
        check(f"coach {field}: {text}", got == ok, "accepted" if got else "rejected")
    X = {"before": "1kr5/p1ppn1pr/1p4p1/8/1P4P1/5N1P/P1P5/1K2R2R w - - 0 21", "after": "1kr5/p1ppn1pr/1p4p1/4N3/1P4P1/7P/P1P5/1K2R2R b - - 1 21", "me": "w", "played": "Ne5", "best": "Ng5", "bestPv": ["f3g5", "h7h8", "e1e7"],
         "replyPv": ["b8b7", "e5d7", "e7d5"], "wBefore": 86, "wAfter": 50, "prev": "Nxe7", "next": "Nd5", "fine": [{"san": "Rxe7", "cost": 0.5}]}
    GOOD = {"text": "The knight on e7 was free: your rook attacked it and nothing guarded it. Ne5 puts your own knight in front of the rook.",
            "facts": [{"on": "before", "moves": [], "is": "count", "side": "them", "square": "e7", "n": 0}, {"on": "after", "moves": [], "is": "count", "side": "you", "square": "e7", "n": 0}]}
    LIE = {**GOOD, "facts": [{"on": "before", "moves": [], "is": "count", "side": "them", "square": "e7", "n": 2}]}
    ask = """async ([x, answers]) => { let n = 0; const seen = [], o = await Explain.run(x, async m => { seen.push(m[m.length - 1].content); return answers[Math.min(n++, answers.length - 1)] }, async () => ({w: 50, pv: []})); return {...o, n, seen: seen.slice(1).join(" ")} }"""
    got = page.evaluate(ask, [X, [GOOD]]); check("explain: a true answer is kept", got.get("text") == GOOD["text"] and got["n"] == 1, str(got))
    got = page.evaluate(ask, [X, [LIE, GOOD]]); check("explain: a false fact goes back with the truth", got.get("text") == GOOD["text"] and "the opponent has 0 pieces aimed at e7" in got["seen"], str(got))
    got = page.evaluate(ask, [X, [LIE]]); check("explain: a fact that stays false is dropped", "dropped" in got and got["n"] == 3, str(got))
    for text in ["Play a4 and the knight on e7 falls straight away.", "Ng5 loses the knight on e7 for nothing at all.", "Ne5 lets them checkmate you on the back row.", "You missed the threat to the knight on e7.", "Stockfish prefers taking the knight on e7.", "Ne5 allows a fork of your king and rook.", "Your knight on e5 is now trapped."]:
        got = page.evaluate("([a, x]) => Explain.check(a, x).wrong", [{**GOOD, "text": text}, X]); check("explain blocks: " + text, bool(got), str(got))
    FORK = {"fen": "8/5bpp/1pk5/2p5/1nN3P1/K1NrP2P/5P2/7R w - - 0 32", "line": ["c4e5"]}
    Y = {**X, "before": FORK["fen"], "after": FORK["fen"], "bestPv": FORK["line"], "replyPv": [], "played": "Kb2", "best": "Ne5+", "next": None}
    F = lambda **k: page.evaluate("([x, f]) => Explain.test(x, f)", [Y, {"on": "before", "moves": ["Ne5+"], **k}])
    check("motif: a real fork is accepted", F(**{"is": "fork", "from": "e5", "targets": ["c6", "d3", "f7"]}) is None); check("motif: a false one isn't", bool(F(**{"is": "fork", "from": "e5", "targets": ["c6", "b6"]})))
    got = page.evaluate("x => Explain.motifs(x)", Y); check("motif: the AI is told about it", any(f["is"] == "fork" and sorted(f["targets"]) == ["c6", "d3", "f7"] for f in got), str(got))
    got = page.evaluate("([t, x]) => Explain.links(t, x, [])", ["After Ne5+ Kd6 Nxd3 you win the rook on d3.", Y]); check("lines are found in a text, squares aren't", [l.get("moves") for l in got] == [["Ne5+", "Kd6", "Nxd3"]], str(got))
    # the same sentence has to be judged the same way by the explanation check and the coach check (from an outside retest of 2.1.0)
    R = {"before": "2k5/8/8/8/8/1r3P2/p4K2/7R w - - 0 40", "after": "2k5/8/8/8/5P2/1r6/p4K2/7R b - - 0 40", "me": "w", "played": "f4", "best": "Ra1", "bestPv": ["h1a1", "b3a3", "f2g3", "b8c7", "g3f4"],
         "replyPv": ["b3b1", "h1h8", "b8b7"], "wBefore": 50, "wAfter": 12, "prev": "a2", "next": "Rb2+", "fine": []}
    CUT = {"on": "after", "moves": ["Rb1"], "is": "behind", "from": "h1", "to": "a1", "through": "b1"}
    CF = {"game": {"youPlayed": "White"}, "phases": [], "moments": [{"id": "1", "played": "f4", "best": "Ra1", "bestLine": "40. Ra1 Ra3 41. Kg3 Kc7 42. Kf4", "theirBestLine": "40... Rb1 41. Rh8+ Kb7", "winBefore": 50, "winAfter": 12}]}
    for text, ok in [("Play Ra1 instead.", 1), ("Play Ra3 instead.", 0), ("Play Kc7 instead.", 0), ("You should have played Kc7.", 0), ("Ra3 was better.", 0), ("After Ra1, Black can try Ra3 but your king comes over.", 1), ("f4 lets them play Rb1.", 1),
                     ("Ra1+ is best.", 0), ("Ra1# is best.", 0), ("After f4 Rb1 Rh8+ the king steps away.", 1), ("After f4 Rb1 Rh8 the king steps away.", 1)]:
        text += " Rb1 cuts your rook off from a1."; one = page.evaluate("([a, x]) => !Explain.check(a, x).wrong.length", [{"text": text, "facts": [CUT]}, R]); two = page.evaluate("([t, f]) => Coach.accept({moments: {1: t}}, f).moments['1'] === t", [text, CF])
        check(("both keep: " if ok else "both block: ") + text, one == two == bool(ok), f"explain {one}, coach {two}")
    for text in ["Rb1 pins your rook to a1.", "Rb1 comes, pinning your rook to a1.", "Rb1 comes and your rook is pinned."]:
        got = page.evaluate("([a, x]) => Explain.check(a, x).wrong", [{"text": "Ra1 is best. After f4, " + text, "facts": [CUT]}, R]); check("a blocked line isn't a pin: " + text, bool(got), str(got))
    Q = page.evaluate("""() => { const g = new Chess(); ['f3', 'e5', 'g4'].forEach(m => g.move(m)); const x = {before: g.fen(), me: 'b', played: 'Nc6', best: 'Qh4#', bestPv: ['d8h4'], replyPv: [], next: 'a3'}; g.move('Nc6'); x.after = g.fen(); return x }""")
    for text, line in [("Black could have played Qh4# immediately.", "before Qh4#"), ("After a3, Qh4# ended the game.", "after a3 Qh4#"), ("After 3. a3, 3... Qh4# ended the game.", "after a3 Qh4#"), ("After a3 Qh4# ended the game.", "after a3 Qh4#"), ("After a3, Qh4# was better.", "before Qh4#")]:
        got = page.evaluate("([t, x]) => { const l = Explain.links(t, x, []).at(-1); return l.on + ' ' + (l.moves || []).join(' ') }", [text, Q]); check("line opens the right position: " + text, got == line, got)
    # reviews arriving from the coach. The first three faults here came from an outside retest of 2.2.1
    def phone(feed):
        q = browser.new_context(viewport={"width": 390, "height": 844}).new_page(); q.on("pageerror", lambda e: errors.append(str(e))); q.feed = feed
        q.route("**/ready.json", lambda r: r.fulfill(json=q.feed)); q.route("**/example.json", lambda r: r.fulfill(status=404)); return visit(q)
    def visit(q): q.goto(sys.argv[1], wait_until="domcontentloaded"); q.wait_for_selector("#home:not([hidden]),#over:not([hidden])"); q.wait_for_timeout(300); return q
    saved = lambda q: q.evaluate("JSON.parse(localStorage.getItem('after-the-game-v1')).games"); shows = lambda q, name: q.is_visible("#over") and "against " + name in q.inner_text("#over")
    first = lambda q, name: q.is_visible("#home") and name in q.locator("#recent .card").first.inner_text()      # the game at the top of the main screen
    back = lambda q: (q.evaluate("Object.defineProperty(document, 'hidden', {value: false, configurable: true}); document.dispatchEvent(new Event('visibilitychange'))"), q.wait_for_timeout(500))
    def add(q, pgn): q.evaluate("document.querySelector('#paste').open = true"); q.fill("#pgn", pgn); q.click("#asb"); q.wait_for_selector("#over:not([hidden])", timeout=300000)
    MATE = '[White "%s"]\n[Black "Ben"]\n[Date "%s"]\n[Link "https://example.invalid/%s"]\n[Result "0-1"]\n\n1. f3 e5 2. g4 Nc6 3. a3 Qh4# 0-1'
    q = phone([]); add(q, MATE % ("Anna", "2026.12.22", "22")); q.locator("#over button:has-text('Nc6')").first.click(); q.click("[data-s=d8]"); q.click("[data-s=h4]"); q.wait_for_timeout(600)
    mine = saved(q)[0]; check("a solved puzzle is saved", mine["done"].get("3") == "held", str(mine["done"]))
    def coach(base, name, date, link, version=1): return {**base, "id": base["id"].replace("/22|", f"/{link}|"), "pgn": MATE % (name, date, link), "title": "You won against " + name, "done": {}, "finished": False, "by": "Tess", "whyV": version, "why": {"3": {"text": "Qh4# was already mate.", "facts": []}}}
    anna, ella, zoe = coach(mine, "Anna", "2026.12.22", "22"), coach(mine, "Ella", "2026.12.21", "21"), coach(mine, "Zoe", "2026.12.23", "23")
    q.feed = [anna]; visit(q); now = saved(q); check("the coach's first delivery keeps the solved puzzle", len(now) == 1 and now[0]["by"] == "Tess" and now[0]["done"].get("3") == "held", str(now)[:200])
    q.feed = [{**anna, "whyV": 2, "by": "Una"}]; visit(q); now = saved(q); check("so does a rewrite", now[0]["by"] == "Una" and now[0]["done"].get("3") == "held", str(now)[:200])
    q.feed = [{**anna, "whyV": 3, "id": anna["id"].replace("/22|", "/live/9022|")}]; visit(q); now = saved(q); check("so does the same game with its link written another way", len(now) == 1 and now[0]["whyV"] == 3 and now[0]["done"].get("3") == "held", str([x["id"] for x in now]))
    q.feed = [anna, ella]; visit(q); check("the main screen comes first, and a late older game goes below", [x["title"][-4:] for x in saved(q)] == ["Anna", "Ella"] and first(q, "Anna"), str([x["title"] for x in saved(q)]))
    check("it knows what was found and what is new", "Found it" in q.inner_text("#recent") and q.locator("#recent .new").count() == 1, q.inner_text("#recent"))
    q.click("#recent .game:has-text('Ella')"); check("a game opens from the main screen", shows(q, "Ella")); q.click("#top"); check("and goes back to it, no longer new", q.locator("#recent .new").count() == 0, q.inner_text("#recent"))
    q.locator("#recent .game .tile, #recent .card.game").first.click(); q.click("#over button:has-text('Step through')"); q.feed = [zoe, anna, ella]; back(q); check("a new game doesn't interrupt stepping through", q.is_visible("#play")); q.click("#top"); q.click("#top")
    q.feed = [zoe, anna, ella]; back(q); check("a newer game is at the top when they come back", first(q, "Zoe") and len(saved(q)) == 3)
    r = phone([zoe, anna, ella]); check("a second device shows the same order", [x["title"] for x in saved(r)] == [x["title"] for x in saved(q)] and first(r, "Zoe"))
    add(r, MATE % ("Anna", "2026.12.22", "22")); check("pasting a game the coach has reviewed opens that review", shows(r, "Anna") and len(saved(r)) == 3 and any("Anna" in x["pgn"] and x.get("by") == "Tess" for x in saved(r)), str([(x["title"], x.get("by")) for x in saved(r)]))
    full = [coach(mine, f"P{n:02}", f"2026.11.{n:02}", 100 + n) for n in range(30, 0, -1)]; full += [coach(mine, f"Q{n:02}", f"2026.{n // 28 + 1:02}.{n % 28 + 1:02}", 200 + n) for n in range(69, -1, -1)]; w = phone(full); check("the backlog opens from one button", w.locator("#recent .line").count() == 0); w.click(".more1"); [w.click(".more2") for _ in range(9) if w.locator(".more2").count()]; check("and holds the rest of a hundred games", w.locator("#recent .line").count() == 97, w.locator("#recent .line").count())
    w.click(".find button:has-text('Lost')"); check("it can be narrowed down", w.locator("#recent .line").count() == 0 and "None here" in w.inner_text("#recent")); add(w, MATE % ("Oldie", "2019.01.01", "1")); check("pasting an old game into a full list keeps it", len(saved(w)) == 100 and any("Oldie" in x["pgn"] for x in saved(w)) and shows(w, "Oldie"))
    # the rest of the library, and asking for a review
    lib = [{"n": str(500 + i), "link": f"https://example.invalid/game/{500 + i}", "side": "w", "opp": f"Lib{i}", "elo": "1000", "won": [1, -1, 0][i % 3], "start": f"2026.10.{28 - i % 28:02} 09:00:00", "end": f"2026.10.{28 - i % 28:02} 10:00:{59 - i:02}", "kind": "Rapid"} for i in range(50)]
    lib[0].update(end="2026.12.23 10:00:00", opp="<b>Newest</b>"); hook = "window.sent = []; window.askCoach = async m => { sent.push(m); if (window.busy) throw Error('busy'); return 'I look every two hours.' };"
    def shelf(feed, init, l=lib):
        c = browser.new_context(viewport={"width": 390, "height": 844}); c.add_init_script(init); q = c.new_page(); q.on("pageerror", lambda e: errors.append(str(e))); q.feed, q.lib = feed, l
        q.route("**/ready.json", lambda r: r.fulfill(json=q.feed)); q.route("**/games.json", lambda r: r.fulfill(json=q.lib)); q.route("**/example.json", lambda r: r.fulfill(status=404)); return visit(q)
    twin = {**lib[1], "n": "999", "link": "https://example.invalid/game/999", "opp": "Anna", "start": "", "end": "2026.12.22 10:00:00"}; rec = coach(mine, "Anna", "2026.12.22", "22"); rec["pgn"] = re.sub(r'\[UTCDate[^\n]*\n|\[UTCTime[^\n]*\n', "", rec["pgn"]).replace("[Result", '[UTCDate "2026.12.22"]\n[UTCTime "09:15:00"]\n[Result', 1)
    q = shelf([rec], hook, [{**twin, "start": "2026.12.22 09:15:00", "side": rec["side"]}, *lib]); top = q.locator("#recent > .card")
    check("a review leads, then the newest games without one", first(q, "Anna") and "<b>Newest</b>" in top.nth(1).inner_text() and q.inner_text(".more1") == "Explore 48 more games", q.inner_text("#recent"))
    q.locator("#recent > .wait .ask").first.click(); q.wait_for_timeout(200); check("one tap asks the coach, once, with the game's number and nothing about the player", q.evaluate("sent") == [{"schema": "after-the-game request 1", "games": ["500"], "text": "Please review this game for After the game, against <b>Newest</b>: https://example.invalid/game/500"}], q.evaluate("sent")); check("it says what happens next", "I look every two hours." in top.nth(1).inner_text() and top.nth(1).locator("button").count() == 0, top.nth(1).inner_text())
    q.evaluate("window.busy = true"); q.click(".more1"); q.locator(".line .ask").first.click(); q.wait_for_timeout(200); check("a request that fails says so and can be tried again", "didn’t reach" in q.inner_text(".old") and "Try again" in q.inner_text(".old") and len(json.loads(q.evaluate("localStorage.getItem('after-the-game-v1')"))["asked"]) == 1, q.inner_text(".old")[:300])
    check("the backlog comes thirty at a time", q.locator("#recent .line").count() == 30); q.click(".more2"); check("and then the rest", q.locator("#recent .line").count() == 48 and q.locator(".more2").count() == 0, q.locator("#recent .line").count()); q.reload(); q.wait_for_selector("#recent .card"); check("a request is remembered", "Your coach is on it" in q.inner_text("#recent"), q.inner_text("#recent"))
    late = coach(mine, "Lib40", "2025.01.01", "40"); late["pgn"] = re.sub(r'\[Link "[^"]*"', '[Link "https://example.invalid/game/540"', late["pgn"]); late["id"] = "https://example.invalid/game/540|b|x"; q.click(".more1"); q.evaluate("window.busy = false"); q.click(".more2"); q.locator(".line:has-text('Lib40') .ask").click(); q.wait_for_timeout(200)
    q.feed = [rec, late]; back(q); check("a review they asked for comes straight below the newest, however old the game", "Lib40" in top.nth(1).inner_text() and "New" in top.nth(1).inner_text(), q.inner_text("#recent")[:600]); q.locator("#recent .game:has-text('Lib40')").click(); check("and opens", shows(q, "Lib40")); q.click("#top"); check("then takes its place by date", "Lib40" not in top.nth(1).inner_text(), q.inner_text("#recent")[:400])
    q = shelf([], "0"); check("with no reviews yet, the library is there to pick from", "Pick a game below" in q.inner_text("#recent") and q.locator("#recent .line").count() == 30 and not q.evaluate("document.querySelector('#paste').open"), q.inner_text("#recent")[:300])
    q.context.grant_permissions(["clipboard-read", "clipboard-write"]); q.locator(".line .ask").nth(0).click(); q.locator(".line .ask").nth(1).click(); q.click(".request .main"); q.wait_for_timeout(200)
    check("where the host can't carry a request, the page writes the message", q.evaluate("navigator.clipboard.readText()") == "Please review these games for After the game:\nhttps://example.invalid/game/500\nhttps://example.invalid/game/528" and "paste the message" in q.inner_text("#recent"), q.inner_text("#recent")[:400])
    claude = "window.kept = {}; window.claude = {use: async n => { await new Promise(r => setTimeout(r, 1500)); return n === 'user' ? {id: async () => 'u1'} : n === 'db' ? {doc: p => ({set: async v => { kept[p] = v }})} : null }};"
    q = shelf([rec], claude); q.locator("#recent > .wait .ask").first.click(); q.wait_for_timeout(2500); got = q.evaluate("kept"); check("on a Claude page the request is saved where Claude can read it, even from an early tap", list(got) == ["data/users/u1/lists/requests/500"] and got["data/users/u1/lists/requests/500"]["link"] == lib[0]["link"] and "Saved for Claude" in q.inner_text("#recent") and q.locator(".request").count() == 0, (got, q.inner_text("#recent")[:300]))
    # a page that can ask Claude makes the review itself
    think = "window.claude = {use: async n => n !== 'sample' ? null : {json: async (p, o) => { await new Promise(r => setTimeout(r, 300)); window.asks = (window.asks || 0) + 1; return {title: 'You finished it off', story: 'You won this one with a mate.', lesson: 'Look at every check first.', moments: {}} }}};"
    q = shelf([rec], think, [{**lib[0], "n": "777", "side": "b", "opp": "Cara", "m": 1}, *lib[1:]]); moves = {"777": re.sub(r'\[Link[^\n]*', '[Link "https://example.invalid/game/777"]', coach(mine, "Cara", "2026.12.23", "23")["pgn"])}; q.route("**/library.json", lambda r: r.fulfill(json=moves)); q.wait_for_timeout(500)
    now = q.locator("#recent > .wait .ask").first; check("where the page can ask Claude, the button makes the review", now.inner_text() == "Review it now", now.inner_text()); now.click(); q.wait_for_selector("#over:not([hidden])", timeout=180000); q.wait_for_function("() => !document.querySelector('#over').innerText.includes('is reading') && document.querySelector('#over h2').innerText.includes('finished it off')", timeout=90000)
    check("with a title and a story, and nobody to wait for", "Cara" in q.inner_text("#over") and "coach’s story" in q.inner_text("#over"), q.inner_text("#over")[:400]); q.click("#top"); check("then it is in the list as a review", "You finished it off" in q.inner_text("#recent") and not q.locator(".wait:has-text('Cara')").count(), q.inner_text("#recent")[:400])
    q = shelf([rec], "0", {"not": "a list"}); check("a broken games.json does no harm", first(q, "Anna") and q.locator(".more1").count() == 0, q.inner_text("#recent")[:200])
    # games copied without a link (from an outside retest of 2.2.2)
    BARE = lambda name, date, moves="1. f3 e5 2. g4 Nc6 3. a3 Qh4# 0-1", more="": f'[White "{name}"]\n[Black "Ben"]\n[Date "{date}"]\n{more}[Result "*"]\n\n{moves}'
    v = phone([]); add(v, BARE("Anna", "2026.12.22")); v.locator("#over button:has-text('Nc6')").first.click(); v.click("[data-s=d8]"); v.click("[data-s=h4]"); v.wait_for_timeout(600)
    v.click("#top"); v.wait_for_selector("#over:not([hidden])"); v.click("#top"); add(v, BARE("Ella", "2026.12.23")); got = {x["title"][-4:]: x["done"] for x in saved(v)}; check("two games without links stay two games", got.get("Anna") == {"3": "held"} and got.get("Ella") == {}, str(got))
    v.click("#top"); add(v, BARE("Anna", "2026.12.22")); check("pasting one of them again finds it, with its progress", len(saved(v)) == 2 and any("Anna" in x["pgn"] and x["done"].get("3") == "held" for x in saved(v)), str([x["done"] for x in saved(v)]))
    LONG = "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. c3 Nf6 5. d3 d6 6. O-O O-O 7. Re1 a6 8. Bb3 Ba7 "
    twins = [BARE("Anna", "2026.12.24", LONG + end) for end in ("9. h3 h6 *", "9. a4 h6 *")]; v.click("#top"); add(v, twins[0]); v.click("#top"); add(v, twins[1]); check("games that differ only after move 8 stay two games", len(saved(v)) == 4 and len({x["id"] for x in saved(v)}) == 4)
    # the best move can be seen from any move of the player's, not only from mistakes
    PIN = '[White "Ann"]\n[Black "Ben"]\n[Result "1-0"]\n\n1. e4 c5 2. Nf3 d5 3. exd5 Qxd5 4. Nc3 Qd8 5. d4 cxd4 6. Nxd4 Nc6 7. Bb5 %s 8. O-O e6 1-0'
    z = phone([]); add(z, PIN % "Bd7"); z.click("button:has-text('Step through')"); wrong, shown, fine_ones = [], 0, 0
    for _ in range(40):
        if z.inner_text("#next") == "Skip puzzle": z.wait_for_timeout(430)
        z.click("#next"); head, said, buttons = z.inner_text("#say h2"), z.inner_text("#say"), z.inner_text("#acts")
        if re.match(r"\d+\.\.\. ", head) and z.inner_text("#next") != "Skip puzzle":
            has = bool(re.search("Show (best move|the mate)", buttons)); fine_ones += not has
            if not has and "best" not in said and "only" not in said: wrong.append(head)
            if has and ":" not in head:
                shown += 1; z.click("#acts button:has-text('Show best move')"); text = z.inner_text("#say"); name = head.split(" ")[1]
                if not text.startswith("Best was ") or name not in text or z.inner_text("#next") != "Back to " + name or z.evaluate("document.querySelector('#board').getBoundingClientRect().top") < 0: wrong.append(text)
                z.click("#next"); z.inner_text("#say h2") == head or wrong.append("came back to " + z.inner_text("#say h2"))
        if "Bd7" in head and "threat" in head: check("a saved pinned piece is called that, not a stopped pin", "Your pinned knight saved" in said and "pin stopped" not in said, said)
        if z.inner_text("#next") == "Finish": break
    check(f"Show best move is there unless the move was best", not wrong and shown + fine_ones > 3, str(wrong)[:400])
    # pawn scores, signed as on Chess.com
    for side, button in (("White", "#asw"), ("Black", "#asb")):
        f = phone([]); f.evaluate("document.querySelector('#paste').open = true"); f.fill("#pgn", PIN % "Qc7"); f.click(button); f.wait_for_selector("#over:not([hidden])", timeout=300000); f.click("button:has-text('Step through')"); pairs, off = set(), []
        for _ in range(60):
            pairs |= set(re.findall(r"(\d+)% \((0\.0|[+−]\d\.\d)\)", f.inner_text("#say") + (f.get_attribute(".dial", "aria-label") if f.locator(".dial").count() else "")))
            if f.inner_text("#next") == "Finish": break
            f.wait_for_timeout(430 if f.inner_text("#next") == "Skip puzzle" else 0); f.click("#next")
        for win, score in pairs:
            white = int(win) if side == "White" else 100 - int(win); true = -math.log(100 / white - 1) / .368208; shown = float(score.replace("−", "-"))
            if abs(shown - true) > .25: off.append((win, score, round(true, 1)))
        check(f"every pawn score has Chess.com's sign and matches its win chance, as {side}", len(pairs) > 5 and not off, (len(pairs), off))
    # the numbers in the title row, and what Play on says about a move
    m = phone([]); add(m, PIN % "Qc7"); m.click("button:has-text('Step through')")
    while "Qc7" not in m.inner_text("#say h2"): m.wait_for_timeout(430 if m.inner_text("#next") == "Skip puzzle" else 0); m.click("#next")
    said = m.get_attribute(".dial", "aria-label"); shown = m.inner_text(".dial"); check("the title row has the win chance, the shift and the pawn score", re.search(r"^\d+%\s*▼\d+\s+[+−]\d\.\d$", shown) and "Your win chance" not in m.inner_text("#say"), shown)
    two = [int(x) for x in re.findall(r"(\d+)% \(", said)]; check("the shift is the difference between the two win chances", len(two) == 2 and f"▼{two[0] - two[1]}" in shown, said + shown)
    m.click(".dial"); check("tapping it says the same in words", m.inner_text(".said") == said); m.click(".dial"); check("and tapping again closes it", m.locator(".said").count() == 0)
    m.click("#acts button:has-text('Play on from here')")
    def ready(): return [m.wait_for_timeout(100) for _ in range(150) if m.locator("#acts button:has-text('Take back')").count() == 0]
    ready(); m.wait_for_timeout(1700); m.click("#acts button:has-text('Show best move')"); m.wait_for_timeout(300); x1, y1, x2, y2 = m.evaluate("(l => ['x1','y1','x2','y2'].map(k => Math.floor(l.getAttribute(k))))(document.querySelector('#arrow line'))"); at = lambda x, y: "hgfedcba"[x] + str(y + 1)
    m.click(f"[data-s={at(x1, y1)}]"); m.click(f"[data-s={at(x2, y2)}]"); ready(); check("Play on: the best move is called that, and gets no arrow", "was the best move" in m.inner_text("#say") and "▼" not in m.inner_text(".dial"), m.inner_text("#say"))
    m.click("#acts button:has-text('Take back')"); ready(); m.wait_for_timeout(300); own = m.evaluate("[...document.querySelectorAll('#board button')].filter(e => /black pawn/.test(e.ariaLabel)).map(e => e.dataset.s)"); m.click(f"[data-s={own[-1]}]"); to = m.evaluate("[...document.querySelectorAll('#board .to')].map(e => e.dataset.s)")
    if to: m.click(f"[data-s={to[0]}]"); ready(); text = m.inner_text("#say"); check("Play on: any other move is compared with the best", re.search("best move|slightly better|was better|Better was|You had mate|quicker", text) and "little or nothing" not in text, text)
    # the hint is about the mistake, not about what happens to be on the board: here taking the free bishop loses to a fork
    BAIT = '[White "Ann"]\n[Black "Ben"]\n[Result "1-0"]\n[SetUp "1"]\n[FEN "rn1k3r/pb1pb1pp/1p3n2/6B1/P7/2Q2N2/1PP2PqP/1KR4R w - - 0 14"]\n\n14. Ne5 Qxg5 15. Nf7+ Ke8 16. Nxg5 1-0'
    y = phone([]); add(y, BAIT); y.locator("#over button:has-text('Qxg5')").first.click(); y.wait_for_timeout(200); before = y.inner_text("#say"); y.click("#acts button:has-text('Hint')"); first = y.inner_text(".hint")
    check("Black's good position has a minus, as on Chess.com", re.search(r"from 8\d% \(−\d\.\d\) to \d+%", before), before)
    check("the first hint names the fork that is coming", "Nf7+" in first and "forks" in first and "npro" not in first and "Nf7" not in before, first); check("and draws it", y.locator("#arrow line").count() == 2)
    y.click("#acts button:has-text('Which piece?')"); marked = y.evaluate("[...document.querySelectorAll('#board .mark')].map(e => e.dataset.s)"); check("the second marks one piece and says which", len(marked) == 1 and ("on " + marked[0]) in y.inner_text(".hint"), y.inner_text(".hint"))
    y.click(f"[data-s={marked[0]}]"); check("a move can still be tried after a hint", y.locator("#board .to").count() > 0)
    # a blunder comes with its reason, and a tactic it allowed is named again when it is played: in the label, the words and the list of good moves
    def walk(pgn, button):
        k = phone([]); k.evaluate("document.querySelector('#paste').open = true"); k.fill("#pgn", pgn); k.click(button); k.wait_for_selector("#over:not([hidden])", timeout=300000); well = k.inner_text("#over"); k.click("button:has-text('Step through')"); seen = {}
        for _ in range(60):
            if k.locator("#say h2").count(): seen.setdefault(k.inner_text("#say h2").split(":")[0], []).append(k.inner_text("#say"))
            if k.inner_text("#next") == "Finish": break
            k.wait_for_timeout(430 if k.inner_text("#next") == "Skip puzzle" else 0); k.click("#next")
        return k, well, {m: " ".join(x) for m, x in seen.items()}
    k, well, seen = walk('[White "Ann"]\n[Black "Ben"]\n[Result "1-0"]\n\n1. Nc3 Nc6 2. e4 e5 3. Nf3 Bc5 4. Nxe5 Qg5 5. d4 Qe7 6. Nxc6 dxc6 7. dxc5 Qxc5 1-0', "#asw"); d4 = seen.get("5. d4", "")
    check("punishing a blunder with a tactic is listed as done well", "\n5. d4\n" in well.split("Tactics\n")[0], well[:1500])
    check("a discovered attack that was allowed is called played when it is played", "threat handled" not in d4 and "Discovered attack played" in d4 and "uncovers an attack on their queen" in d4, d4)
    k, well, seen = walk('[White "Ann"]\n[Black "Ben"]\n[Result "0-1"]\n[SetUp "1"]\n[FEN "r2kq1nr/1pp3pp/p2p4/2b1nb2/8/2NP4/PPP1B1PP/R1BKQ1NR w - - 0 8"]\n\n8. g4 Nxg4 9. Qh4+ N8f6 10. Bd2 Nf2+ 11. Kc1 Nxh1 0-1', "#asb"); g4 = seen.get("8. g4", "") + seen.get("8... Nxg4", "")
    check("a blunder that only loses a pawn says why", "knight and bishop attack it, and only their bishop protects it" in g4, g4)
    check("a move is listed as able to be taken only if that is a good deal", k.evaluate("""() => { const at = (fen, sq, mine) => taking(new Chess(fen), Tactics.idx(sq), mine);
        return [at("r2kq2r/1pp3pp/p2p1n2/2b2b2/7Q/2NP4/PPPBBn1P/R2K2NR w - - 0 11", "f2", true), at("r2kq2r/1pp3pp/p2p1n2/5b2/7Q/2NP4/PPPBBn1P/R2K2NR w - - 0 11", "f2", true)].join("|") }""") == " Their queen can’t safely take the knight, because your bishop on c5 protects it.| But their queen can take the knight.")
    check("coach text that gives no reason is turned away", k.evaluate("""f => ["Their pin did not matter, because this rook was the one doing the work.", "Ra1 keeps the full advantage."].every(t => !Coach.accept({moments: {"1": t}}, f).moments["1"]) && !Coach.accept({moments: {}}, f).dropped.some(d => /moment/.test(d))""", FACTS))
    check("no page errors", not errors, str(errors))
print(f"{passed + len(bad)} checks, {len(bad)} failed. {opened} lines in the text were opened, one check each, and that number varies a little with the engine's line."); sys.exit(bool(bad))
