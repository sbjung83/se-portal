// SE Portal 화면 스크립트 — 팀 지원이력 (팀장)
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── 점검·지원·장애 '전체 이력'(08-svc-history.js)과 같은 틀 + 엔지니어 체크. 자료는 /api/team/history?year= (한 해치), 보기 전용 ──
let _thYM = '', _thPer = 'month', _thTab = 'all', _thData = null, _thPage = 1, _thKey = '', _thRows = [];
const _thOff = new Set();        // 체크를 푼 엔지니어 (처음에는 팀 전체가 체크된 상태)
const TH_TABS = {all: '전체', check: '점검', support: '기술지원', incident: '장애처리', percall: '퍼콜'};

// 화면 탭: 이력(표·목록) / 투입 그래프. 그래프는 늘 모든 구분을 그리므로 구분 탭은 이력에서만 보인다
function thPane(p){
  document.querySelectorAll('#th-panes .svh-tab').forEach(t => t.classList.toggle('active', t.dataset.thv === p));
  $('th-pane-list').style.display = p === 'list' ? '' : 'none';
  $('th-pane-graph').style.display = p === 'graph' ? '' : 'none';
  $('th-tabs').style.display = p === 'list' ? '' : 'none';
  $('th-print').style.display = p === 'graph' ? '' : 'none';
}
function thMove(d){
  const now = _ymd(new Date()).slice(0, 7), [y, m] = (_thYM || now).split('-').map(Number);
  _thYM = d === 0 ? now : _ymd(new Date(y, m - 1 + d * (_thPer === 'year' ? 12 : 1), 1)).slice(0, 7);
  renderTeamHistory();
}
function thPeriod(p){
  _thPer = p;
  document.querySelectorAll('#th-period .svh-tab').forEach(t => t.classList.toggle('active', t.dataset.thp === p));
  _thDraw();
}
function thPick(el){
  ymPick(el, _thPer === 'year' ? _thYM.slice(0, 4) : _thYM, v => { _thYM = String(v).length > 4 ? v : `${v}-${_thYM.slice(5, 7)}`; renderTeamHistory(); });
}
function thGoMonth(y, m){ _thYM = `${y}-${String(m).padStart(2, '0')}`; thPeriod('month'); }
function thSetTab(t){
  _thTab = t;
  document.querySelectorAll('#th-tabs .svh-tab').forEach(x => x.classList.toggle('active', x.dataset.tht === t));
  _thDraw();
}
// 체크칸 = 그 엔지니어 넣기·빼기, 맨 위 체크칸 = 팀 전체, 줄(이름) 누르기 = 그 사람만 (다시 누르면 팀 전체)
function thCheck(id, on){ if(on) _thOff.delete(id); else _thOff.add(id); _thDraw(); }
function thCheckAll(on){ _thOff.clear(); if(!on) _thData.engineers.forEach(e => _thOff.add(e.id)); _thDraw(); }
function thOnly(id){
  const on = _thData.engineers.filter(e => !_thOff.has(e.id)), only = on.length === 1 && on[0].id === id;
  _thOff.clear();
  if(!only) _thData.engineers.forEach(e => { if(e.id !== id) _thOff.add(e.id); });
  _thDraw();
}
$('th-q').addEventListener('input', () => { clearTimeout(window._thT); window._thT = setTimeout(_thDraw, 200); });

async function renderTeamHistory(){
  if(!_thYM) _thYM = _ymd(new Date()).slice(0, 7);
  const year = _thYM.slice(0, 4);
  let d;
  try { d = await _apiSend('GET', `/api/team/history?year=${year}`); }
  catch(e){ if(year !== _thYM.slice(0, 4)) return; _thData = null; _thHead(); $('th-engs').innerHTML = $('th-graph').innerHTML = `<div class="empty" style="color:var(--red-600)">${esc(e.message)}</div>`; $('th-when-sub').innerHTML = $('th-when').innerHTML = $('th-list').innerHTML = $('th-page').innerHTML = $('th-summary').innerHTML = $('th-site-stats').innerHTML = ''; return; }
  if(year !== _thYM.slice(0, 4)) return;             // 기다리는 동안 다른 해로 옮김
  d.groups = svcGroup(d.engineers);
  _thData = d;
  _thDraw();
}

// 달·해 제목 (조회에 실패해도 고른 달로 바꾼다 — 앞 달 제목이 남았음)
function _thHead(){
  const [ty, tm] = _thYM.split('-'), year = _thPer === 'year', per = year ? ty : _thYM, now = _ymd(new Date());
  const isNow = now.startsWith(per), where = year ? `${ty}년` : `${ty}년 ${Number(tm)}월`;
  $('th-label').innerHTML = `${where}${isNow ? ` <span class="wr-now">${year ? '올해' : '이번 달'}</span>` : ''}`;
  $('th-label').title = year ? '눌러서 년도 고르기' : '눌러서 년도·월 고르기';
  $('th-prev').title = year ? '이전 해' : '이전 달'; $('th-next').title = year ? '다음 해' : '다음 달';
  $('th-today').textContent = year ? '올해로' : '이번 달로'; $('th-today').disabled = isNow;
  $('th-graph-title').textContent = `${where} 엔지니어별 투입`; $('th-when-title').textContent = `${where} ${year ? '월별' : '날짜별'} 투입`;
  $('th-q').placeholder = `${year ? '이 해 전체' : '이 달'}에서 검색 (사이트 · 제목 · 내용 · 작업자)`;
  return {ty, year, per, where};
}
function _thDraw(){
  const d = _thData; if(!d) return;
  const {ty, year, per, where} = _thHead();

  const engs = d.engineers, on = engs.filter(e => !_thOff.has(e.id)), all = on.length === engs.length;
  const who = all ? '팀 전체' : on.length === 1 ? on[0].name : `${on.length}명`;
  const views = svcViews(d.groups, on, per), t = svcCount(views);
  const item = (name, val, sub, cls) => `<div class="wr-sum-i ${cls || ''}"><span>${name}${sub ? ` <em>${sub}</em>` : ''}</span><b>${val}</b></div>`;
  $('th-summary').innerHTML =
      item('엔지니어', `${on.length} / ${engs.length}`, '', on.length ? '' : 'zero')
    + item('점검', t.chk, t.chk ? `완료 ${t.chkDone}` : '', t.chk ? '' : 'zero')
    + item('기술지원', t.sup, t.sup ? `완료 ${t.supDone}` : '', t.sup ? '' : 'zero')
    + item('장애처리', t.inc, t.inc ? `긴급·높음 ${t.high}` : '', t.inc ? '' : 'zero')
    + item('미완료 장애', t.open, '', t.open ? 'red' : 'zero')
    + item('장애 시간 합계', t.down ? fmtDuration(t.down) : '-', '', t.down ? 'sm' : 'zero sm')
    + item('합계', `${t.rows}건`, '동행은 1건', 'total');

  const open = v => v.filter(r => r.status !== '완료').length;
  const stats = engs.map(e => { const v = svcViews(d.groups, [e], per); return {e, c: svcCount(v), open: open(v), sel: !_thOff.has(e.id)}; });
  _thGraph(stats, where, {who, c: t, open: open(views)});
  _thWhen(stats, where, year);

  // 엔지니어별 (체크 = 아래 이력·위 숫자에 넣기)
  const n = v => v || '';
  $('th-eng-sub').textContent = '체크한 엔지니어만 위 숫자와 아래 이력에 들어갑니다 · 맨 위 체크칸은 팀 전체 · 줄을 누르면 그 사람만 봅니다 · 동행은 각자 1건';
  $('th-engs').innerHTML = `<div class="svh-table-wrap"><table class="wr-tbl">
    <thead><tr><th class="c" style="width:44px"><input type="checkbox" id="th-all" aria-label="팀 전체" title="팀 전체 체크·해제" ${all ? 'checked' : ''} onchange="thCheckAll(this.checked)"></th>
      <th>엔지니어</th><th class="c" style="width:11%">점검</th><th class="c" style="width:11%">기술지원</th><th class="c" style="width:11%">장애처리</th>
      <th class="c" style="width:11%">미완료 장애</th><th class="c" style="width:13%">장애 시간</th><th class="c" style="width:11%">합계</th></tr></thead>
    <tbody>${stats.map(({e, c, sel}) => `<tr class="clickable${sel ? (all ? '' : ' tr-on') : ' tr-none'}" onclick="thOnly('${e.id}')">
      <td class="c" onclick="event.stopPropagation()"><input type="checkbox" aria-label="${esc(e.name)}" ${sel ? 'checked' : ''} onchange="thCheck('${e.id}', this.checked)"></td>
      <td class="wr-site">${esc(e.name)}${e.position ? ` <span class="wr-dates">${esc(e.position)}</span>` : ''}</td>
      <td class="c">${n(c.chk)}</td><td class="c">${n(c.sup)}</td><td class="c">${n(c.inc)}</td>
      <td class="c">${c.open ? `<span class="badge b-red">${c.open}건</span>` : ''}</td><td class="c">${c.down ? fmtDuration(c.down) : ''}</td><td class="c"><b>${n(c.rows)}</b></td></tr>`).join('')}</tbody></table></div>`;
  $('th-all').indeterminate = on.length > 0 && !all;

  // 이력 목록
  const q = $('th-q').value.trim().toLowerCase(), words = q.split(/\s+/);
  _thRows = views.filter(r => _thInTab(r) && (!q || words.every(w => r.text.includes(w))))
    .sort((a, b) => (b.date || '').slice(0, 10).localeCompare((a.date || '').slice(0, 10)) || (a.site || '').localeCompare(b.site || '', 'ko'));
  $('th-list-title').textContent = `${where} ${who} ${TH_TABS[_thTab] === '전체' ? '' : TH_TABS[_thTab] + ' '}${q ? '검색 결과' : '이력'}`;
  $('th-list-sub').textContent = _thRows.length ? `${_thRows.length}건 · 동행한 작업은 한 줄 · 줄을 누르면 내용을 봅니다` : '';
  const key = [per, _thTab, q, on.map(e => e.id)].join('|');
  if(key !== _thKey){ _thKey = key; _thPage = 1; }
  if(_thRows.length) thGoPage(_thPage);
  else {
    $('th-page').innerHTML = '';
    $('th-list').innerHTML = `<div class="empty">${!on.length ? '체크한 엔지니어가 없습니다 — 위 표에서 고르세요' : q ? `${where}에 "${esc($('th-q').value.trim())}"(으)로 찾은 이력이 없습니다` : `${where}에 등록된 이력이 없습니다`}</div>`;
  }
  // 사이트별 투입 횟수 (전체 이력과 같은 표, 기록이 있는 사이트만)
  _svcStats(svcViews(d.groups, on, ty), _thYM, [], year, {el: 'th-site-stats', tab: _thTab, go: 'thGoMonth'});
}

const _thInTab = r => _thTab === 'all' || (_thTab === 'percall' ? r.percall : _thTab === 'check' ? r.kinds.includes('점검')
  : _thTab === 'incident' ? r.kinds.includes('장애처리') : r.kinds.some(k => k !== '점검' && k !== '장애처리'));
const _svcSrc = x => x.eng.schedules.find(v => v.id === x.id) || x.eng.plans.find(v => v.id === x.id) || {};      // 줄의 원래 기록
const _svcEnd = r => r.recs.map(x => _svcSrc(x).end_date || '').sort().pop() || '';                               // 여러 날 일정의 마지막 날

// ── 투입 그래프 탭: 왼쪽 큰 원 = 체크한 사람 전체의 구분 구성, 오른쪽 작은 원 = 엔지니어마다(많은 순), 아래 칸 = 언제 ──
// 색은 구분 세 가지만 쓴다 — 사람을 색으로 나누면 10명이 넘을 때 색이 모자라고 조각이 너무 잘아진다. 사람 사이 많고 적음은 순서·가운데 숫자·밑줄 길이
const TH_KINDS = [['점검', 'chk', 'var(--slate-400)'], ['기술지원', 'sup', 'var(--blue-600)'], ['장애처리', 'inc', 'var(--red-600)']];
// 12시부터 시계 방향, 조각 사이 2px 틈
function _thDonut(c, size, small){
  const w = Math.round(size * .17), r = (size - w) / 2, len = 2 * Math.PI * r, list = TH_KINDS.filter(k => c[k[1]]), sum = list.reduce((a, k) => a + c[k[1]], 0);
  let at = 0;
  const ring = (col, dash, tip) => `<circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke-width="${w}" style="stroke:${col}"${dash}>${tip ? `<title>${tip}</title>` : ''}</circle>`;
  const seg = ([n, k, col]) => { const full = c[k] / sum * len, on = list.length > 1 ? Math.max(full - 2, 1.5) : len, s = ring(col, ` stroke-dasharray="${on.toFixed(2)} ${(len - on).toFixed(2)}" stroke-dashoffset="${(-at).toFixed(2)}"`, `${n} ${c[k]}건`); at += full; return s; };
  return `<div class="th-donut" style="width:${size}px;height:${size}px"><svg width="${size}" height="${size}" role="img" aria-label="${TH_KINDS.map(([n, k]) => `${n} ${c[k]}건`).join(', ')}"><g transform="rotate(-90 ${size / 2} ${size / 2})">${list.length ? list.map(seg).join('') : ring('var(--slate-200)', '')}</g></svg>
    <div class="th-donut-c" style="font-size:${Math.round(size * .2)}px"><b>${c.rows}${small ? '건' : ''}</b>${small ? `<span>${small}</span>` : ''}</div></div>`;
}
const _thLeg = (c, open) => `<table class="th-leg">${TH_KINDS.map(([n, k, col]) => `<tr class="${c[k] ? '' : 'zero'}"><td><i style="background:${col}"></i>${n}</td><td class="n">${c[k]}</td></tr>`).join('')}
  <tr class="sep${open ? '' : ' zero'}" title="예정이거나 처리 중인 작업"><td>미완료</td><td class="n">${open}</td></tr></table>`;
function _thGraph(stats, where, all){
  const list = stats.filter(x => x.c.rows).sort((a, b) => b.c.rows - a.c.rows), none = stats.filter(x => !x.c.rows);
  if(!list.length){ $('th-graph').innerHTML = `<div class="empty">${where}에 투입한 기록이 없습니다</div>`; return; }
  const max = list[0].c.rows, size = list.length <= 3 ? 190 : list.length <= 8 ? 104 : 80;       // 사람이 많을수록 작게 (한 줄에 여러 명)
  $('th-graph').innerHTML = `<div class="th-split">
    <div class="th-total"><div class="th-card-t">${esc(all.who)}</div>${_thDonut(all.c, 200, '작업')}${_thLeg(all.c, all.open)}</div>
    <div class="th-people"><div class="th-cards${list.length <= 3 ? ' few' : ''}" style="--w:${size + 116}px">${list.map(x => `<div class="th-card${x.sel ? '' : ' dim'}" onclick="thOnly('${x.e.id}')">
      <div class="th-card-t" title="${esc(x.e.name)}">${esc(x.e.name)}${x.e.position ? ` <span class="wr-dates">${esc(x.e.position)}</span>` : ''}</div>
      <div class="th-card-b">${_thDonut(x.c, size)}${_thLeg(x.c, x.open)}</div>
      <div class="th-len" title="가장 많은 사람과 견준 길이"><i style="width:${(x.c.rows / max * 100).toFixed(1)}%"></i></div></div>`).join('')}</div>
      ${none.length ? `<div class="th-none">투입 없음 ${none.length}명 — ${none.map(x => esc(x.e.name)).join(', ')}</div>` : ''}</div></div>`;
}
// 언제: 칸마다 그날(그 달)의 작업들. 여러 날 일정은 월간에서 날마다 1건, 연간은 건수와 같게 시작한 달에만 (보고서 출력 34-team-print.js 도 씀)
function _thCells(groups, e, ym, year, ok){
  const [y, m] = ym.split('-').map(Number), cells = Array.from({length: year ? 12 : new Date(y, m, 0).getDate()}, () => []);
  svcViews(groups, [e], String(y)).filter(ok || (() => true)).forEach(r => {
    const s = r.date.slice(0, 10);
    if(year){ cells[Number(s.slice(5, 7)) - 1].push(r); return; }
    const last = _svcEnd(r), end = last > s ? last : s;
    cells.forEach((c, i) => { const day = `${ym}-${String(i + 1).padStart(2, '0')}`; if(day >= s && day <= end) c.push(r); });
  });
  return cells;
}
function _thWhen(stats, where, year){
  const [y, m] = _thYM.split('-').map(Number), cols = year ? 12 : new Date(y, m, 0).getDate(), idx = Array.from({length: cols}, (_, i) => i);
  stats = [...stats].sort((a, b) => b.c.rows - a.c.rows).map(x => ({...x, cells: _thCells(_thData.groups, x.e, _thYM, year)})).filter(x => x.cells.some(c => c.length));      // 그래프와 같은 순서, 빈 줄은 뺌
  const heat = stats.map(x => x.cells), max = Math.max(...heat.flat().map(c => c.length), 0);
  $('th-when-sub').textContent = max ? `숫자 = 작업 수, 진할수록 많음 · 마우스를 올리면 사이트와 제목${year ? ' · 달을 누르면 그 달로' : ' · 여러 날 일정은 날마다'}` : '';
  if(!max){ $('th-when').innerHTML = `<div class="empty">${where}에 투입한 기록이 없습니다</div>`; return; }
  const lv = v => year ? Math.ceil(v / max * 4) : Math.min(v, 4);
  const wd = i => new Date(y, m - 1, i + 1).getDay(), off = i => !year && (wd(i) === 0 || wd(i) === 6) ? 'off' : '';
  const name = i => year ? `${i + 1}월` : `${m}/${i + 1} (${'일월화수목금토'[wd(i)]})`, go = i => year ? ` onclick="event.stopPropagation();thGoMonth(${y},${i + 1})"` : '';
  const tip = (e, i, c) => esc(`${e.name} · ${name(i)} · ${c.length}건\n` + c.slice(0, 8).map(r => `${r.site || '-'} — ${r.title}`).join('\n') + (c.length > 8 ? `\n외 ${c.length - 8}건` : ''));
  $('th-when').innerHTML = `<div class="svh-table-wrap"><table class="wr-tbl th-when">
    <thead><tr><th style="width:120px">엔지니어</th><th><div class="th-heat">${idx.map(i => `<span class="${off(i)}">${year ? `${i + 1}월` : i + 1}</span>`).join('')}</div></th></tr></thead>
    <tbody>${stats.map(({e, sel}, k) => `<tr class="clickable${sel ? '' : ' tr-none'}" onclick="thOnly('${e.id}')"><td class="wr-site">${esc(e.name)}</td>
      <td><div class="th-heat">${heat[k].map((v, i) => v.length ? `<span class="h${lv(v.length)}" title="${tip(e, i, v)}"${go(i)}>${v.length}</span>` : `<span class="${off(i)}"${go(i)}></span>`).join('')}</div></td></tr>`).join('')}</tbody></table></div>`;
}

function thGoPage(p){
  const pages = Math.max(1, Math.ceil(_thRows.length / SVH_PAGE_SIZE));
  _thPage = Math.min(Math.max(1, p), pages);
  renderPagination('th-page', _thRows.length, _thPage, 'thGoPage', SVH_PAGE_SIZE);
  const from = (_thPage - 1) * SVH_PAGE_SIZE;
  $('th-list').innerHTML = `<div class="svh-table-wrap"><table class="wr-tbl sv-list">
    <thead><tr><th style="width:130px">엔지니어</th><th style="width:220px">구분</th><th style="width:100px">일자</th><th style="width:16%">사이트</th><th>제목</th><th style="width:110px">작업자</th><th style="width:200px">상태</th></tr></thead>
    <tbody>${_thRows.slice(from, from + SVH_PAGE_SIZE).map((r, i) => `<tr onclick="thOpen(${from + i})">
      <td>${esc(r.people.map(e => e.name).join(', '))}</td>
      <td><div class="svc-kind">${_thKinds(r)}</div></td>
      <td class="wr-date">${_smDateLabel(r.date.slice(0, 10))}</td>
      <td class="wr-site">${esc(r.site || '-')}</td>
      <td>${esc(r.title)}${r.sub ? `<div class="wp-purpose" title="${esc(r.sub)}">${esc(r.sub)}</div>` : ''}</td>
      <td>${esc(r.worker || '-')}</td>
      <td>${_thState(r)}</td></tr>`).join('')}</tbody></table></div>`;
}
const _thKinds = r => r.kinds.map(k => _svcKind(k)).join('') + (r.people.length > 1 ? '' : _leadBadge(r)) + _pcBadge(r);
const _thState = r => `<span class="badge ${r.stCls}">${esc(r.status)}</span>` + (r.inc ? ` <span class="badge ${INC_SEV_CLS[r.inc.severity] || 'b-gray'}">${esc(r.inc.severity)}</span>`
  + (r.inc.downtime_min != null ? ` <span class="sv-down">장애 ${fmtDuration(r.inc.downtime_min)}</span>` : '') : '');

// 내용 보기 (다른 엔지니어의 기록이라 고치지 않고 보기만)
function thOpen(i){ if(_thRows[i]) svcShowRow(_thRows[i]); }
function svcShowRow(r){                       // 본인 '전체 이력'의 동행 건도 이 창으로 본다 (08-svc-history.js)
  const dt = v => (v || '').replace('T', ' '), many = r.recs.length > 1;
  const line = (k, v) => v ? `<tr><th style="width:150px">${k}</th><td class="wr-pre">${v}</td></tr>` : '';
  const txt = v => esc((v || '').trim()).replace(/\n/g, '<br>');
  const src = _svcSrc, end = _svcEnd(r);
  // 동행을 각자 등록했으면 기록마다 이름을 붙여 나눠 보여 준다
  const body = x => { const s = src(x), c = x.inc, by = many ? ` (${esc(x.eng.name)})` : '';
    const parts = c ? (c.parts || []).map(v => [v.name, v.part_no && `PN ${v.part_no}`, v.qty && `${v.qty}개`, v.old_sn && `제거 ${v.old_sn}`, v.new_sn && `장착 ${v.new_sn}`].filter(Boolean).join(' · ')).join('\n') : '';
    return (many ? line('제목' + by, `${txt(x.title)} <span class="badge ${x.stCls}">${esc(x.status)}</span>`) : '')
      + line((s.sched_date ? '점검 메모' : '작업 내용') + by, txt(s.sched_date ? s.memo : s.purpose))
      + (c ? line('장애명' + by, txt(c.title)) + line('장애 장비', txt(c.device)) + line('발생 ~ 복구', esc(dt(c.occurred_at) + ' ~ ' + dt(c.recovered_at)))
        + line('증상', txt(c.symptom)) + line('원인', txt(c.cause)) + line('조치', txt(c.action)) + line('사용 파트', txt(parts)) + line('재발 방지', txt(c.prevention)) : ''); };
  $('th-view-title').textContent = r.title;
  $('th-view-body').innerHTML = `<table class="wr-tbl"><tbody>
    ${line('엔지니어', esc(r.people.map(e => e.name).join(', ')))}${line('구분', `<div class="svc-kind" style="justify-content:flex-start">${_thKinds(r)}</div>`)}
    ${line('일자', esc(_smDateLabel(r.date.slice(0, 10)) + (r.date.slice(11, 16) ? ' ' + r.date.slice(11, 16) : '') + (end ? ` ~ ${_smDateLabel(end)}` : '')))}
    ${line('사이트', esc(r.site || '-'))}${line('작업자', esc(r.worker || '-'))}${line('상태', _thState(r))}
    ${r.recs.map(body).join('')}
  </tbody></table>`;
  openModal('modal-team-entry');
}
