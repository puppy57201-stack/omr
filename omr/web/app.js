/* 화면 로직. charts.js의 h(), s(), 차트 함수를 쓴다. */
const CIRC = ['①', '②', '③', '④', '⑤'];
const S = {state: null, keyDraft: null, flaggedOnly: true, typed: false};
const CLIENT = Math.random().toString(36).slice(2) + Date.now().toString(36); // 이 화면(기기)의 표시. 내가 바꾼 것과 남이 바꾼 것을 가린다
let main = document.getElementById('main'); // 저절로 다시 그릴 때는 잠깐 화면 밖의 판으로 바뀐다(softRender)
let lastHash = null;
function put(el, ...kids) { el.replaceChildren(...kids.flat(Infinity).filter((k) => k != null && k !== false)); }

async function api(method, url, body) {
  const opts = {method, headers: {'X-Client': CLIENT}};
  if (body instanceof FormData) opts.body = body;
  else if (body !== undefined) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
  const r = await fetch(url, opts);
  if (r.status === 401) { location.href = '/login'; throw new Error('접속 번호가 필요합니다.'); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const e = new Error(data.error || '요청을 처리하지 못했습니다.');
    e.status = r.status; e.data = data;
    throw e;
  }
  if (method !== 'GET') S.typed = false; // 방금 저장했으니 적다 만 내용이 없다
  else if (url === '/api/state' && r.headers.get('X-Rev')) Live.seen = Number(r.headers.get('X-Rev'));
  return data;
}

let toastTimer = null;
function toast(msg, bad) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.className = 'toast' + (bad ? ' bad' : '');
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, bad ? 5000 : 2500);
}
const fail = (e) => toast(e.message, true);
const answerText = (v) => (v === 0 ? '무응답' : v === -1 ? '중복' : CIRC[v - 1] || '?');
/* 반. 반마다 시험지가 달라 회차와 추이를 따로 둔다. 지금 보는 반은 S.klass('' = 반 미지정). */
const klassName = (k) => k || '반 미지정';
const klasses = () => [...new Set([...S.state.students.filter((x) => x.active), ...S.state.exams].map((x) => x.klass).filter(Boolean))].sort();
const inKlass = (x, k) => !k || x.klass === k;
function klassTabs() {
  const list = klasses();
  return !list.length || S.state.exams.some((e) => !e.klass) ? [...list, ''] : list;
}
function setKlass(k) { S.klass = k; try { sessionStorage.setItem('klass', k); } catch (e) { /* 저장이 막힌 브라우저 */ } }
function curKlass() {
  if (S.klass == null) { try { S.klass = sessionStorage.getItem('klass'); } catch (e) { /* 저장이 막힌 브라우저 */ } }
  const list = klassTabs();
  if (!list.includes(S.klass)) S.klass = list[0];
  return S.klass;
}
function klassBar(onpick) {
  const list = klassTabs(), now = curKlass();
  if (!now && list.length < 2) return null;
  return h('div', {}, h('span', {class: 'seg no-print'},
    list.map((k) => h('button', {class: now === k ? 'on' : '', 'aria-pressed': now === k, onclick: () => { setKlass(k); if (onpick) onpick(k); else render(); }}, klassName(k)))),
    h('strong', {class: 'print-only'}, klassName(now)));
}
/* PC 화면에서: 폰 사진을 PC로 옮기지 않고 폰에서 바로 올리는 방법 */
function phoneHint() {
  const a = S.state.access;
  if (!a || !a.urls.length) return null;
  return h('p', {class: 'muted small no-print', style: 'margin:0'}, '폰으로 찍을 때는 PC로 옮기지 않아도 됩니다. 같은 와이파이의 폰에서 ',
    a.urls.map((u, i) => [i ? ' 또는 ' : '', h('code', {}, u)]), ' 를 열고(접속 번호 ', h('code', {}, a.pin), ') 이 회차에서 촬영하면 이 화면에 나타납니다.');
}
/* ---------------- 다른 기기와 맞추기 ----------------
   서버에 "바뀌면 알려 달라"고 물어 놓고 기다린다(/api/live). 다른 기기가 무언가 저장하면 곧바로 답이 와서 지금 화면을 다시 그린다.
   적고 있거나 끌고 있는 중에는 건드리지 않고, 끝난 뒤에 반영한다. */
const Live = {seen: 0, rev: null, boot: null, subs: new Set(), fails: 0, stale: false, hold: null, pointer: false, told: false};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const typingNow = () => { const a = document.activeElement; return Boolean(a && a.matches && a.matches('textarea, input:not([type=checkbox]):not([type=radio]):not([type=file]):not([type=button])')); };
const safeToRender = () => !keyDirty() && !S.typed && !Live.pointer && !typingNow() && !(Live.hold && Live.hold());
/* 화면의 한 부분만 따로 맞추고 싶을 때. el이 화면에서 사라지면 멈춘다. 등록한 것이 없으면 화면 전체를 다시 그린다 */
function onRemote(el, fn) { Live.subs.add({el, fn}); }
async function softRender() {
  if (!safeToRender()) { Live.stale = true; return; }
  const shown = main, hash = location.hash, y = window.scrollY;
  const open = [...shown.querySelectorAll('details')].map((d) => d.open);
  const draft = shown.cloneNode(false);
  main = draft; // 화면 밖에서 다 그린 뒤 한 번에 바꿔 끼운다(깜빡임과 스크롤 튐을 막는다)
  try { await render(); } finally { main = shown; }
  if (location.hash !== hash) { await render(); return; } // 그리는 사이 다른 화면으로 옮겼다
  const now = draft.querySelectorAll('details');
  if (now.length === open.length) now.forEach((d, i) => { d.open = open[i]; });
  shown.replaceChildren(...draft.childNodes);
  window.scrollTo(0, y);
}
async function remoteChanged() {
  while (Live.pointer || document.hidden) await sleep(300);
  Live.stale = false;
  const subs = [...Live.subs].filter((x) => x.el.isConnected);
  Live.subs = new Set(subs);
  if (!subs.length) { await softRender(); return; }
  for (const x of subs) { try { await x.fn(); } catch (e) { /* 다음 알림 때 다시 */ } }
}
function setOffline(off) { const el = document.getElementById('offline'); if (el) el.hidden = !off; }
async function liveLoop() {
  for (;;) {
    if (document.hidden) { await new Promise((r) => document.addEventListener('visibilitychange', r, {once: true})); continue; }
    try {
      const r = await fetch('/api/live?wait=20' + (Live.rev == null ? '' : '&since=' + Live.rev), {headers: {'X-Client': CLIENT}, cache: 'no-store'});
      if (r.status === 401) { location.href = '/login'; return; }
      if (!r.ok) throw new Error('live');
      const d = await r.json();
      const back = Live.fails >= 2;
      Live.fails = 0; setOffline(false);
      if (Live.boot && d.boot !== Live.boot) { // 프로그램이 다시 켜졌다(새 판일 수 있다)
        if (safeToRender()) { location.reload(); return; }
        if (!Live.told) { Live.told = true; toast('프로그램이 다시 켜졌습니다. 하던 것을 저장한 뒤 새로고침해 주세요.', true); }
      }
      Live.boot = d.boot; Live.rev = d.rev;
      if ((d.others || back) && d.rev !== Live.seen) await remoteChanged();
    } catch (e) {
      Live.fails += 1;
      if (Live.fails >= 2) setOffline(true);
      await sleep(Live.fails < 5 ? 1500 : 4000);
    }
  }
}
window.addEventListener('pointerdown', () => { Live.pointer = true; }, true);
['pointerup', 'pointercancel', 'blur'].forEach((ev) => window.addEventListener(ev, () => { Live.pointer = false; }, true));
document.addEventListener('input', (e) => { if (e.target.matches && e.target.matches('textarea, input:not([type=checkbox]):not([type=radio]):not([type=file])')) S.typed = true; }, true);
setInterval(() => { if (Live.stale && !document.hidden && safeToRender()) remoteChanged(); }, 1500); // 미뤄 둔 것을 손이 비면 반영
const keyDirty = () => S.keyDraft && S.keyDraft.dirty;

window.addEventListener('beforeunload', (e) => { if (keyDirty()) { e.preventDefault(); e.returnValue = ''; } });
window.addEventListener('hashchange', render);
render().then(liveLoop);

async function render() {
  Tip.hide();
  S.typed = false; Live.hold = null;
  if (location.hash !== lastHash) { window.scrollTo(0, 0); lastHash = location.hash; }
  const parts = location.hash.replace(/^#\/?/, '').split('/').filter(Boolean);
  try {
    S.state = await api('GET', '/api/state');
  } catch (e) { put(main, h('p', {class: 'error'}, e.message)); return; }
  const page = parts[0] || 'home';
  document.querySelectorAll('#nav a').forEach((a) => a.classList.toggle('on', a.dataset.nav === (page === 'exam' ? 'home' : page)));
  try {
    if (page === 'exam') await viewExam(Number(parts[1]), parts[2] || 'key', parts[3] ? Number(parts[3]) : null);
    else if (page === 'trends') await viewTrends();
    else if (page === 'students' && Number(parts[1])) await viewReport(Number(parts[1]));
    else if (page === 'students' && (parts[1] === 'manage' || !S.state.students.length)) viewRoster();
    else if (page === 'students') await viewStudents();
    else if (page === 'settings') await viewSettings();
    else await viewHome();
  } catch (e) { put(main, h('p', {class: 'error'}, e.message)); }
}

/* ---------------- 회차 목록 ---------------- */
async function viewHome() {
  const st = S.state;
  const klass = curKlass(), exams = st.exams.filter((e) => e.klass === klass);
  const trends = await api('GET', `/api/trends?klass=${encodeURIComponent(klass)}`);
  const meanBy = {};
  trends.rounds.forEach((r, i) => { meanBy[r.round_no] = trends.means[i]; });
  const byNo = new Map(exams.map((e) => [e.round_no, e]));
  const maxNo = Math.max(st.num_rounds, ...exams.map((e) => e.round_no));
  const active = st.students.filter((x) => x.active && inKlass(x, klass)).length;
  const tiles = [];
  for (let no = 1; no <= maxNo; no++) {
    const e = byNo.get(no);
    if (!e) {
      tiles.push(h('button', {class: 'tile empty', onclick: async () => {
        try { const r = await api('POST', '/api/exams', {round_no: no, klass}); location.hash = `#/exam/${r.id}/key`; } catch (err) { fail(err); }
      }}, h('div', {class: 'big'}, `${no}회`), h('div', {}, '＋ 회차 만들기')));
      continue;
    }
    const notes = [
      e.key_ready ? null : h('span', {class: 'chip warn'}, '⚠ 정답 미입력'),
      e.pending ? h('span', {class: 'chip warn'}, `⚠ 검수 대기 ${e.pending}`) : null,
      e.structure && e.structure.passage.some(Boolean) ? null : h('span', {class: 'chip'}, '지문 미입력'),
    ].filter(Boolean);
    tiles.push(h('a', {class: 'tile', href: `#/exam/${e.id}/${e.key_ready ? (e.confirmed && !e.pending ? 'results' : 'sheets') : 'key'}`},
      h('div', {class: 'row spread'}, h('span', {class: 'big'}, e.title), h('span', {class: 'muted small'}, e.exam_date || '날짜 미입력')),
      h('div', {class: 'avg'}, meanBy[no] == null ? h('span', {class: 'muted'}, '채점 전') : [h('strong', {}, meanBy[no]), h('span', {class: 'muted small'}, '평균')]),
      h('div', {class: 'prog'}, h('b', {style: `width:${active ? Math.min(100, (100 * e.confirmed) / active) : 0}%`})),
      h('div', {class: 'row spread'}, h('span', {class: 'muted small'}, `채점 완료 ${e.confirmed}/${active}명`), h('span', {class: 'row', style: 'gap:4px'}, notes))));
  }
  put(main, 
    st.card.id === 'sample' ? h('div', {class: 'notice'}, '⚠ 지금은 검증용 샘플 양식으로 설정되어 있습니다. 실제 시판 OMR 카드는 양식을 등록한 뒤에 판독할 수 있습니다.') : null,
    active === 0 ? h('div', {class: 'notice info'}, klass ? `${klass}에 학생이 없습니다. ` : '먼저 ', h('a', {href: '#/students/manage'}, '명단 관리'), '에서 명단을 등록하세요.') : null,
    h('div', {class: 'pagehead'}, h('h1', {}, klass ? `${klass} 회차` : '회차'), klassBar()),
    h('p', {class: 'muted'}, '회차를 눌러 정답 입력, 카드 올리기, 결과 보기를 진행합니다.'),
    h('div', {class: 'tiles'}, tiles));
}

/* ---------------- 회차 상세 ---------------- */
async function viewExam(id, tab, sheetId) {
  const exam = S.state.exams.find((e) => e.id === id);
  if (!exam) { location.hash = '#/'; return; }
  if (S.keyDraft && S.keyDraft.examId !== id) S.keyDraft = null;
  setKlass(exam.klass);
  const list = klasses();
  const klassPick = list.length ? h('select', {'aria-label': '이 회차의 반', style: 'font-weight:700', onchange: async (e) => {
    const to = e.target.value;
    if (!confirm(`${exam.title}을(를) ${klassName(exam.klass)}에서 ${klassName(to)}(으)로 옮길까요? 정답과 올린 카드도 함께 옮겨집니다.`)) { e.target.value = exam.klass; return; }
    try { await api('PUT', `/api/exams/${id}`, {klass: to}); toast('옮겼습니다.'); render(); } catch (err) { e.target.value = exam.klass; fail(err); }
  }}, (exam.klass ? list : [...list, '']).map((k) => h('option', {value: k, selected: k === exam.klass}, klassName(k)))) : null;
  const save = async (patch) => { try { await api('PUT', `/api/exams/${id}`, patch); toast('저장했습니다.'); } catch (e) { fail(e); } };
  const head = h('div', {class: 'row spread no-print', style: 'margin-bottom:12px'},
    h('div', {class: 'row'},
      h('a', {href: '#/'}, '← 회차 목록'), klassPick,
      h('input', {value: exam.title, 'aria-label': '회차 이름', style: 'font-weight:700;width:140px', onchange: (e) => save({title: e.target.value})}),
      h('input', {type: 'date', value: exam.exam_date || '', 'aria-label': '시험 날짜', onchange: (e) => save({exam_date: e.target.value})})),
    h('button', {class: 'btn danger sm', onclick: async () => {
      if (!confirm(`${exam.klass ? exam.klass + ' ' : ''}${exam.title}의 정답과 올린 카드 ${exam.confirmed + exam.pending}장이 모두 삭제됩니다. 되돌릴 수 없습니다. 삭제할까요?`)) return;
      try { await api('DELETE', `/api/exams/${id}`); S.keyDraft = null; location.hash = '#/'; } catch (e) { fail(e); }
    }}, '회차 삭제'));
  const tabs = h('div', {class: 'tabs no-print'},
    [['key', '① 정답'], ['sheets', `② 카드 올리기·검수${exam.pending ? ` (${exam.pending})` : ''}`], ['results', '③ 결과']].map(([k, label]) =>
      h('a', {href: `#/exam/${id}/${k}`, class: tab === k || (tab === 'student' && k === 'results') ? 'on' : ''}, label)));
  const body = h('div', {});
  put(main, head, tabs, body);
  if (tab === 'sheets' && sheetId) await reviewView(exam, sheetId, body);
  else if (tab === 'sheets') await sheetsTab(exam, body);
  else if (tab === 'results') await resultsTab(exam, body);
  else if (tab === 'student') await roundStudent(exam, sheetId, body);
  else keyTab(exam, body);
}

/* ----- ① 정답 ----- */
function keyTab(exam, body) {
  // 저장하지 않은 내용이 없으면 늘 서버에 저장된 정답에서 시작한다(폰에서 저장한 정답을 옛 화면이 덮어쓰지 않게)
  if (!keyDirty()) S.keyDraft = {examId: exam.id, answers: [...exam.answers], points: [...exam.points], dirty: false, check: new Set(), preview: S.keyDraft && S.keyDraft.preview};
  const d = S.keyDraft;
  const nq = d.answers.length;
  const grid = h('div', {class: 'keygrid'});
  const sheetView = h('div', {});
  const summary = h('span', {});
  const saveBtn = h('button', {class: 'btn primary', onclick: async () => {
    try {
      await api('PUT', `/api/exams/${exam.id}`, {answers: d.answers, points: d.points});
      d.dirty = false; d.check.clear();
      toast('정답을 저장했습니다. 이미 확정된 카드는 새 정답으로 다시 채점됩니다.');
      render();
    } catch (e) { fail(e); }
  }}, '정답 저장');

  const draw = () => {
    put(sheetView, d.preview ? h('details', {open: true, style: 'margin-bottom:12px'}, h('summary', {style: 'cursor:pointer'}, '찍은 답지와 비교해 확인하세요'),
      h('img', {src: d.preview, alt: '찍은 답지', style: 'width:100%;max-width:900px;border-radius:8px;margin-top:8px;display:block'})) : null);
    put(grid, ...d.answers.map((a, q) => h('div', {class: 'qrow' + (d.check.has(q + 1) ? ' check' : '')},
      h('span', {class: 'qn'}, q + 1),
      CIRC.map((c, i) => h('button', {class: 'opt' + (a === i + 1 ? ' on' : ''), 'aria-label': `${q + 1}번 정답 ${i + 1}`, 'aria-pressed': a === i + 1,
        onclick: () => { d.answers[q] = i + 1; d.check.delete(q + 1); d.dirty = true; draw(); }}, c)),
      h('button', {class: 'opt wide pt' + (d.points[q] === 3 ? ' three' : ''), title: '눌러서 2점/3점 전환',
        onclick: () => { d.points[q] = d.points[q] === 3 ? 2 : 3; if (d.answers[q]) d.check.delete(q + 1); d.dirty = true; draw(); }}, `${d.points[q]}점`),
      d.check.has(q + 1) ? h('span', {class: 'why'}, d.answers[q] ? '⚠ 배점 확인' : '⚠ 골라 주세요') : null)));
    const filled = d.answers.filter((a) => a >= 1).length;
    const total = d.points.reduce((x, y) => x + y, 0);
    put(summary, 
      h('span', {class: 'chip ' + (filled === nq ? 'ok' : 'warn')}, filled === nq ? `✓ 정답 ${filled}/${nq}` : `⚠ 정답 ${filled}/${nq}`), ' ',
      h('span', {class: 'chip ' + (total === 100 ? 'ok' : 'warn')}, total === 100 ? '✓ 배점 합계 100점' : `⚠ 배점 합계 ${total}점`), ' ',
      d.dirty ? h('span', {class: 'chip warn'}, '⚠ 저장 안 됨') : null);
  };

  const applyProposal = (r) => {
    r.answers.forEach((a, q) => { d.answers[q] = a >= 1 ? a : 0; });
    if (r.points) r.points.forEach((p, q) => { if (p) d.points[q] = p; });
    d.check = new Set(r.check || []);
    d.preview = r.preview || null;
    d.dirty = true;
    draw();
    toast(d.check.size ? `읽었습니다. 못 읽은 ${d.check.size}문항을 노랗게 표시했으니 정답과 배점을 확인해 주세요.` : '읽었습니다. 확인한 뒤 저장하세요.');
  };
  const photoInput = (mode, capture) => h('input', {type: 'file', accept: mode === 'key' && !capture ? 'image/*,application/pdf' : 'image/*', capture: capture ? 'environment' : null, hidden: true, onchange: async (e) => {
    const f = e.target.files[0];
    e.target.value = '';
    if (!f) return;
    const fd = new FormData();
    fd.append('file', f);
    toast(mode === 'key' ? '답지를 읽는 중입니다…' : '사진을 읽는 중입니다…');
    try { applyProposal(await api('POST', `/api/exams/${exam.id}/key-photo?mode=${mode}`, fd)); } catch (err) { fail(err); }
  }});
  const camIn = photoInput('key', true), keyIn = photoInput('key'), omrIn = photoInput('omr');
  const digits = h('input', {placeholder: `정답 ${nq}자리를 이어서 입력 (예: 31425…)`, inputmode: 'numeric', style: 'flex:1;min-width:240px'});
  const threes = h('input', {placeholder: '3점 문항 번호 (예: 5, 12, 17)', style: 'flex:1;min-width:240px'});

  put(body, 
    h('div', {class: 'card stack'},
      h('h2', {}, '정답 채우기'),
      h('div', {class: 'row'},
        h('button', {class: 'btn primary', onclick: () => camIn.click()}, '답지 촬영 (휴대폰)'),
        h('button', {class: 'btn', onclick: () => keyIn.click()}, '답지 사진·PDF 선택'),
        h('span', {class: 'muted small'}, '답지 한 장을 화면에 가득 채워 찍으면 정답과 배점이 함께 채워집니다.'), camIn, keyIn),
      phoneHint(),
      h('details', {}, h('summary', {style: 'cursor:pointer'}, '답지 사진 없이 넣기'), h('div', {class: 'stack', style: 'margin-top:12px'},
      h('div', {class: 'row'}, h('button', {class: 'btn', onclick: () => omrIn.click()}, '선생님이 정답을 칠한 OMR 카드 사진'),
        h('span', {class: 'muted small'}, '정답만 채워집니다. 3점 문항은 따로 넣어야 합니다.'), omrIn),
      h('div', {class: 'row'}, digits, h('button', {class: 'btn', onclick: () => {
        const v = digits.value.replace(/[^1-5]/g, '');
        if (v.length !== nq) { toast(`1~5 숫자가 ${v.length}개입니다. ${nq}개가 필요합니다.`, true); return; }
        d.answers = [...v].map(Number); d.check.clear(); d.dirty = true; draw();
      }}, '정답 채우기')),
      h('div', {class: 'row'}, threes, h('button', {class: 'btn', onclick: () => {
        const nums = (threes.value.match(/\d+/g) || []).map(Number).filter((n) => n >= 1 && n <= nq);
        if (!nums.length) { toast('3점 문항 번호를 입력하세요.', true); return; }
        d.points = d.points.map((_, q) => (nums.includes(q + 1) ? 3 : 2)); d.dirty = true; draw();
      }}, '배점 적용'))))),
    structureCard(exam),
    h('div', {class: 'card'},
      h('div', {class: 'row spread', style: 'margin-bottom:10px'}, h('div', {}, h('h2', {style: 'display:inline;margin-right:10px'}, '정답과 배점'), summary), saveBtn),
      sheetView, grid));
  draw();
  onRemote(grid, async () => {
    const now = (await api('GET', '/api/state')).exams.find((e) => e.id === exam.id);
    if (!grid.isConnected) return;
    if (!now) { await softRender(); return; } // 다른 기기에서 이 회차를 지웠다
    if (keyDirty()) return; // 저장하지 않은 정답이 있으면 그대로 둔다
    const pick = (e) => JSON.stringify([e.structure, e.title, e.exam_date, e.klass, e.pending]);
    const keyChanged = String([now.answers, now.points]) !== String([d.answers, d.points]);
    if (!keyChanged && pick(now) === pick(exam)) return;
    if (keyChanged) toast('다른 기기에서 저장한 정답을 불러왔습니다.');
    await softRender();
  });
}

/* 성명 마킹을 명단과 맞춘 결과를 사람이 읽을 말로. [표시 색, 문구] */
function nameMatchText(m) {
  if (!m) return null;
  const name = (S.state.students.find((x) => x.id === m.student_id) || {}).name;
  if (m.level === 'exact') return ['ok', `✓ ${name}`];
  if (m.level === 'similar') return ['warn', `⚠ ${name}? (마킹은 "${m.read}")`];
  if (m.level === 'ambiguous') return ['warn', `⚠ "${m.read}" 동명이인, 직접 선택`];
  if (m.level === 'unread') return ['warn', '⚠ 성명 칸을 못 읽음, 직접 선택'];
  if (m.level === 'blank') return ['warn', '⚠ 성명 마킹 없음, 직접 선택'];
  return ['warn', `⚠ "${m.read}" 명단에 없음, 직접 선택`];
}

/* ----- ② 카드 올리기·검수 ----- */
async function sheetsTab(exam, body) {
  const queue = h('ul', {class: 'queue'});
  const lists = h('div', {});
  const upload = async (files) => {
    for (const f of files) {
      const li = h('li', {}, `${f.name}: 판독 중…`);
      queue.append(li);
      const fd = new FormData();
      fd.append('file', f);
      try {
        const r = await api('POST', `/api/exams/${exam.id}/sheets`, fd);
        const who = nameMatchText(r.name_match);
        li.textContent = `✓ ${f.name}: 판독 완료` + (who ? ` · ${who[1]}` : '') + (r.n_flags ? ` · 물어볼 문항 ${r.n_flags}개` : '') + (r.warnings.length ? ` · ${r.warnings.join(' ')}` : '');
      } catch (e) {
        li.textContent = `✗ ${f.name}: ${e.message}`;
        li.className = 'error';
      }
    }
    await refresh();
  };
  const fileIn = (capture) => h('input', {type: 'file', accept: 'image/*', multiple: !capture, capture: capture ? 'environment' : null, hidden: true,
    onchange: (e) => { const fs = [...e.target.files]; e.target.value = ''; upload(fs); }});
  const camIn = fileIn(true), pickIn = fileIn(false);

  let shown = '';
  const refresh = async () => {
    const [sheets, st] = await Promise.all([api('GET', `/api/exams/${exam.id}/sheets`), api('GET', '/api/state')]);
    const now = JSON.stringify([sheets, st]);
    if (now === shown || !body.isConnected) return; // 바뀐 것이 없으면 그대로 둔다
    shown = now;
    S.state = st;
    const ex = st.exams.find((e) => e.id === exam.id);
    const pending = sheets.filter((x) => x.status === 'pending');
    const byStudent = new Map(sheets.filter((x) => x.status === 'confirmed').map((x) => [x.student_id, x]));
    const roster = st.students.filter((x) => (x.active && inKlass(x, exam.klass)) || byStudent.has(x.id));
    const setAbsent = async (sid, absent) => {
      try { await api('PUT', `/api/exams/${exam.id}/absent`, {student_id: sid, absent}); await refresh(); } catch (e) { fail(e); }
    };
    put(lists, 
      h('div', {class: 'card'},
        h('h2', {}, `검수 대기 ${pending.length}장`),
        pending.length === 0 ? h('p', {class: 'muted'}, '검수할 카드가 없습니다.') :
          h('div', {class: 'table-wrap'}, h('table', {},
            h('thead', {}, h('tr', {}, h('th', {}, '이름 칸'), h('th', {}, '학생'), h('th', {}, '올린 시각'), h('th', {}, '상태'), h('th', {}, ''))),
            h('tbody', {}, pending.map((x) => h('tr', {},
              h('td', {}, h('img', {class: 'namecrop', src: `/img/${x.id}/name`, alt: '이름 칸'})),
              h('td', {}, nameChip(x.name_match)),
              h('td', {class: 'num'}, (x.created_at || '').slice(11, 16)),
              h('td', {}, x.n_flags ? h('span', {class: 'chip warn'}, `⚠ 물어볼 문항 ${x.n_flags}`) : h('span', {class: 'chip ok'}, '✓ 모두 확실함'),
                x.warnings.map((w) => h('div', {class: 'small muted'}, w))),
              h('td', {}, h('div', {class: 'row'},
                h('a', {class: 'btn primary sm', href: `#/exam/${exam.id}/sheets/${x.id}`}, '검수'),
                h('button', {class: 'btn sm', onclick: async () => {
                  if (!confirm('이 카드를 삭제할까요?')) return;
                  try { await api('DELETE', `/api/sheets/${x.id}`); await refresh(); } catch (e) { fail(e); }
                }}, '삭제'))))))))),
      h('div', {class: 'card'},
        h('h2', {}, '학생별 제출 현황'),
        roster.length === 0 ? h('p', {class: 'muted'}, '등록된 학생이 없습니다. 학생 탭에서 명단을 등록하세요.') :
          h('div', {class: 'table-wrap'}, h('table', {},
            h('thead', {}, h('tr', {}, h('th', {}, '학생'), h('th', {}, '상태'), h('th', {}, ''))),
            h('tbody', {}, roster.map((stu) => {
              const sh = byStudent.get(stu.id), absent = ex.absent.includes(stu.id);
              return h('tr', {},
                h('td', {}, stu.name),
                h('td', {}, sh ? h('span', {class: 'chip ok'}, '✓ 확정') : absent ? h('span', {class: 'chip'}, '결시') : h('span', {class: 'chip warn'}, '⚠ 미제출')),
                h('td', {}, sh ? h('a', {class: 'btn sm', href: `#/exam/${exam.id}/sheets/${sh.id}`}, '다시 보기')
                  : h('button', {class: 'btn sm', onclick: () => setAbsent(stu.id, !absent)}, absent ? '결시 취소' : '결시 처리')));
            }))))));
  };

  put(body, 
    h('div', {class: 'card'},
      h('div', {class: 'upload'},
        h('p', {}, '카드를 화면에 가득 채워 바로 위에서 찍어 주세요. 여백은 조금 잘려도 되지만 답안 칸과 성명 칸은 모두 보여야 합니다.'),
        h('div', {class: 'row', style: 'justify-content:center'},
          h('button', {class: 'btn primary', onclick: () => camIn.click()}, '카드 촬영 (휴대폰)'),
          h('button', {class: 'btn', onclick: () => pickIn.click()}, '사진 여러 장 선택'), camIn, pickIn),
        phoneHint(), queue)),
    lists);
  await refresh();
  onRemote(lists, refresh);
}

function nameChip(m) {
  const t = nameMatchText(m);
  return t ? h('span', {class: 'chip ' + t[0]}, t[1]) : h('span', {class: 'muted'}, '-');
}

function flagText(reason, ai, read) {
  if (reason === 'blank') return '칠한 칸이 없어 보임 (점만 찍었을 수 있음)';
  if (reason === 'cancel') return `하나를 X표로 취소하고 ${answerText(read)}(으)로 고친 듯함`;
  if (reason === 'multi') return '두 칸 이상 칠해짐';
  if (reason === 'struck') return `${answerText(read)} 위에 X표나 줄이 있어 취소한 것일 수 있음`;
  if (reason === 'unsure') return `덜 칠했거나 흐림, ${answerText(read)}처럼 보임`;
  if (reason === 'ai_diff') return `AI는 ${answerText(ai)}(으)로 읽음`;
  return '';
}

async function reviewView(exam, sheetId, body) {
  const d = await api('GET', `/api/sheets/${sheetId}`);
  const card = S.state.card;
  const final = [...d.final];
  // 성명 마킹이 명단의 한 명과 완전히 일치할 때만 미리 골라 둔다. 애매하면 선생님이 고른다.
  let studentId = d.student_id || (d.status === 'pending' && d.name_match && d.name_match.level === 'exact' ? d.name_match.student_id : null);
  const flags = d.flags;
  let nFlags = Object.keys(flags).length;
  const asked = new Set(d.status === 'pending' ? Object.keys(flags).map(Number) : []); // 아직 답을 받지 못한 문항
  const overlay = s('svg', {viewBox: `0 0 ${card.width} ${card.height}`, preserveAspectRatio: 'none'});
  const list = h('div', {class: 'qlist'});
  const [bw, bh] = card.bubble;
  let touched = false; // 이 화면에서 답이나 학생을 고쳤는가
  const set = (q, v) => { final[q] = v; asked.delete(q + 1); touched = true; draw(); };
  Live.hold = () => list.isConnected; // 고치는 중인 화면은 저절로 다시 그리지 않는다
  onRemote(list, async () => {
    let now;
    try { now = await api('GET', `/api/sheets/${sheetId}`); } catch (e) {
      if (e.status === 404 && list.isConnected) { toast('다른 기기에서 이 카드를 삭제했습니다.'); location.hash = `#/exam/${exam.id}/sheets`; }
      return;
    }
    if (!list.isConnected) return;
    const changed = now.status !== d.status || now.ai_status !== d.ai_status;
    if (!changed) return;
    if (!touched) { Live.hold = null; await softRender(); return; }
    if (now.status !== d.status) { d.status = now.status; toast('다른 기기에서 이 카드를 확정했습니다.'); }
    d.ai_status = now.ai_status;
  });
  const left = h('strong', {});
  const confirmBtn = h('button', {class: 'btn primary grow', onclick: () => doConfirm(false)});

  /* 물어보는 문항은 카드에서 그 줄만 확대해 함께 보여 준다 */
  const zooms = new Map(); // 한 번 만든 그림을 다시 써서 깜빡이지 않게 한다
  const rowZoom = (q) => {
    if (zooms.has(q)) return zooms.get(q);
    const xs = d.centers[q].map((p) => p[0]), ys = d.centers[q].map((p) => p[1]);
    const x = Math.min(...xs) - bw * 2, y = Math.min(...ys) - bh * 1.1;
    const w = Math.max(...xs) - x + bw * 2, hh = Math.max(...ys) - y + bh * 1.1;
    const el = s('svg', {class: 'rowzoom', viewBox: `${x} ${y} ${w} ${hh}`, role: 'img', 'aria-label': `${q + 1}번 줄 확대`},
      s('image', {href: `/img/${sheetId}/warp`, x: 0, y: 0, width: card.width, height: card.height}));
    zooms.set(q, el);
    return el;
  };

  const draw = () => {
    overlay.replaceChildren();
    d.centers.forEach((row, q) => {
      if (flags[q + 1]) {
        const xs = row.map((p) => p[0]), ys = row.map((p) => p[1]);
        overlay.append(s('rect', {class: 'flag', x: Math.min(...xs) - bw, y: Math.min(...ys) - bh * 0.62, rx: 8,
          width: Math.max(...xs) - Math.min(...xs) + bw * 2, height: Math.max(...ys) - Math.min(...ys) + bh * 1.24}));
      }
      row.forEach(([cx, cy], c) => {
        if (final[q] === c + 1 && !asked.has(q + 1)) overlay.append(s('ellipse', {class: 'sel', cx, cy, rx: bw * 0.85, ry: bh * 0.72}));
        overlay.append(s('ellipse', {class: 'hit', cx, cy, rx: bw * 1.1, ry: bh * 0.7, onclick: () => set(q, c + 1)},
          s('title', {}, `${q + 1}번 ${c + 1}`)));
      });
    });
    const rows = [];
    final.forEach((v, q) => {
      const reason = flags[q + 1];
      if (S.flaggedOnly && nFlags && !reason) return;
      const open = asked.has(q + 1); // 아직 안 고른 문항은 아무것도 선택되지 않은 상태로 둔다
      const on = (x) => !open && v === x;
      rows.push(h('div', {class: 'qrow' + (open ? ' check' : '')},
        reason ? rowZoom(q) : null,
        h('span', {class: 'qn'}, q + 1),
        CIRC.map((c, i) => h('button', {class: 'opt' + (on(i + 1) ? ' on' : ''), 'aria-pressed': on(i + 1), onclick: () => set(q, i + 1)}, c)),
        h('button', {class: 'opt wide' + (on(0) ? ' on' : ''), onclick: () => set(q, 0)}, '무'),
        h('button', {class: 'opt wide' + (on(-1) ? ' on' : ''), onclick: () => set(q, -1)}, '중복'),
        reason ? h('span', {class: 'why'}, (open ? '⚠ ' : '✓ 선생님이 선택 · ') + flagText(reason, d.ai ? d.ai[q] : null, d.auto[q])) : null));
    });
    put(list, ...rows);
    left.textContent = asked.size ? `골라 주세요: ${asked.size}문항 남음` : nFlags ? `${nFlags}문항 모두 골랐습니다` : '물어볼 문항 없음';
    confirmBtn.disabled = asked.size > 0;
    confirmBtn.textContent = asked.size ? `애매한 ${asked.size}문항을 먼저 골라 주세요` : d.status === 'confirmed' ? '수정 내용 저장' : '확정하고 다음';
  };

  const confirmedIds = new Set();
  (await api('GET', `/api/exams/${exam.id}/sheets`)).forEach((x) => { if (x.status === 'confirmed' && x.id !== sheetId) confirmedIds.add(x.student_id); });
  const select = h('select', {onchange: (e) => { studentId = Number(e.target.value) || null; touched = true; }},
    h('option', {value: ''}, '학생 선택'),
    S.state.students.filter((x) => (x.active && inKlass(x, exam.klass)) || x.id === studentId).map((x) =>
      h('option', {value: x.id, selected: x.id === studentId}, x.name + (confirmedIds.has(x.id) ? ' (이미 확정됨)' : ''))));

  const goNext = async () => {
    const rest = (await api('GET', `/api/exams/${exam.id}/sheets`)).filter((x) => x.status === 'pending');
    location.hash = rest.length ? `#/exam/${exam.id}/sheets/${rest[0].id}` : `#/exam/${exam.id}/sheets`;
  };
  const doConfirm = async (replace) => {
    if (!studentId) { toast('학생을 선택하세요.', true); return; }
    try {
      await api('PUT', `/api/sheets/${sheetId}`, {student_id: studentId, final, confirm: true, replace, checked: Object.keys(flags).map(Number).filter((q) => !asked.has(q))});
      toast('확정했습니다.');
      await goNext();
    } catch (e) {
      if (e.status === 409 && e.data.conflict) {
        if (confirm('이 학생은 이번 회차에 이미 확정된 카드가 있습니다. 기존 카드를 지우고 이 카드로 바꿀까요?')) await doConfirm(true);
      } else if (e.data && e.data.unchecked) { // 이 화면을 연 뒤에 AI 확인이 끝나 물어볼 문항이 늘었다
        const fresh = await api('GET', `/api/sheets/${sheetId}`);
        Object.assign(flags, fresh.flags); d.ai = fresh.ai; nFlags = Object.keys(flags).length;
        e.data.unchecked.forEach((q) => asked.add(q));
        draw(); fail(e);
      } else fail(e);
    }
  };

  const aiLine = d.ai_status === 'pending' ? 'AI 교차 확인 진행 중… (잠시 뒤 이 화면을 다시 열면 반영됩니다)'
    : d.ai_status === 'done' ? 'AI 교차 확인 완료'
    : d.ai_status === 'error' ? `AI 교차 확인 실패: ${d.ai_error}` : null;

  put(body, 
    h('div', {class: 'row spread', style: 'margin-bottom:10px'},
      h('a', {href: `#/exam/${exam.id}/sheets`}, '← 카드 목록'),
      h('span', {class: 'chip ' + (d.status === 'confirmed' ? 'ok' : 'warn')}, d.status === 'confirmed' ? '✓ 확정됨' : '⚠ 검수 대기')),
    d.warnings.length ? h('div', {class: 'notice'}, '⚠ ' + d.warnings.join(' ')) : null,
    h('div', {class: 'review'},
      h('div', {class: 'photo'},
        h('div', {class: 'cardview'}, h('img', {src: `/img/${sheetId}/warp`, alt: '반듯하게 편 카드'}), overlay),
        h('p', {class: 'muted small', style: 'margin-top:8px'}, '파란 테두리는 읽은 답, 노란 상자는 애매해서 선생님이 골라야 하는 문항입니다. 사진의 칸을 눌러도 됩니다. ',
          h('a', {href: `/img/${sheetId}/orig`, target: '_blank', rel: 'noopener'}, '원본 사진 보기'))),
      h('div', {class: 'card side stack'},
        d.has_name ? h('img', {class: 'namecrop', style: 'height:56px', src: `/img/${sheetId}/name`, alt: '이름 칸'}) : null,
        h('label', {class: 'field'}, '학생', select),
        d.status === 'pending' && d.name_match ? h('div', {class: 'small'}, '성명 마킹: ', nameChip(d.name_match)) : null,
        aiLine ? h('div', {class: 'small muted'}, aiLine, d.ai_status === 'error' ? h('button', {class: 'btn sm', style: 'margin-left:8px', onclick: async () => {
          try { await api('POST', `/api/sheets/${sheetId}/ai`); toast('다시 요청했습니다.'); render(); } catch (e) { fail(e); }
        }}, '다시 시도') : null) : null,
        h('div', {class: 'row spread'},
          left,
          nFlags ? h('label', {class: 'small'}, h('input', {type: 'checkbox', checked: S.flaggedOnly, style: 'min-height:0;margin-right:4px',
            onchange: (e) => { S.flaggedOnly = e.target.checked; draw(); }}), '물어보는 문항만 보기') : null),
        list,
        h('div', {class: 'sidefoot'},
          confirmBtn,
          h('button', {class: 'btn danger', onclick: async () => {
            if (!confirm('이 카드를 삭제할까요?')) return;
            try { await api('DELETE', `/api/sheets/${sheetId}`); await goNext(); } catch (e) { fail(e); }
          }}, '삭제')))));
  draw();
}

/* ----- ③ 결과 ----- */
const scoreBar = (v, total) => h('div', {class: 'sbar'}, h('span', {}, h('b', {style: `width:${(100 * v) / (total || 100)}%`})), h('strong', {}, v));
async function resultsTab(exam, body) {
  const r = await api('GET', `/api/exams/${exam.id}/results`);
  if (!r.ready) {
    put(body, h('div', {class: 'notice'}, '⚠ ' + r.reason + ' ', h('a', {href: `#/exam/${exam.id}/key`}, '정답 입력하러 가기')));
    return;
  }
  const sm = r.summary;
  const stat = (label, value) => h('div', {class: 'stat'}, h('div', {class: 'label'}, label), h('div', {class: 'value'}, value == null ? '-' : value));
  const maxRate = Math.max(1, ...r.top5.map((q) => q.wrong_rate));
  const distRow = (q) => h('div', {class: 'dist'},
    [1, 2, 3, 4, 5].map((c) => h('span', {class: c === q.answer ? 'ans' : '', style: c === q.answer ? null : heat((100 * q.dist[c]) / sm.n)}, `${CIRC[c - 1]} ${q.dist[c]}명`)),
    q.dist['0'] ? h('span', {}, `무응답 ${q.dist['0']}명`) : null,
    q.dist['-1'] ? h('span', {}, `중복 ${q.dist['-1']}명`) : null);
  const rateOf = new Map(r.questions.map((q) => [q.q, q]));
  const wrongChip = (q) => hoverable(h('span', {style: heat(rateOf.get(q).wrong_rate)}, q), `${q}번: ${sm.n}명 중 ${rateOf.get(q).n_wrong}명 오답`);
  const st = exam.structure;
  const tagOf = (q) => (st ? [st.passage[q - 1], typeOf(st, q)].filter(Boolean).join(' · ') : '');
  put(body, 
    r.pending ? h('div', {class: 'notice no-print'}, `⚠ 검수 대기 중인 카드 ${r.pending}장은 아래 결과에 포함되지 않았습니다. `, h('a', {href: `#/exam/${exam.id}/sheets`}, '검수하러 가기')) : null,
    sm.total !== 100 ? h('div', {class: 'notice no-print'}, `⚠ 배점 합계가 ${sm.total}점입니다. 정답 탭에서 3점 문항을 확인하세요.`) : null,
    h('div', {class: 'row spread no-print', style: 'margin-bottom:12px'},
      h('h1', {}, `${exam.klass ? exam.klass + ' ' : ''}${exam.title} 결과`),
      h('div', {class: 'row'}, h('a', {class: 'btn', href: '/api/export.xlsx'}, '엑셀 내보내기'), h('button', {class: 'btn', onclick: () => window.print()}, '인쇄'))),
    h('div', {class: 'stats'}, stat('응시', sm.n ? `${sm.n}명` : '0명'), stat('평균', sm.mean), stat('최고', sm.max), stat('최저', sm.min), stat('표준편차', sm.stdev)),
    h('div', {class: 'card'},
      h('h2', {}, '학생별 점수'), h('p', {class: 'muted small'}, '이름을 누르면 이 회차의 상세가 나옵니다. 틀린 문항 번호는 반에서 많이 틀린 문항일수록 진합니다.'),
      h('div', {class: 'table-wrap'}, h('table', {},
        h('thead', {}, h('tr', {}, h('th', {class: 'r'}, '등수'), h('th', {}, '학생'), h('th', {}, '점수'), h('th', {class: 'r'}, '틀린 개수'), h('th', {}, '틀린 문항'))),
        h('tbody', {},
          r.rows.map((x) => h('tr', {}, h('td', {class: 'r'}, h('span', {class: 'rank'}, x.rank)), h('td', {}, h('a', {class: 'who', href: `#/exam/${exam.id}/student/${x.student_id}`}, x.name)), h('td', {}, scoreBar(x.score, sm.total)),
            h('td', {class: 'r'}, x.wrong.length), h('td', {}, x.wrong.length ? h('div', {class: 'wrongs'}, x.wrong.map(wrongChip)) : '없음'))),
          r.absent.map((x) => h('tr', {}, h('td', {}), h('td', {}, x.name), h('td', {colspan: 3}, h('span', {class: 'chip'}, '결시')))),
          r.missing.map((x) => h('tr', {}, h('td', {}), h('td', {}, x.name), h('td', {colspan: 3}, h('span', {class: 'chip warn'}, '⚠ 미제출')))))))),
    structureResults(exam, r),
    h('div', {class: 'two'},
      h('div', {class: 'card'}, h('h2', {}, '점수 분포'), h('p', {class: 'muted small'}, '점수 구간별 학생 수'),
        sm.n ? histogramChart(r.hist.labels, r.hist.counts) : h('p', {class: 'muted'}, '확정된 카드가 없습니다.')),
      h('div', {class: 'card'}, h('h2', {}, '오답률 TOP 5'), h('p', {class: 'muted small'}, '아래 다섯 칸은 선지별로 고른 학생 수입니다. 초록 테두리가 정답이고, 오답은 많이 고를수록 진합니다.'),
        r.top5.length ? h('div', {class: 'hbar miss'}, r.top5.map((q) => [
          h('div', {}, h('strong', {}, `${q.q}번`), h('span', {class: 'muted small'}, ` ${q.points}점`), h('div', {class: 'muted small'}, tagOf(q.q))),
          hoverable(h('div', {class: 'track'}, h('div', {class: 'fill', style: `width:${(q.wrong_rate / maxRate) * 78}%`}), h('span', {class: 'v'}, `${q.wrong_rate}%`)),
            `${q.q}번: ${sm.n}명 중 ${q.n_wrong}명 오답`),
          distRow(q)])) : h('p', {class: 'muted'}, '틀린 문항이 없습니다.'))),
    h('details', {class: 'card', style: 'margin-top:16px'},
      h('summary', {style: 'cursor:pointer;font-weight:600'}, '전체 문항 분석 표'),
      h('div', {class: 'table-wrap', style: 'margin-top:10px'}, h('table', {},
        h('thead', {}, h('tr', {}, h('th', {class: 'r'}, '문항'), h('th', {}, '정답'), h('th', {class: 'r'}, '배점'), h('th', {}, '오답률'),
          CIRC.map((c) => h('th', {class: 'r'}, c)), h('th', {class: 'r'}, '무응답'), h('th', {class: 'r'}, '중복'))),
        h('tbody', {}, r.questions.map((q) => h('tr', {}, h('td', {class: 'r'}, q.q), h('td', {}, CIRC[q.answer - 1]), h('td', {class: 'r'}, q.points),
          h('td', {class: 'num'}, h('span', {class: 'meter'}, h('b', {style: `width:${q.wrong_rate}%`})), `${q.wrong_rate}%`),
          [1, 2, 3, 4, 5].map((c) => h('td', {class: 'r'}, c === q.answer ? h('strong', {}, q.dist[c]) : q.dist[c])),
          h('td', {class: 'r'}, q.dist['0']), h('td', {class: 'r'}, q.dist['-1']))))))));
}

/* ---------------- 학생 ---------------- */
function viewRoster() {
  const st = S.state;
  const box = h('textarea', {placeholder: '이름을 한 줄에 한 명씩 붙여넣으세요. 카드의 성명 마킹과 맞춰 학생을 자동으로 찾습니다.'});
  const list = h('datalist', {id: 'klasses'}, klasses().map((k) => h('option', {value: k})));
  const klassIn = h('input', {list: 'klasses', placeholder: '반 이름 (예: 1반)', maxlength: 20, value: S.addKlass || klasses()[0] || '', oninput: (e) => { S.addKlass = e.target.value; }});
  const add = async () => {
    const names = box.value.split(/[\n,]/).map((x) => x.trim()).filter(Boolean);
    if (!names.length) { toast('이름을 입력하세요.', true); return; }
    const errors = [];
    for (const name of names) {
      try { await api('POST', '/api/students', {name, klass: klassIn.value.trim()}); } catch (e) { errors.push(`${name}: ${e.message}`); }
    }
    if (errors.length) toast(errors.join('\n'), true); else toast(`${klassName(klassIn.value.trim())}에 ${names.length}명을 등록했습니다.`);
    render();
  };
  const row = (x) => h('tr', {},
    h('td', {}, h('input', {value: x.name, 'aria-label': '학생 이름', onchange: async (e) => {
      try { await api('PUT', `/api/students/${x.id}`, {name: e.target.value}); toast('이름을 바꿨습니다.'); } catch (err) { fail(err); }
    }})),
    h('td', {}, h('input', {value: x.klass, list: 'klasses', placeholder: '반', maxlength: 20, style: 'width:110px', 'aria-label': `${x.name}의 반`, onchange: async (e) => {
      try { await api('PUT', `/api/students/${x.id}`, {klass: e.target.value}); toast(`${x.name}: ${klassName(e.target.value.trim())}`); render(); } catch (err) { fail(err); }
    }})),
    h('td', {}, h('a', {class: 'btn sm', href: `#/students/${x.id}`}, '누적 기록')),
    h('td', {}, x.active ? null : h('span', {class: 'chip'}, '숨김')),
    h('td', {}, x.active ? h('button', {class: 'btn sm danger', onclick: async () => {
      if (!confirm(`${x.name} 학생을 명단에서 뺄까요? 시험 기록이 있으면 기록은 남고 명단에서만 숨겨집니다.`)) return;
      try { await api('DELETE', `/api/students/${x.id}`); render(); } catch (err) { fail(err); }
    }}, '명단에서 빼기') : h('button', {class: 'btn sm', onclick: async () => {
      try { await api('PUT', `/api/students/${x.id}`, {active: true}); render(); } catch (err) { fail(err); }
    }}, '다시 넣기')));
  put(main, 
    h('div', {class: 'pagehead'}, h('h1', {}, '명단 관리'), st.students.length ? h('a', {class: 'btn', href: '#/students'}, '← 학생 목록') : null),
    h('div', {class: 'card stack'}, h('h2', {}, '학생 추가'), h('label', {class: 'field', style: 'max-width:240px'}, '반', klassIn), list, box, h('button', {class: 'btn primary', onclick: add}, '추가')),
    st.students.length ? [...new Set(st.students.map((x) => x.klass))].map((k) => {
      const mine = st.students.filter((x) => x.klass === k);
      const rename = async () => {
        const to = (prompt(`${k}의 새 이름. 이 반 학생과 회차가 함께 바뀝니다.`, k) || '').trim();
        if (!to || to === k) return;
        try { await api('PUT', '/api/klass', {old: k, new: to}); if (S.klass === k) setKlass(to); S.addKlass = null; toast(`${k} → ${to}`); render(); } catch (err) { fail(err); }
      };
      return h('div', {class: 'card'}, h('div', {class: 'row spread'}, h('h2', {}, `${klassName(k)} ${mine.filter((x) => x.active).length}명`), k ? h('button', {class: 'btn sm', onclick: rename}, '반 이름 바꾸기') : null),
        !k && klasses().length ? h('p', {class: 'notice'}, '⚠ 반을 적어야 그 반의 회차에 나옵니다.') : null,
        h('div', {class: 'table-wrap'}, h('table', {}, h('tbody', {}, mine.map(row)))));
    }) : h('div', {class: 'card'}, h('p', {class: 'muted'}, '등록된 학생이 없습니다.')));
}

/* ---------------- 설정 ---------------- */
async function viewSettings() {
  const cfg = await api('GET', '/api/settings');
  const st = S.state;
  const saveCfg = async (patch, msg) => { try { await api('PUT', '/api/settings', patch); toast(msg || '저장했습니다.'); render(); } catch (e) { fail(e); } };
  const keyIn = h('input', {type: 'password', placeholder: cfg.ai ? '새 키로 바꾸려면 입력' : '제미나이 API 키', autocomplete: 'off', style: 'flex:1;min-width:240px'});
  const modelIn = h('input', {value: cfg.gemini_model, style: 'width:240px', 'aria-label': '모델 이름'});
  const testOut = h('div', {class: 'small muted'});
  const local = cfg.local;
  put(main, 
    h('h1', {}, '설정'),
    !local ? h('div', {class: 'notice'}, '⚠ 설정은 프로그램을 켠 PC에서만 바꿀 수 있습니다.') : null,
    local ? h('div', {class: 'card stack'},
      h('h2', {}, '휴대폰으로 접속하기'),
      h('p', {}, 'PC와 같은 와이파이에 연결한 휴대폰 브라우저에서 아래 주소를 열고 접속 번호를 입력하세요.'),
      st.access.urls.length ? st.access.urls.map((u) => h('div', {}, h('code', {}, u))) : h('p', {class: 'muted'}, '네트워크 주소를 찾지 못했습니다. 와이파이 연결을 확인하세요.'),
      h('div', {}, '접속 번호: ', h('code', {}, cfg.pin)),
      h('p', {class: 'muted small'}, '처음 켤 때 Windows 방화벽이 물어보면 "허용"을 눌러야 휴대폰에서 접속됩니다.')) : null,
    h('div', {class: 'card stack'},
      h('h2', {}, 'AI 보조 (제미나이, 선택)'),
      h('p', {}, cfg.ai ? h('span', {class: 'chip ok'}, '✓ 키 설정됨') : h('span', {class: 'chip'}, '키 없음 · AI 없이 동작 중'),
        ' 키를 넣으면 카드 교차 확인과 지금과 모양이 다른 답지 읽기가 켜집니다. 키가 없어도 채점은 모두 됩니다.'),
      h('div', {class: 'row'}, keyIn,
        h('button', {class: 'btn', disabled: !local, onclick: () => { if (keyIn.value.trim()) saveCfg({gemini_api_key: keyIn.value.trim()}, '키를 저장했습니다.'); }}, '키 저장'),
        cfg.ai ? h('button', {class: 'btn danger', disabled: !local, onclick: () => { if (confirm('저장된 키를 지울까요?')) saveCfg({gemini_api_key: ''}, '키를 지웠습니다.'); }}, '키 지우기') : null),
      h('div', {class: 'row'}, h('label', {class: 'field'}, '모델 (auto = 자동 선택)', modelIn),
        h('button', {class: 'btn', disabled: !local, onclick: () => saveCfg({gemini_model: modelIn.value})}, '모델 저장'),
        h('button', {class: 'btn', disabled: !local || !cfg.ai, onclick: async () => {
          testOut.textContent = '연결 확인 중…';
          try { const r = await api('POST', '/api/gemini/test'); testOut.textContent = `✓ 연결 성공. 사용할 모델: ${r.model}`; }
          catch (e) { testOut.textContent = `✗ ${e.message}`; }
        }}, '연결 테스트')),
      testOut,
      h('label', {}, h('input', {type: 'checkbox', checked: cfg.ai_send_name, disabled: !local, style: 'min-height:0;margin-right:6px',
        onchange: (e) => saveCfg({ai_send_name: e.target.checked})}), '이름 칸도 AI로 보내기 (기본: 가리고 답안 칸만 보냄)')),
    h('div', {class: 'card stack'},
      h('h2', {}, 'OMR 카드 양식'),
      h('div', {class: 'row'}, h('select', {disabled: !local, onchange: (e) => saveCfg({card: e.target.value}, '양식을 바꿨습니다.')},
        cfg.cards.map((c) => h('option', {value: c.id, selected: c.id === cfg.card}, c.name)))),
      h('p', {class: 'muted small'}, `현재 양식: ${st.card.name} · ${st.card.num_questions}문항 ${st.card.num_choices}지선다`)),
    h('div', {class: 'card'},
      h('h2', {}, '데이터 보관'),
      h('p', {class: 'muted'}, '모든 기록은 프로그램 폴더 안의 data 폴더에 저장됩니다. 이 폴더를 통째로 복사해 두면 백업이 됩니다.')));
}
