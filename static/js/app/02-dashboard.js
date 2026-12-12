// SE Portal 화면 스크립트 — 대시보드 (이번 주 일정·할 일·프로젝트·지원 만료·OS 지원 종료)
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── DASHBOARD ─────────────────────────────
async function renderDashboard(){
  // 요약 / 체크리스트를 동시에 불러온다
  const [d] = await Promise.all([
    api.get(`/api/engineers/${ENG_ID}/dashboard`),
    loadDashCL(),
  ]);
  _dashData = d;
  _allIssues = d.issues_all || d.issues || [];
  _dashHead(d);

  (d.week?.schedules || []).forEach(x => { _schedById[x.id] = x; });
  renderDashMetrics();
  renderDashTodo();
  renderDashWeek();
  renderDashIssues();
  renderDashWarranty();
  renderDashEos();
  renderDashProjects();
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
// '사이트 할 일' 카드: 사이트 이슈 / 사이트 체크리스트 탭. 사용자가 탭을 고르기 전에는 건수가 있는 첫 탭을 보여 준다.
let _dashTask = 'issue', _dashTaskPicked = false;
function switchDashTask(tab, picked){
  _dashTask = tab; if(picked) _dashTaskPicked = true;
  document.querySelectorAll('[data-dtask]').forEach(b => b.classList.toggle('active', b.dataset.dtask === tab));
  document.querySelectorAll('[data-dtask-pane]').forEach(p => p.style.display = p.dataset.dtaskPane === tab ? '' : 'none');
  $('dash-task-add').title = tab === 'issue' ? '사이트 이슈 추가' : '체크리스트 항목 추가';
}
function dashTaskAdd(){ _dashTask === 'issue' ? $('btn-add-issue').click() : openAddCLItem(); }
function dashTaskShow(tab){ switchDashTask(tab, true); $('dash-task-card').scrollIntoView({behavior:'smooth', block:'center'}); }
function _dashTaskCounts(){   // 탭 옆 건수, 기본 탭 고르기
  const n = {issue: (_allIssues || []).length, cl: (_allCLItems || []).filter(i => !i.done).length};
  const tag = (id, v) => { $(id).textContent = v || ''; };   // 체크리스트 '할 일 n' 탭과 같은 모양
  tag('dash-issue-cnt', n.issue); tag('dash-cl-cnt', n.cl);
  if(!_dashTaskPicked) switchDashTask(['issue', 'cl'].find(k => n[k]) || 'issue');
  else switchDashTask(_dashTask);
}
// '확인할 것' 카드의 첫 탭 (routers/dashboard.py _todo): 줄 클릭 = 그 화면으로 (사이트·프로젝트는 그 조건으로 거른 채)
function renderDashTodo(){
  const list = _dashData?.todo || [];
  $('dash-todo-cnt').textContent = list.length || '';
  _dashSupPick();
  $('dash-todo').innerHTML = list.length ? '' : '<div class="empty">확인할 것이 없습니다</div>';
  if(list.length) $('dash-todo').innerHTML = list.map((t, i) => `
    <div class="wk-row clickable" onclick="dashTodoGo(${i})" title="눌러서 해당 화면으로 이동">
      <span class="wk-title" title="${esc(t.label + (t.detail ? ' — ' + t.detail : ''))}">${esc(t.label)}${t.detail ? `<span class="wk-note">${esc(t.detail)}</span>` : ''}</span>
      <span class="badge ${/^(late|weekly|team|check|gcal)/.test(t.key) ? 'b-red' : 'b-amber'}">${t.key === 'gcal_fail' ? '실패' : t.count + (t.key.startsWith('weekly') ? '주' : t.key.startsWith('team') ? '명' : '건')}</span>
    </div>`).join('');
}
function dashTodoGo(i){
  const t = (_dashData?.todo || [])[i]; if(!t) return;
  if(t.go === 'entry') return openEntry(t.arg, undefined, t.tab || undefined);   // 캘린더 건: 입력 창을 바로 엶(저장하면 확인 끝)
  if(t.go === 'sites'){ _siteArchived = false; _siteFilter = t.arg; }
  if(t.go === 'projects'){ _projTab = t.arg; _projYearAll = true; }
  if(t.go === 'weekly-report') _wrStart = t.arg;
  if(t.go === 'team-report') _trStart = t.arg;
  if(t.go === 'vulns') _vulPreset = t.arg;   // unchecked = 내 장비·미확인·30일, action = 조치 필요
  if(t.go === 'work-issues') _wiFollow = t.arg === 'follow';   // 작업 이슈: 후속 조치 탭
  document.querySelector(`.nav-item[data-page="${t.go}"]`)?.click();   // 메뉴 클릭과 같게(주소 #화면 남김)
  if(t.go === 'lab' && t.arg) labTab(t.arg);   // 테스트 VM 기한: 테스트 VM / AIX VM 탭 (26-testvm.js)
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
  $('dash-week-title').textContent = isNext ? '다음 주 일정' : '이번 주 일정';
  $('dash-week-range').textContent = `${start.slice(5).replace('-','/')} ~ ${end.slice(5).replace('-','/')}`;

  const inRange = d => d >= start && d <= end;
  const items = [];
  // 제목 옆에 흐리게 붙일 내용(메모·작업 내용): 여러 줄은 ' · ' 로 이어 한 줄로
  const note = t => { t = (t || '').trim(); return t === '구글 캘린더에서 가져옴' ? '' : t.split('\n').map(l => l.trim().replace(/^[-•·]\s*/, '')).filter(Boolean).join(' · '); };
  w.schedules.forEach(x => { const done = x.status === '완료'; items.push({kind:'sched', done, day:x.sched_date.slice(0,10), title:x.title, note:note(x.memo), site:x.site_name + (x.lead ? ` (${x.lead_kind || '동행'})` : ''),
    extra: x.sched_type !== '월간' ? `<span class="badge b-gray">${esc(x.sched_type)}</span>` : '',
    check:`<input type="checkbox" class="wk-check" ${done?'checked':''} title="${done?'완료 취소':'점검 완료 처리'}" onclick="event.stopPropagation()" onchange="weekDoneSched('${x.id}',this)">`,
    open:`openEditSched('${x.id}')`}); });
  w.workplans.forEach(x => { const done = x.status === '완료'; items.push({kind:'plan', done, day:x.work_date.slice(0,10), time:x.work_date.slice(11,16), title:x.title, note:note(x.purpose), site:x.site,
    extra:_wpImpactBadge(x.impact),
    check:`<input type="checkbox" class="wk-check" ${done?'checked':''} title="${done?'완료 취소':'기술지원 완료 처리'}" onclick="event.stopPropagation()" onchange="weekDonePlan('${x.id}',this)">`,
    open:`openEditWorkPlan('${x.id}')`}); });
  _allCLItems.filter(i => i.due && i.due <= end && (!i.done || i.due >= start)).forEach(i => items.push({kind:'cl', done:i.done, day:i.due, title:i.text, site:i.site_name,
    extra:`<span class="badge b-gray">${esc(i.category)} 마감</span>`,
    check:`<input type="checkbox" class="wk-check" ${i.done?'checked':''} title="${i.done?'완료 취소':'완료 처리'}" onclick="event.stopPropagation()" onchange="dashToggleCL('${i.id}',this.checked)">`,
    open:''}));
  // 이번 주에 처리 완료한 장애는 발생일(이번 주 밖이면 복구일) 칸에 흐리게 표시
  (isNext ? [] : w.incidents.filter(i => i.status === '완료')).forEach(i => {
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

  const row = it => `
    <div class="wk-row ${it.open?'clickable':''} ${it.done?'done':''}" ${it.open?`onclick="${it.open}"`:''}>
      ${it.check || '<span class="wk-check-gap"></span>'}
      <span class="wk-kind ${WK_KIND[it.kind].cls}">${WK_KIND[it.kind].label}</span>
      ${it.time ? `<span class="wk-time">${esc(it.time)}</span>` : ''}
      <span class="wk-title" title="${esc(it.title + (it.note ? ' — ' + it.note : ''))}">${esc(it.title)}${it.note ? `<span class="wk-note">${esc(it.note)}</span>` : ''}</span>
      ${it.lateTag ? '<span class="badge b-red">지연</span>' : ''}${it.extra || ''}
      <span class="wk-site" title="${esc(it.site||'')}">${esc(it.site||'-')}</span>
    </div>`;

  const groups = [];
  if(incs.length) groups.push({cls:'hot', head:`진행 중 장애 ${incs.length}건`, rows: incs.map(i => row({kind:'inc', title:i.title, site:i.site,
    time: i.occurred_at ? i.occurred_at.slice(5,10).replace('-','/') : '',
    extra:`<span class="badge ${INC_SEV_CLS[i.severity]||'b-gray'}">${esc(i.severity)}</span><span class="badge ${INC_ST_CLS[i.status]||'b-gray'}">${esc(i.status)}</span>`,
    open:`openEditIncident('${i.id}')`}))});
  // 이번 주 월요일 이전에 못 끝낸 일정
  const late = isNext ? [] : items.filter(i => !i.done && i.day < start).sort((a,b) => a.day.localeCompare(b.day));
  if(late.length) groups.push({cls:'late', head:`지연 ${late.length}건 <span class="wk-meta">지난주 이전 일정인데 미완료</span>`,
    rows: late.map(it => row({...it, time: it.day.slice(5).replace('-','/') + (it.time ? ' ' + it.time : '')}))});
  const [sy, sm, sd] = start.split('-').map(Number);
  let shown = 0, doneCnt = 0;
  // 오늘 전 날짜 중 모두 완료한 날은 한 묶음으로 접어 둔다(펼치면 날짜와 함께 보임) — 남은 일정이 위에 보이도록
  const pastIdx = groups.length, pastDone = [], pastDays = [];
  for(let n = 0; ; n++){
    const day = _ymd(new Date(sy, sm-1, sd+n));
    if(day > end) break;
    const its = items.filter(i => i.day === day).sort((a,b) => (a.done - b.done) || (a.time||'').localeCompare(b.time||''));
    if(!its.length) continue;
    shown += its.length;
    const dn = its.filter(i => i.done).length;
    doneCnt += dn;
    const past = day < today;
    if(past && dn === its.length){
      pastDays.push(day);
      its.forEach(it => pastDone.push(row({...it, time: day.slice(5).replace('-','/') + (it.time ? ' ' + it.time : '')})));
      continue;
    }
    groups.push({cls: day === today ? 'today' : past ? 'past' : '',
      head: `${_dayLabel(day, today)}<span class="wk-meta">${dn === its.length ? '✓ 모두 완료' : dn ? `${dn}/${its.length} 완료` : `${its.length}건`}</span>`,
      rows: its.map(it => row({...it, lateTag: past && !it.done}))});
  }

  if(pastDone.length){
    const f = d => `${Number(d.slice(5,7))}/${Number(d.slice(8,10))}(${'일월화수목금토'[new Date(d + 'T00:00').getDay()]})`;
    groups.splice(pastIdx, 0, {cls:'past', fold:true,
      head:`${pastDays.length > 1 ? `${f(pastDays[0])} ~ ${f(pastDays[pastDays.length-1])}` : f(pastDays[0])}<span class="wk-meta">✓ 모두 완료 ${pastDone.length}건 · 눌러서 보기</span>`, rows: pastDone});
  }
  const total = incs.length + late.length + shown;
  $('dash-week-cnt').innerHTML = !total ? '' : isNext ? `${total}건`
    : `<span class="${doneCnt === total ? 'ok' : ''}">${doneCnt}/${total} 완료</span>`;
  el.innerHTML = groups.length
    ? groups.map(g => g.fold
        ? `<details class="wk-group wk-fold ${g.cls}"><summary class="wk-head">${g.head}</summary>${g.rows.join('')}</details>`
        : `<div class="wk-group ${g.cls}"><div class="wk-head">${g.head}</div>${g.rows.join('')}</div>`).join('')
    : `<div class="empty">${isNext ? '다음 주' : '이번 주'}에 예정된 일정이 없습니다</div>`;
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
function renderDashIssues(){
  // 같은 제목의 이슈(여러 사이트에 같은 일)는 한 줄로 묶고 사이트 이름을 배지로 나열한다 — 배지를 누르면 그 사이트 이슈를 연다.
  // 경과일(D+n)은 7일 이상 지난 것만 표시.
  const el = $('dash-issues');
  const list = [...(_allIssues || [])].sort((a,b) =>
    (ISS_SEV_ORD[a.severity] ?? 9) - (ISS_SEV_ORD[b.severity] ?? 9) || (a.created_at||'').localeCompare(b.created_at||''));
  _dashTaskCounts();
  if(!list.length){ el.innerHTML = '<div class="empty">미해결 이슈 없음</div>'; return; }
  const groups = [], byKey = {};
  list.forEach(i => { const k = (i.title || '').trim().replace(/\s+/g, ' ').toLowerCase();
    if(!byKey[k]){ byKey[k] = []; groups.push(byKey[k]); } byKey[k].push(i); });   // 목록이 등급순이라 묶음의 첫 건이 가장 높은 등급
  const ageTag = i => { const a = _issAge(i); return a !== null && a >= 7 ? `<span class="iss-age ${a>=30?'old':''}" title="등록일 ${esc(i.created_at)}">D+${a}</span>` : ''; };
  el.innerHTML = groups.map(g => {
    const i = g[0], many = g.length > 1;
    const sts = [...new Set(g.map(x => x.status))];
    const sites = g.map(x => many
      ? `<span class="badge b-gray iss-site" title="${esc(x.site_name)} · ${esc(x.status)} — 눌러서 보기" onclick="event.stopPropagation();showIssuePopup('${x.id}')">${esc(x.site_name)}</span>`
      : `<span class="badge b-gray" style="font-size:10px;font-weight:600">${esc(x.site_name)}</span>`).join('');
    return `
    <div class="iss-row iss-sev-${ISS_SEV_ORD[i.severity] ?? 3}" onclick="showIssuePopup('${i.id}')">
      <div style="flex:1;min-width:0">
        <div style="display:flex;gap:4px;margin-bottom:3px;flex-wrap:wrap;align-items:center">
          <span class="badge ${ISS_SEV_CLS[i.severity]||'b-gray'}">${esc(i.severity)}</span>
          ${sts.map(st => `<span class="badge ${ISS_ST_CLS[st]||'b-gray'}">${esc(st)}</span>`).join('')}
          ${many ? `<span class="iss-age">${g.length}곳</span>` : sites}
          ${ageTag(g.reduce((o, x) => (x.created_at || '') < (o.created_at || '') ? x : o, i))}
        </div>
        <div class="iss-title" title="${esc(i.title)}">${esc(i.title)}</div>
        ${many ? `<div class="iss-sites">${sites}</div>` : ''}
      </div>
      ${many ? '' : `<div style="display:flex;gap:2px;flex-shrink:0">
        <button class="icon-btn edit" title="수정" onclick="event.stopPropagation();openEditIssue('${i.id}')">${ICO_EDIT}</button>
        <button class="icon-btn del"  title="삭제" onclick="event.stopPropagation();deleteIssue('${i.id}')">${ICO_DEL}</button>
      </div>`}
    </div>`;
  }).join('');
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
      <span style="font-size:12px;color:#64748b">${esc(i.site_name)}</span>
      <span style="font-size:11px;color:#94a3b8;margin-left:auto">${esc(i.created_at||'')}${age!==null?` (D+${age})`:''}</span>
    </div>
    <div class="issue-popup-body">${i.body ? esc(i.body) : '(내용 없음)'}</div>
    <div style="display:flex;justify-content:flex-end;gap:6px;margin-top:14px;padding-top:12px;border-top:1px solid #f1f5f9">
      <button class="icon-btn edit" title="수정" style="width:32px;height:32px" onclick="closeModal('modal-issue-popup');openEditIssue('${i.id}')">${ICO_EDIT}</button>
      <button class="btn" onclick="closeModal('modal-issue-popup')">닫기</button>
    </div>`;
  openModal('modal-issue-popup');
}

// ── 확인할 것 카드: 확인할 것 / 지원 계약 / OS 지원 종료 탭 (고르기 전에는 건수 있는 첫 탭) ──
let _dashSup = 'todo', _dashSupPicked = false;
function switchDashSup(tab, picked){
  _dashSup = tab; if(picked) _dashSupPicked = true;
  document.querySelectorAll('[data-dsup]').forEach(b => b.classList.toggle('active', b.dataset.dsup === tab));
  document.querySelectorAll('[data-dsup-pane]').forEach(p => p.style.display = p.dataset.dsupPane === tab ? '' : 'none');
  $('dash-sup-sum').innerHTML = _dashSupSum[tab] || '';
  $('dash-sup-sum').title = $('dash-sup-sum').textContent;
}
const _dashSupSum = {todo: '', warr: '', eos: ''};   // 탭 오른쪽 구분별 건수(탭 숫자와 다른 내용만)
function _dashSupPick(){
  const nw = (_dashData?.expiring_warranties || []).filter(w => w.warranty_days > 0).length;
  const ne = (_dashData?.eos_devices || []).length;
  const nt = (_dashData?.todo || []).length;
  if(!_dashSupPicked) switchDashSup(nt ? 'todo' : nw ? 'warr' : ne ? 'eos' : 'todo'); else switchDashSup(_dashSup);
}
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
function renderDashEos(){
  const all = _dashData?.eos_devices || [];
  const n = k => all.filter(x => x.state === k).length;
  $('dash-eos-cnt').textContent = all.length || '';
  _dashSupSum.eos = all.length
    ? [`${new Set(all.map(x=>x.site_id)).size}곳`, n('end') + n('ext') ? `<span class="hot">종료 ${n('end') + n('ext')}</span>` : '', n('soon') ? `<span class="warn">1년 이내 ${n('soon')}</span>` : '']
        .filter(Boolean).join('<span class="sep">·</span>') : '';
  // 사이트별로 묶고, 사이트 안에서는 같은 OS·버전끼리 한 줄(장비 이름을 이어서)
  const rank = st => st === 'end' ? 0 : st === 'ext' ? 1 : 2;
  const sites = {};
  all.forEach(x => {
    const g = sites[x.site_id] ||= {id: x.site_id, name: x.site_name, rows: {}, n: 0, ended: 0, worst: 9};
    const k = x.product + '|' + x.cycle;
    (g.rows[k] ||= {m: x, devs: []}).devs.push(x.name);
    g.n++; if(x.state !== 'soon') g.ended++; g.worst = Math.min(g.worst, rank(x.state));
  });
  const list = Object.values(sites).sort((a,b) => a.worst - b.worst || b.n - a.n || a.name.localeCompare(b.name));
  _dashSupPick();
  if(!list.length){ $('dash-eos').innerHTML = '<div class="empty">지원이 끝났거나 1년 안에 끝나는 OS 가 없습니다</div>'; return; }
  $('dash-eos').innerHTML = list.map(g => {
    const rows = Object.values(g.rows).sort((a,b) => rank(a.m.state) - rank(b.m.state) || (a.m.eol||'').localeCompare(b.m.eol||''));
    const tip = rows.map(r => `${_eosName(r.m)} (${_eosTip(r.m)}): ${r.devs.join(', ')}`).join('\n');
    return `<div class="eos-site" title="${esc(tip)}\n— 눌러서 사이트 장비 보기" onclick="openSiteDetail('${g.id}','devices')">
      <div class="eos-site-name"><span>${esc(g.name)}</span><em>${g.n}대</em></div>
      <div class="eos-chips">${rows.map(r => `<span class="eos-chip ${r.m.state === 'soon' ? 'soon' : 'end'}">${esc(_eosName(r.m))}<b>${r.devs.length}</b></span>`).join('')}</div>
    </div>`;
  }).join('');
}

function renderDashWarranty(){
  const all = _dashData?.expiring_warranties || [];
  const soon = all.filter(w => w.warranty_days > 0).sort((a,b) => a.warranty_days - b.warranty_days);
  const expired = all.filter(w => w.warranty_days <= 0).sort((a,b) => b.warranty_days - a.warranty_days);
  $('dash-warranty-cnt').textContent = soon.length || '';
  _dashSupSum.warr = expired.length ? `<span class="hot">이미 만료 ${expired.length}</span>` : '';
  _dashSupPick();
  const row = w => {
    const dd = w.warranty_days;
    const bc = dd <= 30 ? 'b-red' : 'b-amber';
    return `<div class="w-alert ${dd<=0?'expired':''}" title="사이트 장비 보기" onclick="openSiteDetail('${w.site_id}','devices')">
      <div class="w-main"><div class="w-name">${esc(w.name)}</div>
      <div class="w-meta">${esc(w.site_name)} · ${esc(w.kind || '워런티')} ${esc(w.warranty)}</div></div>
      <span class="badge ${dd<=0?'b-red':bc}">${dd<=0 ? `만료 ${-dd}일` : 'D-'+dd}</span></div>`;
  };
  const el = $('dash-warranty');
  if(!all.length){ el.innerHTML = '<div class="empty">90일 안에 지원이 끝나는 장비가 없습니다</div>'; return; }
  el.innerHTML = (soon.length ? soon.map(row).join('') : '<div class="w-none">90일 안에 지원이 끝나는 장비가 없습니다</div>')
    + (expired.length ? `<details class="dash-fold"><summary>이미 만료된 장비 ${expired.length}대</summary>${expired.map(row).join('')}</details>` : '');
}

// ── 대시보드 상단 메트릭 ──────────────────────
let _dashData = null;

function renderDashMetrics(){
  const d = _dashData;
  if(!d) return;
  const ss = d.schedule_summary;
  const todo = _allCLItems.filter(i => !i.done);
  const byCat = c => todo.filter(i => i.category === c).length;
  const issues = _allIssues || [];
  const hot = issues.filter(i => i.severity === '긴급' || i.severity === '높음').length;
  // 머리 줄 오른쪽 요약 칸: 위 = 이름, 아래 = 숫자 + 보조 설명. 색(위 테두리·숫자)은 챙길 것이 있을 때만, 없으면 회색
  const pct = ss.total ? Math.round(ss.done / ss.total * 100) : 0;
  const clCls = todo.length ? 'm-amber' : 'm-gray';
  const issCls = hot ? 'm-red' : issues.length ? 'm-amber' : 'm-gray';
  $('dash-metrics').innerHTML = `
    <div class="metric m-blue" title="점검 화면으로 이동" onclick="document.querySelector('.nav-item[data-page=\\'schedule-mgmt\\']').click()">
      <div class="metric-label">이번 달 점검</div>
      <div class="dm-row"><div class="metric-value">${ss.done}<small>/${ss.total}</small></div>
        <div class="dm-sub"><span class="prog-wrap"><span class="prog-bar" style="width:${pct}%"></span></span>${pct}%</div></div></div>
    <div class="metric ${clCls}" title="체크리스트 할 일 보기 — 월간 ${byCat('월간')} · 분기 ${byCat('분기')} · 일반 ${byCat('일반')}" onclick="switchDashCL('todo');dashTaskShow('cl')">
      <div class="metric-label">체크리스트</div>
      <div class="dm-row"><div class="metric-value">${todo.length}<small>건</small></div>
        <div class="dm-sub">월간 ${byCat('월간')} · 분기 ${byCat('분기')}</div></div></div>
    <div class="metric ${issCls}" title="사이트 이슈 보기" onclick="dashTaskShow('issue')">
      <div class="metric-label">미해결 이슈</div>
      <div class="dm-row"><div class="metric-value">${issues.length}<small>건</small></div>
        <div class="dm-sub">긴급·높음 ${hot}</div></div></div>
    ${_svcMetric(d)}`;
}

// ── 대시보드 체크리스트 (현재 주기 기준) ─────────
let _dashCLTab = 'todo';
const CL_CATS = ['월간', '분기', '일반'];

async function loadDashCL(){
  try {
    const clData = await api.get(`/api/engineers/${ENG_ID}/site-checklist`);
    _allCLItems = clData.flatMap(s => s.items.map(i => ({...i, site_name: s.site_name})));
    const sel = $('dcl-site'), prev = sel.value;
    sel.innerHTML = '<option value="">전체 사이트</option>' + clData.filter(s => s.items.length)
      .map(s => `<option value="${s.site_id}">${esc(s.site_name)} (${s.items.filter(i => !i.done).length})</option>`).join('');
    if([...sel.options].some(o => o.value === prev)) sel.value = prev;
  } catch(e) {
    console.error('체크리스트 조회 실패:', e);
    _allCLItems = [];
  }
  drawDashCL();
  renderDashMetrics();
  renderDashWeek();
}

function switchDashCL(tab){
  _dashCLTab = tab;
  document.querySelectorAll('[data-dcl]').forEach(b => b.classList.toggle('active', b.dataset.dcl === tab));
  drawDashCL();
}

function _clDue(i){
  if(i.days_left === null || i.days_left === undefined) return '';
  const d = i.days_left;
  const cls = d <= 3 ? 'dcl-due hot' : d <= 7 ? 'dcl-due warn' : 'dcl-due';
  return `<span class="${cls}">${d <= 0 ? '오늘 마감' : `D-${d}`}</span>`;
}

function drawDashCL(){
  const el = $('dash-cl');
  const site = $('dcl-site').value;
  const items = _allCLItems.filter(i => !site || i.site_id === site);
  const todo = items.filter(i => !i.done), done = items.filter(i => i.done);
  $('dcl-todo-cnt').textContent = todo.length;
  if(_dashData) _dashTaskCounts();
  $('dcl-done-cnt').textContent = done.length;

  // 제목 옆 주기별 진행률 (예: 11월 0/3 · 4분기 2/2)
  $('dash-cl-summary').innerHTML = CL_CATS.filter(c => c !== '일반').map(c => {
    const all = items.filter(i => i.category === c);
    if(!all.length) return '';
    const n = all.filter(i => i.done).length;
    return `<span class="${n === all.length ? 'ok' : ''}">${esc(all[0].period)} ${n}/${all.length}</span>`;
  }).filter(Boolean).join('<span class="sep">·</span>');

  if(!items.length){
    el.innerHTML = `<div class="empty">체크리스트 항목이 없습니다<br><span style="font-size:12px">+ 추가 버튼으로 매월/분기 반복 업무를 등록해 보세요</span></div>`;
    return;
  }
  const row = i => `
    <div class="dcl-row">
      <input type="checkbox" ${i.done?'checked':''} onchange="dashToggleCL('${i.id}',this.checked)">
      <span class="dcl-text ${i.done?'done':''}" title="${esc(i.text)}">${esc(i.text)}</span>
      ${!i.done ? _clDue(i) : ''}
      <span class="badge b-gray dcl-site" title="${esc(i.site_name)}">${esc(i.site_name)}</span>
    </div>`;

  if(_dashCLTab === 'done'){
    el.innerHTML = done.length
      ? CL_CATS.map(c => {
          const its = done.filter(i => i.category === c);
          return its.length ? `<div class="dcl-group"><div class="dcl-group-head">${c}${its[0].period ? ` - ${esc(its[0].period)} 완료` : ' - 완료'}</div>${its.map(row).join('')}</div>` : '';
        }).join('')
      : '<div class="empty">이번 주기에 완료한 항목이 없습니다</div>';
    return;
  }
  el.innerHTML = CL_CATS.map(c => {
    const all = items.filter(i => i.category === c);
    if(!all.length) return '';
    const its = todo.filter(i => i.category === c);
    const n = all.length - its.length;
    const p = all[0];
    const head = c === '일반'
      ? `일반 - 상시 <span class="dcl-meta">기한 없음</span>`
      : `${c} - ${esc(p.period)} <span class="dcl-meta">${esc(p.due.slice(5).replace('-', '/'))} 마감 · ${n}/${all.length} 완료</span>`;
    return `<div class="dcl-group">
      <div class="dcl-group-head">${head}</div>
      ${its.length ? its.map(row).join('') : `<div class="dcl-alldone">✓ ${c === '일반' ? '모두 완료' : `${esc(p.period)} 항목 모두 완료`}</div>`}
    </div>`;
  }).join('');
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
  drawDashCL(); renderDashMetrics(); renderDashWeek();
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
  if(id) await api.patch(`/api/engineers/${ENG_ID}/issues/${id}`,payload);
  else   await api.post(`/api/engineers/${ENG_ID}/issues`,payload);
  closeModal('modal-add-issue');
  _refreshDash(); toast(id?'이슈 수정됨':'이슈 등록됨');
}

async function deleteIssue(id){
  if(!confirm('이슈를 삭제하시겠습니까?'))return;
  await api.del(`/api/engineers/${ENG_ID}/issues/${id}`);
  _refreshDash(); toast('삭제됨');
}

