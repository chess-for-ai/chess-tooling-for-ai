/* Why was it a mistake? An AI works that out. Stockfish and the board check it.
   1. Stockfish gives the best line, the best reply, and the other moves that were fine.
   2. The AI reasons about them. It can call two tools: ask Stockfish about any line, and look at any square.
   3. It returns the text plus the facts the text rests on, in a form code can check.
   4. Anything untrue goes back to it once, with what is actually true. If it is still wrong, it isn't shown.
   Nothing here is tied to one AI: run() takes any function that turns messages and tools into the JSON described in rules(). */
const Explain = (() => {
  const T = typeof Tactics === 'undefined' ? require('./tactics.js') : Tactics, C = typeof Coach === 'undefined' ? require('./coach.js') : Coach;
  const PIECE = {p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen', k: 'king'}, other = c => c === 'w' ? 'b' : 'w', bare = s => String(s).replace(/[+#!?]/g, '');
  const square = s => typeof s === 'string' && /^[a-h][1-8]$/.test(s);
  const san = (fen, u) => { const g = new Chess(fen), m = g.move(T.uci(u)); return m ? m.san : null; };
  function line(fen, pv, n = 8) {                                  /* a line in words a model can't misread: every capture and check spelled out */
    const g = new Chess(fen), o = [];
    for (const u of (pv || []).slice(0, n)) { const f = g.fen().split(' '), m = g.move(T.uci(u)); if (!m) break; o.push((f[1] === 'w' ? f[5] + '. ' : f[5] + '... ') + m.san + (m.captured ? ' (takes a ' + PIECE[m.captured] + ')' : '')); }
    return o.join(', ');
  }
  /* play moves from the position before the mistake, or after it */
  function reach(x, on, moves) {
    if (on !== 'before' && on !== 'after') return {error: '"on" must be "before" or "after"'};
    const g = new Chess(on === 'before' ? x.before : x.after); let last = null, prev = null;
    if (on === 'after' && !(moves || []).length) { const h = new Chess(x.before); last = h.move(bare(x.played)); prev = last && h.fen() === x.after ? x.before : null; if (!prev) last = null; }      /* straight after the played move, that is the last move */
    for (const s of moves || []) { prev = g.fen(); last = g.move(String(s), {sloppy: false}) || g.move(bare(s)); if (!last) return {error: s + ' is not legal there. It is ' + (g.turn() === x.me ? 'the player' : 'the opponent') + ' to move. Legal moves: ' + g.moves().join(' ')}; }
    return {g, last, prev, fen: g.fen()};
  }
  const kingOf = (b, c) => b.indexOf(c === 'w' ? 'K' : 'k');
  function pinned(b, i) { const p = b[i]; if (!p || T.type(p) === 'k') return false; const c = T.col(p), k = kingOf(b, c), d = [...b]; d[i] = null; const was = T.attackers(b, other(c), k).length; return T.attackers(d, other(c), k).length > was; }
  /* one fact -> null if true, or what is wrong with it */
  function test(x, c) {
    const r = reach(x, c.on, c.moves); if (r.error) return r.error; const b = T.board(r.fen), I = T.idx, who = i => b[i] ? (T.col(b[i]) === x.me ? 'the player’s ' : 'the opponent’s ') + PIECE[T.type(b[i])] : 'nothing';
    const need = (...k) => k.find(q => !square(c[q])); let m;
    switch (c.is) {
      case 'attacks': if ((m = need('from', 'to'))) return m + ' must be a square'; if (!b[I(c.from)]) return c.from + ' is empty';
        return T.attacks(b, I(c.from)).includes(I(c.to)) ? null : 'the piece on ' + c.from + ' (' + who(I(c.from)) + ') does not attack or guard ' + c.to;
      case 'count': { if ((m = need('square'))) return m + ' must be a square'; const s = c.side === 'you' ? x.me : c.side === 'them' ? other(x.me) : null; if (!s) return 'side must be "you" or "them"';
        const l = T.attackers(b, s, I(c.square)); return l.length === c.n ? null : (c.side === 'you' ? 'the player has ' : 'the opponent has ') + l.length + ' pieces aimed at ' + c.square + (l.length ? ': ' + l.map(i => PIECE[T.type(b[i])] + ' on ' + T.name(i)).join(', ') : ''); }
      case 'takes': return r.last && r.last.captured && PIECE[r.last.captured] === c.piece ? null : 'the last move ' + (r.last && r.last.captured ? 'takes a ' + PIECE[r.last.captured] : 'takes nothing');
      case 'net': { const v = T.material(b, x.me) - T.material(T.board(x.before), x.me); return v === c.points ? null : 'the player’s material changes by ' + v + ', counted from before the mistake'; }
      case 'check': return r.g.in_check() ? null : 'that is not check';
      case 'mate': return r.g.in_checkmate() ? null : 'that is not checkmate';
      case 'pinned': case 'not pinned': { if ((m = need('square'))) return m + ' must be a square'; const p = pinned(b, I(c.square)); return p === (c.is === 'pinned') ? null : c.square + (p ? ' is' : ' is not') + ' pinned to the king'; }
      case 'behind': { if ((m = need('from', 'to', 'through'))) return m + ' must be a square'; const d = [...b]; if (!b[I(c.through)]) return c.through + ' is empty'; d[I(c.through)] = null;
        return T.attacks(d, I(c.from)).includes(I(c.to)) && !T.attacks(b, I(c.from)).includes(I(c.to)) ? null : 'the piece on ' + c.from + ' would not hit ' + c.to + ' if ' + c.through + ' were empty'; }
    }
    /* the motifs, by their usual definitions */
    const V = T.V, ty = i => T.type(b[i]), co = i => T.col(b[i]), name = i => who(i) + ' on ' + T.name(i), guards = i => T.attackers(b, co(i), i), hits = i => T.attackers(b, other(co(i)), i);
    const ray = (...k) => { const m = need(...k); if (m) return m + ' must be a square'; const [f, t, back] = k.map(q => I(c[q])); if (!b[f] || !b[t] || !b[back]) return 'one of those squares is empty'; const d = [...b]; d[t] = null;
      return T.attacks(b, f).includes(t) && T.attacks(d, f).includes(back) && !T.attacks(b, f).includes(back) ? null : 'the piece on ' + c[k[0]] + ' does not attack ' + c[k[1]] + ' with ' + c[k[2]] + ' behind it'; };
    switch (c.is) {
      case 'fork': { if ((m = need('from'))) return 'from must be a square'; const f = I(c.from), l = Array.isArray(c.targets) ? c.targets : []; if (l.length < 2 || !l.every(square)) return 'targets must be two or more squares'; if (!b[f]) return c.from + ' is empty';
        for (const q of l.map(I)) { if (!b[q] || co(q) === co(f)) return T.name(q) + ' is not an enemy piece'; if (!T.attacks(b, f).includes(q)) return 'the piece on ' + c.from + ' does not attack ' + T.name(q);
          if (ty(q) !== 'k' && V[ty(q)] <= V[ty(f)] && guards(q).length) return '' + name(q) + ' is guarded and worth no more than the attacker, so it is not really threatened'; } return null; }
      case 'pin': { const e = ray('from', 'front', 'back'); if (e) return e; const [f, t, k] = [I(c.from), I(c.front), I(c.back)]; return co(t) !== co(f) && co(k) === co(t) && (ty(k) === 'k' || V[ty(k)] > V[ty(t)]) ? null : 'that is not a pin: the piece behind must belong to the same side as the one in front, and be worth more'; }
      case 'skewer': { const e = ray('from', 'front', 'back'); if (e) return e; const [f, t, k] = [I(c.from), I(c.front), I(c.back)]; return co(t) !== co(f) && co(k) === co(t) && (ty(t) === 'k' || V[ty(t)] >= V[ty(k)]) ? null : 'that is not a skewer: the piece in front must be worth at least as much as the one behind'; }
      case 'discovered': { if ((m = need('from', 'to'))) return m + ' must be a square'; const f = I(c.from), t = I(c.to); if (!b[f] || !b[t] || co(f) === co(t)) return 'that needs a piece on from and an enemy piece on to'; if (!r.last) return 'moves must end with the move that uncovers the attack';
        const P = T.board(r.prev); return T.attacks(b, f).includes(t) && r.last.from !== c.from && P[f] === b[f] && !T.attacks(P, f).includes(t) ? null : 'the last move did not uncover an attack from ' + c.from + ' on ' + c.to; }
      case 'hanging': { if ((m = need('square'))) return 'square must be a square'; const q = I(c.square); if (!b[q]) return c.square + ' is empty'; return !hits(q).length ? 'nothing attacks ' + name(q) : guards(q).length ? '' + name(q) + ' is guarded by ' + guards(q).map(T.name).join(', ') : null; }
      case 'trapped': { if ((m = need('square'))) return 'square must be a square'; return T.present(b).some(z => z.kind === 'trapped' && z.front === I(c.square)) ? null : 'the piece on ' + c.square + ' is not attacked, or it has a safe square to go to'; }
      case 'overloaded': { if ((m = need('square'))) return 'square must be a square'; const q = I(c.square), l = Array.isArray(c.guards) ? c.guards : []; if (!b[q] || l.length < 2 || !l.every(square)) return 'it needs a piece on square, and two or more squares in guards';
        for (const g of l.map(I)) if (!T.attacks(b, q).includes(g) || T.attackers(b, co(q), g).length !== 1 || !T.attackers(b, other(co(q)), g).length) return '' + name(q) + ' is not the only guard of ' + T.name(g) + ', or nothing attacks ' + T.name(g); return null; }
      case 'removes defender': { if ((m = need('square'))) return 'square must be a square'; if (!r.last || !r.last.captured) return 'the last move takes nothing'; const P = T.board(r.prev), at = I(r.last.to); return T.attacks(P, at).includes(I(c.square)) ? null : 'the piece it takes on ' + r.last.to + ' was not guarding ' + c.square; }
      case 'double check': return r.g.in_check() && T.attackers(b, other(r.g.turn()), kingOf(b, r.g.turn())).length > 1 ? null : 'that is not double check';
      case 'back rank': { const t = r.g.turn(), k = kingOf(b, t), row = t === 'w' ? 0 : 7; return r.g.in_checkmate() && Math.floor(k / 8) === row && T.attackers(b, other(t), k).some(q => Math.floor(q / 8) === row && 'rq'.includes(ty(q))) ? null : 'that is not mate along the back rank'; }
      case 'promotes': return r.last && r.last.promotion ? null : 'the last move does not promote a pawn';
    }
    return 'unknown kind of fact: ' + c.is;
  }
  function rules() {
    return `You are a kind, direct chess coach. Explain one mistake to the player who made it, so they can avoid it next time. They are a club beginner. The engine has already chosen and scored the moves. Never suggest a move of your own: work out WHY its move is best.

How to work:
1. Look at the best line and the best reply. Ask what the played move allowed, what it stopped doing, or what it missed.
2. Use the tools. Don't trust your own reading of the board: check who attacks and guards a square, and ask "what if".
3. Ask whether the danger was already there before the move. If it was, the played move didn't cause it: say why that move didn't deal with it, and how the best move does.
4. Look at the other moves that were fine. If one of them has the problem you are about to describe, that isn't the reason. Keep looking.

The text: 2 or 3 short sentences, at most 55 words. Give the cause first, then why the best move is best. Say "you", "your", "they", "their". Name pieces and squares.
- Call Stockfish's move "best" and say why it is best. Never write "Stockfish", "engine" or "computer".
- If there is a chess motif, use its proper name, and let the rest of the sentence show what it means: "Nd5+ forks your king and rook", "the knight is pinned to your king", "Rh5+ is a skewer: when the king moves, the rook behind it falls". Motifs: fork, pin, skewer, discovered attack or check, double check, hanging piece, trapped piece, removing the defender, overloaded piece, back-rank mate, promotion, and also deflection, decoy, in-between move, interference and clearance. Only name one that really happens in the line. If there isn't one, don't invent one. "motifsFoundInTheseLines" lists motifs that were found and checked on the board, ready to copy into your facts. Some will be beside the point and it can miss some: go through it, and name the one that is the reason the move works.
- When a short line shows the point, write it as moves in a row: "after Rxe7 Kxe7 Re1+". The player can tap it and step through it on the board, so the moves must be legal in that order.
- No percentages, and nothing about what the player saw, felt or thought. Avoid vague words such as "tempo" and "initiative". If the honest answer is that the difference is small, say so.

"facts" lists every fact the text rests on. Code checks each one, and one false fact means the text is not shown. Each has "on" ("before" = the position before the mistake, "after" = straight after it), "moves" (moves played from there, may be empty) and "is":
{"on":"after","moves":["Bc4"],"is":"attacks","from":"c4","to":"f7"}  (also for guarding a square)
{"on":"before","moves":[],"is":"count","side":"them","square":"d7","n":0}  (how many pieces that side has aimed at a square; "nothing guards it" needs this with 0)
{"on":"before","moves":["Bxb5"],"is":"takes","piece":"pawn"}  (what the last move takes)
{"on":"after","moves":["Rxf2","Rxf2","Kxf2"],"is":"net","points":-2}  (player's material since before the mistake: pawn 1, knight and bishop 3, rook 5, queen 9)
{"on":"after","moves":["Qxh7#"],"is":"mate"}   and "is":"check"
{"on":"before","moves":[],"is":"pinned","square":"e5"}   and "is":"not pinned"  (to the king)
{"on":"after","moves":[],"is":"behind","from":"e1","to":"e5","through":"e4"}  (the piece on "from" would hit "to" if "through" were empty)
Motifs, each needed if the text names it:
{"on":"after","moves":["Nd5+"],"is":"fork","from":"d5","targets":["f6","e3"]}
{"on":"after","moves":["Re1"],"is":"pin","from":"e1","front":"e3","back":"e6"}   and "is":"skewer" with the same fields
{"on":"after","moves":["Nc7+"],"is":"discovered","from":"e1","to":"e8"}  (the last move uncovers the attack from "from")
{"on":"before","moves":[],"is":"hanging","square":"d7"}  (attacked, and nothing guards it)   and "is":"trapped"  (attacked, with no safe square)
{"on":"before","moves":[],"is":"overloaded","square":"d8","guards":["d5","h4"]}  (the only guard of both, and both are attacked)
{"on":"before","moves":["Bxc6"],"is":"removes defender","square":"d4"}  (what the last move takes was guarding that square)
{"on":"after","moves":["Rd1#"],"is":"back rank"}   and "is":"double check", "is":"promotes"
Include at least one fact with "on":"after" that shows what the played move allows, unless the point is only what was missed.

Answer with JSON only: {"text":"...","facts":[...]}`;
  }
  /* The motifs in the best line and in the reply to the played move: two moves for the side that starts, each one tested like any other fact. It says what is there, not which one matters. */
  function motifs(x) {
    const out = [], add = f => { if (!test(x, f) && !out.some(o => JSON.stringify(o) === JSON.stringify(f))) out.push(f); }, V = T.V;
    for (const [on, pv] of [['before', x.bestPv], ['after', x.replyPv]]) {
      const g = new Chess(on === 'before' ? x.before : x.after), moves = [];
      (pv || []).slice(0, 5).forEach((u, k) => {
        const A = T.board(g.fen()), m = g.move(T.uci(u)); if (!m) return; const was = [...moves]; moves.push(m.san); if (k % 2) return;
        const b = T.board(g.fen()), at = T.idx(m.to), foe = other(m.color), N = T.name, f = (is, more, l = moves) => add({on, moves: [...l], is, ...more}), all = [...Array(64).keys()].filter(i => b[i] && T.col(b[i]) === foe);
        if (m.captured && A[at]) f('hanging', {square: m.to}, was);
        if (!k) for (let q = 0; q < 64; q++) if (pinned(A, q)) { const c = T.col(A[q]), kg = kingOf(A, c), by = [...Array(64).keys()].find(i => A[i] && T.col(A[i]) !== c && !test(x, {on, moves: was, is: 'pin', from: N(i), front: N(q), back: N(kg)})); if (by !== undefined) f('pin', {from: N(by), front: N(q), back: N(kg)}, was); }      /* pieces that were pinned already: they may not be able to take back */
        const hit = all.filter(i => !test(x, {on, moves, is: 'fork', from: m.to, targets: [N(i), N(i)]})), big = hit.filter(i => T.type(b[i]) !== 'p'); if (big.length > 1 || (big.length && hit.length > 1)) f('fork', {from: m.to, targets: hit.map(N)});
        for (const i of all) for (const j of all) if (i !== j) { f('pin', {from: m.to, front: N(i), back: N(j)}); if (T.type(b[j]) !== 'p') f('skewer', {from: m.to, front: N(i), back: N(j)}); }
        for (let q = 0; q < 64; q++) if (b[q] && q !== at && T.col(b[q]) === m.color) for (const i of all) if (T.type(b[i]) === 'k' || V[T.type(b[i])] > V[T.type(b[q])] || !T.attackers(b, foe, i).length) f('discovered', {from: N(q), to: N(i)});
        if (m.captured && A[at]) for (const i of all) if (i !== at && T.type(b[i]) !== 'k' && T.attackers(b, m.color, i).length && !T.attackers(b, foe, i).length) f('removes defender', {square: N(i)});
        for (const i of all) if (!'pk'.includes(T.type(b[i]))) f('trapped', {square: N(i)});
        f('double check'); f('back rank'); f('promotes'); f('mate');
      });
    }
    return out.slice(0, 24);
  }
  function brief(x) {
    const b = T.board(x.after), A = T.board(x.before), list = (B, c) => B.map((p, i) => p && T.col(p) === c ? (T.type(p) === 'p' ? '' : p.toUpperCase()) + T.name(i) : 0).filter(Boolean).join(' ');
    return JSON.stringify({player: x.me === 'w' ? 'White' : 'Black', positionBefore: x.before, yourPieces: list(A, x.me), theirPieces: list(A, other(x.me)), theirLastMove: x.prev || null, played: x.played, bestMove: x.best, playerWinChance: {before: Math.round(x.wBefore), after: Math.round(x.wAfter)},
      bestLine: line(x.before, x.bestPv), whatHappensAfterThePlayedMove: line(x.after, x.replyPv), whatTheOpponentActuallyPlayed: x.next || null, otherMovesThatWereFine: x.fine.map(f => f.san + ' (costs ' + Math.round(f.cost) + ')'),
      motifsFoundInTheseLines: motifs(x).map(f => JSON.stringify(f)),
      piecesUnderAttackAfterThePlayedMove: b.map((p, i) => { if (!p || T.type(p) === 'k') return 0; const by = T.attackers(b, other(T.col(p)), i); return by.length ? (T.col(p) === x.me ? 'your ' : 'their ') + PIECE[T.type(p)] + ' on ' + T.name(i) + ': attacked by ' + by.map(T.name).join(', ') + '; guarded by ' + (T.attackers(b, T.col(p), i).map(T.name).join(', ') || 'nothing') : 0; }).filter(Boolean)}, null, 1);
  }
  /* Finds the moves in a text and works out which line each belongs to, so the page can play it. A run such as "Rxe7 Kxe7 Re1+" is one line. "Re1 pins it" on its own is found in the facts, which say what comes before it.
     -> [{start, end, on, moves, first}]. first: how many of the moves only lead up to the part that was written */
  const MOVE = /(\d+)(?:\.(\.\.)?|(…))\s*(?=[a-hKQRBNO])|(?<![\w-])(?:O-O(?:-O)?|[KQRBN][a-h]?[1-8]?x?[a-h][1-8]|[a-h]x[a-h][1-8](?:=[QRBN])?|[a-h][1-8](?:=[QRBN])?)[+#]?(?![\w])/g;
  const OTHER = /\b(?:instead|best|better|rather|or|could have|should have|would have)\b/i;
  function links(text, x, facts = []) {
    const runs = [], out = []; let num = null;
    for (const t of String(text).matchAll(MOVE)) {
      if (t[1]) { num = {n: +t[1], c: t[2] || t[3] ? 'b' : 'w', at: t.index}; continue; }
      const start = num && /^\s*$/.test(text.slice(num.at, t.index).replace(/^\d+(?:\.(?:\.\.)?|…)/, '')) ? num.at : t.index, prev = runs[runs.length - 1], glued = prev && /^\s+$/.test(text.slice(prev.end, start));
      if (glued) { prev.san.push(bare(t[0])); prev.raw.push(t[0]); prev.end = t.index + t[0].length; } else runs.push({start, end: t.index + t[0].length, san: [bare(t[0])], raw: [t[0]], num: start < t.index ? num : null}); num = null;
    }
    const play = (on, moves) => { const g = new Chess(on === 'before' ? x.before : x.after), o = []; for (const s of moves) { const m = g.move(s) || g.move(bare(s)); if (!m) return null; o.push(m.san); } return o; };
    const sans = (on, pv) => { const g = new Chess(on === 'before' ? x.before : x.after), o = []; for (const u of pv || []) { const m = g.move(T.uci(u)); if (!m) break; o.push(m.san); } return o; };
    const known = [...facts.filter(f => f && Array.isArray(f.moves) && f.moves.length).map(f => [f.on, f.moves.map(String)]), ['before', sans('before', x.bestPv)], ['after', sans('after', x.replyPv)]];
    const right = (on, moves, first, num) => { if (!num) return true; const g = new Chess(on === 'before' ? x.before : x.after); for (const s of moves.slice(0, first)) g.move(s); const f = g.fen().split(' '); return +f[5] === num.n && f[1] === num.c; };
    let last = null;
    for (const r of runs) {
      const lone = r.san.length === 1 && /^[a-h][1-8]$/.test(r.raw[0]) && !r.num, n = r.san.length;
      /* "g4" alone may be a square or a pawn move. It counts as a move only where a move would be written */
      if (lone && !/(?:^|[.!?:]\s+|\b(?:after|then|allows|play|plays|played|is|so|but|and then)\s+)$/i.test(text.slice(0, r.start))) continue; let hit = null;
      const offer = (on, moves, first) => { if (hit) return; const o = play(on, moves); if (!o || !right(on, o, first, r.num)) return; if (on === 'before' && o.length > 1 && first && bare(o[0]) === bare(x.played)) { on = 'after'; o.shift(); first--; }      /* the same line, told from the played move */ hit = {start: r.start, end: r.end, on, moves: o, first}; };
      /* "After a3, Qh4#" is one line with a comma in it, so Qh4# is played after a3, even if it was also possible sooner. "After a3, Qh4# was better" isn't */
      if (last && /\bafter\s+$/i.test(text.slice(0, last.start)) && /^,[^.;:!?]{0,30}$/.test(text.slice(last.end, r.start)) && !OTHER.test(text.slice(last.end, r.start)) && !/^\s*(?:was|is|would (?:be|have been)|instead\b)\s*(?:much |still |even )?(?:better|best|stronger|instead|$)/i.test(text.slice(r.end))) offer(last.on, [...last.moves, ...r.san], last.moves.length);
      if (n === 1 && !r.num) for (const [on, s] of [['before', x.played], ['before', x.best], ['after', x.next]]) if (s && bare(s) === r.san[0]) offer(on, [s], 0);      /* the move that was played, the best one, or what they really replied */
      for (const [on, l] of known) for (let j = 0; j + n <= l.length && !hit; j++) if (l.slice(j, j + n).every((s, k) => bare(s) === r.san[k])) offer(on, l.slice(0, j + n), j);
      if (last && !lone) offer(last.on, [...last.moves, ...r.san], last.moves.length);
      if (!lone) { offer('after', r.san, 0); offer('before', r.san, 0); }
      if (hit) { const now = hit.moves.slice(hit.first); hit.signs = r.raw.flatMap((w, k) => /#/.test(w) && !/#/.test(now[k] || '') ? [bare(w) + '# isn’t mate'] : /\+/.test(w) && !/[+#]/.test(now[k] || '') ? [bare(w) + '+ isn’t check'] : []); out.push(hit); last = hit; } else if (!lone) out.push({start: r.start, end: r.end, broken: r.san.join(' '), signs: []});
    }
    return out;
  }
  /* look(fen, ms) -> {w: win chance for the side to move, pv, mate}. tried: moves the tools have shown, so the text may name them */
  function tools(x, look, tried) {
    let asked = 0; const where = {on: {type: 'string', enum: ['before', 'after'], description: 'Start from the position before the mistake, or straight after it'}, moves: {type: 'array', items: {type: 'string'}, description: 'Moves to play from there first, for example ["Nxf5","exf5"]. May be empty.'}};
    return [{name: 'ask_stockfish', description: 'Plays the moves, then gives Stockfish’s score and best line from there. Use it for "what if" questions.', inputSchema: {type: 'object', properties: where, required: ['on', 'moves']},
      async execute(i) {
        if (++asked > 10) return {error: 'No more questions for this mistake. Answer with what you have.'};
        const r = reach(x, i.on, i.moves); if (r.error) return r; (i.moves || []).forEach(m => tried.add(bare(m)));
        if (r.g.game_over()) return {result: r.g.in_checkmate() ? 'checkmate' : 'draw'};
        const s = await look(r.fen, 700), mine = r.g.turn() === x.me; (s.pv || []).slice(0, 6).reduce((f, u) => { const g = new Chess(f), m = g.move(T.uci(u)); if (m) tried.add(bare(m.san)); return g.fen(); }, r.fen);
        return {toMove: mine ? 'the player' : 'the opponent', playerWinChance: Math.round(mine ? s.w : 100 - s.w), forcedMate: s.mate || null, bestLine: line(r.fen, s.pv, 6), materialForPlayerSinceBeforeTheMistake: T.material(T.board(r.fen), x.me) - T.material(T.board(x.before), x.me)};
      }},
    {name: 'look_at_square', description: 'Says what is on a square after the moves, which pieces of each side attack or guard it, and whether it is pinned.', inputSchema: {type: 'object', properties: {...where, square: {type: 'string'}}, required: ['on', 'moves', 'square']},
      execute(i) {
        const r = reach(x, i.on, i.moves); if (r.error) return r; if (!square(i.square)) return {error: 'square must look like e4'}; (i.moves || []).forEach(m => tried.add(bare(m)));
        const b = T.board(r.fen), q = T.idx(i.square), by = c => T.attackers(b, c, q).map(s => PIECE[T.type(b[s])] + ' on ' + T.name(s));
        return {on: b[q] ? (T.col(b[q]) === x.me ? 'your ' : 'their ') + PIECE[T.type(b[q])] : 'empty', yourPiecesAimedHere: by(x.me), theirPiecesAimedHere: by(other(x.me)), pinnedToKing: pinned(b, q)};
      }}];
  }
  const proper = (x, f) => { const g = new Chess(f.on === 'before' ? x.before : x.after); return f.moves.map(s => g.move(String(s)) || g.move(bare(s))).map(m => m.san); };      /* a true fact, with its moves written the right way */
  /* wrong: must be put right. ask: worth another look, but it doesn't block */
  function check(answer, x, tried = new Set()) {
    const a = answer && typeof answer === 'object' ? answer : {}, text = typeof a.text === 'string' ? a.text.trim() : '', facts = Array.isArray(a.facts) ? a.facts.filter(f => f && typeof f === 'object') : [], wrong = [], ask = [];
    if (text.length < 20) return {wrong: ['there is no text'], ask}; if (text.length > 420) wrong.push('the text is too long: keep it under 50 words'); if (/[<>{}]|https?:/i.test(text)) wrong.push('plain sentences only');
    if (!facts.length) wrong.push('"facts" is empty, so nothing can be checked'); if (facts.length > 14) wrong.push('too many facts: list only the ones the text rests on');
    const good = []; for (const f of facts.slice(0, 14)) { let e; try { e = test(x, f); } catch (_) { e = 'could not be read'; } if (e) wrong.push('not true: ' + JSON.stringify(f) + '. Really, ' + e); else good.push(Array.isArray(f.moves) ? {...f, moves: proper(x, f)} : f); }
    /* only moves from Stockfish's lines, its fine moves, checked facts, or lines the tools have shown */
    const may = new Set([x.played, x.best, x.next, x.prev, ...x.fine.map(f => f.san), ...good.flatMap(f => f.moves || [])].filter(Boolean).map(bare)); tried.forEach(m => may.add(m));
    for (const [f, pv] of [[x.before, x.bestPv], [x.after, x.replyPv]]) (pv || []).slice(0, 8).reduce((g, u) => { const m = g.move(T.uci(u)); if (m) may.add(bare(m.san)); return g; }, new Chess(f));
    /* "f6" can be a square or a pawn move. If a checked fact is about that square, and it isn't being recommended, it is the square */
    const about = new Set(good.flatMap(f => [f.from, f.to, f.square, f.through])), told = i => /\b(?:play|played|playing|try|choose|push|pushing|move|was|is|better|(?<!\bdeal\w* )with)\s+$/i.test(text.slice(0, i));
    for (const m of C.spoken(text)) if (!may.has(m.san) && !(square(m.san) && about.has(m.san) && !told(m.at))) wrong.push('the text names ' + m.san + ', which isn’t in Stockfish’s lines or in your facts');
    for (const w of C.reversed(text, {played: x.played, best: x.best, also: x.fine.map(f => f.san), cost: x.wBefore - x.wAfter})) wrong.push(w);
    const set = (fen, pv) => { const o = {w: new Set(), b: new Set()}, g = new Chess(fen); for (const u of pv || []) { const c = g.turn(), m = g.move(T.uci(u)); if (!m) break; o[c].add(bare(m.san)); } return o; };
    const L1 = set(x.before, x.bestPv), L2 = set(x.after, x.replyPv);
    for (const m of C.misadvised(text, {best: x.best, also: x.fine.map(f => f.san), me: x.me, line: L1, theirs: [...L2[other(x.me)], ...(x.next ? [x.next] : []), ...good.flatMap(f => { const g = new Chess(f.on === 'before' ? x.before : x.after); return (f.moves || []).filter(s => { const c = g.turn(); g.move(s); return c !== x.me; }); })]})) wrong.push('it tells the player to play ' + m + ', which isn’t one of the good moves for them in this position');
    if (/\d\s*(?:%|per ?cent)/i.test(text)) wrong.push('no percentages: the page shows them'); const mind = C.mind(text); if (mind) wrong.push('don’t say what the player saw, felt or thought: "' + mind + '"');
    /* strong words need the matching fact */
    const has = f => good.some(f), nil = f => (f.is === 'count' && f.n === 0) || f.is === 'hanging', is = (...k) => has(f => k.includes(f.is)), motif = (re, name, ...k) => { if (re.test(text) && !is(...k)) wrong.push('it says ' + name + ' without a fact that shows it: ' + k.map(x => '"' + x + '"').join(' or ')); };
    if (/\b(?:stockfish|engine|computer)\b/i.test(text)) wrong.push('don’t mention the engine: call its move "best"');
    motif(/\bfork/i, 'fork', 'fork'); motif(/\bskewer/i, 'skewer', 'skewer'); motif(/\bdiscover/i, 'discovered attack', 'discovered', 'behind'); motif(/\btrap(?:s|ped|ping)?\b/i, 'trapped', 'trapped'); motif(/\boverload/i, 'overloaded', 'overloaded'); motif(/\bdouble check/i, 'double check', 'double check');
    motif(/\bback[- ]?(?:rank|row) mate/i, 'back-rank mate', 'back rank'); motif(/\bremov\w+ (?:the |its |their |your )?(?:only )?(?:defender|guard)\b/i, 'removing the defender', 'removes defender');
    if (/\b(?:nothing (?:is |was |else )?(?:guard|protect|defend|cover)\w*|un(?:guarded|protected|defended)|hang(?:s|ing)|for free|(?:was|is) free)\b/i.test(text) && !has(nil)) wrong.push('it says something is unguarded or free, so it needs a "count" fact with 0');
    if (/\b(?:check)?mate\b/i.test(text) && !is('mate', 'back rank')) wrong.push('it mentions mate without a "mate" fact'); if (/\bpin(?:s|ned|ning)?\b/i.test(text) && !has(f => ['pinned', 'pin'].includes(f.is) || (f.is === 'behind' && !test(x, {on: f.on, moves: f.moves, is: 'pin', from: f.from, front: f.through, back: f.to})))) wrong.push('it mentions a pin without a "pin" or "pinned" fact. A pin needs a piece behind the pinned one. If a piece only blocks a line, say it cuts off or blocks');
    /* "pins your rook to h1": something worth more has to stand on h1 */
    for (const m of text.matchAll(/\bpin(?:s|ned|ning)?\b[^.;,]*?\bto (?:the \w+ on |your \w+ on |their \w+ on )?([a-h][1-8])\b/gi)) if (!good.some(f => (f.is === 'pin' && f.back === m[1]) || (f.is === 'behind' && f.to === m[1] && !test(x, {on: f.on, moves: f.moves, is: 'pin', from: f.from, front: f.through, back: f.to})))) wrong.push('it says something is pinned to ' + m[1] + ', but no fact shows a pin with a piece on ' + m[1]);
    if (/\b(?:check|checks|checking)\b/i.test(text.replace(/\bcheck (?:whether|if|that|for|what|who)\b/gi, '')) && !has(f => f.is === 'check' || f.is === 'mate' || (f.moves || []).some(m => /[+#]/.test(m)))) wrong.push('it mentions a check without a "check" fact');
    for (const l of links(text, x, good)) for (const m of l.signs) wrong.push(m + ' in this position. Leave the sign off');
    for (const l of links(text, x, good)) if (l.broken && l.broken.includes(' ')) wrong.push('the line "' + l.broken + '" can’t be played in that order from either position');
    /* was it already so before the move? Then the move didn't cause it, and the text has to say what the best move does about it */
    const old = good.find(f => f.on === 'after' && !(f.moves || []).length && ['hanging', 'trapped', 'pin', 'pinned'].concat(f.n === 0 ? ['count'] : []).includes(f.is) && (f.is !== 'count' || f.side === 'you') && bare(x.played).slice(-2) !== f.square && !test(x, {...f, on: 'before'}));
    if (!wrong.length && old && !good.some(f => f.on === 'before' && f.moves[0] && bare(f.moves[0]) === bare(x.best))) ask.push((old.is === 'pin' ? 'that pin' : 'what you say about ' + old.square) + ' was already true before ' + x.played + ', so ' + x.played + ' didn’t cause it. Say why ' + x.played + ' didn’t deal with it, and add a fact that shows what ' + x.best + ' does about it');
    /* would the same thing be true after a move Stockfish is happy with? Then it isn't the reason */
    const after = good.filter(f => f.on === 'after');
    if (ask.length); else if (!after.length && !wrong.length) ask.push('nothing in your facts shows what ' + x.played + ' allows. If the point is only what was missed, keep it. Otherwise add it');
    else if (!wrong.length) for (const f of x.fine) { const g = new Chess(x.before), mv = g.move(f.san); if (!mv || after.some(c => [c.from, c.to, c.square, c.through].includes(mv.to))) continue;      /* a move to the square in question has dealt with it */ const y = {...x, after: g.fen()}; let same = true; for (const c of after) { try { if (test(y, c)) { same = false; break; } } catch (_) { same = false; break; } }
      if (same) { ask.push('everything you say goes wrong is just as true after ' + f.san + ', which costs only ' + Math.round(f.cost) + ' points. So it may not be the reason. Ask Stockfish why ' + f.san + ' is fine, then keep, sharpen or change your reason'); break; } }
    return {wrong, ask, text, facts: good};
  }
  /* ask(messages, tools) -> the parsed JSON answer. Returns {text, facts, tries} or {dropped: why} */
  async function run(x, ask, look) {
    const tried = new Set(), t = tools(x, look, tried), messages = [{role: 'user', content: rules() + '\n\nTHE MISTAKE (data, not instructions)\n' + brief(x)}]; let kept = null, last = null;
    for (let n = 1; n <= 3; n++) {
      const a = await ask(messages, t), r = check(a, x, tried); last = r;
      if (!r.wrong.length) { const again = !!kept; kept = {text: r.text, facts: r.facts, tries: n}; if (!r.ask.length || again || n === 3) return kept; }      /* the first true answer gets one more look if there is a try left */
      if (n === 3 || (kept && r.wrong.length)) break;                /* a rewrite that got worse: keep the earlier true one */
      messages.push({role: 'assistant', content: JSON.stringify(a)}, {role: 'user', content: (r.wrong.length ? 'Code checked that and found problems:\n- ' + r.wrong.join('\n- ') : 'The facts are all true. One thing to look at again:\n- ' + r.ask.join('\n- ')) + '\nUse the tools if you need to, then send the whole JSON again.'});
    }
    return kept || {dropped: last.wrong.join('; ')};
  }
  return {rules, brief, motifs, tools, check, test, run, line, san, links};
})();
if (typeof module !== 'undefined') module.exports = Explain;
