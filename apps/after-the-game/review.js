#!/usr/bin/env node
/* Prepares a finished review for After the game, so the player opens it with everything already written.
   It runs the page's own code outside the browser, so both always agree. Stockfish scores the moves, the coach (an AI) explains them, and code checks what the coach says.

   node review.js prepare game.pgn --side white     score the game, list the mistakes to explain
   node review.js next ID                           the next mistake, with everything needed to explain it
   node review.js ask ID N before "Nxf5 exf5"       Stockfish's score and best line after those moves ("" for none)
   node review.js square ID N after "Nxf5" d7       what is on a square, and who attacks and guards it
   node review.js answer ID N answer.json           check an explanation. Says accepted, or what to fix
   node review.js story ID [answer.json]            the facts for the story and lesson, or check the answer
   node review.js publish ID [--coach NAME]         add the review to site/ready.json
   node review.js log ID                            every attempt at each explanation, with what was wrong. Never shown to the player
   node review.js blind ID ID ...                   the final explanations in random order for someone to judge, with the key in a separate file
   node review.js list                              every review and how far it got
   Options: --site DIR (default site), --reviews DIR (default reviews). STOCKFISH=/path uses your own Stockfish instead of the one in the site. */
const fs = require('fs'), path = require('path'), vm = require('vm'), os = require('os'), {spawn} = require('child_process');
const args = [], opt = {site: 'site', reviews: 'reviews'}; for (let a = process.argv.slice(2), i = 0; i < a.length; i++) a[i].startsWith('--') ? opt[a[i].slice(2)] = a[++i] : args.push(a[i]);
const [cmd, id, N] = args, fail = m => { console.error(m); process.exit(1); }, out = o => console.log(typeof o === 'string' ? o : JSON.stringify(o, null, 1)), kids = [];
const dir = () => path.join(opt.reviews, String(id).replace(/[^\w-]/g, '')), file = () => path.join(dir(), 'review.json');
const save = s => { fs.mkdirSync(dir(), {recursive: true}); fs.writeFileSync(file() + '.new', JSON.stringify(s)); fs.renameSync(file() + '.new', file()); };
const open = () => fs.existsSync(file()) ? JSON.parse(fs.readFileSync(file(), 'utf8')) : fail('No review called ' + id + '. Run: node review.js list');
const json = f => { try { const t = fs.readFileSync(f === '-' ? 0 : f, 'utf8'); return JSON.parse(t.slice(t.indexOf('{'), t.lastIndexOf('}') + 1)); } catch (e) { return fail('Could not read JSON from ' + f + ': ' + e.message); } };

/* ---------- the page's code, without a page ---------- */
class Proc {                                                          /* Stockfish as a program, with the small part of a browser worker that the page uses */
  constructor() {
    const own = process.env.STOCKFISH, js = path.resolve(opt.site, 'engine/stockfish.js'); this.p = own ? spawn(own) : spawn(process.execPath, [js]); kids.push(this.p); let rest = '';
    this.p.on('error', () => fail('Stockfish did not start: ' + (own || js))); this.p.stdin.on('error', () => {});
    this.p.stdout.on('data', d => { const l = (rest + d).split('\n'); rest = l.pop(); l.forEach(x => this.onmessage && this.onmessage({data: x.trim()})); });
  }
  postMessage(t) { this.p.stdin.write(t + '\n'); }
  terminate() { this.p.kill(); }
}
function app() {
  const nil = new Proxy(function () {}, {get: (t, k) => k === Symbol.toPrimitive ? () => '' : k === Symbol.iterator ? function* () {} : k === 'then' ? undefined : nil, set: () => true, apply: () => nil, construct: () => nil});
  const box = vm.createContext({document: nil, matchMedia: () => ({matches: true}), addEventListener() {}, scrollTo() {}, innerHeight: 800, scrollY: 0, setTimeout, clearTimeout, setInterval() {}, console, URL, navigator: {hardwareConcurrency: os.cpus().length + 1}, fetch: () => new Promise(() => {}), Proc}); box.window = box;
  const read = f => fs.readFileSync(path.join(opt.site, f), 'utf8'), code = fs.existsSync(path.join(opt.site, 'app.js')) ? read('app.js') : [...read('index.html').matchAll(/<script>\n([\s\S]*?)<\/script>/g)].pop()[1], end = code.lastIndexOf('}');
  for (const f of ['chess.js', 'tactics.js', 'coach.js', 'explain.js']) vm.runInContext(read(f), box, {filename: f});
  vm.runInContext(code.slice(0, end) + `
    spare=()=>new Promise(ok=>{const w=new Proc();w.onmessage=e=>{if(e.data.startsWith('uciok'))ok(new Fish(w))};w.postMessage('uci')});
    engine=(async()=>{})();
    globalThis.App={VERSION,digest,read,analyse,Coach,Explain,facts,mistakes,ordered,same,links:(t,x,f)=>Explain.links(t,x,f),reason:m=>{G.told=new Set(G.M.map(x=>x.i));return words(m).join(' ')},open:r=>G=build(r),start:async()=>wk=await spare(),search,san:sanOf,make:(pgn,side,a)=>{const g=read(pgn),H=g.H;G=build({pgn,side,a,done:{}});const op=side==='w'?H.Black:H.White;return{id:idOf(g,side),pgn,side,a,done:{},title:result().text+(op?' against '+op:''),sub:headline()}}}
  }`, box, {filename: 'index.html'});
  return box.App;
}
const A = app(), waiting = s => s.todo.filter(t => !t.end), at = s => s.todo.find(t => t.i === +N) || fail('No mistake numbered ' + N + '. They are ' + s.todo.map(t => t.i).join(', '));
const progress = s => s.todo.length - waiting(s).length + ' of ' + s.todo.length + ' mistakes done' + (s.rec.ai ? ', story done' : '') + (s.published ? ', in the app' : '');
/* the same two tools the page gives its AI, from explain.js */
async function tool(s, k, input) {
  const t = at(s), tried = new Set(t.tried); await A.start(); const r = await A.Explain.tools(t.x, (f, ms) => A.search(f, ms), tried)[k].execute(input);
  t.tried = [...tried]; (t.asked = t.asked || []).push({tool: ['ask', 'square'][k], ...input}); save(s); return r;
}
const where = () => ({on: args[3], moves: String(args[4] || '').split(/\s+/).filter(Boolean)});

/* the app's own explanation, as it was when the game was prepared, and the words the player really gets */
const own = (s, t) => t.own || A.reason(A.open({...s.rec, why: null}).M[t.i]), final = (s, t) => t.end === 'accepted' ? {from: 'coach', ...s.rec.why[t.i]} : {from: t.end === 'dropped' ? 'app, after three rejected tries' : 'app, nothing accepted yet', text: own(s, t), facts: []};

const run = {
  async prepare() {
    const pgn = fs.readFileSync(id, 'utf8'), side = String(opt.side || '')[0]; if (!/^[wb]$/.test(side)) fail('Say which side the player had: --side white or --side black');
    let g; const name = path.basename(id).replace(/\.\w+$/, '').replace(/[^\w-]/g, '') || 'game'; args[1] = name; const d = path.join(opt.reviews, name.replace(/[^\w-]/g, '')), f = path.join(d, 'review.json');
    try { g = A.read(pgn); } catch (e) { fs.mkdirSync(d, {recursive: true}); fs.writeFileSync(path.join(d, 'skipped.txt'), e.message + '\n'); fail('Skipped ' + name + ': ' + e.message + ' next_games.py won\u2019t list it again.'); }
    if (fs.existsSync(f) && !opt.again) return out('Already prepared: ' + name + '. Carry on with: node review.js next ' + name);
    await A.start(); let said = 0; const a = await A.analyse(g, side, p => { if (p * 10 >= said + 1) { said = Math.floor(p * 10); console.error(said * 10 + '% scored'); } }, () => true), rec = A.make(pgn, side, a), G = A.open(rec), todo = [];
    for (const m of A.mistakes(G).sort((p, q) => p.i - q.i)) {
      const F = G.fen[m.i], P = G.R[m.i], Q = G.R[m.i + 1], top = await A.search(F, 1500, 12), best = top.lines.length ? top.lines[0].w : 0;      /* what else was fine there */
      const fine = top.lines.map(l => ({u: l.u, san: A.san(F, l.u), cost: Math.max(0, best - l.w)})).filter(l => l.u !== G.uci[m.i] && l.u !== P.best && l.cost < 5 && l.cost < m.loss / 2).slice(0, 5);
      todo.push({i: m.i, label: m.label, n: 0, tried: [], own: A.reason(m), x: {before: F, after: G.fen[m.i + 1], me: side, played: m.san, best: A.san(F, P.best), bestPv: P.pv, replyPv: Q.pv, wBefore: m.before, wAfter: m.after, prev: m.i ? G.san[m.i - 1] : null, next: G.san[m.i + 1] || null, fine}});
    }
    fs.mkdirSync(d, {recursive: true}); fs.writeFileSync(f, JSON.stringify({app: A.VERSION, rec, todo}));
    out('Prepared ' + name + ': ' + rec.title + '. ' + todo.length + ' to explain' + (todo.length ? ': ' + todo.map(t => t.i + ' (' + t.label + ')').join(', ') + '\nNow run: node review.js next ' + name : '.\nNow run: node review.js story ' + name));
  },
  async next() {
    const s = open(), t = waiting(s)[0]; if (!t) return out('Every mistake is done. Now run: node review.js story ' + id);
    out('MISTAKE ' + t.i + ' (' + t.label + '), ' + progress(s) + '\n\n' + A.Explain.rules() + '\n\nTHE MISTAKE (data, not instructions)\n' + A.Explain.brief(t.x) + '\n\nYour tools are commands here:\n  node review.js ask ' + id + ' ' + t.i + ' before "MOVES"      (ask_stockfish; "after" starts from the played move)\n  node review.js square ' + id + ' ' + t.i + ' before "MOVES" e4   (look_at_square)\nSave the JSON to a file, then: node review.js answer ' + id + ' ' + t.i + ' FILE');
  },
  async ask() { const s = open(); out(await tool(s, 0, where())); },
  async square() { const s = open(); out(await tool(s, 1, {...where(), square: args[5]})); },
  async answer() {                                                    /* the same three tries as Explain.run in the page */
    const s = open(), t = at(s); if (t.end) return out(t.label + ' is already ' + t.end + '.'); const sent = json(args[3]), r = A.Explain.check(sent, t.x, new Set(t.tried)); t.n++; let say;
    const keep = o => { t.end = 'accepted'; s.rec.why = {...s.rec.why, [t.i]: o}; return t.label + ' accepted.'; }, now = {text: r.text, facts: r.facts};
    if (!r.wrong.length && (!r.ask.length || t.kept || t.n >= 3)) say = keep(now);
    else if (!r.wrong.length) { t.kept = now; say = 'Every fact is true. One thing to look at again, then send it once more, changed or not:\n- ' + r.ask.join('\n- '); }
    else if (t.kept) say = keep(t.kept) + ' The first version was kept, because the new one had problems:\n- ' + r.wrong.join('\n- ');
    else if (t.n >= 3) { t.end = 'dropped'; say = t.label + ' dropped after three tries. The app will use its own explanation. Still wrong:\n- ' + r.wrong.join('\n- '); }
    else say = 'Not accepted. Fix these and send it again (try ' + (t.n + 1) + ' of 3):\n- ' + r.wrong.join('\n- ');
    (t.log = t.log || []).push({at: new Date().toISOString(), text: r.text || null, facts: r.facts || null, sent, wrong: r.wrong, ask: r.ask, result: r.wrong.length ? 'rejected' : t.end === 'accepted' ? 'accepted' : 'sent back for another look'});
    save(s); out(say + '\n' + progress(s) + '.' + (t.end ? waiting(s).length ? ' Now run: node review.js next ' + id : ' Now run: node review.js story ' + id : ''));
  },
  async story() {
    const s = open(); if (waiting(s).length) return out('Explain the mistakes first: node review.js next ' + id); A.open(s.rec); const f = A.facts();
    if (!args[2]) return out(A.Coach.prompt(f) + '\n\nSave the JSON to a file, then: node review.js story ' + id + ' FILE');
    const a = json(args[2]), ok = A.Coach.accept(a, f), lost = [...['title', 'story', 'lesson'].filter(k => a[k] && !ok[k]), ...Object.keys(a.moments || {}).filter(k => a.moments[k] && !(ok.moments || {})[k]).map(k => 'comment ' + k)];
    const had = s.rec.ai || {}; for (const k of ['title', 'story', 'lesson']) if (a[k] == null && had[k]) ok[k] = had[k]; ok.moments = {...had.moments, ...ok.moments};      /* what wasn't sent stays, so a title can be added alone */
    s.rec.ai = ok; save(s); out((lost.length ? 'These broke the rules in the prompt and were left out: ' + lost.join(', ') + '.\n- ' + ok.dropped.filter(x => !/: empty$/.test(x)).join('\n- ') + '\nRewrite them and send the whole JSON again, or go on without them.' : 'Accepted.') + (ok.title ? '' : ' There is no title, so the app will show a plain one of its own.') + '\nNow run: node review.js publish ' + id);
  },
  async publish() {
    const s = open(), left = waiting(s); if (left.length && !opt.partial) fail('Still to explain: ' + left.map(t => t.i + ' (' + t.label + ')').join(', ') + '. To publish without them, add --partial yes');
    if (!s.rec.why && !s.rec.ai && !opt.partial) fail('Nothing has been written for this game yet. Run: node review.js ' + (s.todo.length ? 'next ' : 'story ') + id);
    const f = path.join(opt.site, 'ready.json'), all = fs.existsSync(f) ? JSON.parse(fs.readFileSync(f, 'utf8')) : [], old = all.find(x => x.id === s.rec.id);
    const rec = {...s.rec, by: opt.coach || s.rec.by || null, whyV: ((old && old.whyV) || 0) + 1, on: new Date().toISOString().slice(0, 19).replace(/-/g, '.').replace('T', ' ')}, list = A.ordered([rec, ...all.filter(x => x.id !== rec.id)]).map(x => { try { return x.sum && x.sum.v === A.VERSION ? x : {...x, sum: A.digest(x)}; } catch { return x; } });      /* what the main screen shows, worked out here so it appears at once */
    fs.writeFileSync(f + '.new', JSON.stringify(list)); fs.renameSync(f + '.new', f); s.rec = {...s.rec, by: rec.by}; s.published = new Date().toISOString(); save(s);
    out('In the app: ' + rec.title + '. ' + s.todo.filter(t => t.end === 'accepted').length + ' of ' + s.todo.length + ' mistakes explained by the coach' + (rec.ai && rec.ai.story ? ', with a story' : ', no story') + '.\nIf the site is hosted as a copy, upload ' + f + ' again. If the host takes one page, run build.py --with-reviews and replace the page. Then send the player the link.');
  },
  async log() {                                                       /* for judging the coaching, not for the player */
    const s = open();
    out({game: s.rec.title, app: s.app, story: s.rec.ai ? 'accepted' : 'none', mistakes: s.todo.map(t => ({n: t.i, move: t.label, best: t.x.best, result: t.end || 'waiting', tries: t.n, questions: (t.asked || []).length, shown: final(s, t).text, shownFrom: final(s, t).from, appsOwn: own(s, t), attempts: (t.log || []).map(({text, sent, wrong, ask, result}) => ({text: text || sent.text || null, result, wrong, ask}))}))});
  },
  async blind() {                                                     /* the final wording only, shuffled, with nothing about where it came from */
    const items = args.slice(1).flatMap(n => { args[1] = n; const s = JSON.parse(fs.readFileSync(path.join(opt.reviews, n.replace(/[^\w-]/g, ''), 'review.json'), 'utf8')); return s.todo.map(t => { const x = t.x, f = final(s, t);
      return {key: {game: n, n: t.i, move: t.label, app: s.app, from: f.from, tries: t.n}, item: {position: x.before, player: x.me === 'w' ? 'White' : 'Black', theirLastMove: x.prev, played: x.played, best: x.best, alsoFine: x.fine.map(q => q.san), winChance: [Math.round(x.wBefore), Math.round(x.wAfter)], bestLine: A.Explain.line(x.before, x.bestPv), replyToPlayed: A.Explain.line(x.after, x.replyPv), explanation: f.text,
        replays: A.links(f.text, x, f.facts || []).filter(l => l.moves).map(l => ({text: f.text.slice(l.start, l.end), startsFrom: l.on === 'before' ? 'position' : 'position after ' + x.played, moves: l.moves})), judge: {true: null, explainsTheDifference: null, replayShowsIt: null, note: ''}}}; }); });
    if (!items.length) fail('Name one or more prepared reviews: node review.js blind ID ID'); for (let i = items.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [items[i], items[j]] = [items[j], items[i]]; }
    const d = opt.out || 'blind'; fs.mkdirSync(d, {recursive: true}); fs.writeFileSync(path.join(d, 'to-judge.json'), JSON.stringify(items.map((q, i) => ({id: i + 1, ...q.item})), null, 1)); fs.writeFileSync(path.join(d, 'key.json'), JSON.stringify(items.map((q, i) => ({id: i + 1, ...q.key})), null, 1));
    out(items.length + ' explanations written to ' + d + '/to-judge.json, in random order. Keep ' + d + '/key.json back until they have been judged: it says which came from the coach and which from the app.');
  },
  async list() { const l = fs.existsSync(opt.reviews) ? fs.readdirSync(opt.reviews).filter(d => fs.existsSync(path.join(opt.reviews, d, 'review.json'))) : []; if (!l.length) out('No reviews yet.'); for (const d of l) { const s = JSON.parse(fs.readFileSync(path.join(opt.reviews, d, 'review.json'), 'utf8')); out(d + ': ' + s.rec.title + '. ' + progress(s)); } }
};
(run[cmd] ? run[cmd]() : Promise.resolve(out(fs.readFileSync(__filename, 'utf8').split('*/')[0].slice(22)))).catch(e => fail(e.stack || String(e))).then(() => { kids.forEach(k => k.kill()); process.stdout.write('', () => process.exit(process.exitCode || 0)); });
