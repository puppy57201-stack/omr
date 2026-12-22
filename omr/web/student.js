/* 한 회차의 학생 상세(roundStudent), 반별 추이(viewTrends), 학생 목록(viewStudents)과 학생 누적 기록(viewReport). */

/* ----- ③ 결과 > 학생: 이 회차의 기록만 ----- */
async function roundStudent(exam, sid, body) {
  const r = await api('GET', `/api/exams/${exam.id}/results`);
  const me = r.ready ? r.rows.find((x) => x.student_id === sid) : null;
  const back = h('a', {class: 'btn', href: `#/exam/${exam.id}/results`}, `← ${exam.title} 결과`);
  if (!me) { put(body, back, h('p', {class: 'notice', style: 'margin-top:14px'}, '이 회차에 확정된 카드가 없는 학생입니다.')); return; }
  const sm = r.summary, total = sm.total, st = exam.structure, wrong = new Set(me.wrong);
  const allQ = r.questions.map((q) => q.q);
  const info = (q) => r.questions[q - 1];
  const picked = (q) => answerText(me.final[q - 1]);
  const stat = (label, value, sub) => h('div', {}, h('div', {class: 'label'}, label), h('div', {class: 'value'}, value), h('div', {class: 'muted small'}, sub));
  const noPassage = r.passages.length ? null : h('div', {class: 'notice info no-print'}, '이 회차에 갈래를 넣으면 틀린 문항마다 갈래가(문학은 유형도) 나옵니다. ', h('a', {href: `#/exam/${exam.id}/key`}, '갈래 넣기'));

  put(body,
    h('div', {class: 'row spread no-print', style: 'margin-bottom:14px'}, back,
      h('div', {class: 'row'}, h('a', {class: 'btn', href: `#/students/${sid}`}, '누적 기록 보기'), h('button', {class: 'btn', onclick: () => window.print()}, '인쇄'))),
    h('div', {class: 'people no-print'}, r.rows.map((x) => h('a', {class: x.student_id === sid ? 'on' : '', href: `#/exam/${exam.id}/student/${x.student_id}`}, x.name))),
    h('div', {class: 'two', style: 'margin-bottom:18px'},
      h('div', {class: 'card hero'}, scoreRing(me.score, total),
        h('div', {class: 'grow'}, h('div', {class: 'muted'}, [exam.klass, exam.title, exam.exam_date].filter(Boolean).join(' · ')), h('h1', {}, me.name),
          h('div', {class: 'herostats'}, stat('등수', `${me.rank}등`, `${sm.n}명 중`), stat('반 평균', sm.mean, `최고 ${sm.max}`), stat('틀린 문항', `${me.wrong.length}개`, `${allQ.length}문항 중`)))),
      h('div', {class: 'card'}, h('h2', {}, '반에서의 위치'),
        h('div', {class: 'legend'}, h('span', {}, h('i', {class: 'dot'}), me.name), h('span', {}, h('i', {class: 'dot other'}), '다른 학생'), h('span', {}, h('i', {class: 'tick mean'}), '반 평균')),
        scoreStrip(r.rows, sid, sm.mean, total))),
    noPassage,
    me.wrong.length ? h('div', {class: 'card'}, h('h2', {}, `틀린 문항 ${me.wrong.length}개`),
      h('div', {class: 'table-wrap'}, h('table', {},
        h('thead', {}, h('tr', {}, h('th', {class: 'r'}, '문항'), h('th', {}, '지문'), h('th', {}, '유형'), h('th', {class: 'r'}, '배점'), h('th', {class: 'flow'}, '고른 답'), h('th', {class: 'flow'}, '정답'), h('th', {}, '반 오답률'))),
        h('tbody', {}, me.wrong.map((q) => h('tr', {}, h('td', {class: 'r'}, h('strong', {}, q)), h('td', {class: 'nowrap'}, st && st.passage[q - 1] ? areaTag(st.passage[q - 1]) : '-'),
          h('td', {class: 'nowrap'}, typeOf(st, q) || '-'), h('td', {class: 'r'}, info(q).points), h('td', {class: 'flow'}, picked(q)), h('td', {class: 'flow'}, h('strong', {}, CIRC[info(q).answer - 1])),
          h('td', {class: 'num nowrap'}, h('span', {class: 'meter'}, h('b', {style: `width:${info(q).wrong_rate}%`})), `${info(q).wrong_rate}%`))))))) : null);
}

/* ---------------- 반별 ---------------- */
async function viewTrends() {
  const t = await api('GET', `/api/trends?klass=${encodeURIComponent(curKlass())}`);
  const avg = (vals) => { const v = vals.filter((x) => x != null); return v.length ? (v.reduce((a, b) => a + b, 0) / v.length).toFixed(1) : '-'; };
  const score = (v, mean) => (v == null ? h('span', {class: 'zero'}, '-') : h('span', {class: `heat score${mean != null && v >= mean ? ' up' : ''}`}, v));
  put(main, h('div', {class: 'pagehead'}, h('h1', {}, curKlass() ? `${curKlass()} 추이` : '반 추이'), klassBar()),
    h('div', {class: 'card'}, h('div', {class: 'row spread'}, h('h2', {}, '회차별 반 점수'), h('a', {class: 'btn sm no-print', href: '/api/export.xlsx'}, '엑셀 내보내기')),
      h('div', {class: 'legend'}, h('span', {}, h('i', {}), '반 평균'), h('span', {}, h('i', {class: 'range'}), '최저~최고')), trendChart(t, null)),
    h('div', {class: 'card'},
      h('h2', {}, '점수표'), h('p', {class: 'muted small'}, '파란 칸은 그 회차의 반 평균 이상입니다. 이름을 누르면 학생별 누적 기록이 나옵니다.'),
      h('div', {class: 'table-wrap'}, h('table', {class: 'flowtable'},
        h('thead', {}, h('tr', {}, h('th', {}, '학생'), t.rounds.map((r) => h('th', {class: 'flow'}, r.title)), h('th', {class: 'r'}, '평균'))),
        h('tbody', {},
          t.students.map((x) => h('tr', {}, h('td', {}, h('a', {class: 'who', href: `#/students/${x.student_id}`}, x.name)),
            x.scores.map((v, i) => h('td', {class: 'flow'}, score(v, t.means[i]))), h('td', {class: 'r'}, h('strong', {}, avg(x.scores))))),
          h('tr', {}, h('td', {}, h('strong', {}, '반 평균')), t.means.map((v) => h('td', {class: 'flow'}, v == null ? '-' : h('strong', {}, v))), h('td', {})))))),
    areaTrendCard(t));
}

/* ---------------- 학생: 이름을 고르면 누적 기록 ---------------- */
function sparkline(scores, lo, hi) { // lo~hi는 반 전체의 점수 범위. 학생끼리 높이를 비교할 수 있다
  const at = scores.map((v, i) => [i, v]).filter((p) => p[1] != null);
  if (at.length < 2) return null;
  const W = 200, H = 44;
  const x = (i) => 5 + (i / (scores.length - 1)) * (W - 10), y = (v) => (hi === lo ? H / 2 : H - 6 - ((v - lo) / (hi - lo)) * (H - 12));
  const [li, lv] = at[at.length - 1];
  return s('svg', {class: 'spark', viewBox: `0 0 ${W} ${H}`, 'aria-hidden': 'true'},
    s('path', {d: 'M' + at.map((p) => `${x(p[0])},${y(p[1])}`).join('L')}), s('circle', {cx: x(li), cy: y(lv), r: 4}));
}

async function viewStudents() {
  const klass = curKlass();
  const t = await api('GET', `/api/trends?klass=${encodeURIComponent(klass)}`);
  const all = t.students.flatMap((x) => x.scores).filter((q) => q != null);
  const tile = (x) => {
    const v = x.scores.filter((q) => q != null);
    return h('a', {class: 'tile person', href: `#/students/${x.student_id}`}, h('span', {class: 'big'}, x.name), sparkline(x.scores, Math.min(...all), Math.max(...all)),
      h('span', {class: 'muted small'}, v.length ? `평균 ${(v.reduce((a, b) => a + b, 0) / v.length).toFixed(1)} · ${v.length}회 응시` : '기록 없음'));
  };
  put(main, h('div', {class: 'pagehead'}, h('h1', {}, klass ? `${klass} 학생` : '학생'),
      h('div', {class: 'row'}, klassBar(), h('a', {class: 'btn', href: '#/students/manage'}, '명단 관리'))),
    h('p', {class: 'muted'}, '이름을 누르면 지금까지의 모든 회차 기록이 나옵니다.'),
    t.students.length ? h('div', {class: 'tiles'}, t.students.map(tile)) : h('div', {class: 'card'}, h('p', {class: 'muted'}, '이 반에 학생이 없습니다. 명단 관리에서 등록하세요.')));
}

async function viewReport(sid) {
  const rep = await api('GET', `/api/students/${sid}/report`);
  const {name, klass} = rep.student;
  setKlass(klass);
  const members = S.state.students.filter((x) => (x.active && inKlass(x, klass)) || x.id === sid).map((x) => ({student_id: x.id, name: x.name}));
  const only = {rounds: rep.rounds, means: rep.rounds.map((x) => x.mean), students: [{student_id: sid, name, scores: rep.rounds.map((x) => x.score)}]};
  put(main,
    h('div', {class: 'row spread no-print', style: 'margin-bottom:14px'}, h('a', {class: 'btn', href: '#/students'}, '← 학생 목록'), h('button', {class: 'btn', onclick: () => window.print()}, '인쇄 / PDF 저장')),
    h('div', {class: 'people no-print'}, members.map((x) => h('a', {class: x.student_id === sid ? 'on' : '', href: `#/students/${x.student_id}`}, x.name))),
    h('div', {class: 'pagehead'}, h('h1', {}, name, h('span', {class: 'sub'}, `${klass ? klass + ' · ' : ''}모든 회차 누적`))),
    studentTiles(rep),
    h('div', {class: 'card'}, h('h2', {}, '회차별 점수'),
      h('div', {class: 'legend'}, h('span', {}, h('i', {}), name), h('span', {}, h('i', {class: 'mean'}), '반 평균')), trendChart(only, sid)),
    studentMiniCards(rep), studentAreaCards(rep), studentFlowCard(rep),
    h('div', {class: 'card'}, h('h2', {}, '회차별 기록'), h('p', {class: 'muted small'}, '회차를 누르면 그 회차의 상세가 나옵니다.'),
      h('div', {class: 'table-wrap'}, h('table', {},
        h('thead', {}, h('tr', {}, h('th', {}, '회차'), h('th', {}, '날짜'), h('th', {class: 'r'}, '점수'), h('th', {class: 'r'}, '등수'), h('th', {class: 'r'}, '반 평균'), h('th', {}, '틀린 문항'))),
        h('tbody', {}, rep.rounds.map((x) => h('tr', {},
          h('td', {class: 'nowrap'}, x.score != null ? h('a', {class: 'who', href: `#/exam/${x.exam_id}/student/${sid}`}, x.title) : x.title), h('td', {class: 'num nowrap'}, x.exam_date || '-'),
          h('td', {class: 'r'}, x.score == null ? (x.absent ? '결시' : '-') : h('strong', {}, x.score)),
          h('td', {class: 'r'}, x.rank ? `${x.rank}/${x.n}` : '-'), h('td', {class: 'r'}, x.mean == null ? '-' : x.mean),
          h('td', {}, x.wrong && x.wrong.length ? h('div', {class: 'wrongs'}, x.wrong.map((q) => h('span', {}, q))) : (x.score == null ? '-' : '없음')))))))));
}
