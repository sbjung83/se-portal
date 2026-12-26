// SE Portal 화면 스크립트 — 점검 일정 화면 · 이전 달 일정 복사
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── 점검 일정 관리 페이지 ──────────────────
let _smYM = _ymd(new Date()).slice(0, 7);   // 보고 있는 달 "YYYY-MM"
let _smType = '';                            // 유형 탭 ('' = 전체)
let _smOnly = '';                            // 요약 카드로 고른 조건 ('' | done | todo | late)
function smSetOnly(k){ _smOnly = _smOnly === k ? '' : k; drawSchedMgmt(); }
const _smData = {};                          // 연도별 일정 캐시
const SCHED_TYPE_CLS = {월간:'b-monthly', 분기:'b-quarterly', 특별:'b-special'};
const _schedBase = () => `/api/engineers/${ENG_ID}/schedules`;

async function _smLoad(year, force){
  if(force || !_smData[year]) _smData[year] = await _apiSend('GET', `${_schedBase()}/all?year=${year}`);
  _smData[year].forEach(s => { _schedById[s.id] = s; });
  return _smData[year];
}
function _smDateLabel(day){   // "11/18 (수)"
  const [y, m, d] = day.slice(0, 10).split('-').map(Number);
  return `${m}/${d} (${_WD[new Date(y, m - 1, d).getDay()]})`;
}
function smMove(delta){
  const [y, m] = _smYM.split('-').map(Number);
  smGo(_ymd(new Date(y, m - 1 + delta, 1)).slice(0, 7));
}
function smGo(ym){ _smYM = ym; _smOnly = ''; renderSchedMgmt(false); }
function smToday(){ smGo(_ymd(new Date()).slice(0, 7)); }
function smSetType(t){ _smType = t; drawSchedMgmt(); }

async function renderSchedMgmt(force = true){
  const year = _smYM.slice(0, 4);
  try {
    await Promise.all([_smLoad(year, force), _loadIncLinks()]);
    await loadSchedWorkPlans();
  } catch(e){
    $('sm-content').innerHTML = `<div class="empty">점검 일정을 불러오지 못했습니다: ${esc(e.message)}</div>`;
    return;
  }
  drawSchedMgmt();
}

function drawSchedMgmt(){
  const year = _smYM.slice(0, 4), mon = Number(_smYM.slice(5, 7));
  const all = _smData[year] || [];
  const today = _ymd(new Date()), nowYM = today.slice(0, 7);
  const isLate = s => s.status !== '완료' && _svcLast(s.sched_date.slice(0, 10), s.end_date) < today;   // 여러 날이면 마지막 날 기준
  const month = all.filter(s => s.sched_date.startsWith(_smYM));
  $('sm-label').textContent = `${year}년 ${mon}월`;
  $('sm-ym').value = _smYM;
  $('sm-today-btn').style.visibility = _smYM === nowYM ? 'hidden' : 'visible';
  $('sm-others').innerHTML = _svcOthers(all.filter(isLate).map(s => s.sched_date.slice(0, 10)), _smYM, 'smGo', '지연', '점검');

  // 이 달 요약
  const done = month.filter(s => s.status === '완료').length, late = month.filter(isLate).length;
  const pct = month.length ? Math.round(done / month.length * 100) : 0;
  const act = k => _smOnly === k ? ' active' : '';
  $('sm-summary').innerHTML = `
    <div class="metric m-gray${act('')}" onclick="smSetOnly('')" title="전체 보기"><div class="metric-label">${mon}월 전체</div><div class="metric-value">${month.length}<small>건</small></div></div>
    <div class="metric m-green${act('done')}" onclick="smSetOnly('done')" title="완료한 건만 보기"><div class="metric-label">완료</div><div class="metric-value">${done}<small>건 (${pct}%)</small></div>
      <div class="prog-wrap"><div class="prog-bar" style="width:${pct}%;background:#22c55e"></div></div></div>
    <div class="metric m-blue${act('todo')}" onclick="smSetOnly('todo')" title="남은 건만 보기"><div class="metric-label">남음</div><div class="metric-value">${month.length - done}<small>건</small></div></div>
    <div class="metric m-red${act('late')}" onclick="smSetOnly('late')" title="점검일이 지났는데 완료하지 않은 건만 보기"><div class="metric-label">지연</div><div class="metric-value" style="${late ? 'color:#dc2626' : ''}">${late}<small>건</small></div></div>`;

  // 12개월 띠
  $('sm-months').innerHTML = Array.from({length: 12}, (_, i) => {
    const ym = `${year}-${String(i + 1).padStart(2, '0')}`;
    const its = all.filter(s => s.sched_date.startsWith(ym)), dn = its.filter(s => s.status === '완료').length;
    const cls = [ym === _smYM ? 'active' : '', ym === nowYM ? 'cur' : '', !its.length ? 'none' : dn === its.length ? 'full' : its.some(isLate) ? 'late' : ''].join(' ');
    return `<button class="sm-mon ${cls}" onclick="smGo('${ym}')" title="${i + 1}월${its.length ? ` · 완료 ${dn}/${its.length}` : ' · 일정 없음'}">
      <span class="sm-mon-name">${i + 1}월</span><span class="sm-mon-cnt">${its.length ? `${dn}/${its.length}` : '-'}</span></button>`;
  }).join('');

  // 유형 탭 · 사이트 선택
  $('sm-types').innerHTML = ['', '월간', '분기', '특별'].map(t =>
    `<button class="svh-tab ${_smType === t ? 'active' : ''}" onclick="smSetType('${t}')">${t || '전체'} ${month.filter(s => !t || s.sched_type === t).length}</button>`).join('');
  const sel = $('sm-site'), prev = sel.value;
  const skey = s => s.site_id || ('c:' + s.site_name);          // 동행 점검은 사이트 id 가 없어 고객사 이름으로
  const sites = [...new Map(month.map(s => [skey(s), s.site_name])).entries()].sort((a, b) => a[1].localeCompare(b[1], 'ko'));
  // 값은 사이트 id 또는 'c:고객사 이름'(구글 캘린더 제목·직접 입력에서 옴) — 꼭 esc (따옴표·꺾쇠가 있으면 거르기가 안 되고 화면에 태그가 들어갔음)
  sel.innerHTML = '<option value="">전체 사이트</option>' + sites.map(([id, name]) => `<option value="${esc(id)}">${esc(name)}</option>`).join('');
  if(sites.some(([id]) => id === prev)) sel.value = prev;

  const plans = {}; _schedWorkPlans.forEach(p => { plans[p.id] = p; });     // 일정 id → 작업자·작업계획 보관 레코드
  const q = $('sm-search').value.toLowerCase().trim();
  const list = month.filter(s => (!_smType || s.sched_type === _smType) && (!sel.value || skey(s) === sel.value)
      && (!q || [s.title, s.site_name, s.memo, s.lead ? (s.lead_kind || '동행') + ' ' + s.lead : '', s.percall ? '퍼콜' : '', (plans[s.id] || {}).worker, ...(s.extra_types || []), _incByEntry[s.id] ? '장애처리' : ''].some(v => (v || '').toLowerCase().includes(q)))
      && (!_smOnly || (_smOnly === 'done' ? s.status === '완료' : _smOnly === 'late' ? isLate(s) : s.status !== '완료')))
    // 최신 일정이 맨 위 (날짜 내림차순 — 12-25 사용자 요청), 같은 날은 사이트 이름 순
    .sort((a, b) => b.sched_date.localeCompare(a.sched_date) || a.site_name.localeCompare(b.site_name, 'ko'));

  const row = s => {
    const isDone = s.status === '완료', day = s.sched_date.slice(0, 10), time = s.sched_date.slice(11, 16);
    const plan = plans[s.id], worker = plan ? plan.worker : '';
    return `<tr class="${isDone ? 'done' : ''} ${day === today ? 'today' : ''}" onclick="openEditSched('${s.id}')" style="cursor:pointer">
      ${_svcDate(day, time, isDone, today, '지연', s.end_date)}
      <td class="sm-s" title="${esc(s.site_name)}${s.lead ? ` — ${s.lead_kind || '동행'}, 담당 ` + esc(s.lead) : ''}">${esc(s.site_name)}</td>
      <td class="sm-t">${esc(s.title)}${_svcReview(s.id)}${_svcDocs(s.id)}${s.memo ? `<div class="wp-purpose" title="${esc(s.memo)}">${esc(s.memo)}</div>` : ''}</td>
      <td class="c"><div class="svc-kind"><span class="badge ${SCHED_TYPE_CLS[s.sched_type] || 'b-gray'}" title="점검 유형">${esc(s.sched_type || '-')}</span>${(s.extra_types || []).map(t => _svcKind(t)).join('')}${_svcIncLink(s.id)}${_leadBadge(s)}${_pcBadge(s)}</div></td>
      <td class="wp-worker" title="${esc(worker)}">${esc(worker || '-')}</td>
      ${_svcCheck(isDone, `toggleSchedStatusMgmt('${s.id}')`)}
      ${_svcActs(plan && plan.has_plan ? {title: '작업계획서 엑셀 내려받기', fn: `downloadWorkPlanExcel('${s.id}')`} : null, `openEditSched('${s.id}')`, `deleteSchedAndRefresh('${s.id}')`)}
    </tr>`;
  };
  const emptyMsg = !month.length
    ? `${mon}월에 등록된 점검이 없습니다`
    : '조건에 맞는 일정이 없습니다';
  // 표 상자 하나: 위쪽 줄(일정 목록 제목 + 유형·사이트 필터 + 진행 상황) → 열 제목 → 일정
  const cols = _svcCols();
  $('sm-panel-title').textContent = `${mon}월 점검`;
  $('sm-panel-info').innerHTML = (list.length !== month.length ? `<span class="sh-mon-note">${list.length}건 표시 중</span>` : '')
    + (late ? `<span class="sh-mon-cnt late">지연 ${late}건</span>` : '')
    + (month.length ? `<span class="sh-mon-cnt">${done}/${month.length} 완료</span>` : '');
  $('sm-content').innerHTML = `<table class="cl-table sm-table sh-table sh-inhead">${cols}
    <thead><tr><th>날짜</th><th>사이트</th><th>제목</th><th class="c">유형 · 구분</th><th>작업자</th><th class="c">완료</th><th class="c">관리</th></tr></thead>
    <tbody>${list.length ? list.map(row).join('') : `<tr class="cl-msg"><td colspan="7">${emptyMsg}</td></tr>`}</tbody></table>`;
}

async function toggleSchedStatusMgmt(id){
  const s = _schedById[id];
  if(!s) return;
  const next = s.status === '완료' ? '예정' : '완료';
  try { await _apiSend('PATCH', `${_schedBase()}/${id}`, {status: next}); }
  catch(e){ toast('변경 실패: ' + e.message); return; }
  await renderSchedMgmt();
  _refreshDash();
  toast(next === '완료' ? '완료 처리됨' : '완료 취소됨');
}

async function deleteSchedAndRefresh(id){
  const s = _schedById[id];
  const more = _incByEntry[id] ? '\n함께 등록된 장애 기록은 장애처리에 그대로 남습니다.' : await idocDelWarn(id);
  if(!confirm(`${s ? `"${s.site_name} - ${s.title}" ` : ''}점검 일정을 삭제하시겠습니까?${more}`)) return;
  try { await _apiSend('DELETE', `${_schedBase()}/${id}`); }
  catch(e){ toast('삭제 실패: ' + e.message); return; }
  _schedWpLoaded = false;
  await renderSchedMgmt(); _refreshDash(); toast('삭제됨');
}

// ── 이전 달 일정 복사 ─────────────────────
let _smCopyRows = [];
// 같은 주차·같은 요일로 옮김 (예: 둘째 주 화요일 → 둘째 주 화요일). 달을 넘기면 한 주 당김.
function _smShiftDate(src, targetYM){
  const [y, m, d] = src.slice(0, 10).split('-').map(Number);
  const wd = new Date(y, m - 1, d).getDay(), nth = Math.floor((d - 1) / 7);
  const [ty, tm] = targetYM.split('-').map(Number);
  const first = 1 + (wd - new Date(ty, tm - 1, 1).getDay() + 7) % 7;
  const last = new Date(ty, tm, 0).getDate();
  let day = first + nth * 7;
  while(day > last) day -= 7;
  return `${targetYM}-${String(day).padStart(2, '0')}`;
}
// 제목 앞의 "06월" 같은 달 표기를 대상 달로 바꿈
function _smShiftTitle(title, srcYM, targetYM){
  const sm = Number(srcYM.slice(5, 7)), tm = Number(targetYM.slice(5, 7));
  return title.replace(/^(\s*)(\d{1,2})월/, (all, sp, n) => Number(n) === sm ? `${sp}${n.length === 2 ? String(tm).padStart(2, '0') : tm}월` : all);
}
async function openSchedCopy(){
  const [y] = _smYM.split('-').map(Number);
  let rows;
  try { rows = [...await _smLoad(String(y - 1), false), ...await _smLoad(String(y), false)]; }
  catch(e){ toast('조회 실패: ' + e.message); return; }
  const months = [...new Set(rows.map(s => s.sched_date.slice(0, 7)))].filter(ym => ym < _smYM).sort().reverse();
  if(!months.length){ toast('복사할 이전 달 일정이 없습니다'); return; }
  $('smc-title').textContent = `${Number(_smYM.slice(5, 7))}월 일정으로 복사`;
  $('smc-src').innerHTML = months.map(ym => `<option value="${ym}">${ym.slice(0, 4)}년 ${Number(ym.slice(5, 7))}월 (${rows.filter(s => s.sched_date.startsWith(ym)).length}건)</option>`).join('');
  $('smc-plan').checked = true;
  drawSchedCopy();
  openModal('modal-sched-copy');
}
function drawSchedCopy(){
  const srcYM = $('smc-src').value;
  const src = (_smData[srcYM.slice(0, 4)] || []).filter(s => s.sched_date.startsWith(srcYM))
    .sort((a, b) => a.sched_date.localeCompare(b.sched_date));
  const target = (_smData[_smYM.slice(0, 4)] || []).filter(s => s.sched_date.startsWith(_smYM));
  _smCopyRows = src.map(s => {
    const dup = target.some(t => t.site_id === s.site_id && t.sched_type === s.sched_type);
    return {src: s, dup, on: !dup && s.sched_type === '월간',
            title: _smShiftTitle(s.title, srcYM, _smYM), date: _smShiftDate(s.sched_date, _smYM)};
  });
  $('smc-list').innerHTML = `<div class="cl-panel" style="margin-bottom:0"><table class="cl-table">
    <thead><tr><th class="c" style="width:46px"><input type="checkbox" id="smc-all" title="전체 선택" onchange="smcToggleAll(this.checked)"></th>
      <th style="width:24%">사이트</th><th>제목</th><th style="width:66px">유형</th><th style="width:104px">원래 날짜</th><th style="width:210px">새 점검일</th></tr></thead>
    <tbody>${_smCopyRows.map((r, i) => `<tr>
      <td class="c"><input type="checkbox" id="smc-chk-${i}" ${r.on ? 'checked' : ''} onchange="smcCount()"></td>
      <td class="sm-s">${esc(r.src.site_name)}${r.dup ? '<div class="smc-note">이 달에 이미 등록됨</div>' : r.src.sched_type !== '월간' ? '<div class="smc-note">월간이 아니라 선택 해제됨</div>' : ''}</td>
      <td><input type="text" class="smc-in" id="smc-title-${i}" value="${esc(r.title)}"></td>
      <td><span class="badge ${SCHED_TYPE_CLS[r.src.sched_type] || 'b-gray'}">${esc(r.src.sched_type || '-')}</span></td>
      <td class="pj-period">${_smDateLabel(r.src.sched_date)}</td>
      <td><div class="smc-date"><input type="date" class="smc-in" id="smc-date-${i}" value="${r.date}" onchange="smcWd(${i})"><span id="smc-wd-${i}">(${_WD[new Date(r.date + 'T00:00:00').getDay()]})</span></div></td>
    </tr>`).join('')}</tbody></table></div>`;
  smcCount();
}
function smcWd(i){
  const v = $(`smc-date-${i}`).value;
  $(`smc-wd-${i}`).textContent = v ? `(${_WD[new Date(v + 'T00:00:00').getDay()]})` : '';
}
function smcToggleAll(on){
  _smCopyRows.forEach((_, i) => { $(`smc-chk-${i}`).checked = on; });
  smcCount();
}
function smcCount(){
  const n = _smCopyRows.filter((_, i) => $(`smc-chk-${i}`).checked).length;
  $('smc-save').textContent = `선택한 ${n}건 등록`;
  $('smc-save').disabled = !n;
  $('smc-all').checked = n === _smCopyRows.length && n > 0;
}
async function saveSchedCopy(){
  const withPlan = $('smc-plan').checked, items = [];
  for(const [i, r] of _smCopyRows.entries()){
    if(!$(`smc-chk-${i}`).checked) continue;
    const title = $(`smc-title-${i}`).value.trim(), date = $(`smc-date-${i}`).value;
    if(!title || !date){ toast(`${r.src.site_name}: 제목과 점검일을 입력해주세요`); return; }
    items.push({site_id: r.src.site_id, title, sched_date: date, sched_type: r.src.sched_type, memo: '',
                copy_plan_from: withPlan ? r.src.id : null});
  }
  if(!items.length) return;
  const btn = $('smc-save'); btn.disabled = true;
  try { await _apiSend('POST', `${_schedBase()}/bulk`, {items}); }
  catch(e){ toast('등록 실패: ' + e.message); btn.disabled = false; return; }
  closeModal('modal-sched-copy');
  _schedWpLoaded = false;
  Object.keys(_smData).forEach(k => delete _smData[k]);
  await renderSchedMgmt(); _refreshDash();
  toast(`점검 일정 ${items.length}건 등록됨`);
}

