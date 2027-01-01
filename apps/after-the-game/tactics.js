/* Names a tactic only when the engine's line actually plays it and wins something. */
const Tactics = (() => {
  const V = {p:1, n:3, b:3, r:5, q:9, k:100};
  const FILES = 'abcdefgh';
  const idx = s => (s.charCodeAt(1) - 49) * 8 + s.charCodeAt(0) - 97;
  const name = i => FILES[i % 8] + (Math.floor(i / 8) + 1);
  const col = p => p === p.toUpperCase() ? 'w' : 'b';
  const type = p => p.toLowerCase();
  const other = c => c === 'w' ? 'b' : 'w';
  const DIAG = [[1,1],[1,-1],[-1,1],[-1,-1]], LINE = [[1,0],[-1,0],[0,1],[0,-1]];
  const JUMP = [[1,2],[2,1],[-1,2],[-2,1],[1,-2],[2,-1],[-1,-2],[-2,-1]];

  function board(fen) {
    const b = Array(64).fill(null);
    fen.split(' ')[0].split('/').forEach((row, y) => {
      let x = 0;
      for (const ch of row) if (+ch) x += +ch; else b[(7 - y) * 8 + x++] = ch;
    });
    return b;
  }
  const dirs = t => t === 'b' ? DIAG : t === 'r' ? LINE : t === 'q' ? DIAG.concat(LINE) : [];
  function attacks(b, i) {
    const p = b[i], out = [];
    if (!p) return out;
    const t = type(p), f = i % 8, r = Math.floor(i / 8);
    const add = (x, y) => { if (x >= 0 && x < 8 && y >= 0 && y < 8) { out.push(y * 8 + x); return true; } return false; };
    if (t === 'p') { const d = col(p) === 'w' ? 1 : -1; add(f - 1, r + d); add(f + 1, r + d); }
    else if (t === 'n') JUMP.forEach(([x, y]) => add(f + x, r + y));
    else if (t === 'k') DIAG.concat(LINE).forEach(([x, y]) => add(f + x, r + y));
    else for (const [dx, dy] of dirs(t)) { let x = f + dx, y = r + dy; while (add(x, y) && !b[y * 8 + x]) { x += dx; y += dy; } }
    return out;
  }
  const attackers = (b, c, i) => { const o = []; for (let s = 0; s < 64; s++) if (b[s] && col(b[s]) === c && attacks(b, s).includes(i)) o.push(s); return o; };
  const king = (b, c) => b.indexOf(c === 'w' ? 'K' : 'k');
  function pinned(b, c, i) {
    const k = king(b, c); if (k < 0 || i === k) return false;
    const before = attackers(b, other(c), k), t = b.slice(); t[i] = null;
    return attackers(t, other(c), k).some(s => !before.includes(s));
  }
  const material = (b, c) => b.reduce((n, p) => !p || type(p) === 'k' ? n : n + V[type(p)] * (col(p) === c ? 1 : -1), 0);
  function through(b, i) {               /* front and back enemy pieces on one line */
    const p = b[i], out = [], f = i % 8, r = Math.floor(i / 8);
    for (const [dx, dy] of p ? dirs(type(p)) : []) {
      let x = f + dx, y = r + dy; const hit = [];
      while (x >= 0 && x < 8 && y >= 0 && y < 8) {
        const q = b[y * 8 + x];
        if (q) { if (col(q) === col(p)) break; hit.push(y * 8 + x); if (hit.length === 2) { out.push(hit); break; } }
        x += dx; y += dy;
      }
    }
    return out;
  }
  const uci = u => ({from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] || 'q'});

  /* The side to move plays pv. owed = value the other side has just captured, so a recapture isn't a win. */
  function find(fen, pv, owed = 0, small = false) {      /* small: a single pawn counts too, when it is all a blunder gave away */
    const g = new Chess(fen), me = g.turn(), them = other(me), B = [board(fen)], M = [];
    for (const u of pv || []) {
      const m = g.move(uci(u)); if (!m) break;
      M.push({from: idx(m.from), to: idx(m.to), san: m.san, promo: !!m.promotion}); B.push(board(g.fen()));
    }
    const none = gain => ({name: null, gain, moves: M});
    if (!M.length) return none(0);
    const hit = (name_, gain, step, extra) => ({name: name_, gain, step, move: M[2 * step], moves: M, ...extra});
    if (g.in_checkmate() && g.turn() !== me) {
      const k = king(B[B.length - 1], them), l = M[M.length - 1], t = type(B[B.length - 2][l.from]);
      const back = Math.floor(k / 8) === (me === 'w' ? 7 : 0) && 'rq'.includes(t) && Math.floor(l.to / 8) === Math.floor(k / 8);
      return hit(back ? 'back-rank mate' : 'mate', 99, 0, {inMoves: Math.ceil(M.length / 2)});
    }
    const m0 = material(B[0], me), n = M.length - M.length % 2, last = material(B[B.length - 1], me);
    const end = (n ? Math.min(material(B[n], me), last) : last) - m0 - owed;
    /* a tactic still counts if they win a pawn back much later: take the best quiet point, as long as you end up ahead */
    let quiet = end;
    for (let i = 2; i <= n; i += 2) { const r = M[i + 1]; if (!r || !B[i + 1][r.to]) quiet = Math.max(quiet, material(B[i], me) - m0 - owed); }
    const gain = end < 2 && end >= 1 && quiet >= 2 ? quiet : end;
    const promo = M.findIndex((m, i) => i % 2 === 0 && m.promo);
    if (promo >= 0 && gain >= 3) return hit('promotion', gain, 0);
    if (gain < 2) {
      const at = M[0].to, c = B[0][at];
      if (small && quiet >= 1 && c && type(c) === 'p') { const d = attackers(B[0], them, at).length; if (!d || attackers(B[0], me, at).length > d) return hit(d ? 'outnumbered' : 'loose pawn', Math.max(gain, 1), 0, {squares: [at], on: B[0]}); }
      return none(gain);
    }
    for (const step of [0, 1]) {
      const i = 2 * step; if (i >= M.length) break;
      const m = M[i], pre = B[i], post = B[i + 1], pt = type(pre[m.from]), cap = pre[m.to], val = V[pt] === 100 ? 100 : V[pt];
      const later = []; for (let j = i + 2; j < M.length; j += 2) later.push({m: M[j], took: B[j][M[j].to]});
      const taken = new Set(later.filter(x => x.took).map(x => x.m.to));
      const enemy = s => post[s] && col(post[s]) !== me;
      const targets = attacks(post, m.to).filter(s => enemy(s) && type(post[s]) !== 'p' && (type(post[s]) === 'k' || V[type(post[s])] > val || !attackers(post, them, s).length));
      const cashed = later.filter(x => x.m.from === m.to && targets.includes(x.m.to) && x.took);
      for (const [a, c] of through(post, m.to)) if (type(post[c]) !== 'p' && taken.has(c) && later.some(x => x.m.from === m.to && x.m.to === c) && (type(post[a]) === 'k' || V[type(post[a])] >= V[type(post[c])])) return hit('skewer', gain, step, {squares: [a, c], on: post});
      /* a fork also works when they give something up for the piece that forks, because they can't save both */
      const gave = M[i + 1] && M[i + 2] && M[i + 1].to === m.to && M[i + 2].to === m.to;
      if (targets.length >= 2 && (cashed.length || gave)) return hit('fork', gain, step, {squares: targets, on: post});
      for (let s = 0; s < 64; s++) if (post[s] && col(post[s]) === me && s !== m.to && 'brq'.includes(type(post[s]))) {
        const old = attacks(pre, s), fresh = attacks(post, s).filter(q => !old.includes(q) && enemy(q) && type(post[q]) !== 'p');
        const x = later.find(x => x.m.from === s && fresh.includes(x.m.to)); if (x) return hit('discovered attack', gain, step, {squares: [x.m.to], on: post, by: s});
        /* two threats at once: they save the piece that was uncovered, and the piece that moved takes something else */
        const big = fresh.filter(q => type(post[q]) === 'k' || V[type(post[q])] > V[type(post[s])] || !attackers(post, them, q).length).sort((x, y) => V[type(post[y])] - V[type(post[x])]);
        if (big.length && cashed.length && !big.includes(cashed[0].m.to)) return hit('discovered attack', gain, step, {squares: [big[0]], on: post, by: s, also: cashed[0].m.to});
        /* or the uncovered piece has to react at once, whichever way it goes: the line may never show it being taken. A move that takes a piece is better explained by that */
        const run = M[i + 1]; if (step === 0 && (!cap || type(cap) === 'p') && run && big.length && 'kq'.includes(type(post[big[0]])) && run.from === big[0]) { const more = targets.filter(q => q !== big[0]); return hit('discovered attack', gain, step, {squares: [big[0]], on: post, by: s, ...(more.length ? {also: more[0]} : {})}); }
      }
      if (cap && type(cap) !== 'p' && pinned(pre, them, m.to)) return hit('pinned piece', gain, step, {squares: [m.to], on: pre});
      if (cap) {
        const guard = attackers(pre, them, m.to), at = {squares: [m.to], on: pre};
        if (!guard.length) { if (V[type(cap)] >= 2 || step === 0) return hit(type(cap) === 'p' ? 'loose pawn' : 'loose piece', gain, step, at); }
        if (V[type(cap)] > val) return hit('cheaper piece', gain, step, at);
        /* the only guard of two things: once it has taken back on one square, it no longer protects the other */
        const back = M[i + 1], then = M[i + 2], held = then && B[i + 2][then.to];
        if (back && then && back.to === m.to && then.to !== m.to && held && type(held) !== 'p' && pre[then.to] === held && attacks(pre, back.from).includes(then.to) && attackers(pre, them, then.to).length === 1 && attackers(pre, me, then.to).length) return hit('overloaded piece', gain, step, {squares: [m.to, then.to], on: pre, by: back.from, back, then});
        const was = attacks(pre, m.to).filter(s => pre[s] && col(pre[s]) !== me && taken.has(s));
        if (was.length) return hit('removed the defender', gain, step, {squares: [m.to, was[0]], on: pre});
        if (guard.length < attackers(pre, me, m.to).length) return hit('outnumbered', gain, step, at);
      }
      if (cashed.length) return hit('attacked piece', gain, step, {squares: [cashed[0].m.to], on: post});
    }
    return none(gain);
  }
  /* What is on the board, used or not. Pure geometry, no engine: {kind, by, at, squares, arrows, ...}. by is the side it favours. */
  function present(b) {
    if (typeof b === 'string') b = board(b);
    const out = [], K = {w: king(b, 'w'), b: king(b, 'b')}, reach = b.map((p, i) => p ? attacks(b, i) : []), tied = {};
    const ray = (i, dx, dy) => { const o = []; let x = i % 8 + dx, y = Math.floor(i / 8) + dy; while (x >= 0 && x < 8 && y >= 0 && y < 8) { o.push(y * 8 + x); x += dx; y += dy; } return o; };
    const line = (s, t) => { const dx = Math.sign(t % 8 - s % 8), dy = Math.sign(Math.floor(t / 8) - Math.floor(s / 8)), o = [s]; for (const q of ray(s, dx, dy)) { o.push(q); if (q === t) break; } return o; };
    /* pieces held to a line by their own king: they can only capture along it */
    b.forEach((p, s) => { if (p) for (const [f, k] of through(b, s)) if (type(b[k]) === 'k') tied[f] = line(s, k); });
    const can = (s, t) => reach[s].includes(t) && (!tied[s] || tied[s].includes(t));
    const by = (c, t, B = b) => { const o = []; for (let s = 0; s < 64; s++) if (B[s] && col(B[s]) === c && (B === b ? can(s, t) : attacks(B, s).includes(t) && (!tied[s] || tied[s].includes(t)))) o.push(s); return o; };
    /* would the piece on t be lost if side c went for it? a king can only take what nothing guards */
    const falls = (t, B = b) => {
      const v = V[type(B[t])], e = col(B[t]), hits = by(other(e), t, B); if (!hits.length) return null;
      const guards = by(e, t, B), cheap = hits.filter(s => type(B[s]) !== 'k').sort((x, y) => V[type(B[x])] - V[type(B[y])])[0];
      if (!guards.length) return {from: cheap === undefined ? hits[0] : cheap, why: 'free'};
      return cheap !== undefined && V[type(B[cheap])] < v ? {from: cheap, why: 'cheaper'} : null;
    };
    const big = i => 'nbrq'.includes(type(b[i]));
    /* can this pawn step off the line between s and k: one square forward, or by taking something? */
    const clears = (b, i, s, k) => { const on = i + (col(b[i]) === 'w' ? 8 : -8), way = [...line(s, k), k]; return (!b[on] && !way.includes(on) && !tied[i]) || (!tied[i] && attacks(b, i).some(t => b[t] && col(b[t]) !== col(b[i]) && t !== k && !way.includes(t))); };
    for (let s = 0; s < 64; s++) {
      const p = b[s]; if (!p) continue;
      const c = col(p), e = other(c), v = type(p) === 'k' ? 100 : V[type(p)], own = falls(s);
      for (const [f, x] of through(b, s)) {
        const vf = V[type(b[f])], vx = V[type(b[x])], bites = can(f, s);
        if (type(b[x]) === 'k') { if (big(f)) out.push({kind: 'pin', by: c, at: s, front: f, back: x, full: true, squares: [s, f, x], arrows: [[s, x]]}); }
        else if (big(f) && vx > vf && 'rq'.includes(type(b[x])) && (vx > v || !by(e, x).length) && !bites && !own) out.push({kind: 'pin', by: c, at: s, front: f, back: x, squares: [s, f, x], arrows: [[s, x]]});
        else if (big(x) && !own && (type(b[f]) === 'k' || (vf > v && vf >= vx && !(bites && !by(c, s).length)))) {
          const B = b.slice(); B[f] = null;               /* once the front piece steps off the line */
          if (vx > v || !attackers(B, e, x).filter(q => type(b[f]) !== 'k' || q !== f).length) out.push({kind: 'skewer', by: c, at: s, front: f, back: x, squares: [s, f, x], arrows: [[s, x]]});
        }
      }
      const hit = reach[s].filter(t => b[t] && col(b[t]) === e && can(s, t) && (type(b[t]) === 'k' || (big(t) && (V[type(b[t])] > v || !by(e, t).length)) && !(can(t, s) && (V[type(b[t])] <= v || !by(c, s).length))));
      if (hit.length >= 2 && !own) out.push({kind: 'fork', by: c, at: s, squares: [s, ...hit], hit, arrows: hit.map(t => [s, t])});
      for (const [dx, dy] of dirs(type(p))) {              /* own piece in the way of a line to the king or queen */
        const q = ray(s, dx, dy).filter(i => b[i]).slice(0, 2);
        if (q.length === 2 && col(b[q[0]]) === c && col(b[q[1]]) === e && (type(b[q[1]]) === 'k' || (type(b[q[1]]) === 'q' && type(p) !== 'q')) && type(b[q[0]]) !== 'k' && (type(b[q[0]]) !== 'p' || clears(b, q[0], s, q[1]))) out.push({kind: 'discovery', by: c, at: s, front: q[0], back: q[1], squares: [s, q[0], q[1]], arrows: [[s, q[1]]]});
      }
      if (big(s) && own) {                                 /* this piece is in danger: can it get away? */
        const away = tied[s] ? reach[s].filter(t => tied[s].includes(t)) : reach[s];
        const safe = away.some(t => { if (b[t] && col(b[t]) === c) return false; if (b[t] && V[type(b[t])] >= v) return true; const B = b.slice(); B[t] = p; B[s] = null; return !falls(t, B); });
        out.push({kind: safe || tied[s] ? (own.why === 'free' ? 'hanging' : 'attacked') : 'trapped', by: e, at: own.from, front: s, squares: [own.from, s], arrows: [[own.from, s]]});
      }
    }
    for (const c of ['w', 'b']) {                          /* a king shut in behind its own pawns with nobody guarding the back row */
      const e = other(c), k = K[e], home = e === 'w' ? 0 : 7, up = e === 'w' ? 8 : -8;
      if (k < 0 || Math.floor(k / 8) !== home || !b.some(p => p && col(p) === c && 'rq'.includes(type(p)))) continue;
      const front = [-1, 0, 1].filter(d => k % 8 + d >= 0 && k % 8 + d < 8).map(d => k + up + d);
      if (front.every(t => (b[t] && col(b[t]) === e) || attackers(b, c, t).length) && front.filter(t => b[t] && type(b[t]) === 'p' && col(b[t]) === e).length >= 2 && !b.some((p, i) => p && col(p) === e && 'rq'.includes(type(p)) && (Math.floor(i / 8) === home || reach[i].some(t => Math.floor(t / 8) === home)))) out.push({kind: 'back rank', by: c, at: k, squares: [k, ...front], arrows: []});
    }
    /* say each thing once: a forked or trapped piece needn't also be listed as hanging */
    const said = new Set(out.filter(x => x.kind === 'fork').flatMap(x => x.hit.map(t => x.by + t)));
    return out.filter(x => !['hanging', 'attacked'].includes(x.kind) || !said.has(x.by + x.front));
  }
  return {find, present, board, material, attackers, attacks, idx, name, type, col, V, uci};
})();
/* Plain words for what Tactics finds. Each piece of text says only what was checked on the board. Shared by the apps. */
const Words = (() => {
const T=Tactics,NAMES={p:'pawn',n:'knight',b:'bishop',r:'rook',q:'queen',k:'king'},isMate=t=>/mate$/.test(t.name||'');
const lst=a=>a.length<2?a.join(''):a.slice(0,-1).join(', ')+' and '+a[a.length-1];
function verb(t,whose){                                /* "forks your king and rook" */
  const on=t.on,nm=s=>NAMES[T.type(on[s])],sq=t.squares||[];
  const many=()=>{const o=[...sq].sort((a,b)=>T.V[T.type(on[b])]-T.V[T.type(on[a])]).map(nm),c={};o.forEach(x=>c[x]=(c[x]||0)+1);return lst(Object.keys(c).map(x=>c[x]>1?(c[x]===2?'both ':'')+x+'s':x))};
  switch(t.name){
    case'fork':return'forks '+(whose+' '+many()).replace(/^(your|their) both /,'both $1 ');
    case'skewer':return'skewers '+whose+' '+nm(sq[0])+' and the '+nm(sq[1])+' behind it';
    case'discovered attack':return(T.type(on[sq[0]])==='k'?'gives a discovered check':'uncovers an attack on '+whose+' '+nm(sq[0]))+(t.also==null?'':' and attacks '+(T.type(on[sq[0]])==='k'?whose:'the')+' '+nm(t.also)+' as well');
    case'pinned piece':return'takes '+whose+' pinned '+nm(sq[0]);
    case'loose piece':return'takes '+whose+' '+(T.type(on[sq[0]])==='q'?'':'unprotected ')+nm(sq[0]);
    case'loose pawn':return'takes '+whose+' unprotected pawn';
    case'cheaper piece':return'takes '+whose+' '+nm(sq[0])+' with a cheaper piece';
    case'removed the defender':return'takes the '+nm(sq[0])+' that was protecting '+whose+' '+nm(sq[1]);
    case'overloaded piece':return'overloads '+whose+' '+nm(t.by)+' on '+T.name(t.by)+': it can’t protect both '+T.name(sq[0])+' and '+T.name(sq[1]);
    case'outnumbered':return'wins '+whose+' '+nm(sq[0])+': '+count(on,sq[0],whose);
    case'attacked piece':return'attacks '+whose+' '+nm(sq[0])+', and it can’t be saved';
    case'promotion':return'leads to a new queen';
    case'mate':return t.inMoves===1?'is checkmate':'starts a forced mate in '+t.inMoves;
    case'back-rank mate':return t.inMoves===1?'is checkmate on the back rank':'starts a '+(t.inMoves>3?'forced':'back-rank')+' mate in '+t.inMoves;
  }
}
/* for a move already on the board: the win chance beside it says how many moves are left */
/* who attacks a piece and who protects it, by name: "your knight and bishop attack it, and only their bishop protects it" */
function count(b,q,whose){
  const own=T.col(b[q]),by=c=>T.attackers(b,c,q).map(i=>T.type(b[i])).sort((x,y)=>T.V[x]-T.V[y]),say=l=>{const c={};l.forEach(t=>c[t]=(c[t]||0)+1);return lst(Object.keys(c).map(t=>c[t]>1?(c[t]===2?'two ':'three ')+NAMES[t]+'s':NAMES[t]))},A=by(own==='w'?'b':'w'),D=by(own);if(!D.length)return(whose==='their'?'your ':'their ')+say(A)+(A.length>1?' attack':' attacks')+' it, and nothing protects it';
  return(whose==='their'?'your ':'their ')+say(A)+(A.length>1?' attack':' attacks')+' it, and '+(D.length===1?'only ':'')+whose+' '+say(D)+(D.length>1?' protect':' protects')+' it';
}
const did=(t,whose)=>isMate(t)&&t.inMoves>1?'forces mate':verb(t,whose);
const clause=(t,whose)=>t.step?t.moves[0].san+', and after '+t.moves[1].san+', '+t.move.san+' '+verb(t,whose):t.move.san+', which '+verb(t,whose);
function numbered(fen,pv,k=5){const g=new Chess(fen);let o='';(pv||[]).slice(0,k).forEach((u,i)=>{const f=g.fen().split(' '),m=g.move(T.uci(u));if(m)o+=(f[1]==='w'?f[5]+'. ':i?'':f[5]+'... ')+m.san+' '});return o.trim()}
const pawnsOnly=(fen,pv)=>{const g=new Chess(fen);for(const u of pv.slice(0,6)){const m=g.move(T.uci(u));if(m&&m.captured&&m.captured!=='p')return false}return true};
/* reasons other than a tactic, each one checked on the board or in the engine's line */
function reason(fen,pv,played){
  const g=new Chess(fen);let checks=0;pv.slice(0,6).forEach((u,i)=>{const m=g.move(T.uci(u));if(m&&i%2===0&&/[+#]/.test(m.san))checks++});
  if(checks>=2)return'king';
  if(played&&played.captured===played.piece&&'qrbn'.includes(played.piece)&&pv[0]&&pv[0].slice(2,4)===played.to)return'trade';
  if(!/[qrbn]/i.test(fen.split(' ')[0]))return'pawns';
  return null;
}
function why(fen,pv,took,known,played){                       /* why a move of yours went wrong: the opponent is to move in fen */
  const t=known||T.find(fen,pv,took);
  if(t.name)return'It lets them play '+clause(t,'your')+'.'+(t.name==='overloaded piece'?' After '+t.back.san+', '+t.then.san+' takes your '+NAMES[T.type(t.on[t.squares[1]])]+'.':'');
  if(!pv.length)return'';
  const l=numbered(fen,pv),k=reason(fen,pv,played);
  if(k==='king')return'It leaves your king open to a run of checks: '+l+'.';
  if(k==='trade')return'It trades '+NAMES[played.piece]+'s, and the position after that is worse for you: '+l+'.';
  if(t.gain>=2)return'Their best line wins material: '+l+'.';
  if(k==='pawns')return'With only kings and pawns left, one step decides it. Their best line is '+l+'.';
  if(t.gain===1)return(pawnsOnly(fen,pv)?'It loses a pawn: ':'It costs you material: ')+l+'.';
  return'';
}
return {lst,isMate,verb,count,did,clause,numbered,pawnsOnly,reason,why};
})();
if (typeof module !== 'undefined') module.exports = Object.assign(Tactics, {Words});
