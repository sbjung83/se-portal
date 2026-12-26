// SE Portal 화면 스크립트 — 팀 지원이력 (팀장)
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── 점검·지원·장애 '전체 이력'(08-svc-history.js)과 같은 틀 + 엔지니어 체크. 자료는 /api/team/history?year= (한 해치), 보기 전용 ──
let _thYM = '', _thPer = 'month', _thTab = 'all', _thData = null, _thPage = 1, _thKey = '', _thRows = [];
const _thOff = new Set();        // 체크를 푼 엔지니어 (처음에는 팀 전체가 체크된 상태)
const TH_TABS = {all: '전체', check: '점검', support: '기술지원', incident: '장애처리', percall: '퍼콜'};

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
  catch(e){ _thData = null; $('th-engs').innerHTML = `<div class="empty" style="color:var(--red-600)">${esc(e.message)}</div>`; $('th-list').innerHTML = $('th-page').innerHTML = $('th-summary').innerHTML = $('th-site-stats').innerHTML = ''; return; }
  if(year !== _thYM.slice(0, 4)) return;             // 기다리는 동안 다른 해로 옮김
  d.engineers.forEach(e => {                         // 입력 1건 = 1줄 (전체 이력과 같은 규칙)
    e.rows = buildSvcEntries(e.schedules, e.plans, e.incidents, e.sched_plans);
    e.rows.forEach(r => { r.eng = e; });
  });
  _thData = d;
  _thDraw();
}

// 한 엔지니어(또는 여럿)의 구분별 건수 — 전체 이력 위 숫자와 같은 셈
function _thCount(engs, per){
  const pick = (k, f) => engs.flatMap(e => e[k].filter(x => (x[f] || '').startsWith(per)));
  const chk = pick('schedules', 'sched_date'), sup = pick('plans', 'work_date'), inc = pick('incidents', 'occurred_at');
  const done = l => l.filter(x => x.status === '완료').length;
  return {chk: chk.length, chkDone: done(chk), sup: sup.length, supDone: done(sup), inc: inc.length, open: inc.length - done(inc),
          high: inc.filter(i => i.severity === '긴급' || i.severity === '높음').length,
          down: inc.reduce((a, i) => a + (i.downtime_min || 0), 0), rows: pick('rows', 'date').length};
}

function _thDraw(){
  const d = _thData; if(!d) return;
  const [ty, tm] = _thYM.split('-'), year = _thPer === 'year', per = year ? ty : _thYM, now = _ymd(new Date());
  const isNow = now.startsWith(per), where = year ? `${ty}년` : `${ty}년 ${Number(tm)}월`;
  $('th-label').innerHTML = `${where}${isNow ? ` <span class="wr-now">${year ? '올해' : '이번 달'}</span>` : ''}`;
  $('th-label').title = year ? '눌러서 년도 고르기' : '눌러서 년도·월 고르기';
  $('th-prev').title = year ? '이전 해' : '이전 달'; $('th-next').title = year ? '다음 해' : '다음 달';
  $('th-today').textContent = year ? '올해로' : '이번 달로'; $('th-today').disabled = isNow;
  $('th-q').placeholder = `${year ? '이 해 전체' : '이 달'}에서 검색 (사이트 · 제목 · 내용 · 작업자)`;

  const engs = d.engineers, on = engs.filter(e => !_thOff.has(e.id)), all = on.length === engs.length;
  const who = all ? '팀 전체' : on.length === 1 ? on[0].name : `${on.length}명`;
  const t = _thCount(on, per);
  const item = (name, val, sub, cls) => `<div class="wr-sum-i ${cls || ''}"><span>${name}${sub ? ` <em>${sub}</em>` : ''}</span><b>${val}</b></div>`;
  $('th-summary').innerHTML =
      item('엔지니어', `${on.length} / ${engs.length}`, '', on.length ? '' : 'zero')
    + item('점검', t.chk, t.chk ? `완료 ${t.chkDone}` : '', t.chk ? '' : 'zero')
    + item('기술지원', t.sup, t.sup ? `완료 ${t.supDone}` : '', t.sup ? '' : 'zero')
    + item('장애처리', t.inc, t.inc ? `긴급·높음 ${t.high}` : '', t.inc ? '' : 'zero')
    + item('미완료 장애', t.open, '', t.open ? 'red' : 'zero')
    + item('장애 시간 합계', t.down ? fmtDuration(t.down) : '-', '', t.down ? 'sm' : 'zero sm')
    + item('합계', `${t.rows}건`, '함께 한 구분은 1건', 'total');

  // 엔지니어별 (체크 = 아래 이력·위 숫자에 넣기)
  const n = v => v || '';
  $('th-eng-sub').textContent = '체크한 엔지니어만 위 숫자와 아래 이력에 들어갑니다 · 맨 위 체크칸은 팀 전체 · 줄을 누르면 그 사람만 봅니다';
  $('th-engs').innerHTML = `<div class="svh-table-wrap"><table class="wr-tbl">
    <thead><tr><th class="c" style="width:44px"><input type="checkbox" id="th-all" aria-label="팀 전체" title="팀 전체 체크·해제" ${all ? 'checked' : ''} onchange="thCheckAll(this.checked)"></th>
      <th>엔지니어</th><th class="c" style="width:11%">점검</th><th class="c" style="width:11%">기술지원</th><th class="c" style="width:11%">장애처리</th>
      <th class="c" style="width:11%">미완료 장애</th><th class="c" style="width:13%">장애 시간</th><th class="c" style="width:11%">합계</th></tr></thead>
    <tbody>${engs.map(e => { const c = _thCount([e], per), sel = !_thOff.has(e.id); return `<tr class="clickable${sel ? (all ? '' : ' tr-on') : ' tr-none'}" onclick="thOnly('${e.id}')">
      <td class="c" onclick="event.stopPropagation()"><input type="checkbox" aria-label="${esc(e.name)}" ${sel ? 'checked' : ''} onchange="thCheck('${e.id}', this.checked)"></td>
      <td class="wr-site">${esc(e.name)}${e.position ? ` <span class="wr-dates">${esc(e.position)}</span>` : ''}</td>
      <td class="c">${n(c.chk)}</td><td class="c">${n(c.sup)}</td><td class="c">${n(c.inc)}</td>
      <td class="c">${c.open ? `<span class="badge b-red">${c.open}건</span>` : ''}</td><td class="c">${c.down ? fmtDuration(c.down) : ''}</td><td class="c"><b>${n(c.rows)}</b></td></tr>`; }).join('')}</tbody></table></div>`;
  $('th-all').indeterminate = on.length > 0 && !all;

  // 이력 목록
  const q = $('th-q').value.trim().toLowerCase(), words = q.split(/\s+/);
  const inTab = r => _thTab === 'all' || (_thTab === 'percall' ? r.percall : _thTab === 'check' ? r.kinds.includes('점검')
    : _thTab === 'incident' ? r.kinds.includes('장애처리') : r.kinds.some(k => k !== '점검' && k !== '장애처리'));
  _thRows = on.flatMap(e => e.rows).filter(r => (r.date || '').startsWith(per) && inTab(r) && (!q || words.every(w => r.text.includes(w))))
    .sort((a, b) => (b.date || '').slice(0, 10).localeCompare((a.date || '').slice(0, 10)) || (a.site || '').localeCompare(b.site || '', 'ko') || a.eng.name.localeCompare(b.eng.name, 'ko'));
  $('th-list-title').textContent = `${where} ${who} ${TH_TABS[_thTab] === '전체' ? '' : TH_TABS[_thTab] + ' '}${q ? '검색 결과' : '이력'}`;
  $('th-list-sub').textContent = _thRows.length ? `${_thRows.length}건 · 함께 간 작업은 엔지니어마다 한 줄 · 줄을 누르면 내용을 봅니다` : '';
  const key = [per, _thTab, q, on.map(e => e.id)].join('|');
  if(key !== _thKey){ _thKey = key; _thPage = 1; }
  if(_thRows.length) thGoPage(_thPage);
  else {
    $('th-page').innerHTML = '';
    $('th-list').innerHTML = `<div class="empty">${!on.length ? '체크한 엔지니어가 없습니다 — 위 표에서 고르세요' : q ? `${where}에 "${esc($('th-q').value.trim())}"(으)로 찾은 이력이 없습니다` : `${where}에 등록된 이력이 없습니다`}</div>`;
  }
  // 사이트별 투입 횟수 (전체 이력과 같은 표, 기록이 있는 사이트만)
  renderSvhSiteStats(on.flatMap(e => e.plans), on.flatMap(e => e.incidents), on.flatMap(e => e.schedules), _thYM, [], year,
                     {el: 'th-site-stats', tab: _thTab, go: 'thGoMonth'});
}

function thGoPage(p){
  const pages = Math.max(1, Math.ceil(_thRows.length / SVH_PAGE_SIZE));
  _thPage = Math.min(Math.max(1, p), pages);
  renderPagination('th-page', _thRows.length, _thPage, 'thGoPage', SVH_PAGE_SIZE);
  const from = (_thPage - 1) * SVH_PAGE_SIZE;
  $('th-list').innerHTML = `<div class="svh-table-wrap"><table class="wr-tbl sv-list">
    <thead><tr><th style="width:100px">엔지니어</th><th style="width:220px">구분</th><th style="width:100px">일자</th><th style="width:16%">사이트</th><th>제목</th><th style="width:110px">작업자</th><th style="width:200px">상태</th></tr></thead>
    <tbody>${_thRows.slice(from, from + SVH_PAGE_SIZE).map((r, i) => `<tr onclick="thOpen(${from + i})">
      <td>${esc(r.eng.name)}</td>
      <td><div class="svc-kind">${_thKinds(r)}</div></td>
      <td class="wr-date">${_smDateLabel(r.date.slice(0, 10))}</td>
      <td class="wr-site">${esc(r.site || '-')}</td>
      <td>${esc(r.title)}${r.sub ? `<div class="wp-purpose" title="${esc(r.sub)}">${esc(r.sub)}</div>` : ''}</td>
      <td>${esc(r.worker || '-')}</td>
      <td>${_thState(r)}</td></tr>`).join('')}</tbody></table></div>`;
}
const _thKinds = r => r.kinds.map(k => _svcKind(k)).join('') + _leadBadge(r) + _pcBadge(r);
const _thState = r => `<span class="badge ${r.stCls}">${esc(r.status)}</span>` + (r.inc ? ` <span class="badge ${INC_SEV_CLS[r.inc.severity] || 'b-gray'}">${esc(r.inc.severity)}</span>`
  + (r.inc.downtime_min != null ? ` <span class="sv-down">장애 ${fmtDuration(r.inc.downtime_min)}</span>` : '') : '');

// 내용 보기 (다른 엔지니어의 기록이라 고치지 않고 보기만)
function thOpen(i){
  const r = _thRows[i]; if(!r) return;
  const e = r.eng, s = e.schedules.find(x => x.id === r.id), p = e.plans.find(x => x.id === r.id), c = r.inc;
  const dt = v => (v || '').replace('T', ' '), end = (s || p || {}).end_date;
  const parts = c ? (c.parts || []).map(x => [x.name, x.part_no && `PN ${x.part_no}`, x.qty && `${x.qty}개`, x.old_sn && `제거 ${x.old_sn}`, x.new_sn && `장착 ${x.new_sn}`].filter(Boolean).join(' · ')).join('\n') : '';
  const line = (k, v) => v ? `<tr><th style="width:120px">${k}</th><td class="wr-pre">${v}</td></tr>` : '';
  const txt = v => esc((v || '').trim()).replace(/\n/g, '<br>');
  $('th-view-title').textContent = r.title;
  $('th-view-body').innerHTML = `<table class="wr-tbl"><tbody>
    ${line('엔지니어', esc(e.name))}${line('구분', `<div class="svc-kind" style="justify-content:flex-start">${_thKinds(r)}</div>`)}
    ${line('일자', esc(_smDateLabel(r.date.slice(0, 10)) + (r.date.slice(11, 16) ? ' ' + r.date.slice(11, 16) : '') + (end ? ` ~ ${_smDateLabel(end)}` : '')))}
    ${line('사이트', esc(r.site || '-'))}${line('작업자', esc(r.worker || '-'))}${line('상태', _thState(r))}
    ${line(s ? '점검 메모' : '작업 내용', txt(s ? s.memo : p ? p.purpose : ''))}
    ${c ? line('장애명', txt(c.title)) + line('장애 장비', txt(c.device)) + line('발생 ~ 복구', esc(dt(c.occurred_at) + ' ~ ' + dt(c.recovered_at)))
      + line('증상', txt(c.symptom)) + line('원인', txt(c.cause)) + line('조치', txt(c.action)) + line('사용 파트', txt(parts)) + line('재발 방지', txt(c.prevention)) : ''}
  </tbody></table>`;
  openModal('modal-team-entry');
}
