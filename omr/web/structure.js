/* 지문·유형 입력: 이름을 고르고 문항 번호 위를 드래그하면 끝. 놓는 순간 저장된다. */
// 시험지에 나오는 순서. 영역은 화법과 언어 / 독서와 작문 / 문학. '복합'은 두 갈래를 한 지문에서 함께 묻는 것
const PASSAGES = ['화법과 언어 복합', '화법', '언어', '인문', '경제', '과학기술', '기타', '가나복합', '독서와 작문 복합', '작문',
  '고전시가', '고전소설', '현대시', '현대소설'];
const OPTIONAL = ['기타']; // 놓은 뒤 저절로 넘어갈 때 건너뛰는 갈래(필요할 때만 직접 누른다)
const QTYPES = ['표현법', '내용일치', '보기문제'];
const ERASE = '';
const baseName = (name) => name.replace(/\s*\d+$/, ''); // '과학기술 2' -> '과학기술'. 누적에서는 같은 갈래로 합친다(omr/structure.py area)

// 갈래를 알아보는 앞글자. omr/structure.py와 같아야 한다.
const passageKind = (name) => (/^(독서|작문|인문|경제|과학|기술|사회|예술|철학|법|주제|기타|가나)/.test(name) ? 'read'
  : /^(고전|현대|문학|수필|극|갈래)/.test(name) ? 'lit' : /^(화법|언어|문법|매체)/.test(name) ? 'talk' : 'etc');
const hasType = (name) => passageKind(name) === 'lit'; // 유형은 문학 지문만 나눈다
const canRepeat = (name) => Boolean(name); // 한 번 끈 것이 지문 하나. 같은 갈래를 다른 문항에 또 끌면 지문이 하나 더 생긴다('화법 2')

/* [1,2,3,5] -> "1~3, 5" */
function rangeText(qs) {
  const out = [];
  qs.forEach((q) => {
    const last = out[out.length - 1];
    if (last && last[1] === q - 1) last[1] = q; else out.push([q, q]);
  });
  return out.map(([a, b]) => (a === b ? `${a}` : `${a}~${b}`)).join(', ');
}

/* 번호 칸(data-q) 위를 끌면 onPick([문항 번호들])을 부른다. 마우스·손가락·펜 모두 된다.
   번호순으로 이어서 고르되, 칸에 data-r(줄)이 있으면 네모 모양으로 고른다(세로로 끌어 여러 지문을 한 번에). */
function dragPick(box, onPick) {
  let from = null, to = null;
  const at = (e) => {
    const el = document.elementFromPoint(e.clientX, e.clientY);
    const cell = el && el.closest('[data-q]');
    return cell && box.contains(cell) ? cell : null;
  };
  const between = (v, a, b) => v >= Math.min(a, b) && v <= Math.max(a, b);
  const picked = () => {
    if (!from) return [];
    const keys = from.dataset.r === undefined ? ['q'] : ['r', 'c'];
    return [...box.querySelectorAll('[data-q]')].filter((el) => keys.every((k) => between(+el.dataset[k], +from.dataset[k], +to.dataset[k])));
  };
  const paint = () => {
    const on = new Set(picked());
    box.querySelectorAll('[data-q]').forEach((el) => el.classList.toggle('drag', on.has(el)));
  };
  box.addEventListener('pointerdown', (e) => {
    const cell = e.button === 0 ? at(e) : null;
    if (!cell) return;
    e.preventDefault();
    if (document.activeElement) document.activeElement.blur(); // 입력하던 제목이 있으면 먼저 저장된다
    from = to = cell;
    box.setPointerCapture(e.pointerId);
    paint();
  });
  box.addEventListener('pointermove', (e) => {
    const cell = from && at(e);
    if (cell && cell !== to) { to = cell; paint(); }
  });
  box.addEventListener('pointerup', () => {
    if (!from) return;
    const qs = picked().map((el) => +el.dataset.q);
    from = to = null;
    paint();
    onPick(qs);
  });
  box.addEventListener('pointercancel', () => { from = to = null; paint(); });
  box.addEventListener('click', (e) => { // 키보드(엔터)로 누른 경우
    const cell = e.detail === 0 && e.target.closest('[data-q]');
    if (cell) onPick([+cell.dataset.q]);
  });
}

function structureCard(exam) {
  const nq = exam.answers.length;
  const copy = (x) => JSON.parse(JSON.stringify(x));
  let d = exam.structure ? copy(exam.structure) : {passage: Array(nq).fill(''), type: Array(nq).fill(''), titles: {}};
  const dropTypes = () => { d.type = d.type.map((t, i) => (hasType(d.passage[i]) ? t : '')); }; // 문학이 아닌 문항의 유형은 지운다
  dropTypes();
  const past = [];
  const extraP = new Set(), extraT = new Set(); // 이번에 직접 추가한 이름
  const everyExam = S.state.exams.map((e) => e.structure).filter(Boolean);
  const passageNames = () => { // '과학기술 2'처럼 번호가 붙은 것은 이 회차에 있을 때만, 원래 이름 옆에
    const mine = [...new Set([...d.passage, ...extraP])].filter((n) => n && n !== baseName(n)).sort();
    const bases = [...new Set([...PASSAGES, ...everyExam.flatMap((x) => x.passage), ...d.passage, ...extraP].map(baseName))].filter(Boolean);
    return bases.flatMap((b) => [b, ...mine.filter((n) => baseName(n) === b)]);
  };
  const typeNames = () => [...new Set([...QTYPES, ...everyExam.flatMap((x) => x.type), ...extraT])].filter(Boolean);
  const qsOf = (key, name) => d[key].flatMap((v, i) => (v === name ? [i + 1] : []));
  const nextPassage = (after) => { // 방금 넣은 갈래의 다음 것. 건너뛴 갈래(이번 시험지에 없는 경제 등)로 되돌아가지 않는다
    const rest = PASSAGES.filter((n) => !OPTIONAL.includes(n) && !d.passage.includes(n));
    return rest.find((n) => PASSAGES.indexOf(n) > PASSAGES.indexOf(baseName(after || ''))) ?? rest[0];
  };
  // 이미 넣은 갈래를 다른 문항에 또 끌면 새 지문('과학기술 2'), 겹치게 끌면 그 지문의 범위를 고친다
  const target = (name, qs) => {
    if (!canRepeat(name) || !d.passage.includes(name)) return name;
    const base = baseName(name), hit = qs.map((q) => d.passage[q - 1]).find((n) => n && baseName(n) === base);
    if (hit) return hit;
    if (!d.passage.includes(base)) return base;
    let k = 2;
    while (d.passage.includes(`${base} ${k}`)) k += 1;
    return `${base} ${k}`;
  };
  // 다음에 넣을 갈래. 다 넣었으면 null(아무것도 고르지 않음): 무심코 끌어도 지워지거나 바뀌지 않는다
  const nextBrush = () => (d.passage.every(Boolean) ? null : nextPassage() ?? null);
  let brushP = nextBrush(), brushT = QTYPES[0];

  const status = h('span', {class: 'chip'}, exam.structure ? '✓ 저장됨' : '아직 입력 전');
  let queue = Promise.resolve();
  const save = () => {
    const snapshot = copy(d);
    exam.structure = snapshot;
    status.className = 'chip'; status.textContent = '저장 중…';
    queue = queue.then(() => api('PUT', `/api/exams/${exam.id}`, {structure: snapshot}))
      .then(() => { status.className = 'chip ok'; status.textContent = '✓ 자동 저장됨'; })
      .catch((e) => { status.className = 'chip bad'; status.textContent = '⚠ 저장 실패'; fail(e); });
  };
  const change = (fn) => { past.push(copy(d)); fn(); save(); draw(); };

  const pBar = h('div', {class: 'brushes'}), tBar = h('div', {class: 'brushes'});
  const pHint = h('p', {class: 'hint'}), tHint = h('p', {class: 'hint'});
  const pGrid = h('div', {class: 'cells'}), tRows = h('div', {class: 'typerows'});
  const typeBody = h('div', {});
  const typeEmpty = h('div', {class: 'notice info', style: 'margin:0'}, '1단계에서 문학 지문(고전시가·고전소설·현대시·현대소설)을 끌어 놓으면 그 문항들이 여기에 나옵니다. 문항마다 표현법·내용일치·보기문제를 드래그로 정합니다. 유형은 문학만 나눕니다.');
  const undoBtn = h('button', {class: 'btn sm', onclick: () => { if (past.length) { d = past.pop(); save(); draw(); } }}, '되돌리기');
  const prev = S.state.exams.filter((e) => e.klass === exam.klass && e.round_no < exam.round_no && e.structure && e.structure.passage.some(Boolean)).pop();

  const brush = (name, on, label, pick, kind) => h('button', {class: `brush ${kind || ''}${on ? ' on' : ''}`, 'aria-pressed': on, onclick: pick}, name || '✕',
    h('small', {}, label || '–'));
  const adder = (what, add) => h('button', {class: 'brush add', onclick: () => {
    const name = (prompt(`추가할 ${what} 이름 (예: ${what === '지문' ? '예술, 사회, 갈래복합' : '어휘, 추론'})`) || '').trim().slice(0, 20);
    if (name) { add(name); draw(); }
  }}, '＋ 직접', h('small', {}, '추가'));

  const cell = (q, label, cls, r, c, full = label) => h('button', {class: `cell ${cls}`, 'data-q': q, 'data-r': r, 'data-c': c, 'aria-label': `${q}번 ${full || '미입력'}`}, h('b', {}, q), h('span', {}, label));

  function draw() {
    undoBtn.disabled = !past.length;
    if (brushP === null || (brushP === ERASE && !d.passage.some(Boolean))) brushP = nextBrush();
    // 1단계: 지문
    put(pBar, passageNames().map((n) => brush(n, brushP === n, rangeText(qsOf('passage', n)), () => { brushP = n; draw(); }, passageKind(n))),
      adder('지문', (n) => { extraP.add(n); brushP = n; }), brush(ERASE, brushP === ERASE, '지우기', () => { brushP = ERASE; draw(); }));
    const left = d.passage.flatMap((v, i) => (v ? [] : [i + 1]));
    put(pHint, brushP === ERASE ? '지울 문항을 누르거나 드래그하세요.'
      : brushP === null ? (left.length ? `남은 문항 ${rangeText(left)}. 위에서 갈래를 누르고 드래그하세요.` : `✓ ${nq}문항 모두 갈래를 정했습니다. 고치려면 위에서 갈래를 누르고 다시 드래그하세요.`)
      : canRepeat(brushP) && d.passage.includes(brushP) ? [h('strong', {}, brushP), `은(는) ${rangeText(qsOf('passage', brushP))}번에 있습니다. 다른 문항을 끌면 같은 갈래의 지문이 하나 더 생기고, 겹치게 끌면 범위를 고칩니다. 바로 옆 칸을 하나만 누르면 그 문항이 더해집니다.`]
      : [h('strong', {}, brushP), ' 문항을 첫 번호부터 끝 번호까지 드래그하세요. 놓으면 다음 지문으로 넘어갑니다.', left.length && left.length < nq ? ` (남은 문항 ${rangeText(left)})` : '']);
    const cols = matchMedia('(max-width: 700px)').matches ? 9 : 15;
    put(pGrid, d.passage.map((name, i) => {
      const first = name !== d.passage[i - 1], last = name !== d.passage[i + 1];
      return cell(i + 1, first || i % cols === 0 ? name : '', name ? `${passageKind(name)}${first ? ' first' : ''}${last ? ' last' : ''}` : 'first last', undefined, undefined, name);
    }));
    // 2단계: 유형 (문학만)
    const groups = [...new Set(d.passage)].filter(hasType);
    typeBody.hidden = !groups.length;
    typeEmpty.hidden = Boolean(groups.length);
    const blanks = groups.flatMap((n) => qsOf('passage', n)).filter((q) => !d.type[q - 1]);
    put(tBar, typeNames().map((n) => brush(n, brushT === n, (qsOf('type', n).length || '') && `${qsOf('type', n).length}문항`, () => { brushT = n; draw(); })),
      adder('유형', (n) => { extraT.add(n); brushT = n; }), brush(ERASE, brushT === ERASE, '지우기', () => { brushT = ERASE; draw(); }));
    put(tHint, brushT === ERASE ? '유형을 지울 문항을 누르거나 드래그하세요.' : [h('strong', {}, brushT), '에 해당하는 문항을 누르거나 드래그하세요. 세로로 끌면 여러 지문을 한 번에 칠합니다. ',
      blanks.length ? h('button', {class: 'btn sm', onclick: () => change(() => { blanks.forEach((q) => { d.type[q - 1] = brushT; }); })}, `남은 ${blanks.length}문항 모두 ${brushT}`) : '✓ 모두 입력했습니다.']);
    put(tRows, groups.map((n, r) => h('div', {class: 'typerow'},
      h('div', {class: 'who'}, h('strong', {}, n),
        h('input', {value: d.titles[n] || '', placeholder: '작품·글 제목 (선택)', maxlength: 60, 'aria-label': `${n} 제목`, onchange: (e) => {
          const v = e.target.value.trim();
          past.push(copy(d));
          if (v) d.titles[n] = v; else delete d.titles[n];
          undoBtn.disabled = false;
          save();
        }})),
      h('div', {class: 'typecells'}, qsOf('passage', n).map((q, c) => cell(q, d.type[q - 1], d.type[q - 1] ? (d.type[q - 1] === brushT ? 'typed same' : 'typed') : '', r, c))))));
  }

  dragPick(pGrid, (qs) => {
    if (brushP === null) { toast('위에서 갈래를 먼저 눌러 주세요.', true); return; }
    const one = brushP !== ERASE && qs.length === 1; // 한 칸만 누름: 있던 범위를 지우지 않고 그 문항만 더한다
    const same = (v) => v === brushP || (Boolean(v) && brushP === baseName(brushP) && baseName(v) === brushP);
    if (one ? same(d.passage[qs[0] - 1]) : qs.every((q) => d.passage[q - 1] === brushP && brushP === ERASE)) return;
    const near = one ? [d.passage[qs[0] - 2], d.passage[qs[0]]].filter(same) : [];
    change(() => {
      const name = near.find((v) => v === brushP) || near[0] || target(brushP, qs);
      if (name !== brushP) toast(`${name}: ${rangeText(qs)}번`);
      if (name && !one) d.passage = d.passage.map((v) => (v === name ? '' : v));
      qs.forEach((q) => { d.passage[q - 1] = name; });
      dropTypes();
      Object.keys(d.titles).forEach((k) => { if (!d.passage.includes(k)) delete d.titles[k]; });
      if (name) brushP = one ? name : nextPassage(name) ?? name; // 한 칸씩 누를 때는 갈래를 넘기지 않는다
      if (d.passage.every(Boolean)) brushP = null;
    });
  });
  dragPick(tRows, (qs) => change(() => { qs.forEach((q) => { d.type[q - 1] = brushT; }); }));

  put(typeBody, tBar, tHint, tRows);
  draw();
  return h('div', {class: 'card structure'},
    h('div', {class: 'row spread', style: 'margin-bottom:10px'},
      h('div', {}, h('h2', {style: 'display:inline;margin-right:10px'}, '지문·유형'), status),
      h('div', {class: 'row'},
        prev ? h('button', {class: 'btn sm', onclick: () => change(() => {
          d = copy(prev.structure);
          dropTypes();
          d.titles = {}; // 작품은 회차마다 다르므로 제목은 가져오지 않는다
          brushP = nextBrush();
        })}, `${prev.title} 구성 가져오기`) : null, undoBtn)),
    h('h3', {}, '1단계. 갈래(지문) 나누기'), pBar, pHint, pGrid,
    h('h3', {}, '2단계. 문항마다 유형 정하기 (문학만)'), typeEmpty, typeBody);
}

/* 틀린 정도를 주황 농도로. rate는 0~100 */
const heat = (rate) => `--p:${Math.min(80, Math.round(rate * 0.8))}%`;
const typeOf = (st, q) => (st && hasType(st.passage[q - 1]) ? st.type[q - 1] : ''); // 유형은 문학 문항만 센다
const areaTag = (name) => h('span', {class: `tag ${passageKind(name)}`}, name);

/* ----- 결과: 해설할 지문 찾기 -----
   지문마다 학생을 틀린 개수로 나눠 쌓는다. 순서는 한 학생을 2문항까지만 쳐서 정한다(structure.py breakdown). */
function structureResults(exam, r) {
  const n = r.summary.n;
  if (!n) return null;
  if (!r.passages.length) {
    return h('div', {class: 'notice info no-print'}, '정답 탭에서 지문을 드래그로 넣으면 어떤 지문에서 많이 틀렸는지 볼 수 있습니다. ', h('a', {href: `#/exam/${exam.id}/key`}, '지문 넣기'));
  }
  const missed = (x) => n - x.spread[0]; // 이 지문에서 하나라도 틀린 학생 수
  return h('div', {class: 'card'}, h('h2', {}, '학생 × 지문'), h('p', {class: 'muted small'}, '지문마다 틀린 문항 수입니다. 많이 틀릴수록 진합니다. 맨 아래 줄은 그 지문에서 한 문항이라도 틀린 학생 수입니다.'),
    h('div', {class: 'table-wrap'}, h('table', {class: 'flowtable'},
      h('thead', {}, h('tr', {}, h('th', {}, '학생'), r.passages.map((x) => h('th', {class: 'flow'}, areaTag(x.name), h('div', {class: 'muted'}, `${rangeText(x.qs)}번`))))),
      h('tbody', {}, r.rows.map((row) => h('tr', {}, h('td', {}, row.name), r.passages.map((x) => {
        const w = x.students.find((p) => p.student_id === row.student_id).wrong;
        return h('td', {class: 'flow'}, w ? hoverable(h('span', {class: 'heat', style: heat((100 * w) / x.qs.length)}, w), `${row.name} · ${x.name}: ${x.qs.length}문항 중 ${w}개 오답`) : h('span', {class: 'zero'}, '·'));
      }))), h('tr', {class: 'sum'}, h('td', {}, h('strong', {}, '틀린 학생')), r.passages.map((x) => h('td', {class: 'flow'},
        hoverable(h('strong', {}, `${missed(x)}명`), `${x.name} · ${n}명 중 ${missed(x)}명이 틀림${x.missed.map((m) => `\n${m.q}번 ${m.n_wrong}명 오답`).join('')}`))))))));
}

/* 반별: 회차별 반 오답률 표 */
function areaTrendCard(t) {
  if (!t.areas.length) return null;
  const worst = (a, b) => b.total - a.total;
  const cell = (v, what) => h('td', {class: 'flow'}, v == null ? h('span', {class: 'zero'}, '-') : hoverable(h('span', {class: 'heat', style: heat(v * 1.4)}, `${Math.round(v)}%`), `${what}: ${v}%`));
  const row = (x) => h('tr', {}, h('td', {}, areaTag(x.name)),
    x.rates.map((v, i) => cell(v, `${t.rounds[i].title} ${x.name} 반 오답률`)), h('td', {class: 'r'}, h('strong', {}, `${x.total}%`)));
  return h('div', {class: 'card'}, h('h2', {}, '갈래별 반 오답률'),
    h('p', {class: 'muted small'}, '학생들이 틀린 개수의 합 ÷ (문항 수 × 응시한 학생 수). 많이 틀린 순서이고, 높을수록 진합니다.'),
    h('div', {class: 'table-wrap'}, h('table', {class: 'flowtable'},
      h('thead', {}, h('tr', {}, h('th', {}, ''), t.rounds.map((r) => h('th', {class: 'flow'}, r.title)), h('th', {class: 'r'}, '전체'))),
      h('tbody', {}, [...t.areas].sort(worst).map(row)))));
}

const TOP_MIN = 3;
/* 학생 페이지: 갈래별·유형별로 무엇을 많이 틀리는지. 막대는 학생, 세로선은 반 전체. */
function studentAreaCards(rep) {
  const worst = (a, b) => b.mine - a.mine || b.mine_wrong - a.mine_wrong;
  const solved = (items) => items.filter((x) => x.mine_asked).sort(worst);
  const areas = solved(rep.areas), types = solved(rep.types);
  if (!areas.length) {
    return h('div', {class: 'notice info no-print'}, '이 학생이 본 회차에 지문·유형을 넣으면 갈래별·유형별로 무엇을 많이 틀리는지 여기에 나옵니다. 회차의 ① 정답 화면에서 넣을 수 있습니다.');
  }
  const scale = (items) => 100 / Math.max(10, ...items.flatMap((x) => [x.mine, x.total]));
  const bar = (x, k, label) => h('div', {class: 'vsrow'},
    h('div', {class: 'nm'}, label),
    hoverable(h('div', {class: 'vs'}, h('div', {class: 'fill', style: `width:${x.mine * k}%`}), h('i', {style: `left:${x.total * k}%`})),
      `${x.name}: ${x.mine_asked}문항 중 ${x.mine_wrong}개 오답 (${x.mine}%)\n반 전체 ${x.total}%`),
    h('div', {class: 'pv'}, h('strong', {}, `${x.mine}%`), h('span', {class: 'muted small'}, ` ${x.mine_wrong}/${x.mine_asked}`)));
  const legend = () => h('div', {class: 'legend'}, h('span', {}, h('i', {class: 'box'}), `${rep.student.name} 오답률`), h('span', {}, h('i', {class: 'tick'}), '반 전체'));
  const ka = scale(areas), kt = scale(types);
  const enough = rep.type_areas.filter((x) => x.mine_asked >= TOP_MIN); // 한두 문항만 푼 조합이 100%로 맨 위에 오지 않게
  const top = solved(enough).filter((x) => x.mine_wrong).slice(0, 3);
  return [
    h('div', {class: 'two', style: 'margin-bottom:18px'},
      h('div', {class: 'card'}, h('h2', {}, '갈래별 오답률'), h('p', {class: 'muted small'}, '모든 회차를 합친 값. 많이 틀린 순서'), legend(),
        areas.map((x) => bar(x, ka, areaTag(x.name)))),
      h('div', {class: 'card'}, h('h2', {}, '유형별 오답률'),
        types.length ? [h('p', {class: 'muted small'}, '모든 회차의 문학 문항만. 많이 틀린 순서'), legend(), types.map((x) => bar(x, kt, x.name))]
          : h('p', {class: 'muted'}, '정답 화면의 2단계에서 문학 문항의 유형을 넣으면 나옵니다.'))),
    types.length ? h('div', {class: 'card'}, h('h2', {}, '갈래 × 유형 TOP 3'),
      h('p', {class: 'muted small'}, `모든 회차를 합쳐 오답률이 높은 조합입니다. ${TOP_MIN}문항 이상 푼 조합만 셉니다.`),
      top.length ? h('div', {class: 'top3'}, top.map((x, i) => h('div', {}, h('span', {class: 'rank'}, i + 1),
        h('div', {}, h('div', {class: 'row', style: 'gap:7px'}, areaTag(x.area), h('strong', {}, x.type)),
          h('div', {class: 'big'}, `${x.mine}%`), h('div', {class: 'muted small'}, `${x.mine_asked}문항 중 ${x.mine_wrong}개 틀림 · 반 전체 ${x.total}%`)))))
        : h('p', {class: 'muted'}, enough.length ? '틀린 문항이 없습니다.' : '회차가 더 쌓이면 나옵니다.')) : null,
  ];
}

/* 학생 페이지 맨 위: 숫자 요약 */
function studentTiles(rep) {
  const taken = rep.rounds.filter((x) => x.score != null);
  if (!taken.length) return null;
  const avg = (v) => v.reduce((a, b) => a + b, 0) / v.length;
  const last = taken[taken.length - 1], mine = avg(taken.map((x) => x.score)), klass = avg(taken.map((x) => x.mean));
  const most = (items) => items.filter((x) => x.mine_wrong).sort((a, b) => b.mine - a.mine || b.mine_wrong - a.mine_wrong)[0];
  const area = most(rep.areas), type = most(rep.types);
  const tile = (label, value, sub) => h('div', {class: 'stat'}, h('div', {class: 'label'}, label), h('div', {class: 'value'}, value), h('div', {class: 'muted small'}, sub));
  const missTile = (label, x) => (x ? tile(label, x.name, `${x.mine_asked}문항 중 ${x.mine_wrong}개 · ${x.mine}%`) : null);
  return h('div', {class: 'stats'},
    tile('최근 점수', `${last.score}점`, `${last.title} · 반 평균 ${last.mean}`),
    tile('최근 등수', `${last.rank}등`, `${last.n}명 중`),
    tile('평균 점수', mine.toFixed(1), `${taken.length}회 응시 · 반 평균 ${klass.toFixed(1)}`),
    missTile('가장 많이 틀린 갈래', area), missTile('가장 많이 틀린 유형', type));
}

/* 학생 페이지: 갈래와 유형의 회차별 오답률. 선이 겹치지 않게 하나씩 작은 그래프로 나눈다. */
function studentMiniCards(rep) {
  const shown = (items) => items.filter((x) => x.mine_rounds.filter((v) => v[1]).length >= 2).sort((a, b) => b.mine - a.mine);
  const areas = shown(rep.areas), types = shown(rep.types);
  if (!areas.length) return null;
  const order = (x) => (PASSAGES.includes(x.name) ? PASSAGES.indexOf(x.name) : 99);
  const kinds = [['talk', '화법과 언어'], ['read', '독서와 작문'], ['lit', '문학'], ['etc', '기타']]
    .map(([k, label]) => [label, areas.filter((x) => passageKind(x.name) === k).sort((a, b) => order(a) - order(b))]).filter((v) => v[1].length);
  const rate = (v) => (v[1] ? Math.round((1000 * v[0]) / v[1]) / 10 : null);
  const top = Math.max(20, ...[...areas, ...types].flatMap((x) => [...x.mine_rounds.map(rate), ...x.rates]).filter((v) => v != null));
  const yMax = Math.min(100, Math.ceil(top / 20) * 20);
  const mini = (x) => h('div', {class: 'mini'},
    h('div', {class: 'row spread'}, h('strong', {}, x.name), h('span', {class: 'muted small'}, `전체 ${x.mine}%`)),
    miniChart(rep.rounds.map((r) => r.title), x.mine_rounds.map(rate), x.rates, yMax,
      (i) => `${rep.rounds[i].title} ${x.name}\n${rep.student.name}: ${x.mine_rounds[i][1] ? `${rate(x.mine_rounds[i])}% (${x.mine_rounds[i][0]}/${x.mine_rounds[i][1]})` : '기록 없음'}\n반 전체: ${x.rates[i] == null ? '-' : x.rates[i] + '%'}`));
  return h('div', {class: 'card'}, h('h2', {}, '회차별 오답률'),
    h('p', {class: 'muted small'}, '위로 갈수록 많이 틀린 것입니다. 한 회차의 문항이 적은 갈래는 한 문제에도 크게 움직입니다.'),
    h('div', {class: 'legend'}, h('span', {}, h('i', {}), rep.student.name), h('span', {}, h('i', {class: 'mean'}), '반 전체')),
    kinds.map(([label, items]) => [h('h3', {style: 'margin-top:18px'}, label), h('div', {class: 'minis'}, items.map(mini))]),
    types.length ? [h('h3', {style: 'margin-top:18px'}, '문제 유형'), h('div', {class: 'minis'}, types.map(mini))] : null);
}

/* 학생 페이지: 갈래와 유형마다 회차별로 몇 개 틀렸는지 */
function studentFlowCard(rep) {
  const has = rep.rounds.map((_, i) => rep.areas.some((x) => x.mine_rounds[i][1]));
  if (has.filter(Boolean).length < 2) return null;
  const solved = (items) => items.filter((x) => x.mine_asked).sort((a, b) => b.mine - a.mine || b.mine_wrong - a.mine_wrong);
  const cell = (x, v, i) => {
    if (!v[1]) return h('td', {class: 'flow'}, h('span', {class: 'zero'}, '-'));
    const rate = Math.round((100 * v[0]) / v[1]);
    return h('td', {class: 'flow'}, hoverable(h('span', {class: v[0] ? 'heat' : 'heat none', style: heat(rate)}, `${v[0]}/${v[1]}`),
      `${rep.rounds[i].title} ${x.name}: ${v[1]}문항 중 ${v[0]}개 오답 (${rate}%)\n반 전체 ${x.rates[i]}%`));
  };
  const row = (x, label) => h('tr', {}, h('td', {}, label),
    x.mine_rounds.map((v, i) => cell(x, v, i)), h('td', {class: 'r'}, h('strong', {}, `${x.mine}%`)));
  const title = (t) => h('tr', {class: 'band'}, h('th', {colspan: rep.rounds.length + 2}, t));
  const areas = solved(rep.areas), types = solved(rep.types);
  return h('div', {class: 'card'}, h('h2', {}, '회차별 틀린 개수'),
    h('p', {class: 'muted small'}, '틀린 개수/푼 문항 수. 많이 틀릴수록 진합니다.'),
    h('div', {class: 'table-wrap'}, h('table', {class: 'flowtable'},
      h('thead', {}, h('tr', {}, h('th', {}, ''), rep.rounds.map((r) => h('th', {class: 'flow'}, r.title)), h('th', {class: 'r'}, '전체'))),
      h('tbody', {}, title('갈래'), areas.map((x) => row(x, areaTag(x.name))), types.length ? [title('문제 유형'), types.map((x) => row(x, h('strong', {}, x.name)))] : null))));
}
