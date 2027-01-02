/* Halfway Line: data.json holds the analysis (rebuilt on a schedule); line-ups and live scores are read from ESPN by the visitor's browser. */
{
const FEED = 'https://site.api.espn.com/apis/site/v2/sports/soccer/';
const MIN = 60e3, main = document.getElementById('main');
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const time = t => new Date(t).toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'});
const day = t => { const d = new Date(t); return `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`; };
const date = (t, o = {day: 'numeric', month: 'short'}) => { const d = new Date(t); return d.toLocaleDateString([], d.getFullYear() === new Date().getFullYear() ? o : {...o, year: 'numeric'}); };
let D, T, sel = {day: null, lg: '', stat: 'venue', tab: 'all', full: false};
const live = {}, xis = {}, tried = {};
let feedDown = false;

/* ---------- voting: one pick per browser; totals come from the poll database once config.js names one */
const POLL = window.POLL && window.POLL.url ? window.POLL : null, totals = {}, pollDown = {};
const mem = {get: k => { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private window */ } }};
const picks = mem.get('picks') || {};
let voter = mem.get('voter'), voteMsg = '';
if (!voter) mem.set('voter', voter = crypto.randomUUID());
async function rpc(name, body) {
  const r = await fetch(`${POLL.url}/rest/v1/rpc/${name}`, {method: 'POST', headers: {apikey: POLL.key, 'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  if (!r.ok) throw Error(r.status); return r.json();
}
async function loadPoll(m) { if (!POLL) return; try { totals[m.id] = await rpc('poll', {m: m.id, kick: m.t}); delete pollDown[m.id]; if (now() === m) paintVote(m); } catch (e) { console.error(e); pollDown[m.id] = true; if (now() === m) paintVote(m); } }
async function vote(m, p) {
  if (Date.now() >= +new Date(m.t)) { paintVote(m); loadPoll(m); return; }
  const before = picks[m.id]; picks[m.id] = p; voteMsg = ''; paintVote(m);
  if (POLL) try { totals[m.id] = await rpc('cast_vote', {m: m.id, kick: m.t, v: voter, p}); }
  catch (e) { console.error(e); if (before == null) delete picks[m.id]; else picks[m.id] = before; voteMsg = 'Your vote didn’t go through. Try again.'; }
  mem.set('picks', picks); if (now() === m) paintVote(m);
}
const paintVote = m => { const box = document.getElementById('vote'), id = document.activeElement && document.activeElement.id; if (!box) return; box.innerHTML = voting(m, pair(m)); if (/^v-/.test(id)) { const b = document.getElementById(id); if (b) b.focus({preventScroll: true}); } };
function share(v) {            /* whole percentages that add up to 100 */
  const n = v.reduce((a, b) => a + b, 0); if (!n) return [0, 0, 0];
  const x = v.map(k => k / n * 100), f = x.map(Math.floor); let left = 100 - f.reduce((a, b) => a + b, 0);
  x.map((k, i) => [k - f[i], i]).sort((a, b) => b[0] - a[0]).forEach(([, i]) => { if (left-- > 0) f[i]++; }); return f;
}
function voting(m, cs) {
  const open = Date.now() < +new Date(m.t), mine = picks[m.id], t = totals[m.id], n = t ? t[0] + t[1] + t[2] : 0, show = t && n && (mine != null || !open), pc = show ? share(t) : null;
  const names = [T[m.h].short, 'Draw', T[m.a].short], cols = [fill(cs[0]), '#8a93a3', fill(cs[1])], many = `${n.toLocaleString()} ${n === 1 ? 'vote' : 'votes'}`;
  if (!open) {                 /* kicked off: the result of the vote, nothing to press */
    const L = live[m.id], w = L && L.state === 'post' ? (L.score[0] > L.score[1] ? 0 : L.score[0] === L.score[1] ? 1 : 2) : null;
    const you = mine == null ? '' : ` You picked ${mine === 1 ? 'a draw' : esc(names[mine])}${w == null ? '' : w === mine ? ', and you were right' : ''}.`;
    return `<h2>How fans voted</h2>${n ? `<ul class="result">${names.map((x, i) => `<li style="--c:${cols[i]};--w:${pc[i]}%"><span>${i === 1 ? '' : logo(i ? m.a : m.h, cs[i / 2])}${esc(x)}</span><b>${pc[i]}%</b><i></i></li>`).join('')}</ul>` : ''}<p class="key">${n ? `${many}.` : t ? 'Nobody voted on this match.' : POLL && !pollDown[m.id] ? 'Loading the votes…' : 'The votes can’t be loaded right now.'}${you}</p>`;
  }
  const say = voteMsg || (mine == null ? (n ? `${many} so far. Pick one to see how others voted.` : 'Pick one. You can change it until kick-off.') : show ? `${many}. You can change yours until kick-off.` : 'Your pick is saved on this device. You can change it until kick-off.');
  return `<h2>Who will win?</h2><div class="vote" role="group" aria-label="Who will win?">${names.map((x, i) => `<button id="v-${i}" data-vote="${i}" aria-pressed="${mine === i}" style="--c:${cols[i]};--w:${pc ? pc[i] : 0}%"><span>${i === 1 ? '' : logo(i ? m.a : m.h, cs[i / 2])}${esc(x)}</span>${pc ? `<b>${pc[i]}%</b>` : ''}</button>`).join('')}</div><p class="key" aria-live="polite">${say}</p>`;
}
function guess(m, cs) {
  const g = m.guess; if (!g) return '<section><h2>Our guess</h2><p class="key">Too few games this season to make one.</p></section>';
  const p = share(g.p), other = g.top.filter(([a, b]) => a !== g.s[0] || b !== g.s[1]).slice(0, 2);
  return `<section><h2>Our guess</h2><div class="guess"><span>${logo(m.h, cs[0], 44)}${esc(T[m.h].short)}</span><b>${g.s.join('–')}</b><span>${logo(m.a, cs[1], 44)}${esc(T[m.a].short)}</span></div>
  <div class="split3" aria-hidden="true"><i style="width:${p[0]}%;background:${fill(cs[0])}"></i><i style="width:${p[1]}%;background:#8a93a3"></i><i style="width:${p[2]}%;background:${fill(cs[1])}"></i></div>
  <p class="three"><span>${esc(T[m.h].short)} win <b>${p[0]}%</b></span><span>Draw <b>${p[1]}%</b></span><span>${esc(T[m.a].short)} win <b>${p[2]}%</b></span></p>
  <p class="key">${other.length ? `Also likely: ${other.map(([a, b, v]) => `${a}–${b} (${pct(v)}%)`).join(' and ')}. ` : ''}Worked out from goals, shots and possession, before line-ups. <a href="#accuracy">How often we’re right</a></p></section>`;
}
/* ---------- what if: change the match and see the chances move. The same sum as what_if() in pipeline/predict.py */
const MOOD = [.75, 1, 1.25], fresh = () => ({s: [0, 0], min: 0, n: false, mood: [1, 1]});
let W = fresh();
function chances(m, w) {
  const [x0, y0, nx, ny, rho] = m.wi, second = D.leagues[m.lg].second, top = 11, f = w.min > 45 ? second * (90 - w.min) / 45 : second + (1 - second) * (45 - w.min) / 45;
  const x = (w.n ? nx : x0) * MOOD[w.mood[0]] * (w.s[0] < w.s[1] ? 1.1 : 1) * f, y = (w.n ? ny : y0) * MOOD[w.mood[1]] * (w.s[1] < w.s[0] ? 1.1 : 1) * f, out = [0, 0, 0];
  const po = l => { const v = [Math.exp(-l)]; for (let i = 1; i <= top; i++) v.push(v[i - 1] * l / i); return v; }, px = po(x), py = po(y), r = rho * f, level = !w.s[0] && !w.s[1];
  for (let i = 0; i <= top; i++) for (let j = 0; j <= top; j++) {
    const low = !level ? 1 : i + j === 0 ? 1 - x * y * r : i === 0 && j === 1 ? 1 + x * r : i === 1 && j === 0 ? 1 + y * r : i === 1 && j === 1 ? 1 - r : 1, d = w.s[0] - w.s[1] + i - j;
    out[d > 0 ? 0 : d ? 2 : 1] += px[i] * py[j] * low;
  }
  return share(out);
}
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b), presets = m => [[`${T[m.a].short} score first`, {...fresh(), s: [0, 1], min: 20}], [`${T[m.h].short} lead at half-time`, {...fresh(), s: [1, 0], min: 45}], ['0–0 with 20 to go', {...fresh(), min: 70}]];
function readout(m, cs) {
  const p = chances(m, W), b = chances(m, fresh()), cols = [fill(cs[0]), '#8a93a3', fill(cs[1])], names = [`${T[m.h].short} win`, 'Draw', `${T[m.a].short} win`], key = W.s.join('-'), H = W.min === 45 && !W.n && same(W.mood, [1, 1]) && D.half[key], n = H && H.reduce((a, k) => a + k, 0);
  const say = H ? (W.s[0] === W.s[1] ? `In ${n.toLocaleString()} league matches that were ${W.s.join('–')} at half-time, the home side won ${pct(H[0] / n)}% and the away side ${pct(H[2] / n)}%.` : `In ${n.toLocaleString()} league matches with this half-time score, the side behind came back to win ${pct(H[W.s[0] > W.s[1] ? 2 : 0] / n)}% of the time.`) : '';
  return `<div class="odd">${p.map((v, i) => `<p><b>${v}%</b>${esc(names[i])}<small>${v === b[i] ? 'no change' : `${v > b[i] ? 'up' : 'down'} from ${b[i]}%`}</small></p>`).join('')}</div><div class="split3" aria-hidden="true">${p.map((v, i) => `<i style="width:${v}%;background:${cols[i]}"></i>`).join('')}</div><p class="key">${say}</p>`;
}
const clock = () => W.min === 0 ? 'Kick-off' : W.min === 45 ? 'Half-time' : `${W.min} minutes`;
function whatIf(m, cs) {
  if (!m.wi) return '';
  const side = (i, t) => `<div class="side"><strong>${logo(t, cs[i])}${esc(T[t].short)}</strong><div class="step"><button id="w-d${i}" data-w="goal" data-i="${i}" data-v="-1" aria-label="One goal fewer for ${esc(T[t].short)}" ${W.s[i] ? '' : 'disabled'}>−</button><output>${W.s[i]}</output><button id="w-u${i}" data-w="goal" data-i="${i}" data-v="1" aria-label="One goal more for ${esc(T[t].short)}" ${W.s[i] > 5 ? 'disabled' : ''}>+</button></div>
   <div class="mood" role="group" aria-label="How ${esc(T[t].short)} play">${['Off day', 'Usual', 'On fire'].map((x, k) => `<button id="w-m${i}${k}" data-w="mood" data-i="${i}" data-v="${k}" aria-pressed="${W.mood[i] === k}">${x}</button>`).join('')}</div></div>`;
  return `<h2>What if?</h2><p class="ask">Change the match and watch the chances move.</p>
  <div class="ideas">${presets(m).map(([t, w], k) => `<button id="w-p${k}" data-w="set" data-v="${k}" aria-pressed="${same(w, W)}">${esc(t)}</button>`).join('')}</div>
  <div id="moves" aria-live="polite">${readout(m, cs)}</div>
  <div class="sides">${side(0, m.h)}${side(1, m.a)}</div>
  <label class="min" for="w-min"><span>When</span><input type="range" id="w-min" min="0" max="85" step="5" value="${W.min}" aria-valuetext="${clock()}"><b id="w-clock">${clock()}</b></label>
  <div class="last"><label class="only"><input type="checkbox" id="w-n" ${W.n ? 'checked' : ''}>Neutral ground</label><span><button class="more" id="w-reset" data-w="reset" ${same(W, fresh()) ? 'disabled' : ''}>Reset</button><button class="more" id="w-share" data-w="share">Copy link to this</button></span></div>
  <p class="key">An off day is a quarter fewer goals than usual, on fire a quarter more. Tested on ${D.tested.half[0].toLocaleString()} real half-time scores, it named the final result ${pct(D.tested.half[1])}% of the time.</p>`;
}
const paintWhat = m => { const box = document.getElementById('what'), id = document.activeElement && document.activeElement.id; if (!box) return; box.innerHTML = whatIf(m, pair(m)); const b = /^w-/.test(id) && document.getElementById(id); if (b) b.focus({preventScroll: true}); };
function setWhat(m, b) {
  const {w, i, v} = b.dataset;
  if (w === 'goal') { W.s[i] = Math.min(6, Math.max(0, W.s[i] + +v)); if (!W.min && W.s[0] + W.s[1]) W.min = 20; } else if (w === 'mood') W.mood[i] = +v; else if (w === 'set') W = presets(m)[v][1]; else if (w === 'reset') W = fresh();
  else if (w === 'share') { const url = `${location.origin}${location.pathname}#match-${m.id}~${[...W.s, W.min, +W.n, ...W.mood].join('.')}`; navigator.clipboard.writeText(url).then(() => { b.textContent = 'Link copied'; }, () => { b.textContent = 'Couldn’t copy'; }); return; }
  paintWhat(m);
}
function fromLink() {          /* a shared what-if: #match-123~home.away.minute.neutral.mood.mood */
  const v = ((location.hash.match(/^#match-\d+~([\d.]+)$/) || [])[1] || '').split('.').map(Number);
  W = v.length === 6 && v.every(Number.isInteger) && v[0] < 7 && v[1] < 7 && v[2] <= 85 && v[3] < 2 && v[4] < 3 && v[5] < 3 ? {s: [v[0], v[1]], min: v[2], n: !!v[3], mood: [v[4], v[5]]} : fresh();
}
/* ---------- likely calls */
const words = ([k, s, n], h, a) => { const t = s == null ? '' : T[s ? a : h].short; return {nolose: `${t} to win or draw`, goals: s == null ? (n === 1 ? 'At least 1 goal' : `${n} or more goals`) : n === 1 ? `${t} to score` : `${t} to score ${n} or more`,
  corners: s == null ? `${n} or more corners` : `${t} to win ${n} or more corners`, target: s == null ? `${n} or more shots on target` : n === 1 ? `${t} to have a shot on target` : `${t} to have ${n} or more shots on target`,
  cards: s == null ? (n === 1 ? 'At least 1 card' : `${n} or more cards`) : n === 1 ? `${t} to get a card` : `${t} to get ${n} or more cards`}[k]; };
const shirts = (c, cs, m) => c[1] == null ? `<i class="two-kits">${logo(m.h, cs[0], 22)}${logo(m.a, cs[1], 22)}</i>` : logo(c[1] ? m.a : m.h, cs[c[1]], 28);
const pct = x => Math.round(x * 100);
const callsNote = () => `We only show things we think are at least ${pct(D.tested.sure)}% likely. <a href="#accuracy">How often we’re right</a>`;
const likely = (m, cs) => m.calls.length ? `<section><h2>Likely to happen</h2><ul class="calls">${m.calls.map(c => `<li>${shirts(c, cs, m)}<span>${esc(words(c, m.h, m.a))}</span><b>${Math.round(c[3] * 100)}%</b></li>`).join('')}</ul><p class="key">${callsNote()}</p></section>` : '';
function surest(all) {         /* the day's five surest, one per match and at most two of a kind */
  const kinds = {}, used = {}, out = [];
  for (const [m, c] of all.filter(m => Date.now() < +new Date(m.t)).flatMap(m => m.calls.map(c => [m, c])).sort((a, b) => b[1][3] - a[1][3])) {
    if (used[m.id] || (kinds[c[0]] || 0) > 1 || out.length > 4) continue;
    used[m.id] = 1; kinds[c[0]] = (kinds[c[0]] || 0) + 1; out.push([m, c]);
  }
  return out.length ? `<div class="lg"><h2>Surest calls</h2><ul class="calls">${out.map(([m, c]) => { const cs = pair(m); return `<li>${shirts(c, cs, m)}<a href="#match-${m.id}">${esc(words(c, m.h, m.a))}<small>${esc(T[m.h].short)} v ${esc(T[m.a].short)}, ${time(m.t)}</small></a><b>${Math.round(c[3] * 100)}%</b></li>`; }).join('')}</ul><p class="key">${callsNote()}</p></div>` : '';
}
/* ---------- accuracy page */
const WHAT = {goals: 'Goals', corners: 'Corners', target: 'Shots on target', cards: 'Cards', nolose: 'A side to win or draw'};
function accuracy() {
  document.title = 'How accurate we are, Halfway Line';
  const X = D.tested, C = D.calls, R = D.record, mark = (ok, t) => `<span class="${ok ? 'yes' : 'no'}"><b>${ok ? '✓' : '✗'}</b><span class="skip">${ok ? 'Right: ' : 'Wrong: '}</span>${esc(t)}</span>`;
  const big = (k, n, t, small, from = 'since launch') => `<div><h3>${t}</h3><p class="big">${n ? pct(k / n) + '%' : '–'}</p><p>${n ? `${k.toLocaleString()} of ${n.toLocaleString()} ${from}` : 'No results yet'}</p><p>${small}</p></div>`;
  const game = x => `<p>${esc(T[x.h].short)} <b>${x.s[0]}–${x.s[1]}</b> ${esc(T[x.a].short)} <small>${date(x.t)}</small></p>`;
  main.innerHTML = `<h1 class="title">How accurate we are</h1>
  <p class="lead">Every prediction is saved before kick-off and marked after full time, right or wrong. We also ran the same method on ${X.matches.toLocaleString()} past matches, using only what was known before each one.</p>
  <div class="bigs">${C.n ? big(C.right, C.n, 'Likely to happen', `${pct(X.calls_right)}% in the past-match test`, 'since January 2') : `<div><h3>Likely to happen</h3><p class="big">${pct(X.calls_right)}%</p><p>in the past-match test</p><p>Live count begins with the next results</p></div>`}${big(R.safe, R.n, 'Our favourite didn’t lose', `${pct(X.safe)}% in the past-match test`)}${big(R.right, R.n, 'Right result', `${pct(X.result)}% in the past-match test. Always saying “home win” gets ${pct(X.home)}%.`)}</div>
  <div class="lg"><h2>Likely to happen, by type</h2><table class="kinds"><thead><tr><th>Type</th><th>Since January 2</th><th>Past matches</th></tr></thead><tbody>${Object.keys(WHAT).filter(k => X.kinds[k]).map(k => { const [n, r] = C.kinds[k] || [0, 0]; return `<tr><td>${WHAT[k]}</td><td>${n ? `${r} of ${n}` : 'None yet'}</td><td>${pct(X.kinds[k][1])}%</td></tr>`; }).join('')}</tbody></table>
  <p class="key">We show something only when we think it is at least ${pct(X.sure)}% likely. That rule began on January 2, 2027, so these calls are counted from then. Before that the bar was 82%.</p></div>
  ${C.recent.length ? `<div class="lg"><h2>Latest calls</h2><ul class="done">${C.recent.map(x => `<li>${game(x)}<p>${x.calls.map(c => mark(c[4], words(c, x.h, x.a))).join('')}</p></li>`).join('')}</ul></div>` : ''}
  ${R.recent.length ? `<div class="lg"><h2>Latest results</h2><ul class="done">${R.recent.map(x => `<li>${game(x)}<p>${mark(x.ok, x.said === 1 ? 'We said a draw' : `We said ${T[x.said ? x.a : x.h].short} to win`)}</p></li>`).join('')}</ul><p class="key">We predict the result first. Exact scores are much harder: ${R.exact} of ${R.n} since launch, and ${pct(X.score)}% in the past-match test.</p></div>` : ''}`;
}
function myRecord() {
  const done = Object.keys(picks).filter(i => i in D.results), ok = done.filter(i => D.results[i] === picks[i]).length;
  return done.length ? `<p class="key mine">Your picks: ${ok} of ${done.length} right</p>` : '';
}

/* ---------- club colours */
const rgb = h => [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16));
const light = h => { const [r, g, b] = rgb(h).map(v => (v /= 255) <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4); return .2126 * r + .7152 * g + .0722 * b; };
const far = (a, b) => Math.hypot(...rgb(a).map((v, i) => v - rgb(b)[i]));
const fill = c => light(c[0]) < .05 ? `color-mix(in srgb, #${c[0]} 55%, #cfd6e4)` : '#' + c[0];      /* dark clubs stay visible on the dark page */
const on = h => light(h) > .2 ? '#0b0c0e' : '#ffffff';
const pair = m => {            /* away side changes shirt when the two look alike, as in a real match */
  const [h, h2] = T[m.h].col, [a, a2] = T[m.a].col;
  return far(h, a) > 110 ? [[h, h2], [a, a2]] : far(h, a2) > 110 ? [[h, h2], [a2, a]] : [[h, h2], far(h, 'ffffff') > 110 ? ['ffffff', a] : ['2b2f38', a]];
};
const kit = (c, size = 24) => `<svg class="kit" width="${size}" height="${size}" viewBox="0 0 40 40" aria-hidden="true"><path d="M14 4 4 9.500l3.500 9 4-1.500V36h17V17l4 1.500 3.500-9L26 4c-1.500 3-3.500 4.200-6 4.200S15.500 7 14 4z" fill="#${c[0]}" stroke="${size > 99 ? on(c[0]) : light(c[0]) < .05 ? '#8b93a3' : '#00000055'}" stroke-width="${size > 99 ? .7 : 1.2}" stroke-linejoin="round"/><path d="M14 4c1.500 3 3.500 4.200 6 4.200S24.500 7 26 4" fill="none" stroke="#${c[1]}" stroke-width="2.600"/><path d="m5.200 12.500 2.300 6 4-1.500M34.800 12.500l-2.300 6-4-1.500" fill="none" stroke="#${c[1]}" stroke-width="1.800"/></svg>`;

/* club logos come from ESPN's image server; the version for dark pages first, then the normal one, then our shirt */
const LOGOS = true, stage = {};
const logo = (t, c, size = 24, big = false) => !LOGOS || (stage[t] || 0) > 1 ? kit(c, big ? 150 : size) : `<img class="logo" data-t="${t}" data-c="${c}" data-big="${big ? 1 : ''}" width="${size}" height="${size}" alt="" decoding="async" src="https://a.espncdn.com/combiner/i?img=/i/teamlogos/soccer/${big || stage[t] ? 500 : '500-dark'}/${t}.png&w=${size * 2}&h=${size * 2}">`;
addEventListener('error', e => {
  const i = e.target; if (!i.matches || !i.matches('img.logo')) return;
  const t = i.dataset.t; stage[t] = i.dataset.big || i.src.includes('/500/') ? 2 : Math.max(1, stage[t] || 0);
  i.outerHTML = logo(t, i.dataset.c.split(','), i.width, !!i.dataset.big);
}, true);

/* ---------- line-up status */
const due = m => new Date(m.t) - D.leagues[m.lg].early * MIN;
const SIGNS = {             /* a team sheet with a clock, a team sheet with a tick, a live dot */
  pending: '<path d="M4 2.500h12v7M4 2.500v15h6M7 6.500h6M7 10h3"/><circle cx="15" cy="15" r="4"/><path d="M15 13v2l1.300 1"/>',
  out: '<path d="M4 2.500h12v15H4zM7 6.500h6"/><path d="m7 12 2.200 2.200L13.500 10"/>', live: '<circle cx="10" cy="10" r="4.500" fill="currentColor"/>'};
const sign = k => `<svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.600" stroke-linecap="round" stroke-linejoin="round">${SIGNS[k]}</svg>`;
function status(m) {
  const now = Date.now(), ko = +new Date(m.t), L = live[m.id];
  if (L && L.state === 'post') return ['', 'Full time'];
  if (L && L.state === 'in') return ['live', `Live, ${L.clock}`];
  if (xis[m.id] && now < ko) return ['out', 'Line-ups out'];
  if (now > ko + 125 * MIN) return ['', 'Finished'];
  if (now > ko) return ['live', 'Under way'];
  return ['pending', 'Line-ups pending'];
}
const chip = (m, short) => { const [c, t] = status(m), quiet = short && (c === 'pending' || c === 'out'); const brief = !short ? t : c === 'live' ? t.replace(/^Live, /, '').replace('Under way', 'Live') : t; return `<span class="st ${c}" ${quiet ? `title="${t}"` : ''}>${c ? sign(c) : ''}<span class="${quiet ? 'skip' : ''}">${esc(brief)}</span></span>`; };
const key = '<p class="legend"><span class="st pending">' + sign('pending') + 'Line-ups pending</span><span class="st out">' + sign('out') + 'Line-ups out</span><span class="st live">' + sign('live') + 'Live</span></p>';
const score = m => live[m.id] && live[m.id].state !== 'pre' ? live[m.id].score : null;

/* ---------- front page */
const hook = m => m.runs.length ? `<b>${esc(T[m.runs[0].team].short)}:</b> ${esc(m.runs[0].text)}` : esc(m.feel[1] || m.feel[0] || '');
const ofDay = d => D.matches.filter(m => day(m.t) === d);
function featured(ms) {        /* the day's four matches with the biggest fan followings, unfinished ones first */
  const open = ms.filter(m => Date.now() < +new Date(m.t) + 125 * MIN);
  return (open.length ? open : ms).slice().sort((a, b) => b.big - a.big || (a.ph + a.pa || 99) - (b.ph + b.pa || 99)).slice(0, 4);
}
const slide = {id: null, rest: 0};
const track = () => document.getElementById('slides');
const at = () => { const el = track(); return el ? Math.round(el.scrollLeft / el.clientWidth) : 0; };
function goTo(i, smooth = true) { const el = track(); if (el) el.scrollTo({left: i * el.clientWidth, behavior: smooth && !matchMedia('(prefers-reduced-motion: reduce)').matches ? 'smooth' : 'instant'}); }
function dots() {
  const el = track(); if (!el) return; const i = at(); slide.id = el.children[i] && el.children[i].dataset.m;
  document.querySelectorAll('[data-slide]').forEach((b, k) => b.setAttribute('aria-current', k === i));
}
const slider = (big) => `<section class="feat" aria-roledescription="carousel" aria-label="Featured matches"><div class="feat-top"><h2>Featured matches</h2>${big.length > 1 ? `<div>${big.map((m, i) => `<button id="sl-${i}" data-slide="${i}" aria-label="${esc(T[m.h].short)} v ${esc(T[m.a].short)}"></button>`).join('')}</div>` : ''}</div>
  <div id="slides" tabindex="-1">${big.map(m => `<div class="slide" data-m="${m.id}">${hero(m, true)}<div class="under"><p>${hook(m)}</p><span class="lgname">${esc(D.leagues[m.lg].name)}</span>${chip(m)}</div></div>`).join('')}</div></section>`;
setInterval(() => {            /* move on every six seconds, unless someone is using it or it is out of sight */
  const el = track(); if (!el || document.hidden || Date.now() < slide.rest || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const box = el.parentElement, r = el.getBoundingClientRect(); if (r.bottom < 80 || box.matches(':hover') || box.contains(document.activeElement)) return;
  const i = (at() + 1) % el.children.length; goTo(i, i > 0);      /* back to the first in one jump, not past all the others */
}, 6000);
main.addEventListener('scroll', e => { if (e.target.id === 'slides') dots(); }, true);
main.addEventListener('touchstart', e => { if (e.target.closest('#slides')) slide.rest = Date.now() + 15e3; }, {passive: true});
addEventListener('resize', () => { const el = track(); if (el) goTo([...el.children].findIndex(x => x.dataset.m === slide.id), false); });
function hero(m, link) {
  const [h, a] = pair(m), s = score(m), tag = link ? 'a' : 'div', th = n => n ? `${n}${n % 100 > 10 && n % 100 < 14 ? 'th' : ['th', 'st', 'nd', 'rd'][n % 10] || 'th'} in the table` : '';
  const half = (c, k, id, p) => `<div class="half ${k}" style="background:#${c[0]};color:${on(c[0])}"><div><b style="--n:${Math.max(6, ...[m.h, m.a].map(t => T[t].short.length))}">${esc(T[id].short)}</b><span>${th(p)}</span></div><i class="crest">${logo(id, c, 110, true)}</i></div>`;
  return `<${tag} class="hero" ${link ? `href="#match-${m.id}"` : ''}>${half(h, 'h', m.h, m.ph)}${half(a, 'a', m.a, m.pa)}<div class="mid"><time datetime="${m.t}">${s ? s.join('–') : time(m.t)}<small>${s ? esc(status(m)[1]) : date(m.t, {weekday: 'short', day: 'numeric', month: 'short'})}</small></time></div></${tag}>`;
}
function home() {
  const days = [...new Set(D.matches.map(m => day(m.t)))];
  if (!days.length) { main.innerHTML = '<p class="wait">No league matches in the coming week. New fixtures appear here as soon as they are listed.</p>'; return; }
  const today = day(Date.now());
  if (!days.includes(sel.day)) sel.day = days.find(d => ofDay(d).some(m => Date.now() < +new Date(m.t) + 125 * MIN)) || days[days.length - 1];
  const all = ofDay(sel.day), big = featured(all), lgs = Object.keys(D.leagues).filter(l => all.some(m => m.lg === l));
  if (!lgs.includes(sel.lg)) sel.lg = '';
  const label = d => { const t = ofDay(d)[0].t; return d === today ? 'Today' : day(Date.now() + 864e5) === d ? 'Tomorrow' : new Date(t).toLocaleDateString([], {weekday: 'long'}); };
  main.innerHTML = `<h1 class="skip">Football matches this week</h1>${slider(big)}
  <nav class="bar" aria-label="Day">${days.map(d => `<button id="d-${d}" data-day="${d}" aria-pressed="${d === sel.day}">${label(d)}<small>${date(ofDay(d)[0].t)}, ${ofDay(d).length} ${ofDay(d).length > 1 ? 'matches' : 'match'}</small></button>`).join('')}</nav>
  ${surest(all)}
  <div class="tools"><label for="lg">Show</label><select id="lg"><option value="">All leagues</option>${lgs.map(l => `<option value="${l}" ${l === sel.lg ? 'selected' : ''}>${esc(D.leagues[l].name)}</option>`).join('')}</select>${key}${myRecord()}</div>
  ${lgs.filter(l => !sel.lg || l === sel.lg).map(l => `<div class="lg"><h2>${esc(D.leagues[l].name)}<small>${esc(D.leagues[l].country)}</small></h2>${all.filter(m => m.lg === l).map(row).join('')}</div>`).join('')}`;
  goTo(Math.max(0, big.findIndex(m => String(m.id) === slide.id)), false); dots();
}
function row(m) {
  const [h, a] = pair(m), s = score(m), side = (t, c, p, i) => `<span>${logo(t, c)}${esc(T[t].short)} <i>${p || ''}</i>${s ? `<em>${s[i]}</em>` : ''}</span>`;
  return `<a class="row" href="#match-${m.id}"><time datetime="${m.t}">${time(m.t)}</time><div class="vs">${side(m.h, h, m.ph, 0)}${side(m.a, a, m.pa, 1)}</div><p class="hook">${hook(m).replace('league games', 'games').replace(/ (of|in) their last /, ' $1 last ')}</p>${chip(m, true)}</a>`;
}

/* ---------- match page */
const NAMES = {gf: 'Goals scored', ga: 'Goals conceded', sot: 'Shots on target', pos: 'Possession', cor: 'Corners', yel: 'Yellow cards'};
const wdl = (f, a) => f > a ? 'W' : f < a ? 'L' : 'D', badge = (f, a) => `<i class="bd ${wdl(f, a)}">${wdl(f, a)}</i>`;
const past = (t, h, a, x, y, mark = '') => `<li><time datetime="${t}">${date(t)}</time><span class="h ${x > y ? 'win' : ''}">${logo(h, T[h].col, 22)}${esc(T[h].short)}</span><b class="x">${x}</b><span class="a ${y > x ? 'win' : ''}">${logo(a, T[a].col, 22)}${esc(T[a].short)}</span><b class="y">${y}</b>${mark}</li>`;
function record(m, cs) {       /* recent form and past meetings: one list at a time, picked with the buttons */
  const tab = sel.rec || (m.h2h.length ? 'h2h' : 'h'), ids = [m.h, m.a], n = m.h2h.length;
  const button = (k, t) => `<button id="r-${k}" data-rec="${k}" aria-pressed="${tab === k}">${esc(t)}</button>`;
  const five = ids.map((t, i) => `<li><strong>${logo(t, cs[i])}${esc(T[t].short)}</strong><span>${T[t].form.slice(-5).map(g => badge(g[3], g[4])).join('') || 'No games yet'}</span></li>`).join('');
  let body;
  if (tab === 'h2h') {
    const w = [0, 0, 0], goals = m.h2h.reduce((k, [, , h, , x, y]) => { w[x === y ? 1 : (x > y) === (h === m.h) ? 0 : 2]++; return k + x + y; }, 0), cols = [fill(cs[0]), '#8a93a3', fill(cs[1])];
    body = n ? `<div class="tally"><p><b>${w[0]}</b>${esc(T[m.h].short)} won</p><p><b>${w[1]}</b>Drawn</p><p><b>${w[2]}</b>${esc(T[m.a].short)} won</p></div>
    <div class="split3" aria-hidden="true">${w.map((k, i) => k ? `<i style="flex:${k};background:${cols[i]}"></i>` : '').join('')}</div>
    <ul class="past">${m.h2h.map(([t, , h, a, x, y]) => past(t, h, a, x, y)).join('')}</ul><p class="key">${n === 1 ? 'Their only league meeting' : `Their ${n} league meetings`} since August 2023${n > 1 ? `, with ${(goals / n).toFixed(1)} goals a game` : ''}.</p>` : '<p class="key">They haven’t met in the league since August 2023.</p>';
  } else {
    const t = ids[tab === 'h' ? 0 : 1], home = tab === 'h' ? 1 : 0, where = home ? 'home' : 'away', list = T[t].form.filter(g => !sel.at || g[2] === home).slice(-8).reverse();
    body = `<label class="only"><input type="checkbox" id="r-at" ${sel.at ? 'checked' : ''}>Only ${where} games</label>
    ${list.length ? `<ul class="past">${list.map(([d, o, h, f, a]) => h ? past(d, t, o, f, a, badge(f, a)) : past(d, o, t, a, f, badge(f, a))).join('')}</ul><p class="key">${esc(T[t].short)}’s latest league games${sel.at ? (home ? ' at home' : ' away') : ''}, newest first.</p>` : `<p class="key">No league ${sel.at ? where + ' ' : ''}games to show yet.</p>`}`;
  }
  return `<h2>Form and head to head</h2><ul class="five">${five}</ul><p class="key">Last five league games, newest on the right.</p>
  <div class="seg" role="group" aria-label="Which matches">${button('h2h', 'Head to head')}${button('h', T[m.h].short)}${button('a', T[m.a].short)}</div>${body}`;
}
function compare(m, [hc, ac]) {
  const v = sel.stat === 'venue', A = T[m.h].stats[v ? 'home' : 'all'], B = T[m.a].stats[v ? 'away' : 'all'], L = D.leagues[m.lg].avg, LA = L[v ? 'home' : 'all'], LB = L[v ? 'away' : 'all'];
  const f = (k, x) => x == null ? '–' : k === 'pos' ? Math.round(x) + '%' : x.toFixed(1);
  return `<div class="seg" role="group" aria-label="Which games">${[['venue', 'Home side at home, away side away'], ['all', 'All games']].map(([k, t]) => `<button id="s-${k}" data-stat="${k}" aria-pressed="${sel.stat === k}">${t}</button>`).join('')}</div>
  <div class="names"><span>${logo(m.h, hc)}${esc(T[m.h].short)}</span><span>${esc(T[m.a].short)}${logo(m.a, ac)}</span></div>
  <ul class="cmp">${Object.keys(NAMES).map(k => { const top = Math.max(A[k] || 0, B[k] || 0, LA[k] || 0, LB[k] || 0) * 1.08 || 1, w = x => ((x || 0) / top * 100).toFixed(1) + '%';
    return `<li><h3>${NAMES[k]}</h3><b>${f(k, A[k])}</b><div class="tr"><span><i style="width:${w(A[k])};background:${fill(hc)}"></i><u style="right:${w(LA[k])}"></u></span><span><i style="width:${w(B[k])};background:${fill(ac)}"></i><u style="left:${w(LB[k])}"></u></span></div><b>${f(k, B[k])}</b></li>`; }).join('')}</ul>
  <p class="key">Average per league game this season (${A.n} and ${B.n} games). The white line is the league average.</p>`;
}
function halves(m, cs) {
  const big = Math.max(...[m.h, m.a].flatMap(t => T[t].halves || [0]), 1), cell = (t, c, i) => { const n = T[t].halves[i]; return `<td style="text-align:left"><div style="display:flex;align-items:center;gap:8px"><span style="height:14px;width:${n / big * 72}%;background:${fill(c)};box-shadow:inset 0 0 0 1px #ffffff40"></span>${n}</div></td>`; };
  return `<table><thead><tr><th></th><th style="width:38%">First half</th><th style="text-align:left;width:38%">Second half</th></tr></thead><tbody>${[m.h, m.a].map((t, j) => [['scored', 0], ['conceded', 2]].map(([w, i]) => `<tr><td style="color:inherit"><span class="tm">${logo(t, cs[j], 20)}<span><span class="skip">${esc(T[t].short)} </span>${w[0].toUpperCase() + w.slice(1)}</span></span></td>${cell(t, cs[j], i)}${cell(t, cs[j], i + 1)}</tr>`).join('')).join('')}</tbody></table>`;
}
function tableOf(m) {
  const L = D.leagues[m.lg], rows = L.table[sel.tab], at = rows.map((r, i) => r[0] === m.h || r[0] === m.a ? i : -1).filter(i => i >= 0);
  const show = rows.map((r, i) => [r, i]).filter(([, i]) => sel.full || i < 1 || at.some(x => Math.abs(x - i) <= 1));
  return `<div class="seg" role="group" aria-label="Table">${[['all', 'Overall'], ['home', 'Home'], ['away', 'Away']].map(([k, t]) => `<button id="t-${k}" data-tab="${k}" aria-pressed="${sel.tab === k}">${t}</button>`).join('')}</div>
  <table><thead><tr><th></th><th>Team</th><th>P</th><th>W</th><th>D</th><th>L</th><th>GD</th><th>Pts</th></tr></thead><tbody>${show.map(([r, i]) => `<tr class="${at.includes(i) ? 'me' : ''}"><td>${i + 1}</td><td><span class="tm">${logo(r[0], T[r[0]].col, 20)}${esc(T[r[0]].short)}</span></td><td>${r[1]}</td><td>${r[2]}</td><td>${r[3]}</td><td>${r[4]}</td><td>${r[5] - r[6] > 0 ? '+' : ''}${String(r[5] - r[6]).replace('-', '−')}</td><td>${r[7]}</td></tr>`).join('')}</tbody></table>
  <button class="more" id="full" data-full>${sel.full ? 'Show fewer teams' : `Show all ${rows.length} teams`}</button>${L.note ? `<p class="key">${esc(L.note)}</p>` : ''}`;
}
const line = p => { p = (p || '').toUpperCase(); return p === 'G' ? 0 : /^(D|CD|RB|LB|SW|RWB|LWB)($|-)/.test(p) ? 1 : /^(F|ST|RF|LF|RCF|LCF|CF)($|-)/.test(p) ? 3 : 2; };
const last = n => n.split(' ').length > 2 ? n.split(' ').slice(-2).join(' ') : n;
const eleven = (t, c, ps, note = '') => `<div><h3>${logo(t, c)}${esc(T[t].short)}</h3>${[0, 1, 2, 3].map(k => { const l = ps.filter(p => p[1] === k); return l.length ? `<ul class="ln">${l.map(p => `<li>${kit(c, 30)}${esc(last(p[0]))}</li>`).join('')}</ul>` : ''; }).join('')}${note}</div>`;
function lineups(m, [hc, ac]) {
  const X = xis[m.id];
  if (X) return `<h2>Line-ups</h2>${chip(m)}<div class="pitch">${eleven(m.h, hc, X.home)}${eleven(m.a, ac, X.away)}</div>`;
  const best = [[m.h, hc], [m.a, ac]].filter(([t]) => T[t].xi), gone = t => T[t].xi.out.length ? `<p class="gone"><b>Left out:</b> ${T[t].xi.out.map(([n, w]) => `${esc(last(n))} (${w})`).join(', ')}</p>` : '';
  const head = `<h2>${best.length ? 'Strongest available XI' : 'Line-ups'}</h2>${chip(m)}`, say = Date.now() > +new Date(m.t) ? 'The confirmed line-ups can’t be loaded right now.' : 'The confirmed line-ups show up here as soon as they are out.';
  return `${head}<p>${best.length ? `Our pick from each club’s last ${Math.max(...best.map(([t]) => T[t].xi.games))} league games. ` : ''}${say}</p>${best.length ? `<div class="pitch">${best.map(([t, c]) => eleven(t, c, T[t].xi.xi, gone(t))).join('')}</div>` : ''}`;
}
function match(m) {
  const cs = pair(m), L = D.leagues[m.lg];
  document.title = `${T[m.h].short} v ${T[m.a].short}, Halfway Line`;
  main.innerHTML = `<h1 class="skip">${esc(T[m.h].name)} v ${esc(T[m.a].name)}</h1><div><a class="back" href="#">All matches</a></div>${hero(m, false)}
  <div class="under"><p>${esc(L.name)}</p>${chip(m)}</div>
  <div class="two"><div>
   <section class="first" id="vote">${voting(m, cs)}</section>
   ${m.wi ? `<section class="first" id="what">${whatIf(m, cs)}</section>` : ''}
   <section class="first" id="rec">${record(m, cs)}</section>
   <section class="first"><h2>The short version</h2><div class="feel">${m.feel.map(x => `<p>${esc(x)}</p>`).join('')}</div></section>
   ${guess(m, cs)}
   ${likely(m, cs)}
   ${m.runs.length ? `<section><h2>Streaks going in</h2><ul class="runs">${m.runs.map(r => `<li>${logo(r.team, r.team === m.h ? cs[0] : cs[1], 30)}<span><b>${esc(T[r.team].short)}:</b> ${esc(r.text)}</span></li>`).join('')}</ul></section>` : ''}
   <section id="cmp"><h2>How they play</h2>${compare(m, cs)}</section>
   <section><h2>When their goals come</h2>${halves(m, cs)}<p class="key">League goals this season.</p></section>
  </div><div>
   <div class="xi" id="xi">${lineups(m, cs)}</div>
   <section id="tab"><h2>${esc(L.name)} table</h2>${tableOf(m)}</section>
  </div></div>`;
}

/* ---------- live: only matches near kick-off, only while the page is open */
async function get(path) { const r = await fetch(FEED + path); if (!r.ok) throw Error(r.status); return r.json(); }
const near = m => Date.now() >= due(m) && Date.now() < +new Date(m.t) + 150 * MIN;
async function scores() {
  const on = D.matches.filter(m => near(m) && Date.now() > +new Date(m.t) && (live[m.id] || {}).state !== 'post');
  for (const lg of new Set(on.map(m => m.lg))) try {
    for (const e of (await get(`${lg}/scoreboard`)).events || []) {
      const c = e.competitions[0], g = s => +(c.competitors.find(x => x.homeAway === s) || {}).score || 0, t = e.status.type;
      live[e.id] = {...live[e.id], state: t.state, clock: t.name === 'STATUS_HALFTIME' ? 'half-time' : e.status.displayClock, score: [g('home'), g('away')]};
    }
    feedDown = false;
  } catch { feedDown = true; }
}
async function teamsheets() {
  const cur = now(), on = D.matches.filter(m => near(m) && !xis[m.id] && Date.now() - (tried[m.id] || 0) > 3 * MIN && (cur ? m === cur : day(m.t) === sel.day && Date.now() < +new Date(m.t)));
  for (const m of on.slice(0, 16)) { tried[m.id] = Date.now(); try {
    const side = {};
    for (const t of (await get(`${m.lg}/summary?event=${m.id}`)).rosters || []) side[t.homeAway] = (t.roster || []).filter(p => p.starter).map(p => [p.athlete.displayName, line((p.position || {}).abbreviation)]);
    if ((side.home || []).length === 11 && (side.away || []).length === 11) xis[m.id] = side;
    feedDown = false;
  } catch { feedDown = true; break; } }
}
let busy = false, seen = '';
async function tick() {
  if (busy || document.hidden) return; busy = true;
  await scores(); await teamsheets(); busy = false;
  const mark = JSON.stringify([live, Object.keys(xis), feedDown, D.matches.map(m => status(m)[1])]);
  if (mark === seen) return; seen = mark;
  const m = now(), id = document.activeElement && document.activeElement.id, menu = document.activeElement === document.getElementById('lg');
  if (menu) return;
  const y = scrollY; draw(); scrollTo(0, y); if (id && id !== 'main') (document.getElementById(id) || main).focus({preventScroll: true});
}

/* ---------- start */
const now = () => { const id = (location.hash.match(/^#match-(\d+)(?:~[\d.]+)?$/) || [])[1]; return id && D.matches.find(m => m.id === +id); };
const asked = {};
function draw() { const m = now(); if (m) { match(m); if (!totals[m.id] || Date.now() > (asked[m.id] || 0) + MIN) { asked[m.id] = Date.now(); loadPoll(m); } } else if (location.hash === '#accuracy') accuracy(); else { document.title = 'Halfway Line'; home(); }
  document.querySelectorAll('.top nav a').forEach(a => (a.hash === '#accuracy') === (location.hash === '#accuracy') && !m ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current')); }
main.addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.slide) { slide.rest = Date.now() + 15e3; goTo(+b.dataset.slide); return; }
  if (b.dataset.w) { setWhat(now(), b); return; }
  if (b.dataset.vote) { vote(now(), +b.dataset.vote); return; }
  if (b.dataset.day) sel.day = b.dataset.day; else if (b.dataset.rec) sel.rec = b.dataset.rec; else if (b.dataset.stat) sel.stat = b.dataset.stat; else if (b.dataset.tab) sel.tab = b.dataset.tab; else if ('full' in b.dataset) sel.full = !sel.full; else return;
  const y = scrollY, x = (document.querySelector('.bar') || {}).scrollLeft; draw(); scrollTo(0, y); if (x) document.querySelector('.bar').scrollLeft = x;
  const again = document.getElementById(b.id); if (again) again.focus({preventScroll: true});
  tick();
});
main.addEventListener('input', e => { if (e.target.id === 'w-min') { const m = now(); W.min = +e.target.value; document.getElementById('moves').innerHTML = readout(m, pair(m)); document.getElementById('w-clock').textContent = clock(); e.target.setAttribute('aria-valuetext', clock()); } });
main.addEventListener('change', e => { if (e.target.id === 'w-min') paintWhat(now()); if (e.target.id === 'w-n') { W.n = e.target.checked; paintWhat(now()); } if (e.target.id === 'r-at') { const y = scrollY; sel.at = e.target.checked; draw(); scrollTo(0, y); document.getElementById('r-at').focus({preventScroll: true}); } if (e.target.id === 'lg') { sel.lg = e.target.value; draw(); document.getElementById('lg').focus(); } });
addEventListener('hashchange', () => { if (!D || location.hash === '#main') return; sel.full = false; sel.rec = null; sel.at = false; fromLink(); voteMsg = ''; draw(); scrollTo(0, 0); main.focus({preventScroll: true}); tick(); });
document.addEventListener('visibilitychange', () => D && tick());
fetch('data.json', {cache: 'no-cache'}).then(r => r.json()).then(d => {
  D = d; T = d.teams; fromLink();
  draw(); tick(); setInterval(tick, MIN);
}).catch(e => { console.error(e); main.innerHTML = '<p class="wait">The matches didn’t load. Check your connection and reload the page.</p>'; });
}
