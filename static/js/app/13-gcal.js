// SE Portal 화면 스크립트 — 캘린더 가져오기 (구글 캘린더 연동)
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── GOOGLE CALENDAR ───────────────────────
let _gcal = null, _gcalSites = [];
const GC_SCHED = ['월간', '분기', '특별'], GC_SUPPORT = ['기술지원', '납품', '유선원격', '이전', '실사', '기타'];
const _gcalUrl = () => `/api/engineers/${ENG_ID}/calendar`;

async function renderGcal(){
  try {
    [_gcal, _gcalSites] = await Promise.all([api.get(_gcalUrl()), api.get(`/api/engineers/${ENG_ID}/sites`)]);
  } catch (e) { $('gcal-content').innerHTML = '<div class="dv-panel"><div class="dv-empty">불러오지 못했습니다</div></div>'; return; }
  drawGcal();
}

function drawGcal(){
  const g = _gcal, evs = g.events || [];
  const wait = evs.filter(e => e.state === '확인 대기').sort((a, b) => a.event_date.localeCompare(b.event_date));
  const rest = evs.filter(e => e.state !== '확인 대기');
  const failed = (g.last_result || '').startsWith('실패');
  const typeOpts = sel => `<optgroup label="점검 일정">${GC_SCHED.map(t => `<option value="점검|${t}" ${sel === '점검|' + t ? 'selected' : ''}>점검 - ${t}</option>`).join('')}</optgroup>
    <optgroup label="기술지원">${GC_SUPPORT.map(t => `<option value="기술지원|${t}" ${sel === '기술지원|' + t ? 'selected' : ''}>기술지원 - ${t}</option>`).join('')}</optgroup>
    <optgroup label="장애처리"><option value="장애처리|" ${sel === '장애처리|' ? 'selected' : ''}>장애처리</option></optgroup>`;
  const placeLabel = e => e.kind === '장애처리' ? '장애처리'
    : (e.kind === '점검' ? '점검' : '기술지원') + ' - ' + (e.sub_type || '') + (e.with_incident ? ' + 장애' : '');
  const siteOpts = `<option value="">사이트 선택</option>` + _liveSites(_gcalSites).map(s => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('')
    + '<option value="__percall__">퍼콜 (사이트 없이 고객사 이름으로)</option>';
  const stCls = { '등록': 'ok', '무시': 'off', '포털에서 삭제': 'off' };

  $('gcal-content').innerHTML = `
  <div class="dv-panel gc-gap">
    <div class="dv-panel-head">
      <span class="dv-panel-title">연동 설정</span>
      <span class="gc-state ${g.linked ? (failed ? 'bad' : 'ok') : 'off'}">${g.linked ? (failed ? '가져오기 실패' : '연동 중') : '연동 안 됨'}</span>
      ${g.linked ? `<span class="gc-last">마지막 확인 ${esc(g.last_sync || '-')} · ${/^실패/.test(g.last_result || '') ? `<b style="color:var(--red-600)">${esc(g.last_result)}</b> · 마지막 성공 ${esc(g.last_ok || '없음')}` : esc(g.last_result || '')}</span>
        <button class="btn btn-sm btn-primary gc-right" id="gc-sync-btn" onclick="gcalSync()">지금 가져오기</button>
        <button class="btn btn-sm" onclick="gcalUnlink()">연동 해제</button>` : ''}
    </div>
    <div class="gc-body">
      <div class="gc-url">
        <input type="text" id="gc-url" placeholder="${g.linked ? '주소를 바꾸려면 새 주소를 붙여 넣으세요 (등록된 주소는 보안상 표시하지 않습니다)' : 'https://calendar.google.com/calendar/ical/…/basic.ics'}" autocomplete="off">
        <button class="btn btn-primary" id="gc-save-btn" onclick="gcalSaveLink()">${g.linked ? '주소 변경' : '연동하기'}</button>
      </div>
      <div class="gc-start">
        <label for="gc-start">가져오기 시작일</label>
        <input type="date" id="gc-start" value="${esc(g.start_date || g.today)}">
        ${g.linked ? `<button class="btn btn-sm" onclick="gcalSetStart()">시작일 변경</button>` : ''}
        <span class="gc-last">이 날짜 이후의 일정만 가져옵니다 (그 전 일정은 캘린더에 있어도 건드리지 않음). 앞쪽은 오늘부터 180일 뒤까지.</span>
      </div>
      <table class="gc-guide">
        <tr><th>주소 찾는 곳</th><td>구글 캘린더 → 왼쪽 캘린더 이름 옆 ⋮ → 설정 및 공유 → 맨 아래 <b>iCal 형식의 비공개 주소</b>를 복사</td></tr>
        <tr><th>제목 규칙</th><td><code>[종류] 고객사이름 - 엔지니어이름</code> &nbsp;예: <code>[점검] A병원 - ${esc(g.engineer_name)}</code> · 여러 명이면 <code>${esc(g.engineer_name)}, 홍길동</code><br>엔지니어 이름에 <b>${esc(g.engineer_name)}</b> 이(가) 들어 있는 일정만 가져옵니다.</td></tr>
        <tr><th>종류</th><td><code>[점검]</code> <code>[분기점검]</code> <code>[특별점검]</code> → 점검 일정 &nbsp;·&nbsp; <code>[기술지원]</code> <code>[납품]</code> <code>[원격]</code> <code>[이전]</code> <code>[기타]</code> → 기술지원 &nbsp;·&nbsp; <code>[장애처리]</code> → 장애처리<br><code>[점검 및 기술지원]</code> <code>[점검/납품]</code> 처럼 함께 적으면 점검 일정 한 건에 지원 구분이 같이 체크됩니다. <code>[점검/장애처리]</code> <code>[기술지원 및 장애처리]</code>는 그 일정에 연결된 장애가 함께 생깁니다.</td></tr>
        <tr><th>설명</th><td>캘린더 일정의 <b>설명</b> 칸 내용은 기술지원의 <b>작업 목적</b>에 들어갑니다 (점검 일정은 메모, 장애처리는 장애 증상). 구글에서 설명을 고치면 반영하지만, 포털에서 직접 고친 내용은 덮어쓰지 않습니다.</td></tr>
        <tr><th>이미 있는 일정</th><td>포털에 <b>같은 날짜 · 같은 사이트</b>로 이미 등록된 건이 있으면 새로 만들지 않고 그 건에 연결합니다. 이렇게 연결된 건은 구글에서 일정을 지워도 포털에서 지우지 않습니다.</td></tr>
        <tr><th>반영 방식</th><td>${g.sync_minutes}분마다 자동으로 확인합니다. 구글에서 날짜를 바꾸거나 지우면 포털에도 반영하지만, 포털에서 <b>완료 처리한 건은 그대로</b> 둡니다. 장애처리는 원인·조치·파트 등 보고서를 쓰기 시작했거나 처리중으로 바꾼 건도 지우지 않습니다. 포털에서 직접 지운 건은 다시 만들지 않으며, 아래 표의 "다시 가져오기"로 되살릴 수 있습니다.</td></tr>
      </table>
    </div>
  </div>

  ${g.linked ? `<div class="dv-panel gc-gap">
    <div class="dv-panel-head"><span class="dv-panel-title">확인 대기</span><span class="dv-panel-sub ${wait.length ? 'warn' : ''}">${wait.length}건</span>
      <span class="gc-last">종류나 사이트를 자동으로 정하지 못한 일정입니다. 직접 골라 등록하거나 무시하세요.</span></div>
    ${wait.length ? `<table class="dv-tbl gc-tbl"><thead><tr><th style="width:104px">날짜</th><th>캘린더 제목</th><th style="width:170px">종류</th><th style="width:220px">사이트</th><th style="width:132px">처리</th></tr></thead><tbody>
      ${wait.map(e => `<tr>
        <td class="gc-date">${esc(e.event_date)}</td>
        <td><div class="dv-task">${esc(e.summary)}</div><div class="dv-desc">${esc(e.reason)}</div></td>
        <td><select class="filter-select gc-sel" id="gc-kind-${e.id}">${typeOpts(e.kind ? e.kind + '|' + (e.kind === '장애처리' ? '' : (e.sub_type || (e.kind === '점검' ? '월간' : '기술지원'))) : '점검|월간')}</select></td>
        <td><select class="filter-select gc-sel" id="gc-site-${e.id}">${siteOpts}</select></td>
        <td class="gc-act"><button class="btn btn-sm btn-primary" onclick="gcalRegister('${e.id}')">등록</button><button class="btn btn-sm" onclick="gcalEvent('${e.id}','ignore')">무시</button></td>
      </tr>`).join('')}</tbody></table>` : '<div class="dv-empty">확인할 일정이 없습니다</div>'}
  </div>

  <div class="dv-panel">
    <div class="dv-panel-head"><span class="dv-panel-title">가져온 일정</span><span class="dv-panel-sub">${rest.length}건</span></div>
    ${rest.length ? `<table class="dv-tbl gc-tbl"><thead><tr><th style="width:104px">날짜</th><th>캘린더 제목</th><th style="width:150px">등록된 곳</th><th style="width:220px">사이트</th><th style="width:210px">상태</th></tr></thead><tbody>
      ${rest.map(e => `<tr>
        <td class="gc-date">${esc(e.event_date)}</td>
        <td><div class="dv-task">${esc(e.summary)}</div></td>
        <td>${e.state === '무시' ? '<span class="dev-muted">-</span>' : esc(placeLabel(e))}</td>
        <td>${esc(e.site_name || (e.state === '무시' ? '' : e.customer))}</td>
        <td><span class="gc-state ${stCls[e.state] || 'off'}">${esc(e.state === '등록' && e.adopted ? '기존 일정 연결' : e.state)}</span>${e.state === '무시' ? ` <button class="btn btn-sm" onclick="gcalEvent('${e.id}','restore')">되돌리기</button>` : ''}${e.state === '포털에서 삭제' ? ` <button class="btn btn-sm" title="포털에서 지운 일정을 캘린더 내용으로 다시 등록합니다" onclick="gcalEvent('${e.id}','reimport')">다시 가져오기</button>` : ''}</td>
      </tr>`).join('')}</tbody></table>` : '<div class="dv-empty">아직 가져온 일정이 없습니다</div>'}
  </div>` : ''}`;
}

async function gcalSaveLink(){
  const url = $('gc-url').value.trim();
  if(!url){ toast('캘린더 주소를 붙여 넣어주세요'); return; }
  const btn = $('gc-save-btn'); btn.disabled = true; btn.textContent = '확인 중...';
  try { await _apiSend('POST', _gcalUrl() + '/link', {url, start_date: $('gc-start').value || null}); toast('캘린더를 연동했습니다'); }
  catch (e) { toast(e.message); }
  await renderGcal();
}
async function gcalSync(){
  const btn = $('gc-sync-btn'); btn.disabled = true; btn.textContent = '가져오는 중...';
  try {
    const n = await _apiSend('POST', _gcalUrl() + '/sync');
    toast(_gcalMsg(n));
  } catch (e) { toast(e.message); }
  await renderGcal();
}
const _gcalMsg = n => `새로 등록 ${n.added}건 · 기존 연결 ${n.linked}건 · 확인 대기 ${n.waiting}건 · 변경 ${n.updated}건 · 삭제 ${n.removed}건`;
async function gcalSetStart(){
  const start_date = $('gc-start').value;
  if(!start_date){ toast('시작일을 골라주세요'); return; }
  if(start_date < _gcal.start_date && !confirm(`${start_date} 이후의 지난 일정도 가져옵니다. 계속하시겠습니까?`)){ $('gc-start').value = _gcal.start_date; return; }
  try { toast(_gcalMsg(await _apiSend('POST', _gcalUrl() + '/start', {start_date}))); }
  catch (e) { toast(e.message); }
  await renderGcal();
}
async function gcalUnlink(){
  if(!confirm('캘린더 연동을 해제하시겠습니까?\n이미 등록된 점검 일정·기술지원·장애처리는 그대로 남습니다.')) return;
  try { await _apiSend('DELETE', _gcalUrl() + '/link'); toast('연동을 해제했습니다'); }
  catch (e) { toast(e.message); }
  await renderGcal();
}
async function gcalRegister(id){
  const [kind, sub_type] = $('gc-kind-' + id).value.split('|');
  const sv = $('gc-site-' + id).value, percall = sv === '__percall__';      // '퍼콜 (사이트 없이)' = 고객사 이름으로
  const site_id = percall ? null : (sv || null);
  if(kind === '점검' && !site_id && !percall){ toast('점검 일정은 사이트를 고르거나 \'퍼콜 (사이트 없이)\'을 골라주세요'); return; }
  try { await _apiSend('POST', `${_gcalUrl()}/events/${id}/register`, {kind, sub_type, site_id, percall}); toast('등록했습니다'); }
  catch (e) { toast(e.message); }
  await renderGcal();
}
async function gcalEvent(id, action){
  try { await _apiSend('POST', `${_gcalUrl()}/events/${id}/${action}`); }
  catch (e) { toast(e.message); }
  await renderGcal();
}

