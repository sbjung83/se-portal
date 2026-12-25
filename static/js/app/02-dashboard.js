// SE Portal 화면 스크립트 — 대시보드 (주간 시간표·프로젝트 현황·To Do)
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// 2026-12-14 B안: 이번 주 7일 시간표가 주인공, 아래 왼쪽 = 프로젝트 현황(예전 카드 그대로), 오른쪽 = To Do.
// 예전 2×2 카드 대시보드는 git 태그 dashboard-before-b 에 있다.
// ── DASHBOARD ─────────────────────────────
async function renderDashboard(){
  const [d] = await Promise.all([
    api.get(`/api/engineers/${ENG_ID}/dashboard`),
    loadDashCL(true),
  ]);
  _dashData = d;
  _allIssues = d.issues_all || d.issues || [];
  await loadMyEvents();
  _dashHead(d);

  (d.week?.schedules || []).forEach(x => { _schedById[x.id] = x; });
  renderDashWeek();
  renderDashProjects();
  loadTodos();
}
// 대시보드를 열어 둔 채로 있어도 최신 내용이 보이도록: 1분마다, 그리고 다른 창에 갔다 돌아올 때 다시 불러온다
// (구글 캘린더에서 들어온 일정처럼 화면 밖에서 바뀐 내용 반영). 입력 창이 열려 있을 때는 건드리지 않는다.
let _dashAutoBusy = false;
async function _dashAutoRefresh(){
  if(_dashAutoBusy || !ENG_ID || document.hidden) return;
  if(!$('main-app') || $('main-app').style.display === 'none') return;
  if(!$('page-dashboard').classList.contains('active') || document.querySelector('.overlay.open')) return;
  _dashAutoBusy = true;
  try { await renderDashboard(); } catch(e) {} finally { _dashAutoBusy = false; }
}
setInterval(_dashAutoRefresh, 60000);
document.addEventListener('visibilitychange', () => { if(!document.hidden) _dashAutoRefresh(); });
window.addEventListener('focus', _dashAutoRefresh);

function _refreshDash(){
  if($('page-dashboard').classList.contains('active')) renderDashboard();
  if($('modal-site-detail').classList.contains('open')) loadOverview();
  if($('page-sites').classList.contains('active')) renderSites();
}

// ── 공통: 날짜 ─────────────────────────────
const _WD = ['일','월','화','수','목','금','토'];
function _daysBetween(a, b){   // "YYYY-MM-DD" 두 날짜의 차이(b - a, 일)
  const [y1,m1,d1] = a.split('-').map(Number), [y2,m2,d2] = b.split('-').map(Number);
  return Math.round((Date.UTC(y2,m2-1,d2) - Date.UTC(y1,m1-1,d1)) / 86400000);
}
function _dayLabel(day, today){
  const n = _daysBetween(today, day);
  const [y,m,dd] = day.split('-').map(Number);
  const wd = _WD[new Date(y, m-1, dd).getDay()];
  const md = `${m}/${dd} (${wd})`;
  return n === 0 ? `오늘 · ${md}` : n === 1 ? `내일 · ${md}` : md;
}

// ── 이번 주 일정 ─────────────────────────
const WK_KIND = {
  sched: {label:'점검',     cls:'wk-sched'},
  plan:  {label:'기술지원', cls:'wk-plan'},
  inc:   {label:'장애',     cls:'wk-inc'},
  my:    {label:'개인',     cls:'wk-my'},
  cl:    {label:'체크',     cls:'wk-cl'},
};
let _dashWeekTab = 'this';
function switchDashWeek(tab){
  _dashWeekTab = tab;
  document.querySelectorAll('[data-wk]').forEach(b => b.classList.toggle('active', b.dataset.wk === tab));
  renderDashWeek();
}
// 주간·팀 보고서 지원일자 칸: 여러 날 일정이면 '11/30 (월)<br>~ 12/1 (화)'
function _wrDay(r, fmt){
  if(!r.end) return `${fmt(r.date)} (${r.weekday})`;
  const [y, m, d] = r.end.split('-').map(Number);
  return `${fmt(r.date)} (${r.weekday})<br>~ ${fmt(r.end)} (${_WD[new Date(y, m-1, d).getDay()]})`;
}
// ── To Do (routers/todos.py): 자동 항목 + 개인 할 일을 체크 목록 하나로. 묶음 = 기한 지남 / 이번 주 / 언제든 / 오늘 완료 ──
// 체크하면: 체크리스트·개인 할 일 = 완료, 지난 일정 = 완료 처리, 사이트 이슈 = 완료(확인), 보안('조치 필요'로 넘긴 권고) = 조치 완료(확인),
// MOP·장애 보고서·확인(go) = 그 화면을 엶(처리하면 다음 계산에서 저절로 빠짐, MOP·장애는 '해당 없음'으로 넘길 수 있음).
let _todo = {items: [], done: []}, _todoF = '', _todoView = [];
const TD_GROUP = {'일정':'work', 'MOP':'work', '장애':'work', '체크':'check', '이슈':'issue', '보안':'vuln', '메모':'memo', '확인':'etc'};
const TD_FILTERS = [['', '전체'], ['work', '작업'], ['check', '체크리스트'], ['issue', '이슈'], ['vuln', '보안'], ['memo', '메모'], ['etc', '확인']];
const TD_BUCKETS = [['late', '기한 지남'], ['week', '이번 주'], ['any', '언제든']];
const TD_FOLD = 3, TD_FOLD_LABEL = {'MOP': '작업계획서 미작성', '장애': '장애 보고서 미작성', '일정': '완료 처리 안 한 일정', '보안': '보안 권고', '이슈': '사이트 이슈', '확인': '확인할 것'};
const _todoOpen = new Set();
async function loadTodos(){
  // api.get 은 4xx·5xx 에도 {detail} 을 돌려줌 — items 가 없으면 실패로 보고 '할 일 없음' 대신 오류를 보인다
  let d = null, err = '';
  try { d = await api.get(`/api/engineers/${ENG_ID}/todos`); } catch(e) { console.error('To Do 조회 실패:', e); err = e.message || '응답 오류'; }
  if(!d || !Array.isArray(d.items)){
    _todo = {items: [], done: []};
    $('td-filter').innerHTML = ''; $('dash-todo-cnt').textContent = '';
    $('dash-todo').innerHTML = `<div class="empty td-empty">To Do 를 불러오지 못했습니다 — ${esc((d && d.detail) || err || '응답 오류')} <button class="btn btn-sm" onclick="loadTodos()">다시</button></div>`;
    return;
  }
  _todo = d;
  renderTodos();
}
function todoFilter(k){ _todoF = k; renderTodos(); }
function renderTodos(){
  const all = _todo.items || [];
  const cnt = k => all.filter(t => !k || TD_GROUP[t.kind] === k).length;
  if(_todoF && !cnt(_todoF)) _todoF = '';
  $('td-filter').innerHTML = TD_FILTERS.filter(([k]) => !k || cnt(k))
    .map(([k, n]) => `<button class="svh-tab ${_todoF === k ? 'active' : ''}" onclick="todoFilter('${k}')">${n} ${cnt(k)}</button>`).join('');
  $('dash-todo-cnt').textContent = all.length ? `${all.length}건` : '';
  const list = all.filter(t => !_todoF || TD_GROUP[t.kind] === _todoF);
  _todoView = [];
  const md = d => /^\d{4}-\d{2}-\d{2}/.test(d || '') ? `${Number(d.slice(5,7))}/${Number(d.slice(8,10))}` : '';
  const row = t => {
    const i = _todoView.push(t) - 1, g = TD_GROUP[t.kind] || 'etc';
    const right = t.act === 'go' ? (t.when ? `<b class="td-n">${esc(t.when)}</b>` : '') : `<span class="td-when">${md(t.when)}</span>`;
    return `<div class="td-row td-${g}" onclick="todoOpen(${i})" title="${esc(t.title + (t.sub ? ' — ' + t.sub : '') + (t.site ? '\n' + t.site : ''))}">
      <input type="checkbox" onclick="event.stopPropagation()" onchange="todoCheck(${i}, this)" title="${TD_CHECK_TIP[t.act] || '처리하러 가기'}">
      <span class="td-kind">${esc(t.kind)}</span>
      <span class="td-main"><span class="td-t">${esc(t.title)}</span>${t.sub || t.site ? `<small>${esc([t.sub, t.site].filter(Boolean).join(' · '))}</small>` : ''}</span>
      ${t.skip ? `<button class="td-skip" onclick="event.stopPropagation();todoSkip(${i})" title="이 건은 할 필요 없음 — 목록에서 뺌">해당 없음</button>` : ''}
      ${t.act === 'memo' ? `<button class="icon-btn del" title="삭제" onclick="event.stopPropagation();todoDel('${t.ref}')">${ICO_DEL}</button>` : ''}
      ${right}
    </div>`;
  };
  const sorted = b => list.filter(t => t.bucket === b).sort((a, c) => (a.order || '').localeCompare(c.order || ''));
  const done = _todoF ? [] : (_todo.done || []);
  // 한 묶음에 같은 종류가 4건 넘으면(예: 점검표 미등록) 접힌 한 줄로 — 눌러서 펼침 (펼친 상태는 _todoOpen 에 기억)
  const body = l => {
    const kinds = {}; l.forEach(t => { (kinds[t.kind] ||= []).push(t); });
    const done = new Set();
    return l.map(t => {
      const g = kinds[t.kind];
      if(g.length <= TD_FOLD || t.act === 'check' || t.act === 'memo') return row(t);
      if(done.has(t.kind)) return '';
      done.add(t.kind);
      return `<details class="td-fold" ${_todoOpen.has(t.kind) ? 'open' : ''} ontoggle="_todoOpen[this.open ? 'add' : 'delete']('${esc(t.kind)}')">
        <summary class="td-row"><span class="td-kind">${esc(t.kind)}</span><span class="td-main"><span class="td-t">${esc(TD_FOLD_LABEL[t.kind] || t.kind)} ${g.length}건</span>${(ss => ss.length ? `<small>${esc(ss.slice(0, 3).join(', '))}${ss.length > 3 ? ' 외' : ''}</small>` : '')([...new Set(g.map(x => x.site).filter(Boolean))])}</span></summary>
        ${g.map(row).join('')}</details>`;
    }).join('');
  };
  const html = TD_BUCKETS.map(([b, name]) => { const l = sorted(b); return l.length ? `<div class="td-h td-h-${b}">${name} <em>${l.length}</em></div>${body(l)}` : ''; }).join('')
    + (done.length ? `<div class="td-h">오늘 완료 <em>${done.length}</em></div>` + done.map(d => `<div class="td-row td-done">
        <input type="checkbox" checked ${d.kind === 'memo' ? `onchange="todoUndo('${d.id}')" title="완료 취소"` : 'disabled'}>
        <span class="td-main"><span class="td-t">${esc(d.text)}</span></span><span class="td-when">${esc((d.done_at || '').slice(11, 16))}</span></div>`).join('') : '');
  $('dash-todo').innerHTML = html || '<div class="empty td-empty">할 일이 없습니다</div>';
}
const TD_CHECK_TIP = {check: '완료', memo: '완료', sched: '점검 완료 처리', plan: '기술지원 완료 처리', issue: '이슈 완료', vuln: '조치 완료'};
async function _todoLog(t){ try { await _apiSend('POST', `/api/engineers/${ENG_ID}/todos/log`, {ref: t.key, text: t.title}); } catch(e) {} }
async function todoCheck(i, el){
  const t = _todoView[i]; if(!t) return;
  if(!TD_CHECK_TIP[t.act]){ el.checked = false; return todoOpen(i); }
  try {
    if(t.act === 'check'){
      const res = await _apiSend('PATCH', `/api/engineers/${ENG_ID}/site-checklist/${t.ref}`, {done: true});
      const it = _allCLItems.find(x => x.id === t.ref); if(it) Object.assign(it, res && typeof res === 'object' ? res : {done: true});
    } else if(t.act === 'memo'){
      await _apiSend('PATCH', `/api/engineers/${ENG_ID}/todos/${t.ref}`, {done: true});
    } else if(t.act === 'sched' || t.act === 'plan'){
      await _apiSend('PATCH', `/api/engineers/${ENG_ID}/${t.act === 'sched' ? 'schedules' : 'workplans'}/${t.ref}`, {status: '완료'});
    } else if(t.act === 'issue'){
      const ids = t.ref.split(',');
      if(!confirm(`이슈를 '완료'로 바꿀까요?\n${t.title}${ids.length > 1 ? `\n(${ids.length}곳 모두)` : ''}`)){ el.checked = false; return; }
      let n = 0;
      try { for(const id of ids){ await api.patch(`/api/engineers/${ENG_ID}/issues/${id}`, {status: '완료'}); n++; } }
      catch(e){ if(n){ toast(`${ids.length}곳 중 ${n}곳만 완료했습니다 — ${e.message}`, 5000); _refreshDash(); return; } throw e; }
    } else if(t.act === 'vuln'){
      if(!confirm(`보안 권고를 '조치 완료'로 바꿀까요?\n${t.title}`)){ el.checked = false; return; }
      await _apiSend('PUT', `/api/engineers/${ENG_ID}/vulns/${encodeURIComponent(t.ref)}/check`, {status: '조치 완료', memo: t.arg || ''});
    }
    if(t.act !== 'memo') await _todoLog(t);
    toast('완료했습니다');
  } catch(e) { el.checked = false; toast('변경 실패: ' + e.message); return; }
  if(t.act === 'check'){ loadTodos(); renderDashWeek(); } else _refreshDash();     // 시간표 카드·'n건 중 m건 완료'도 (dashToggleCL 과 같게)
}
function todoOpen(i){
  const t = _todoView[i]; if(!t) return;
  if(t.act === 'check') return document.querySelector('.nav-item[data-page="checklist"]')?.click();
  if(t.act === 'memo'){ const v = prompt('할 일 고치기', t.title); if(v && v.trim() && v.trim() !== t.title) _apiSend('PATCH', `/api/engineers/${ENG_ID}/todos/${t.ref}`, {text: v}).then(loadTodos).catch(e => toast(e.message)); return; }
  if(t.act === 'sched') return openEditSched(t.ref);
  if(t.act === 'plan' || t.act === 'open') return openEntry(t.ref, undefined, t.act === 'open' ? 'plan' : undefined);
  if(t.act === 'incident') return openEditIncident(t.ref);
  if(t.act === 'issue') return showIssuePopup(t.ref.split(',')[0]);
  if(t.act === 'vuln') return vulPopOpen(t.ref);
  if(t.act === 'go') return dashTodoGo(t);
}
function dashTodoGo(t){
  if(t.go === 'entry') return openEntry(t.arg, undefined, t.tab || undefined);   // 캘린더 건: 입력 창을 바로 엶(저장하면 확인 끝)
  if(t.go === 'sites'){ _siteArchived = false; _siteFilter = t.arg; }
  if(t.go === 'projects'){ _projTab = t.arg || ''; _projYearAll = true; }
  if(t.go === 'weekly-report') _wrStart = t.arg;
  if(t.go === 'team-report') _trStart = t.arg;
  if(t.go === 'vulns') _vulPreset = t.arg;
  if(t.go === 'work-issues') _wiFollow = t.arg === 'follow';   // 작업 이슈: 후속 조치 탭
  if(t.go === 'inventory') _invPreset = t.arg;                  // 재고 부족: 부족한 품목만 (32-inventory.js)
  document.querySelector(`.nav-item[data-page="${t.go}"]`)?.click();   // 메뉴 클릭과 같게(주소 #화면 남김)
  if(t.go === 'lab' && t.arg) labTab(t.arg);   // 테스트 VM 기한: 테스트 VM / AIX VM 탭 (26-testvm.js)
}
async function todoSkip(i){
  const t = _todoView[i]; if(!t) return;
  if(!confirm(`'해당 없음'으로 넘길까요? 이 건은 To Do 에 다시 나오지 않습니다.\n${t.title}`)) return;
  try { await _apiSend('POST', `/api/engineers/${ENG_ID}/todos/skip`, {ref: t.key, text: t.title}); } catch(e) { toast(e.message); return; }
  loadTodos();
}
function todoAddOpen(){ $('td-add').style.display = ''; $('td-add-text').value = ''; $('td-add-text').focus(); }
function todoAddClose(){ $('td-add').style.display = 'none'; }
async function todoAddSave(){
  const text = $('td-add-text').value.trim(); if(!text) return;
  try { await _apiSend('POST', `/api/engineers/${ENG_ID}/todos`, {text}); } catch(e) { toast(e.message); return; }
  todoAddClose(); loadTodos();
}
async function todoDel(id){
  if(!confirm('이 할 일을 지울까요?')) return;
  try { await api.del(`/api/engineers/${ENG_ID}/todos/${id}`); } catch(e) { toast(e.message); return; }
  loadTodos();
}
async function todoUndo(id){
  try { await _apiSend('PATCH', `/api/engineers/${ENG_ID}/todos/${id}`, {done: false}); } catch(e) { toast(e.message); }
  loadTodos();
}
function renderDashWeek(){
  const w = _dashData?.week;
  const el = $('dash-week');
  if(!w){ el.innerHTML = ''; return; }
  const isNext = _dashWeekTab === 'next';
  const today = w.today;
  const thisEnd = w.this_end || w.end;
  const [ey, em, ed] = thisEnd.split('-').map(Number);
  // 이번 주: 월 ~ 일 전체 (완료한 일정도 흐리게 남김, 지난주 이전 미완료는 "지연") / 다음 주: 다음 주 월 ~ 일
  const start = isNext ? _ymd(new Date(ey, em-1, ed+1)) : (w.this_start || _ymd(new Date(ey, em-1, ed-6)));
  const end   = isNext ? _ymd(new Date(ey, em-1, ed+7)) : thisEnd;
  $('dash-week-range').textContent = `${start.slice(5).replace('-','/')} ~ ${end.slice(5).replace('-','/')}`;

  const inRange = d => d >= start && d <= end;
  const items = [];
  // 제목 옆에 흐리게 붙일 내용(메모·작업 내용): 여러 줄은 ' · ' 로 이어 한 줄로
  const note = t => { t = (t || '').trim(); return t === '구글 캘린더에서 가져옴' ? '' : t.split('\n').map(l => l.trim().replace(/^[-•·]\s*/, '')).filter(Boolean).join(' · '); };
  w.schedules.forEach(x => { const done = x.status === '완료'; items.push({kind:'sched', done, day:x.sched_date.slice(0,10), end:x.end_date || '', title:x.title, note:note(x.memo), site:x.site_name + (x.lead ? ` (${x.lead_kind || '동행'})` : ''),
    extra: x.sched_type !== '월간' ? `<span class="badge b-gray">${esc(x.sched_type)}</span>` : '',
    check:`<input type="checkbox" class="wk-check" ${done?'checked':''} title="${done?'완료 취소':'점검 완료 처리'}" onclick="event.stopPropagation()" onchange="weekDoneSched('${x.id}',this)">`,
    open:`openEditSched('${x.id}')`}); });
  w.workplans.forEach(x => { const done = x.status === '완료'; items.push({kind:'plan', done, day:x.work_date.slice(0,10), end:x.end_date || '', time:x.work_date.slice(11,16), title:x.title, note:note(x.purpose), site:x.site,
    extra:_wpImpactBadge(x.impact),
    check:`<input type="checkbox" class="wk-check" ${done?'checked':''} title="${done?'완료 취소':'기술지원 완료 처리'}" onclick="event.stopPropagation()" onchange="weekDonePlan('${x.id}',this)">`,
    open:`openEditWorkPlan('${x.id}')`}); });
  _allCLItems.filter(i => i.due && i.due <= end && (!i.done || i.due >= start)).forEach(i => items.push({kind:'cl', done:i.done, day:i.due, title:i.text, site:i.site_name,
    extra:`<span class="badge b-gray">${esc(i.category)} 마감</span>`,
    check:`<input type="checkbox" class="wk-check" ${i.done?'checked':''} title="${i.done?'완료 취소':'완료 처리'}" onclick="event.stopPropagation()" onchange="dashToggleCL('${i.id}',this.checked)">`,
    open:''}));
  // 이번 주에 처리 완료한 장애는 발생일(이번 주 밖이면 복구일) 칸에 흐리게 표시
  // 점검·기술지원과 함께 등록한 장애는 그 일정 카드가 이번 주에 나오면 따로 넣지 않는다(예전: 카드 두 장·건수 두 번)
  const _shown = new Set([...(w.schedules || []), ...(w.workplans || [])].map(x => x.id));
  (isNext ? [] : w.incidents.filter(i => i.status === '완료' && !(i.entry_id && _shown.has(i.entry_id)))).forEach(i => {
    const occ = (i.occurred_at || '').slice(0,10), rec = (i.recovered_at || '').slice(0,10);
    items.push({kind:'inc', done:true, day: inRange(occ) ? occ : rec, time: inRange(occ) ? (i.occurred_at || '').slice(11,16) : '', title:i.title, site:i.site,
      extra:`<span class="badge ${INC_ST_CLS[i.status]||'b-gray'}">${esc(i.status)}</span>`, open:`openEditIncident('${i.id}')`});
  });
  // 미완료 장애: 발생일이 오늘 이전(또는 없음)이면 이번 주 위쪽 '진행 중 장애', 앞으로 예정된 건 그 날짜 칸에
  // (점검 일정·기술지원과 함께 등록한 장애는 그 일정이 이미 날짜 칸에 나오므로 따로 넣지 않는다)
  const _occ = i => (i.occurred_at || '').slice(0, 10);
  w.incidents.filter(i => i.status !== '완료' && _occ(i) > today && inRange(_occ(i)) && !i.entry_id).forEach(i => {
    items.push({kind:'inc', done:false, day:_occ(i), time:(i.occurred_at || '').slice(11,16), title:i.title, site:i.site,
      extra:`<span class="badge ${INC_SEV_CLS[i.severity]||'b-gray'}">${esc(i.severity)}</span><span class="badge ${INC_ST_CLS[i.status]||'b-gray'}">${esc(i.status)}</span>`,
      open:`openEditIncident('${i.id}')`});
  });
  const incs = isNext ? [] : w.incidents.filter(i => i.status !== '완료' && (!_occ(i) || _occ(i) <= today));
  // 개인 일정(개인 테스트·사내 업무): 주간보고서에 안 들어감, 지연 표시 없음. 누르면 개인 일정 창
  // 개인 일정: 여러 날(end_day)이면 아래에서 날짜 칸을 가로지르는 막대 하나로 그림
  _myEvents.forEach(x => items.push({kind:'my', my:x.category, done:x.done, day:x.day, end:x.end_day || '', time:x.time, title:x.title,
    site:x.category + (x.record ? ' · 기록 있음' : ''),
    check:`<input type="checkbox" class="wk-check" ${x.done?'checked':''} title="${x.done?'완료 취소':'완료'}" onclick="event.stopPropagation()" onchange="myEvDone('${x.id}',this)">`,
    open:`openMyEvent('${x.id}')`}));

  // 일정 칸(카드): 체크박스 · 구분 · 시간 / 제목 / 사이트. 누르면 입력 창
  const card = it => `
    <div class="kb-ev k-${it.kind} ${it.open?'clickable':''} ${it.done?'done':''} ${it.lateTag?'late':''}" ${it.open?`onclick="${it.open}"`:''}
         title="${esc(it.title + (it.note ? ' — ' + it.note : '') + (it.site ? '\n' + it.site : ''))}">
      <div class="kb-ev-top">${it.check || ''}<span class="kb-k">${it.my || WK_KIND[it.kind].label}${it.time ? ` · ${esc(it.time)}` : ''}</span>${it.lateTag ? '<span class="badge b-red">지연</span>' : ''}${it.extra || ''}</div>
      <b>${esc(it.title)}</b>
      <small>${esc(it.site || '-')}</small>
    </div>`;

  // 시간표 위 띠: 진행 중 장애 / 지난주 이전에 못 끝낸 일정
  const late = isNext ? [] : items.filter(i => !i.done && (i.end > i.day ? i.end : i.day) < start).sort((a,b) => a.day.localeCompare(b.day));
  const alerts = [];
  if(incs.length) alerts.push(`<div class="kb-alert hot"><span class="kb-alert-h">진행 중 장애 ${incs.length}</span>${incs.map(i => card({kind:'inc', title:i.title, site:i.site,
    time: i.occurred_at ? i.occurred_at.slice(5,10).replace('-','/') : '',
    extra:`<span class="badge ${INC_SEV_CLS[i.severity]||'b-gray'}">${esc(i.severity)}</span>`, open:`openEditIncident('${i.id}')`})).join('')}</div>`);
  if(late.length) alerts.push(`<div class="kb-alert"><span class="kb-alert-h">지연 ${late.length}<small>지난주 이전 미완료</small></span>${late.map(it => card({...it, time: it.day.slice(5).replace('-','/') + (it.time ? ' ' + it.time : '')})).join('')}</div>`);
  $('dash-alert').innerHTML = alerts.join('');

  // 시간표 = 7칸 격자, 위에서부터 (2026-12-15 사용자 결정 — 구글 캘린더처럼):
  //   ① 개인 일정 줄: 개인 일정 전부(하루짜리도) 남색 막대, 걸친 날만큼
  //   ② 여러 날 줄: 구글에서 가져온 이틀 이상 점검·기술지원(end > day) 막대
  //   ── 가는 선 ──
  //   ③ 하루 일정 카드(점검·기술지원·체크리스트 마감·장애)는 날짜 칸마다
  //   줄 안에서 겹치면 그 묶음 안에서만 줄을 늘림, 이번 주에 없으면 그 줄은 안 생김. 주 밖으로 이어지면 끝이 화살표 모양.
  const [sy, sm, sd] = start.split('-').map(Number);
  const days = [...Array(7)].map((_, n) => _ymd(new Date(sy, sm-1, sd+n)));
  const md = d => `${+d.slice(5,7)}/${+d.slice(8,10)}`;
  const isMulti = i => i.end && i.end > i.day;
  const toBars = list => {   // 이번 주에 걸친 것만, 칸 번호(s~e)와 줄 번호(lane) 붙이기
    const out = list.map(i => ({...i, end: isMulti(i) ? i.end : i.day})).filter(i => i.day <= end && i.end >= start)
      .map(i => ({...i, s: days.indexOf(i.day < start ? start : i.day), e: days.indexOf(i.end > end ? end : i.end)}))
      .sort((a, b) => a.s - b.s || (b.e - b.s) - (a.e - a.s) || (a.time || '').localeCompare(b.time || ''));
    const lanes = [];
    out.forEach(b => { let l = lanes.findIndex(last => last < b.s); if(l < 0){ l = lanes.length; lanes.push(-1); } lanes[l] = b.e; b.lane = l; });
    return {list: out, n: lanes.length};
  };
  const myB = toBars(items.filter(i => i.kind === 'my'));
  const mulB = toBars(items.filter(i => i.kind !== 'my' && isMulti(i)));
  mulB.list.forEach(b => b.lane += myB.n);             // 여러 날 줄은 개인 일정 줄 아래
  const spans = [...myB.list, ...mulB.list], L = myB.n + mulB.n;
  const singles = items.filter(i => i.kind !== 'my' && !isMulti(i));
  const sepRow = L ? L + 2 : 0, cardRow = L ? L + 3 : 2;  // 행: 1 머리 · 2~L+1 막대 줄 · 선 · 카드
  let shown = spans.length, doneCnt = spans.filter(i => i.done).length;
  const bgs = [], heads = [], cols = [];
  days.forEach((day, n) => {
    const its = singles.filter(i => i.day === day).sort((a,b) => (a.done - b.done) || (a.time||'').localeCompare(b.time||''));
    shown += its.length; doneCnt += its.filter(i => i.done).length;
    const past = day < today, wd = new Date(sy, sm-1, sd+n).getDay(), c = `grid-column:${n+1};order:${n}`;   // order = 좁은 화면(한 줄)에서 날짜 순
    bgs.push(`<div class="kb-col ${day === today ? 'today' : ''} ${wd === 0 || wd === 6 ? 'wkend' : ''}" style="${c};grid-row:1/-1"></div>`);
    heads.push(`<div class="kb-dh ${day === today ? 'today' : ''} ${past ? 'past' : ''}" style="${c};grid-row:1"><b>${Number(day.slice(8))}</b><span>${_WD[wd]}</span>${day === today ? '<em>오늘</em>' : ''}</div>`);
    cols.push(`<div class="kb-evs" style="${c};grid-row:${cardRow}" onclick="if(event.target===this)openMyEvent('', '${day}')" title="빈 곳을 누르면 개인 일정(개인 테스트·사내 업무) 등록">${its.map(it => card({...it, lateTag: past && !it.done && it.kind !== 'my'})).join('')}</div>`);
  });
  const bars = spans.map(sp => {
    const lateTag = !sp.done && sp.kind !== 'my' && sp.end < today;
    return `<div class="kb-ev kb-span k-${sp.kind} ${sp.open?'clickable':''} ${sp.done?'done':''} ${lateTag?'late':''} ${sp.day < start ? 'cont-l' : ''} ${sp.end > end ? 'cont-r' : ''}"
      style="grid-column:${sp.s + 1}/${sp.e + 2};grid-row:${sp.lane + 2}" ${sp.open?`onclick="${sp.open}"`:''}
      title="${esc(sp.title + '\n' + (sp.end > sp.day ? md(sp.day) + ' ~ ' + md(sp.end) : md(sp.day)) + (sp.site ? '\n' + sp.site : ''))}">
      ${sp.check || ''}${sp.end > sp.day ? `<span class="kb-k">${sp.my || WK_KIND[sp.kind].label}</span>` : ''}${lateTag ? '<span class="badge b-red">지연</span>' : ''}${sp.extra || ''}
      <b>${esc(sp.title)}</b><small>${esc((sp.my && sp.site.startsWith(sp.my) ? sp.site.slice(sp.my.length).replace(/^ · /, '') : sp.site) || '')}</small><span class="kb-span-d">${sp.end > sp.day ? `${md(sp.day)}~${md(sp.end)}` : ''}${sp.time ? (sp.end > sp.day ? ' · ' : '') + esc(sp.time) : ''}</span></div>`;
  });
  // 행: 머리 · 막대 줄 L개(30px) · 선(9px) · 하루 카드. 막대가 없으면 머리 · 카드만
  el.style.gridTemplateRows = L ? `auto repeat(${L},30px) 9px minmax(0,1fr)` : 'auto minmax(0,1fr)';
  const sep = L ? `<div class="kb-sep" style="grid-column:1/-1;grid-row:${sepRow}"></div>` : '';
  el.innerHTML = bgs.join('') + heads.join('') + sep + bars.join('') + cols.join('');

  const total = incs.length + late.length + shown;
  $('dash-week-cnt').innerHTML = isNext ? (total ? `${total}건` : '일정 없음') : '';   // 이번 주 건수는 머리말(#dash-sub)에
  if($('dash-sub') && !isNext) $('dash-sub').innerHTML = total ? `<span class="dash-h-dot"></span>이번 주 ${total}건 중 ${doneCnt}건 완료` : '';
}

// ── 개인 일정 (routers/personal.py): 시간표 빈 곳을 눌러 개인 테스트·사내 업무 등록. 주간보고서에 안 들어가고 '기록'을 남김 ──
let _myEvents = [];
async function loadMyEvents(){
  const w = _dashData?.week; if(!w) { _myEvents = []; return; }
  const [y, m, d] = (w.this_end || w.end).split('-').map(Number);
  const start = w.this_start || _ymd(new Date(y, m-1, d-6)), end = _ymd(new Date(y, m-1, d+7));
  try { _myEvents = await api.get(`/api/engineers/${ENG_ID}/personal-events?start=${start}&end=${end}`); } catch(e) { _myEvents = []; }
  if(!Array.isArray(_myEvents)) _myEvents = [];
}
let _myEvCache = {};
function myEvDayChange(){   // 시작일을 종료일 뒤로 옮기면 종료일 비움
  const e = $('my-ev-endday'); if(e.value && e.value < $('my-ev-day').value) e.value = '';
  e.min = $('my-ev-day').value;
}
function openMyEvent(id, day){
  const x = id ? (_myEvCache[id] || _myEvents.find(e => e.id === id)) : null;
  if(id && !x) return;
  $('my-ev-title-h').textContent = x ? '개인 일정 수정' : '개인 일정 등록';
  $('my-ev-id').value = x ? x.id : '';
  $('my-ev-day').value = x ? x.day : (day || _ymd(new Date()));
  $('my-ev-endday').value = x ? (x.end_day || '') : ''; $('my-ev-endday').min = $('my-ev-day').value;
  $('my-ev-time').value = x ? x.time : '';
  $('my-ev-end').value = x ? x.end_time : '';
  $('my-ev-cat').value = x ? x.category : '개인 테스트';
  $('my-ev-title').value = x ? x.title : '';
  $('my-ev-memo').value = x ? x.memo : '';
  $('my-ev-record').value = x ? x.record : '';
  $('my-ev-done').checked = x ? x.done : false;
  $('my-ev-del').style.display = x ? '' : 'none';
  openModal('modal-my-event');
  setTimeout(() => $('my-ev-title').focus(), 50);
}
async function _myEvAfter(){
  if($('page-dashboard').classList.contains('active')){ await loadMyEvents(); renderDashWeek(); }
  if($('modal-my-log').classList.contains('open')) myLogLoad();
}
async function saveMyEvent(){
  const id = $('my-ev-id').value;
  const body = {day: $('my-ev-day').value, end_day: $('my-ev-endday').value, time: $('my-ev-time').value, end_time: $('my-ev-end').value, category: $('my-ev-cat').value,
    title: $('my-ev-title').value.trim(), memo: $('my-ev-memo').value, record: $('my-ev-record').value, done: $('my-ev-done').checked};
  if(!body.title) return toast('제목을 입력하세요');
  if(!body.day) return toast('날짜를 입력하세요');
  try { await _apiSend(id ? 'PATCH' : 'POST', `/api/engineers/${ENG_ID}/personal-events${id ? '/' + id : ''}`, body); }
  catch(e) { return toast(e.message); }
  closeModal('modal-my-event'); toast(id ? '수정했습니다' : '개인 일정을 등록했습니다');
  _myEvAfter();
}
async function deleteMyEvent(){
  const id = $('my-ev-id').value; if(!id || !confirm('이 개인 일정을 삭제할까요? 남긴 기록도 함께 지워집니다.')) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/personal-events/${id}`); } catch(e) { return toast(e.message); }
  closeModal('modal-my-event'); toast('삭제했습니다'); _myEvAfter();
}
async function myEvDone(id, el){
  try { await _apiSend('PATCH', `/api/engineers/${ENG_ID}/personal-events/${id}`, {done: el.checked}); }
  catch(e) { el.checked = !el.checked; return toast(e.message); }
  _myEvAfter();
}
// 개인 일정 기록 창: 기간·구분·검색으로 지난 개인 일정과 남긴 기록을 본다
function openMyLog(){
  const t = new Date();
  if(!$('my-log-start').value){ $('my-log-start').value = _ymd(new Date(t.getFullYear(), t.getMonth() - 2, 1)); $('my-log-end').value = _ymd(new Date(t.getFullYear(), t.getMonth() + 1, 0)); }
  openModal('modal-my-log'); myLogLoad();
}
async function myLogLoad(){
  const p = new URLSearchParams({start: $('my-log-start').value, end: $('my-log-end').value, category: $('my-log-cat').value, q: $('my-log-q').value.trim()});
  let rows = [];
  try { rows = await api.get(`/api/engineers/${ENG_ID}/personal-events?${p}`); } catch(e) {}
  if(!Array.isArray(rows)) rows = [];
  _myEvCache = Object.fromEntries(rows.map(r => [r.id, r]));
  $('my-log-sum').textContent = `${rows.length}건`;
  $('my-log-list').innerHTML = rows.length ? `<div class="cl-panel"><table class="cl-table">
    <thead><tr><th style="width:120px">날짜</th><th style="width:92px">구분</th><th>제목 · 내용</th><th style="width:40%">기록</th><th class="c" style="width:60px">완료</th></tr></thead>
    <tbody>${rows.map(r => `<tr class="clickable" onclick="openMyEvent('${r.id}')">
      <td class="mono">${esc(r.day)}${r.end_day ? `<br>~ ${esc(r.end_day)}` : ''}${r.time ? `<br><small class="eos-muted">${esc(r.time)}${r.end_time ? '~' + esc(r.end_time) : ''}</small>` : ''}</td>
      <td><span class="badge b-gray">${esc(r.category)}</span></td>
      <td><b>${esc(r.title)}</b>${r.memo ? `<div class="my-log-txt">${esc(r.memo)}</div>` : ''}</td>
      <td>${r.record ? `<div class="my-log-txt">${esc(r.record)}</div>` : '<span class="eos-muted">-</span>'}</td>
      <td class="c">${r.done ? '<span class="badge b-green">완료</span>' : '<span class="badge b-gray">예정</span>'}</td></tr>`).join('')}</tbody></table></div>`
    : '<div class="empty">해당 기간에 개인 일정이 없습니다</div>';
}

// 이번 주 일정의 점검 체크박스: 체크하면 완료, 풀면 예정으로 되돌림
async function weekDoneSched(id, el){
  const toDone = el ? el.checked : true;
  try {
    await _apiSend('PATCH', `/api/engineers/${ENG_ID}/schedules/${id}`, { status: toDone ? '완료' : '예정' });
    toast(toDone ? '점검 완료 처리됨' : '완료 취소됨');
  } catch(e) {
    console.error('점검 상태 변경 실패:', e);
    toast('변경 실패: ' + e.message);
    if(el) el.checked = !toDone;
    return;
  }
  _refreshDash();
  if($('page-schedule-mgmt').classList.contains('active')) renderSchedMgmt();
}

async function weekDonePlan(id, el){
  const toDone = el ? el.checked : true;
  try {
    await _apiSend('PATCH', `/api/engineers/${ENG_ID}/workplans/${id}`, { status: toDone ? '완료' : '예정' });
    toast(toDone ? '기술지원 완료 처리됨' : '완료 취소됨');
  } catch(e) {
    toast('변경 실패: ' + e.message);
    if(el) el.checked = !toDone;
    return;
  }
  _refreshDash();
}

// ── 사이트 이슈 (심각도 → 오래된 순) ─────────────
const ISS_SEV_CLS = {긴급:'b-red',높음:'b-amber',보통:'b-blue',낮음:'b-gray'};
const ISS_ST_CLS  = {오픈:'b-red',처리중:'b-amber',완료:'b-green'};
const ISS_SEV_ORD = {긴급:0,높음:1,보통:2,낮음:3};
function _issAge(i){
  const c = (i.created_at || '').slice(0,10);
  return /^\d{4}-\d{2}-\d{2}$/.test(c) ? _daysBetween(c, _ymd(new Date())) : null;
}
function showIssuePopup(i){
  if(typeof i === 'string') i = (_allIssues || []).find(x => x.id === i) || (_ovData?.issues || []).find(x => x.id === i);
  if(!i) return;
  const age = _issAge(i);
  $('issue-popup-content').innerHTML=`
    <div class="modal-head">
      <div class="issue-popup-title">${esc(i.title)}</div>
      <button class="icon-btn" style="width:24px;height:24px;flex-shrink:0" onclick="closeModal('modal-issue-popup')">${ICO_CLOSE}</button>
    </div>
    <div class="issue-popup-meta">
      <span class="badge ${ISS_SEV_CLS[i.severity]||'b-gray'}">${esc(i.severity)}</span>
      <span class="badge ${ISS_ST_CLS[i.status]||'b-gray'}">${esc(i.status)}</span>
      <span style="font-size:12px;color:var(--slate-500)">${esc(i.site_name)}</span>
      <span style="font-size:11px;color:var(--slate-400);margin-left:auto">${esc(i.created_at||'')}${age!==null?` (D+${age})`:''}</span>
    </div>
    <div class="issue-popup-body">${i.body ? esc(i.body) : '(내용 없음)'}</div>
    <div style="display:flex;justify-content:flex-end;gap:6px;margin-top:14px;padding-top:12px;border-top:1px solid var(--slate-100)">
      <button class="icon-btn edit" title="수정" style="width:32px;height:32px" onclick="closeModal('modal-issue-popup');openEditIssue('${i.id}')">${ICO_EDIT}</button>
      <button class="btn" onclick="closeModal('modal-issue-popup')">닫기</button>
    </div>`;
  openModal('modal-issue-popup');
}

// 장비 OS ↔ OS별 EOS 현황 (서버 eos_match.py) — 상태 배지
const EOS_DEV = {end: ['b-red', '지원 종료'], ext: ['b-purple', '연장 지원만'], soon: ['b-amber', '종료 임박']};
function _eosTip(m){ return `${m.product_label} ${m.label} · 지원 종료(EOL) ${m.eol === 'Y' ? '종료됨' : m.eol === 'N' ? '미발표' : m.eol}${m.eoes ? ` · 연장 지원 ${m.eoes}` : ''}`; }
function _eosBadge(m){
  if(!m || !EOS_DEV[m.state]) return '';
  const [cls, t] = EOS_DEV[m.state];
  return `<span class="badge ${cls}" title="${esc(_eosTip(m))}">${m.state === 'soon' && m.days != null ? `EOL D-${m.days}` : t}</span>`;
}
// 제품 이름 + 버전 (버전에 제품 이름이 이미 들어 있으면 한 번만: 'IBM HMC' + 'HMC V10 R2')
function _eosName(m){
  const last = (m.product_label || '').split(' ').pop().toLowerCase();
  return last && (m.label || '').toLowerCase().includes(last) ? `${m.product_label.replace(/\s*\S+$/, '')} ${m.label}`.trim() : `${m.product_label} ${m.label}`;
}
let _dashData = null;

// ── 대시보드: 프로젝트 현황 (완료 전 프로젝트의 진행률, 없으면 최근 완료 건) ──
// 프로젝트 현황 카드 '확인할 것'(서버 _project_todo: 산출물 미제출 / 이번 달 마감) — 머리 버튼으로 목록 위에 펼침
let _dashProjTodoOpen = false;
function dashProjTodo(){ _dashProjTodoOpen = !_dashProjTodoOpen; renderDashProjects(); }
function _dashProjTodoHtml(list){
  return list.map(g => `<div class="dp-sub dp-todo-h">${esc(g.label)} ${g.projects.length}</div>`
    + g.projects.map(p => `<div class="wk-row clickable dp-todo-row" onclick="openProjectDetail('${p.id}')" title="프로젝트 상세 보기">
        <span class="wk-title" title="${esc(p.name + ' — ' + p.detail)}">${esc(p.name)}<span class="wk-note">${esc(p.detail)}</span></span>
        <span class="badge ${g.key === 'docs_due' ? 'b-red' : 'b-amber'}">${esc(g.label)}</span></div>`).join('')).join('')
    + '<div class="dp-sub">진행 중인 프로젝트</div>';
}
function renderDashProjects(){
  const pj = _dashData?.projects || { active: [], recent_done: [] };
  const ptodo = _dashData?.project_todo || [];
  const nTodo = new Set(ptodo.flatMap(g => g.projects.map(p => p.id))).size;
  if(!nTodo) _dashProjTodoOpen = false;
  const tb = $('dash-proj-todo-btn');
  tb.style.display = nTodo ? '' : 'none';
  tb.classList.toggle('on', _dashProjTodoOpen);
  tb.innerHTML = `확인할 것 <span class="badge ${ptodo.some(g => g.key === 'docs_due') ? 'b-red' : 'b-amber'}">${nTodo}</span> ${_dashProjTodoOpen ? '▴' : '▾'}`;
  const today = _ymd(new Date());
  const cnt = st => pj.active.filter(p => p.status === st).length;
  $('dash-proj-cnt').innerHTML = pj.active.length
    ? [['진행 중', 'var(--accent)'], ['진행 대기', 'var(--slate-500)'], ['보류', 'var(--amber-600)']].filter(([st]) => cnt(st))
        .map(([st, c]) => `<span style="color:${c}">${st} ${cnt(st)}</span>`).join('<span class="sep">·</span>') : '';
  const stCls = {'진행 대기':'b-gray', '진행 중':'b-blue', '보류':'b-amber', '완료':'b-green'};
  const row = (p, dim) => {
    const pct = p.task_total ? Math.round(p.task_done / p.task_total * 100) : 0;
    const dd = p.end_date && /^\d{4}-\d{2}-\d{2}/.test(p.end_date) ? _daysBetween(today, p.end_date.slice(0, 10)) : null;
    const due = p.status === '완료' || dd === null ? '' : dd < 0 ? `<span class="badge b-red">지연 D+${-dd}</span>` : `<span class="badge ${dd <= 14 ? 'b-amber' : 'b-gray'}">D-${dd}</span>`;
    return `<div class="dp-row ${dim ? 'dim' : ''}" title="프로젝트 상세 보기" onclick="openProjectDetail('${p.id}')">
      <div class="dp-top"><span class="dp-name" title="${esc(p.name)}">${esc(p.name)}</span><span class="badge ${stCls[p.status] || 'b-gray'}">${esc(p.status)}</span>${due}</div>
      <div class="dp-meta">${esc(p.customer || '-')}${p.end_date ? ` · 종료 ${esc(p.end_date.slice(0, 10))}` : ''}</div>
      <div class="dp-prog">${p.task_total
        ? `<span class="dp-bar"><i style="width:${pct}%"></i></span><span class="dp-pct">${p.task_done}/${p.task_total} · ${pct}%</span>`
        : '<span class="dp-pct none">세부 작업 없음</span>'}</div>
    </div>`;
  };
  $('dash-projects').innerHTML = (_dashProjTodoOpen ? _dashProjTodoHtml(ptodo) : '') + (pj.active.length ? pj.active.map(p => row(p, false)).join('')
    : `<div class="empty">진행 중인 프로젝트가 없습니다</div>`
      + (pj.recent_done.length ? `<div class="dp-sub">최근 완료</div>${pj.recent_done.map(p => row(p, true)).join('')}` : ''));
}

// ── 대시보드 체크리스트 (현재 주기 기준): 이번 주 마감 항목은 시간표 칸, 남은 건수는 챙길 것 한 줄 ──
const CL_CATS = ['월간', '분기', '일반'];

async function loadDashCL(silent){
  try {
    const clData = await api.get(`/api/engineers/${ENG_ID}/site-checklist`);
    _allCLItems = clData.flatMap(s => s.items.map(i => ({...i, site_name: s.site_name})));
  } catch(e) {
    console.error('체크리스트 조회 실패:', e);
    _allCLItems = [];
  }
  if(!silent && _dashData){ renderDashWeek(); loadTodos(); }
}

function _clDue(i){
  if(i.days_left === null || i.days_left === undefined) return '';
  const d = i.days_left;
  const cls = d <= 3 ? 'dcl-due hot' : d <= 7 ? 'dcl-due warn' : 'dcl-due';
  return `<span class="${cls}">${d <= 0 ? '오늘 마감' : `D-${d}`}</span>`;
}

async function dashToggleCL(id, checked){
  try {
    const r = await fetch(`/api/engineers/${ENG_ID}/site-checklist/${id}`, {
      method:'PATCH', headers:{'Content-Type':'application/json'}, body: JSON.stringify({ done: checked }) });
    if(!r.ok) throw new Error(`HTTP ${r.status}`);
    const res = await r.json();
    const item = _allCLItems.find(i => i.id === id);
    if(item) Object.assign(item, res);
    toast(checked ? '완료 처리됨' : '완료 취소됨');
  } catch(e) {
    console.error('체크리스트 변경 실패:', e);
    toast('변경 실패: 서버 오류가 발생했습니다.');
  }
  renderDashWeek(); loadTodos();
}

// ── 점검 일정 CRUD ────────────────────────
async function fillSiteSel(selId, selectedId=''){
  const sites=await api.get(`/api/engineers/${ENG_ID}/sites`);
  $(selId).innerHTML='<option value="">— 선택 —</option>'+
    _liveSites(sites, selectedId).map(s=>`<option value="${s.id}" ${s.id===selectedId?'selected':''}>${esc(s.name)}</option>`).join('');
}

$('btn-sm-add') && $('btn-sm-add').addEventListener('click', () => openEntry(null, ['점검']));

const _schedById = {};   // 대시보드·점검 화면이 불러온 일정 (id → 일정)
// 점검 일정 수정 → 점검·기술지원 공통 입력 창 (아래 '일정 공통 입력 창' 참고)
function openEditSched(s){ return openEntry(typeof s === 'string' ? s : s && s.id); }

// ── 이슈 CRUD ─────────────────────────────
$('btn-add-issue').addEventListener('click', async()=>{
  $('issue-modal-title').textContent='이슈 등록';
  $('issue-id').value='';
  ['issue-title','issue-body'].forEach(id=>$(id).value='');
  $('issue-severity').value='보통'; $('issue-status').value='오픈';
  await fillSiteSel('issue-site');
  openModal('modal-add-issue');
});

async function openEditIssue(iss){
  if(typeof iss === 'string') iss = (_allIssues || []).find(x => x.id === iss) || (_ovData?.issues || []).find(x => x.id === iss);
  if(!iss){ toast('이슈를 찾을 수 없습니다'); return; }
  $('issue-modal-title').textContent='이슈 수정';
  $('issue-id').value=iss.id;
  await fillSiteSel('issue-site', iss.site_id);   // ← site_id 미리 선택
  $('issue-title').value=iss.title;
  $('issue-body').value=iss.body||'';
  $('issue-severity').value=iss.severity;
  $('issue-status').value=iss.status;
  openModal('modal-add-issue');
}

async function saveIssue(){
  const site_id=$('issue-site').value, title=$('issue-title').value.trim();
  if(!site_id||!title){toast('사이트와 제목을 입력해주세요');return}
  const payload={site_id,title,body:$('issue-body').value,severity:$('issue-severity').value,status:$('issue-status').value};
  const id=$('issue-id').value;
  try {   // 서버가 거절하면 창을 닫지 않고 안내 (api.* 가 오류를 던짐)
    if(id) await api.patch(`/api/engineers/${ENG_ID}/issues/${id}`,payload);
    else   await api.post(`/api/engineers/${ENG_ID}/issues`,payload);
  } catch(e){ toast(e.message); return; }
  closeModal('modal-add-issue');
  _refreshDash(); toast(id?'이슈 수정됨':'이슈 등록됨');
}

async function deleteIssue(id){
  if(!confirm('이슈를 삭제하시겠습니까?'))return;
  try { await api.del(`/api/engineers/${ENG_ID}/issues/${id}`); } catch(e){ toast(e.message); _refreshDash(); return; }
  _refreshDash(); toast('삭제됨');
}

