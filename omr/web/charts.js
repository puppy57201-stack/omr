/* DOM 도우미와 차트(SVG). 외부 라이브러리 없이 동작한다. */
const SVGNS = 'http://www.w3.org/2000/svg';

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'value' || k === 'checked' || k === 'disabled' || k === 'selected' || k === 'hidden') el[k] = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid == null || kid === false) continue;
    el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

function s(tag, attrs, ...kids) {
  const el = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid == null || kid === false) continue;
    el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

const Tip = {
  el: null,
  show(evt, text) {
    const el = this.el || (this.el = document.getElementById('tip'));
    el.textContent = text;
    el.hidden = false;
    let x, y;
    if (evt.clientX != null && evt.type !== 'focus') { x = evt.clientX + 14; y = evt.clientY + 14; }
    else { const r = evt.target.getBoundingClientRect(); x = r.left + r.width / 2; y = r.top + 8; }
    const w = el.offsetWidth, hh = el.offsetHeight;
    el.style.left = Math.max(6, Math.min(x, innerWidth - w - 6)) + 'px';
    el.style.top = Math.max(6, Math.min(y, innerHeight - hh - 6)) + 'px';
  },
  hide() { if (this.el) this.el.hidden = true; },
};

function hoverable(el, text) {
  el.setAttribute('tabindex', '0');
  el.setAttribute('aria-label', text.replace(/\n/g, ', '));
  el.addEventListener('mousemove', (e) => Tip.show(e, text));
  el.addEventListener('mouseleave', () => Tip.hide());
  el.addEventListener('focus', (e) => Tip.show(e, text));
  el.addEventListener('blur', () => Tip.hide());
  return el;
}

/* 점수 분포: 구간별 학생 수 막대 */
function histogramChart(labels, counts) {
  const W = innerWidth < 600 ? 360 : 560, H = 250, m = {l: 30, r: 8, t: 20, b: 44};
  const pw = W - m.l - m.r, ph = H - m.t - m.b;
  const maxC = Math.max(1, ...counts);
  const step = Math.max(1, Math.ceil(maxC / 4));
  const yMax = Math.ceil(maxC / step) * step;
  const y = (v) => m.t + ph - (v / yMax) * ph;
  const band = pw / labels.length, bw = Math.min(24, band * 0.6);
  const svg = s('svg', {class: 'chart', viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': '점수 구간별 학생 수'});
  for (let v = 0; v <= yMax; v += step) {
    svg.append(s('line', {class: v === 0 ? 'axisline' : 'gridline', x1: m.l, x2: W - m.r, y1: y(v), y2: y(v)}),
      s('text', {x: m.l - 6, y: y(v) + 4, 'text-anchor': 'end'}, v));
  }
  labels.forEach((lab, i) => {
    const cx = m.l + band * (i + 0.5), c = counts[i];
    if (c > 0) {
      const top = y(c), bh = y(0) - top, r = Math.min(4, bh), x0 = cx - bw / 2;
      svg.append(s('path', {class: 'bar', d: `M${x0},${y(0)}V${top + r}Q${x0},${top} ${x0 + r},${top}H${x0 + bw - r}Q${x0 + bw},${top} ${x0 + bw},${top + r}V${y(0)}Z`}),
        s('text', {class: 'val', x: cx, y: top - 5, 'text-anchor': 'middle'}, c));
    }
    if (W > 400 || i % 2) svg.append(s('text', {x: cx, y: H - m.b + 16, 'text-anchor': 'middle'}, lab));
    svg.append(hoverable(s('rect', {class: 'hot', x: cx - band / 2, y: m.t, width: band, height: ph}), `${lab}점: ${c}명`));
  });
  svg.append(s('text', {x: m.l + pw / 2, y: H - 6, 'text-anchor': 'middle'}, '점수 구간'));
  return svg;
}

/* 점수 추이: 학생을 주면 그 학생과 반 평균, 안 주면 반 평균과 최저~최고 범위 */
function trendChart(data, selectedId) {
  const W = innerWidth < 600 ? 360 : 960, H = W < 400 ? 230 : 290, m = {l: 34, r: 24, t: 24, b: 32};
  const pw = W - m.l - m.r, ph = H - m.t - m.b;
  const n = data.rounds.length;
  const sel = data.students.find((st) => st.student_id === selectedId);
  const all = data.students.flatMap((st) => st.scores).concat(data.means).filter((v) => v != null);
  const svg = s('svg', {class: 'chart', viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': '회차별 점수 추이'});
  if (!n || !all.length) {
    svg.append(s('text', {x: W / 2, y: H / 2, 'text-anchor': 'middle'}, '아직 채점된 회차가 없습니다.'));
    return svg;
  }
  const yMax = Math.max(100, ...all);
  const yMin = Math.max(0, Math.floor((Math.min(...all) - 5) / 10) * 10);
  const step = yMax - yMin > 60 ? 20 : 10;
  const x = (i) => (n === 1 ? m.l + pw / 2 : m.l + 22 + ((pw - 34) * i) / (n - 1));
  const y = (v) => m.t + ph - ((v - yMin) / (yMax - yMin)) * ph;
  for (let v = yMin; v <= yMax; v += step) {
    svg.append(s('line', {class: v === yMin ? 'axisline' : 'gridline', x1: m.l, x2: W - m.r, y1: y(v), y2: y(v)}),
      s('text', {x: m.l - 6, y: y(v) + 4, 'text-anchor': 'end'}, v));
  }
  data.rounds.forEach((r, i) => svg.append(s('text', {x: x(i), y: H - m.b + 18, 'text-anchor': 'middle'}, r.title)));
  const path = (vals) => {
    let d = '', pen = false;
    vals.forEach((v, i) => {
      if (v == null) { pen = false; return; }
      d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
      pen = true;
    });
    return d;
  };
  const label = (vals) => vals.forEach((v, i) => { if (v != null) svg.append(s('text', {class: 'val', x: x(i), y: y(v) - 11, 'text-anchor': 'middle'}, v)); });
  const low = [], high = [];
  if (!sel) { // 반 전체: 최저~최고 범위와 평균
    data.rounds.forEach((r, i) => {
      const v = data.students.map((st) => st.scores[i]).filter((q) => q != null);
      low.push(v.length ? Math.min(...v) : null); high.push(v.length ? Math.max(...v) : null);
    });
    const at = data.rounds.map((r, i) => i).filter((i) => low[i] != null);
    svg.append(s('path', {class: 'range', d: 'M' + [...at.map((i) => `${x(i)},${y(high[i])}`), ...[...at].reverse().map((i) => `${x(i)},${y(low[i])}`)].join('L') + 'Z'}),
      s('path', {class: 'line-main', d: path(data.means)}));
    data.means.forEach((v, i) => { if (v != null) svg.append(s('circle', {class: 'dot-main', cx: x(i), cy: y(v), r: 5})); });
    label(data.means);
  } else {
    svg.append(s('path', {class: 'line-mean', d: path(data.means)}));
    data.means.forEach((v, i) => { if (v != null) svg.append(s('circle', {class: 'dot-mean', cx: x(i), cy: y(v), r: 3.5})); });
  }
  if (sel) {
    svg.append(s('path', {class: 'line-main', d: path(sel.scores)}));
    sel.scores.forEach((v, i) => {
      if (v == null) return;
      svg.append(s('circle', {class: 'dot-main', cx: x(i), cy: y(v), r: 5}));
    });
    label(sel.scores);
  }
  const cross = s('line', {class: 'cross', y1: m.t, y2: m.t + ph, visibility: 'hidden'});
  svg.append(cross);
  const bandW = n === 1 ? pw : pw / (n - 1);
  data.rounds.forEach((r, i) => {
    const lines = [r.title];
    if (sel) lines.push(`${sel.name}: ${sel.scores[i] == null ? '기록 없음' : sel.scores[i] + '점'}`);
    lines.push(`반 평균: ${data.means[i] == null ? '-' : data.means[i] + '점'}`);
    if (!sel && low[i] != null) lines.push(`최저 ${low[i]}점 ~ 최고 ${high[i]}점`);
    const hot = hoverable(s('rect', {class: 'hot', x: x(i) - bandW / 2, y: m.t, width: bandW, height: ph}), lines.join('\n'));
    const on = () => { cross.setAttribute('x1', x(i)); cross.setAttribute('x2', x(i)); cross.setAttribute('visibility', 'visible'); };
    const off = () => cross.setAttribute('visibility', 'hidden');
    hot.addEventListener('mouseenter', on); hot.addEventListener('focus', on);
    hot.addEventListener('mouseleave', off); hot.addEventListener('blur', off);
    svg.append(hot);
  });
  return svg;
}

/* 작은 선그래프: 한 항목의 회차별 값(학생)과 반 값. y축은 0부터 yMax(%)까지 */
function miniChart(titles, mine, klass, yMax, tip) {
  const W = 300, H = 132, m = {l: 34, r: 12, t: 10, b: 24};
  const pw = W - m.l - m.r, ph = H - m.t - m.b, n = titles.length;
  const x = (i) => m.l + 8 + ((pw - 16) * i) / Math.max(1, n - 1), y = (v) => m.t + ph - (v / yMax) * ph;
  const svg = s('svg', {class: 'chart', viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': '회차별 오답률'});
  for (const v of [0, yMax / 2, yMax]) {
    svg.append(s('line', {class: v ? 'gridline' : 'axisline', x1: m.l, x2: W - m.r, y1: y(v), y2: y(v)}), s('text', {x: m.l - 5, y: y(v) + 4, 'text-anchor': 'end'}, `${v}%`));
  }
  titles.forEach((t, i) => svg.append(s('text', {x: x(i), y: H - 7, 'text-anchor': 'middle'}, t.length > 4 ? t.slice(0, 4) : t)));
  const line = (vals, cls) => {  // 기록이 없는 회차는 건너뛰고 잇는다
    const pts = vals.map((v, i) => [i, v]).filter((p) => p[1] != null);
    svg.append(s('path', {class: `line-${cls}`, d: pts.map(([i, v], k) => `${k ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('')}));
    if (cls === 'main') pts.forEach(([i, v]) => svg.append(s('circle', {class: 'dot-main', cx: x(i), cy: y(v), r: 4})));
  };
  line(klass, 'mean'); line(mine, 'main');
  const bw = pw / n;
  titles.forEach((t, i) => svg.append(hoverable(s('rect', {class: 'hot', x: x(i) - bw / 2, y: m.t, width: bw, height: ph}), tip(i))));
  return svg;
}

/* 점수 고리 */
function scoreRing(score, total) {
  const R = 52, L = 2 * Math.PI * R;
  return s('svg', {class: 'ring', viewBox: '0 0 128 128', role: 'img', 'aria-label': `${total}점 만점에 ${score}점`},
    s('circle', {class: 'ring-bg', cx: 64, cy: 64, r: R}),
    s('circle', {class: 'ring-on', cx: 64, cy: 64, r: R, 'stroke-dasharray': `${(L * score) / (total || 100)} ${L}`, transform: 'rotate(-90 64 64)'}),
    s('text', {class: 'ring-v', x: 64, y: 72, 'text-anchor': 'middle'}, score), s('text', {class: 'ring-t', x: 64, y: 90, 'text-anchor': 'middle'}, `/ ${total}점`));
}

/* 한 회차의 모든 학생 점수를 한 줄에. 점수가 겹치면 위로 쌓는다 */
function scoreStrip(rows, sid, mean, total) {
  const W = innerWidth < 600 ? 340 : 520, H = 136, l = 18, r = 18, base = 92;
  const min = Math.max(0, Math.min(Math.floor((Math.min(...rows.map((q) => q.score)) - 5) / 10) * 10, total - 40));
  const x = (v) => l + ((v - min) / (total - min)) * (W - l - r);
  const svg = s('svg', {class: 'chart strip', viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': '반 학생들의 점수 위치'});
  svg.append(s('line', {class: 'axisline', x1: l, x2: W - r, y1: base + 14, y2: base + 14}));
  for (let v = min; v <= total; v += 10) svg.append(s('text', {x: x(v), y: base + 32, 'text-anchor': 'middle'}, v));
  svg.append(s('line', {class: 'meanline', x1: x(mean), x2: x(mean), y1: 20, y2: base + 14}), s('text', {x: x(mean), y: 14, 'text-anchor': 'middle'}, `평균 ${mean}`));
  const placed = [];
  [...rows].sort((a, b) => (b.student_id === sid) - (a.student_id === sid)).forEach((q) => {
    const me = q.student_id === sid;
    let lift = 0;
    while (placed.some((p) => Math.abs(p[0] - x(q.score)) < 16 && p[1] === lift)) lift += 1;
    placed.push([x(q.score), lift]);
    svg.append(hoverable(s('circle', {class: me ? 'dot-me' : 'dot-other', cx: x(q.score), cy: base - lift * 17, r: me ? 9 : 7}), `${q.name} ${q.score}점 · ${q.rank}등`));
  });
  return svg;
}
