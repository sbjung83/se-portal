// SE Portal 화면 스크립트 — 사이트 관리 (목록·개요·장비·접속 정보·파일·특이사항)
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── SITES ─────────────────────────────────
let _sites = [];
async function renderSites(){
  try { _sites = await api.get(`/api/engineers/${ENG_ID}/sites`); }
  catch(e){ $('site-list').innerHTML = '<div class="empty" style="color:#dc2626">사이트 목록을 불러오지 못했습니다</div>'; return; }
  drawSites();
  if(_siteView === 'insp') renderInspection();       // 점검 이행 보기 (30-inspection.js) — 일정 저장 뒤 _refreshDash 가 부름
}
let _siteFilter = '';      // 요약 칸을 눌러 고른 묶음: '' | issue | check | support | osinfo (예전 칸 이름도 받음 — _SITE_FKEY)
let _siteArchived = false; // 보관한 사이트 보기
function siteFilter(k){ _siteFilter = _siteFilter === k ? '' : k; drawSites(); }
// 사이트 '확인할 것' 묶음 4개 — 요약 칸과 줄 배지가 같은 묶음을 쓴다. 보안 권고가 만든 이슈(vuln_issues)는 '이슈'에 세지 않는다
const _SITE_FKEY = {open_issues:'issue', late_sched:'check', check_missing:'check', check_late:'check', checklist_todo:'check',
                    contract_due:'support', expiring_count:'support', eos_count:'support', os_missing:'osinfo', os_unknown:'osinfo'};
const _SITE_GROUPS = [
  ['issue',   '미해결 이슈',     s => s.open_issues],
  ['check',   '점검·체크리스트', s => s.late_sched + s.check_missing + (s.check_late || 0) + s.checklist_todo],
  ['support', '계약·지원 만료',  s => s.contract_due + s.expiring_count + s.eos_count],
  ['osinfo',  '장비 OS 확인',    s => s.os_missing + s.os_unknown],
];
// 줄 배지 한 묶음의 항목: [빨강 여부, 짧은 글, 설명] — 묶음마다 배지 하나에 ' · '로 이어 씀, 색은 첫 항목(빨강 먼저), 설명은 마우스 올림
function _siteParts(s, g){
  if(g === 'issue') return [s.open_issues && [1, `이슈 ${s.open_issues}`, `미해결 이슈 ${s.open_issues}건`],
                           s.vuln_issues && [0, `권고 ${s.vuln_issues}`, `보안 권고가 등록한 이슈 ${s.vuln_issues}건 (상세 개요에서 보기)`]].filter(Boolean);
  if(g === 'check') return [s.late_sched && [1, `점검 지연 ${s.late_sched}`, `날짜가 지난 미완료 점검 ${s.late_sched}건`],
                           s.check_late && [1, `누락 ${s.check_late}`, `점검 계약 기간인데 완료한 점검이 없는 지난 기간 (최근 12개월): ${(s.check_late_list || []).join(', ')} — 사이트 관리 '점검 이행'에서 보기`],
                           s.check_missing && [1, `${s.check_missing_label} 점검 없음`, `${(s.check_cycles || []).join('·')} 점검 계약인데 ${s.check_missing_label} 점검 일정이 없습니다`],
                           s.checklist_todo && [0, `체크 ${s.checklist_todo}`, `이번 주기에 남은 체크리스트 ${s.checklist_todo}개`]].filter(Boolean);
  if(g === 'support') return [s.contract_due && [s.contract_days < 0 ? 1 : 0, s.contract_days < 0 ? '계약 만료' : `계약 D-${s.contract_days}`, `유지보수 계약 종료 ${s.contract_end}`],
                             s.eos_count && [1, `OS ${s.eos_count}`, `OS 지원 종료(EOL)·1년 안에 종료되는 장비 ${s.eos_count}대`],
                             s.expiring_count && [0, `지원 ${s.expiring_count}`, `지원(워런티·백계약·자체 유지보수)이 끝났거나 90일 안에 끝나는 장비 ${s.expiring_count}대`]]
                             .filter(Boolean).sort((a, b) => b[0] - a[0]);
  return [s.os_missing && [0, `OS 미입력 ${s.os_missing}`, `OS 칸이 비어 있는 서버 ${s.os_missing}대 (장비 리스트의 엑셀 올리기로 한 번에 채울 수 있음)`],
          s.os_unknown && [0, `버전 확인 ${s.os_unknown}`, `OS 버전을 알 수 없어 지원 종료를 확인하지 못하는 장비 ${s.os_unknown}대`]].filter(Boolean);
}
function _siteBadge(s, g){
  const parts = _siteParts(s, g); if(!parts.length) return '';
  const red = parts[0][0], cls = g === 'osinfo' || (g === 'issue' && !red) ? 'b-gray' : red ? 'b-red' : 'b-amber';
  return `<span class="badge ${cls}" title="${esc(parts.map(p => p[2]).join('\n'))}">${esc(parts.map(p => p[1]).join(' · '))}</span>`;
}
function siteShowArchived(on){ _siteArchived = on; _siteFilter = ''; drawSites(); }
// 사이트 선택 칸: 보관한 사이트는 빼되 지금 고른 사이트는 남긴다
const _liveSites = (sites, keep = '') => sites.filter(s => !s.archived || s.id === keep);
function exportSites(){ location.href = `/api/engineers/${ENG_ID}/sites/export/all${_siteArchived ? '?archived=true' : ''}`; }
function _contractTxt(s){
  const cy = (s.check_cycles || []).length ? `${s.check_cycles.join('·')} 점검` : '';   // 점검 주기는 지원 계약에서 (inspection.py)
  if(!s.contract_start && !s.contract_end) return cy;
  return `계약 ${s.contract_start || '?'} ~ ${s.contract_end || ''}${cy ? ' · ' + cy : ''}`;
}
function drawSites(){
  const q = ($('site-search').value || '').trim().toLowerCase();
  const el = $('site-list');
  const live = _sites.filter(s => !s.archived), nArch = _sites.length - live.length;
  const base = _siteArchived ? _sites.filter(s => s.archived) : live;
  const sum = k => base.reduce((a, s) => a + (s[k] || 0), 0);
  _siteFilter = _SITE_FKEY[_siteFilter] || _siteFilter;   // 대시보드 '확인할 것'은 예전 칸 이름으로 넘김
  const gsum = fn => _siteArchived ? 0 : base.reduce((a, s) => a + fn(s), 0);   // 보관한 사이트는 확인할 것을 세지 않음
  const vul = _siteArchived ? 0 : sum('vuln_issues');
  $('site-summary').innerHTML =
      `<div class="wr-sum-i"><span>사이트</span><b>${base.length}</b></div>`
    + `<div class="wr-sum-i"><span>장비</span><b>${sum('device_count')}</b></div>`
    + _SITE_GROUPS.map(([k, name, fn]) => {
        const v = gsum(fn), n = base.filter(s => fn(s)).length;
        const red = base.some(s => _siteParts(s, k).some(p => p[0] && k !== 'issue')) || k === 'issue';
        const cls = !v ? 'zero' : k === 'osinfo' ? 'gray' : red ? 'red' : 'amber';
        const tip = (k === 'issue' && vul ? `보안 권고가 등록한 이슈 ${vul}건은 따로 셉니다 (줄의 '권고' 배지·상세 개요)\n` : '') + (v ? '눌러서 해당 사이트만 보기 (다시 누르면 해제)' : '');
        return `<div class="wr-sum-i st-f ${cls}${_siteFilter === k ? ' on' : ''}" ${v ? `onclick="siteFilter('${k}')"` : ''} ${tip ? `title="${esc(tip)}"` : ''}>
          <span>${name}${v ? ` <em>${n}곳</em>` : ''}${k === 'issue' && vul ? ` <em>· 권고 ${vul} 따로</em>` : ''}</span><b>${v}</b></div>`; }).join('');
  const gfn = (_SITE_GROUPS.find(g => g[0] === _siteFilter) || [])[2];
  const list = base.filter(s => (!q || [s.name, s.location, s.manager, s.contact, s.memo].some(v => (v || '').toLowerCase().includes(q)))
                               && (!gfn || gfn(s)));
  const fname = (_SITE_GROUPS.find(g => g[0] === _siteFilter) || [])[1];
  $('site-list-sub').innerHTML = `${_siteArchived ? '<b>보관한 사이트</b> ' : ''}${list.length}곳${fname ? ` · <b>${fname}</b> 있는 사이트만 <a href="#" onclick="siteFilter('');return false">전체 보기</a>` : ''} · 줄을 누르면 상세 화면을 엽니다`
    + (_siteArchived ? ` · <a href="#" onclick="siteShowArchived(false);return false">사용 중인 사이트 보기</a>`
                     : nArch ? ` · <a href="#" onclick="siteShowArchived(true);return false">보관한 사이트 ${nArch}곳</a>` : '');
  if(!list.length){ el.innerHTML = `<div class="empty">${base.length ? '조건에 맞는 사이트가 없습니다' : _siteArchived ? '보관한 사이트가 없습니다' : '사이트가 없습니다. [+ 사이트 추가]로 등록해주세요'}</div>`; return; }
  const none = '<span class="lab-none">-</span>';
  el.innerHTML = `<div class="svh-table-wrap"><table class="wr-tbl st-tbl">
    <thead><tr><th style="width:19%">사이트</th><th>위치</th><th style="width:9%">담당자</th><th style="width:13%">연락처</th>
      <th class="c" style="width:56px">장비</th><th class="c" style="width:92px" title="이번 달 점검 일정 완료 / 전체">이번 달 점검</th><th style="width:21%">확인할 것</th><th class="act-h" style="width:84px">관리</th></tr></thead>
    <tbody>${list.map(s => {
      // 묶음마다 배지 하나 (이슈 / 점검·체크리스트 / 계약·지원). 장비 OS 확인은 그 묶음을 골랐을 때만
      const badges = ['issue', 'check', 'support', ...(_siteFilter === 'osinfo' ? ['osinfo'] : [])].map(g => _siteBadge(s, g)).filter(Boolean).join(' ');
      return `<tr id="site-card-${s.id}" onclick="openSiteDetail('${s.id}')">
        <td><div class="wr-site">${esc(s.name)}${s.archived ? ' <span class="badge b-gray">보관</span>' : ''}</div>${s.memo ? `<div class="st-memo" title="${esc(s.memo)}">${esc(s.memo)}</div>` : ''}</td>
        <td class="st-loc">${esc(s.location) || none}</td>
        <td>${esc(s.manager) || none}</td>
        <td class="st-tel">${esc(s.contact) || none}</td>
        <td class="c"><b id="dev-count-${s.id}">${s.device_count}</b></td>
        <td class="c">${_stMonth(s.month_sched)}</td>
        <td>${s.archived ? '<span class="lab-none">-</span>' : badges || '<span class="st-ok">이상 없음</span>'}</td>
        <td class="lab-act">
          <button class="icon-btn edit" title="정보 수정" onclick="event.stopPropagation();openEditSite('${s.id}')">${ICO_EDIT}</button>
          <button class="icon-btn del" title="삭제" onclick="event.stopPropagation();deleteSite('${s.id}')">${ICO_DEL}</button>
        </td></tr>`; }).join('')}</tbody></table></div>`;
}
// 사이트 목록의 '이번 달 점검' 칸: 없음 / 남은 건수(완료/전체) / 모두 완료
function _stMonth(ms){
  if(!ms || !ms.total) return '<span class="lab-none" title="이번 달 점검 일정 없음">-</span>';
  const by = (ms.others || []).length ? `\n다른 엔지니어가 대신 점검: ${ms.others.join(', ')}` : '';   // 서버 sites._covered
  const sub = (ms.others || []).length ? `<div class="smc-note">${esc(ms.others.join(', '))}</div>` : '';
  return (ms.done === ms.total
    ? `<span class="st-ms ok" title="이번 달 점검 ${ms.total}건 모두 완료${esc(by)}">✓ 완료</span>`
    : `<span class="st-ms" title="이번 달 점검 ${ms.total}건 중 ${ms.done}건 완료${esc(by)}">${ms.done} / ${ms.total}</span>`) + sub;
}
$('site-search').addEventListener('input', () => { clearTimeout(window._siteT); window._siteT = setTimeout(() => { drawSites(); if(_siteView === 'insp') drawInspection(); }, 150); });

function openAddSite(){
  $('site-modal-title').textContent = '사이트 추가';
  $('s-id').value = '';
  ['s-name','s-loc','s-mgr','s-contact','s-memo','s-cstart','s-cend'].forEach(id => $(id).value = '');
  $('s-name-note').style.display = 'none';
  $('s-archived').checked = false; $('s-archived-row').style.display = 'none';
  openModal('modal-add-site');
}
async function openEditSite(id){
  let s = _sites.find(x => x.id === id);
  if(!s){ await renderSites(); s = _sites.find(x => x.id === id); }
  if(!s){ toast('사이트를 찾을 수 없습니다'); return; }
  $('site-modal-title').textContent = '사이트 정보 수정';
  $('s-id').value = s.id;
  $('s-name').value = s.name; $('s-loc').value = s.location || ''; $('s-mgr').value = s.manager || '';
  $('s-contact').value = s.contact || ''; $('s-memo').value = s.memo || '';
  $('s-cstart').value = s.contract_start || ''; $('s-cend').value = s.contract_end || '';
  $('s-archived').checked = !!s.archived; $('s-archived-row').style.display = '';
  $('s-name-note').style.display = '';
  openModal('modal-add-site');
}
// 실패면 서버 detail 로 오류를 던진다 (01-core _apiWrite — api.post/patch/del 과 같음)
const _apiSend = (method, url, body) => _apiWrite(url, body === undefined ? {method} : _jsonOpt(method, body));
async function saveSite(){
  const name = $('s-name').value.trim();
  if(!name){ toast('사이트명을 입력해주세요'); return; }
  const id = $('s-id').value;
  const body = {name, location:$('s-loc').value, manager:$('s-mgr').value, contact:$('s-contact').value, memo:$('s-memo').value,
                contract_start:$('s-cstart').value, contract_end:$('s-cend').value};
  if(body.contract_start && body.contract_end && body.contract_start > body.contract_end){ toast('계약 종료일이 시작일보다 빠릅니다'); return; }
  if(id) body.archived = $('s-archived').checked;
  let res;
  try {
    if(id) res = await _apiSend('PATCH', `/api/engineers/${ENG_ID}/sites/${id}`, body);
    else   await _apiSend('POST',  `/api/engineers/${ENG_ID}/sites`, body);
  } catch(e){ toast(e.message); return; }
  closeModal('modal-add-site');
  await renderSites();
  if(id && id === currentSiteId && $('modal-site-detail').classList.contains('open')){ _drawSiteHead(); loadOverview(); }
  if(res && res.nas_warning) toast(res.nas_warning, 8000);     // 이름을 바꿨는데 NAS 점검표 폴더를 못 옮김
  else toast(id ? '사이트 정보 수정됨' : '사이트 추가됨');
}
async function deleteSite(id){
  let sm;
  try { sm = await _apiSend('GET', `/api/engineers/${ENG_ID}/sites/${id}/summary`); }
  catch(e){ toast(e.message); return; }
  const parts = [['장비',sm.devices,'대'],['접속 정보',sm.accesses,'건'],['파일(점검표·구성도)',sm.reports,'개'],['특이사항',sm.notes,'건'],
                 ['점검일정',sm.schedules,'건'],['이슈',sm.issues,'건'],['체크리스트',sm.checklists,'건']]
    .filter(x => x[1]).map(x => `· ${x[0]} ${x[1]}${x[2]}`).join('\n');
  const typed = prompt(`'${sm.name}' 사이트를 삭제합니다.\n아래 데이터도 모두 함께 삭제되며 되돌릴 수 없습니다.\n\n${parts || '· (연결된 데이터 없음)'}\n\n※ 기술지원·장애처리 기록은 남습니다.\n\n삭제하려면 사이트명을 정확히 입력하세요.`);
  if(typed === null) return;
  if(typed.trim() !== sm.name){ toast('사이트명이 일치하지 않아 취소했습니다'); return; }
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/sites/${id}`); } catch(e){ toast(e.message); return; }
  if(currentSiteId === id) closeModal('modal-site-detail');
  renderSites(); toast('사이트 삭제됨');
}

function _drawSiteHead(){
  const s = _sites.find(x => x.id === currentSiteId);
  $('detail-site-name').textContent = s ? s.name : '';
  $('detail-site-info').innerHTML = s
    ? ([s.location, s.manager ? `담당 ${s.manager}` : '', s.contact, _contractTxt(s)].filter(Boolean).map(esc).join(' · ') || '<span style="color:var(--slate-300)">위치·담당자 미입력</span>')
      + (s.archived ? ' <span class="badge b-gray">보관</span>' : '')
    : '';
}
function _siteTabCnt(key, n){ const e = $('tcnt-' + key); if(e) e.textContent = n === '' ? '' : n; }
function _siteTab(tab){
  document.querySelectorAll('.tab[data-dtab]').forEach(t => t.classList.toggle('active', t.dataset.dtab === tab));
  document.querySelectorAll('[id^="dtab-"]').forEach(t => t.classList.toggle('active', t.id === 'dtab-' + tab));
  if(tab === 'racks' && _rkData.racks.length) drawRacks();   // 보이는 폭에 맞춰 배치도 칸 크기를 다시 잡는다
}
async function openSiteDetail(siteId, tab='overview'){
  currentSiteId = siteId; revealedPw = {};
  _devType = ''; _repCat = ''; ['dev-search','acc-search','rep-search','note-search'].forEach(i => $(i).value = '');
  ['devices','contracts','racks','access','checks','reports','notes'].forEach(k => _siteTabCnt(k, ''));
  _ckData = {cycle: '', items: []}; _ckYear = ''; _ckMon = ''; $('ck-table').innerHTML = ''; $('ck-months').innerHTML = '';
  _ctData = {contracts: [], no_support: [], site_contract: {}}; _ctKind = ''; $('ct-search').value = ''; $('contract-table').innerHTML = '';
  _rkData = {racks: [], rooms: [], unplaced: []}; _rkRoom = ''; _rkSel = ''; $('rk-q').value = '';
  $('rk-racks').innerHTML = ''; $('rk-unplaced').innerHTML = ''; $('rk-sum').textContent = ''; $('rk-floor-panel').style.display = 'none'; $('rk-room-tabs').innerHTML = '';
  if(!_sites.some(s => s.id === siteId)){ try { _sites = await api.get(`/api/engineers/${ENG_ID}/sites`); } catch(e){} }
  _drawSiteHead();
  _siteTab(tab);
  $('site-overview').innerHTML = '<div class="empty">불러오는 중...</div>';
  openModal('modal-site-detail');
  await Promise.all([loadOverview(), loadDevices(), loadAccesses(), loadChecks(), loadReports(), loadNotes()]);
}

// ── 사이트 개요 ────────────────────────────
let _ovData = null;
async function loadOverview(){
  const el = $('site-overview');
  const sid = currentSiteId;
  let d;
  try { d = await _apiSend('GET', `/api/engineers/${ENG_ID}/sites/${sid}/overview`); }
  catch(e){ el.innerHTML = `<div class="empty" style="color:#dc2626">${esc(e.message)}</div>`; return; }
  if(sid !== currentSiteId) return;
  _ovData = d;
  (d.schedules_pending.concat(d.schedules_done)).forEach(x => { _schedById[x.id] = x; });
  const today = d.today, c = d.counts;
  const card = (cls, title, body, extra='') => `<div class="ov-card ${cls}"><div class="ov-title">${title}${extra}</div><div class="ov-body">${body}</div></div>`;
  const empty = t => `<div class="ov-empty">${t}</div>`;
  const sevCls = INC_SEV_CLS;

  const sched = d.schedules_pending.map(x => {
    const day = x.sched_date.slice(0,10), last = _svcLast(day, x.end_date), late = last < today;   // 여러 날이면 마지막 날 기준
    return `<div class="ov-row clickable" onclick="openEditSched('${x.id}')">
      <span class="ov-date ${late?'late':day<=today && today<=last?'today':''}">${esc(day.slice(5).replace('-','/'))}${last !== day ? '~' + esc(last.slice(5).replace('-','/')) : ''}</span>
      <span class="ov-text">${esc(x.title)}</span>
      ${x.sched_type!=='월간'?`<span class="badge b-gray">${esc(x.sched_type)}</span>`:''}
      ${late?`<span class="ov-late">${_daysBetween(last, today)}일 지남</span>`:''}</div>`;
  }).join('') || empty('예정된 점검 없음');
  const schedDone = d.schedules_done.length
    ? `<div class="ov-sub">최근 완료: ${d.schedules_done.map(x => `${esc(x.sched_date.slice(5,10).replace('-','/'))} ${esc(x.title)}`).join(', ')}</div>` : '';

  const issRow = i => {
    const age = _issAge(i);
    return `<div class="ov-row clickable" onclick="showIssuePopup(_ovData.issues.find(x=>x.id==='${i.id}'))">
      <span class="badge ${ISS_SEV_CLS[i.severity]||'b-gray'}">${esc(i.severity)}</span>
      <span class="badge ${ISS_ST_CLS[i.status]||'b-gray'}">${esc(i.status)}</span>
      <span class="ov-text">${esc(i.title)}</span>
      ${age!==null?`<span class="iss-age ${age>=30?'old':''}">D+${age}</span>`:''}</div>`;
  };
  // 보안 권고가 등록한 이슈(vuln)는 접어 두고 한 줄로 — 직접 등록한 이슈가 묻히지 않게
  const myIss = d.issues.filter(i => !i.vuln), vulIss = d.issues.filter(i => i.vuln);
  const issues = (myIss.map(issRow).join('') || (vulIss.length ? '' : empty('미해결 이슈 없음')))
    + (vulIss.length ? `<div class="ov-row clickable" onclick="this.nextElementSibling.hidden=!this.nextElementSibling.hidden;this.querySelector('.ov-fold').textContent=this.nextElementSibling.hidden?'펼치기':'접기'">
        <span class="badge b-gray">권고</span><span class="ov-text">보안 권고가 등록한 이슈 ${vulIss.length}건</span><span class="ov-fold iss-age">펼치기</span></div>
        <div hidden>${vulIss.map(issRow).join('')}</div>` : '');

  const cls = d.checklists;
  const clTodo = cls.filter(i => !i.done);
  const clBody = cls.length
    ? (clTodo.map(i => `<div class="ov-row">
        <input type="checkbox" class="wk-check" onchange="ovToggleCL('${i.id}',this.checked)">
        <span class="badge b-gray">${esc(i.category)}${i.period?' · '+esc(i.period):''}</span>
        <span class="ov-text">${esc(i.text)}</span>${_clDue(i)}</div>`).join('') || `<div class="dcl-alldone">✓ 이번 주기 항목 모두 완료</div>`)
      + `<div class="ov-sub">완료 ${cls.length - clTodo.length} / 전체 ${cls.length}</div>`
    : empty('체크리스트 항목 없음');

  // 최근 기술지원·장애: 구분 이름은 서비스 지원 목록과 같게(_svcKind). 기술지원과 함께 등록된 장애는 그 줄에 '장애처리'만 붙인다
  const wpIds = new Set(d.workplans.map(p => p.id));
  const linked = {}; d.incidents.forEach(i => { if(i.entry_id && wpIds.has(i.entry_id)) linked[i.entry_id] = i; });
  const svc = [
    ...d.workplans.map(p => ({d:p.work_date, html:`<div class="ov-row clickable" onclick="openEditWorkPlan('${p.id}')">
      <span class="ov-date">${esc((p.work_date||'').slice(5,10).replace('-','/') || '-')}</span>
      <span class="ov-kinds">${_wpTypes(p).map(t => _svcKind(t)).join('')}${linked[p.id] ? _svcKind('장애처리', `함께 등록된 장애: ${linked[p.id].title} (${linked[p.id].status})`) : ''}</span>
      <span class="ov-text">${esc(p.title)}</span>
      <span class="badge ${WP_ST_CLS[p.status]||'b-gray'}">${esc(p.status)}</span></div>`})),
    ...d.incidents.filter(i => !linked[i.entry_id] || linked[i.entry_id].id !== i.id).map(i => ({d:i.occurred_at, html:`<div class="ov-row clickable" onclick="openEditIncident('${i.id}')">
      <span class="ov-date">${esc((i.occurred_at||'').slice(5,10).replace('-','/') || '-')}</span>
      <span class="ov-kinds">${_svcKind('장애처리')}</span><span class="ov-text">${esc(i.title)}</span>
      <span class="badge ${sevCls[i.severity]||'b-gray'}">${esc(i.severity)}</span>
      <span class="badge ${INC_ST_CLS[i.status]||'b-gray'}">${esc(i.status)}</span></div>`})),
  ].sort((a,b) => (b.d||'').localeCompare(a.d||'')).slice(0, 6).map(x => x.html).join('') || empty('기술지원·장애처리 기록 없음');

  const warr = d.warranty.map(w => `<div class="ov-row">
      <span class="ov-text">${esc(w.name)}</span><span class="badge ${SUP_CLS[w.kind] || 'b-gray'}">${esc(_supShort(w.kind))}</span><span style="font-size:11px;color:var(--slate-400)">${esc(w.warranty)}</span>
      <span class="badge ${w.warranty_days<=30?'b-red':'b-amber'}">${w.warranty_days<=0?`만료 ${-w.warranty_days}일`:'D-'+w.warranty_days}</span></div>`).join('');

  const eos = (d.eos || []).map(x => `<div class="ov-row" style="cursor:pointer" onclick="_siteTab('devices')" title="${esc(_eosTip(x))}">
      <span class="ov-text">${esc(x.name)}</span><span style="font-size:11px;color:var(--slate-400)">${esc(x.product_label)} ${esc(x.label)}</span>
      ${_eosBadge(x)}</div>`).join('');

  // 건수는 위 탭 이름 옆에 있으므로 따로 두지 않는다. 지원 미입력만 알림 한 줄
  el.innerHTML = `
    ${c.no_warranty ? `<div class="ov-sub" style="margin:0 0 10px;cursor:pointer" onclick="_siteTab('contracts')" title="지원 계약도 워런티 만료일도 없는 장비 (철수 제외)"><span class="ov-warn">지원 미입력 ${c.no_warranty}</span> 지원 계약 탭에서 장비를 연결하세요</div>` : ''}
    ${d.site.memo ? `<div class="ov-memo">${esc(d.site.memo)}</div>` : ''}
    <div class="ov-grid">
      <div>
        ${card('dc-week', '점검 일정', sched + schedDone, _ovMonthSched())}
        ${card('dc-issue', '미해결 이슈', issues, myIss.length ? ` <span class="ov-cnt">${myIss.length}</span>` : '')}
      </div>
      <div>
        ${card('dc-cl', '체크리스트', clBody, clTodo.length ? ` <span class="ov-cnt">${clTodo.length}</span>` : '')}
        ${card('dc-proj', '최근 기술지원 · 장애처리', svc)}
        ${warr ? card('dc-warr', '지원 만료 임박', warr) : ''}
        ${eos ? card('dc-issue', 'OS 지원 종료 · 임박', eos, ` <span class="ov-cnt">${d.eos.length}</span>`) : ''}
      </div>
    </div>`;
}
function _ovMonthSched(){
  const ms = (_sites.find(x => x.id === currentSiteId) || {}).month_sched;
  if(!ms || !ms.total) return ' <span class="ov-month">이번 달 점검 없음</span>';
  return ` <span class="ov-month ${ms.done === ms.total ? 'ok' : ''}">이번 달 ${ms.done}/${ms.total} 완료</span>`;
}
async function ovToggleCL(id, checked){
  try { await _apiSend('PATCH', `/api/engineers/${ENG_ID}/site-checklist/${id}`, {done: checked}); }
  catch(e){ toast(e.message); }
  _refreshDash();   // 개요·사이트 목록·대시보드 갱신
}

// ── Devices ───────────────────────────────
let _siteDevs = [], _devType = '';
// 장비 한 대의 이력 (GET /sites/{id}/devices/{dev}/history)
let _devHistId = '';
async function openDeviceHistory(devId, siteId){
  _devHistId = devId;
  const sid = siteId || currentSiteId;
  const d0 = _siteDevs.find(x => x.id === devId) || _pjDevs.find(x => x.device_id === devId);
  $('dh-title').textContent = `장비 이력 - ${d0 ? d0.name : ''}`;
  $('dh-info').innerHTML = ''; $('dh-list').innerHTML = '<div class="empty">불러오는 중…</div>';
  openModal('modal-dev-history');
  let r;
  try { r = await api.get(`/api/engineers/${ENG_ID}/sites/${sid}/devices/${devId}/history`); }
  catch(e){ $('dh-list').innerHTML = `<div class="empty" style="color:var(--red-600)">이력을 불러오지 못했습니다</div>`; return; }
  if(_devHistId !== devId) return;
  const d = r.device, it = r.items;
  const info = [['유형', d.dev_type], ['모델', d.model], ['S/N', d.serial_no], ['펌웨어', d.firmware], ['OS', d.os ? esc(d.os) + (d.eos ? ' ' + (_eosBadge(d.eos) || `<span class="dev-muted" style="font-size:11px">EOL ${esc(d.eos.eol)}</span>`) : '') : ''],
                ['워런티', d.warranty], ['상태', d.status]].filter(x => x[1]);
  $('dh-info').innerHTML = info.map(([k, v]) => `<span><em>${k}</em>${k === 'OS' ? v : esc(v)}</span>`).join('')
    + `<span><em>기록</em>${it.length}건${r.parts_total ? ` · 파트 교체 ${r.parts_total}줄` : ''}</span>`;
  if(!it.length){
    $('dh-list').innerHTML = `<div class="empty">아직 이 장비로 남긴 기록이 없습니다.<br><span class="dev-muted">점검·기술지원·장애처리를 등록할 때 입력 창의 <b>대상 장비</b>에서 이 장비를 고르면 여기에 쌓입니다.</span></div>`;
    return;
  }
  const part = q => `<div class="dh-part">${esc(q.name || '파트')}${q.part_no ? ` <span class="mono">${esc(q.part_no)}</span>` : ''}${q.qty > 1 ? ` ×${q.qty}` : ''}${q.old_sn || q.new_sn ? ` · <span class="mono">${esc(q.old_sn || '?')} → ${esc(q.new_sn || '?')}</span>` : ''}</div>`;
  $('dh-list').innerHTML = `<table class="dev-tbl dh-tbl"><colgroup><col style="width:96px"><col style="width:150px"><col><col style="width:30%"><col style="width:70px"></colgroup>
    <thead><tr><th>날짜</th><th>구분</th><th>내용</th><th>사용 파트</th><th>상태</th></tr></thead><tbody>
    ${it.map(x => `<tr class="clickable" onclick="closeModal('modal-dev-history');${x.open_inventory ? `invOpenFrom('${x.open_inventory}')` : x.open_project ? `openProjectDetail('${x.open_project}','devices')` : `openEntry('${x.open_id}', undefined, ${x.kinds.includes('장애처리') ? "'report'" : 'undefined'})`}" title="눌러서 열기${x.legacy ? ' · 예전 기록: 장애 장비 칸의 이름·S/N 으로 찾음' : ''}">
      <td>${esc((x.date || '').slice(0, 10))}</td>
      <td><div class="svc-kind">${[...new Set(x.kinds)].map(k => _svcKind(k)).join('')}</div></td>
      <td class="dev-name" style="white-space:normal">${esc(x.title)}${x.detail ? `<div class="wp-purpose">${esc(x.detail)}</div>` : ''}</td>
      <td>${x.parts.length ? x.parts.map(part).join('') : '<span class="dev-muted">-</span>'}</td>
      <td><span class="badge ${INC_ST_CLS[x.status] || (x.status === '완료' ? 'b-green' : 'b-gray')}">${esc(x.status)}</span></td>
    </tr>`).join('')}</tbody></table>`;
}

// 장비 엑셀 올리기: 고른 파일로 미리 보기(apply=false) → 창에서 확인 → 반영(apply=true)
let _devImportFile = null;
async function _devImportSend(apply){
  const fd = new FormData(); fd.append('file', _devImportFile); fd.append('apply', apply ? 'true' : 'false');
  const r = await fetch(`/api/engineers/${ENG_ID}/sites/${currentSiteId}/devices/import`, {method:'POST', body: fd});
  let d = null; try { d = await r.json(); } catch(e) {}
  if(!r.ok) throw new Error((d && typeof d.detail === 'string') ? d.detail : `서버 오류 (HTTP ${r.status})`);
  return d;
}
async function devImportPick(ev){
  const f = ev.target.files[0]; ev.target.value = '';
  if(!f) return;
  _devImportFile = f;
  let d;
  try { d = await _devImportSend(false); } catch(e){ toast(e.message); return; }
  const n = d.added + d.updated;
  $('di-sum').innerHTML = `<b>${esc(f.name)}</b> · 추가 <b>${d.added}</b>대 · 수정 <b>${d.updated}</b>대 · 그대로 ${d.unchanged}대`
    + (d.errors.length ? ` · <span style="color:var(--red-600)">건너뛸 줄 ${d.errors.length}</span>` : '') + ' · 빈 칸은 기존 값을 그대로 둡니다';
  const rows = d.rows.map(r => `<tr><td class="c">${r.row}</td><td><span class="badge ${r.action === '추가' ? 'b-green' : 'b-blue'}">${r.action}</span></td>
      <td class="dev-name">${esc(r.name)}</td>
      <td>${r.changes.length ? r.changes.map(c => `<div><span class="dev-muted">${esc(c.field)}</span> ${c.old ? `${esc(c.old)} → ` : ''}<b>${esc(c.new)}</b></div>`).join('') : '<span class="dev-muted">새 장비</span>'}</td></tr>`).join('');
  const errs = d.errors.map(e => `<tr><td class="c">${e.row}</td><td><span class="badge b-red">건너뜀</span></td><td class="dev-name">${esc(e.name || '-')}</td><td style="color:var(--red-600)">${esc(e.msg)}</td></tr>`).join('');
  $('di-list').innerHTML = (rows || errs) ? `<div class="cl-panel pj-panel"><table class="cl-table">
      <thead><tr><th class="c" style="width:72px">엑셀 행</th><th style="width:80px">처리</th><th style="width:28%">장비명</th><th>바뀌는 칸</th></tr></thead>
      <tbody>${errs}${rows}</tbody></table></div>` : '<div class="empty">바뀌는 내용이 없습니다 (파일의 값이 포털과 같습니다)</div>';
  $('di-apply').disabled = !n;
  $('di-apply').textContent = n ? `반영 (${n}대)` : '반영';
  openModal('modal-dev-import');
}
async function devImportApply(){
  if(!_devImportFile) return;
  let d;
  $('di-apply').disabled = true;
  try { d = await _devImportSend(true); } catch(e){ toast(e.message); $('di-apply').disabled = false; return; }
  closeModal('modal-dev-import'); _devImportFile = null;
  await Promise.all([loadDevices(), loadOverview()]); renderSites();
  toast(`장비 추가 ${d.added}대 · 수정 ${d.updated}대 반영${d.errors.length ? ` · ${d.errors.length}줄 건너뜀` : ''}`);
}

async function loadDevices(){
  const sid = currentSiteId;
  const devs = await api.get(`/api/engineers/${ENG_ID}/sites/${sid}/devices`);
  if(sid !== currentSiteId) return;
  _siteDevs = devs;
  _siteTabCnt('devices', devs.length);
  _siteTabCnt('racks', ''); _rkLoading = loadRacks();
  loadContracts();
  const cntEl=$(`dev-count-${sid}`);
  if(cntEl) cntEl.textContent=devs.length;
  drawDevices();
}
const DEV_TYPES = ['서버', '스토리지', 'SAN Switch', '네트워크', '기타'];   // 장비 유형(이 순서로 탭·정렬)
const _devTypeIdx = t => { const i = DEV_TYPES.indexOf(t); return i < 0 ? DEV_TYPES.length : i; };
function devSetType(t){ _devType = t; drawDevices(); }
function drawDevices(){
  const el = $('device-table');
  const devs = _siteDevs;
  // 유형 탭 (건수 포함)
  const types = DEV_TYPES.filter(t => devs.some(d => d.dev_type === t));
  devs.forEach(d => { if(d.dev_type && !types.includes(d.dev_type)) types.push(d.dev_type); });
  if(_devType && !types.includes(_devType)) _devType = '';
  $('dev-type-tabs').innerHTML = [['', `전체 ${devs.length}`], ...types.map(t => [t, `${t} ${devs.filter(d => d.dev_type === t).length}`])]
    .map(([t, label]) => `<button class="svh-tab ${t===_devType?'active':''}" onclick="devSetType('${esc(t)}')">${esc(label)}</button>`).join('');
  if(!devs.length){ el.innerHTML='<div class="empty">장비가 없습니다</div>'; return; }

  const q = ($('dev-search').value || '').trim().toLowerCase();
  const list = devs.filter(d => (!_devType || d.dev_type === _devType)
      && (!q || [d.name, d.model, d.serial_no, d.os, d.firmware, d.memo].some(v => (v || '').toLowerCase().includes(q))))
    .sort((a,b) => _devTypeIdx(a.dev_type) - _devTypeIdx(b.dev_type) || (a.dev_type||'').localeCompare(b.dev_type||'', 'ko') || (a.name||'').localeCompare(b.name||'', 'ko', {numeric:true}));
  if(!list.length){ el.innerHTML = '<div class="empty">조건에 맞는 장비가 없습니다</div>'; return; }

  const wBadge = d => _supBadge(d.support);
  const sCls={'점검중':'b-amber','교체예정':'b-red','철수':'b-gray'};
  const cell = (v, cls='') => `<td class="${cls}" title="${esc(v||'')}">${v ? esc(v) : '<span class="dev-muted">-</span>'}</td>`;
  el.innerHTML=`<div class="dev-wrap"><table class="dev-tbl">
    <colgroup><col style="width:16%"><col style="width:8%"><col style="width:14%"><col style="width:13%"><col style="width:12%"><col style="width:12%"><col style="width:12%"><col style="width:8%"><col style="width:${list.some(_devHasSan) ? 136 : 104}px"></colgroup>
    <thead><tr><th>장비명</th><th>유형</th><th>모델</th><th>OS</th><th>펌웨어</th><th>S/N</th><th>지원</th><th>메모</th><th class="act-h r">관리</th></tr></thead><tbody>
    ${list.map(d=>`<tr class="clickable" onclick="openEditDevice('${d.id}')">
      <td class="dev-name" title="${esc(d.name)}">${esc(d.name)}${d.status && d.status!=='운영중' ? ` <span class="badge ${sCls[d.status]||'b-gray'}">${esc(d.status)}</span>` : ''}${(d.ext || []).length ? ` <span class="badge b-blue" title="랙 실장도에서 붙인 확장 장치\n${esc(d.ext.map(x => `${x.label}${x.model ? ' · ' + x.model : ''} — ${x.rack} ${x.u}U`).join('\n'))}">확장 ${d.ext.length}</span>` : ''}</td>
      ${cell(d.dev_type)}${cell(d.model)}<td title="${esc(d.eos ? d.os + ' — ' + _eosTip(d.eos) : d.os || '')}">${d.os ? esc(d.os) : '<span class="dev-muted">-</span>'}${_eosBadge(d.eos) ? '<br>' + _eosBadge(d.eos) : d.os_unknown ? `<br><span class="badge b-gray" title="버전을 알 수 없어 지원 종료를 확인하지 못합니다 — 'Windows Server 2019', 'RHEL 8.6'처럼 버전까지 적어 주세요">버전 확인</span>` : ''}</td>${cell(d.firmware)}${cell(d.serial_no,'mono')}
      <td title="${esc(_supTip(d.support))}">${wBadge(d)}</td>${cell(d.memo,'dev-memo')}
      <td class="dev-act" onclick="event.stopPropagation()">
        ${_devHasSan(d) ? `<button class="icon-btn san" title="SAN 설정 (${d.config_count ? `${d.config_count}개 · 최근 ${esc(d.config_date)}` : '없음 — 눌러서 올리기'})" onclick="openSanConfig('${d.id}')">${ICO_SAN}${d.config_count ? '' : '<i class="san-dot"></i>'}</button>` : ''}
        <button class="icon-btn hist" title="이력 보기 (점검 · 기술지원 · 장애 · 파트 교체)" onclick="openDeviceHistory('${d.id}')">${ICO_HIST}</button>
        <button class="icon-btn edit" title="수정" onclick="openEditDevice('${d.id}')">${ICO_EDIT}</button>
        <button class="icon-btn del"  title="삭제" onclick="deleteDevice('${d.id}')">${ICO_DEL}</button>
      </td>
    </tr>`).join('')}
  </tbody></table></div>
  <div class="dev-foot">${list.length !== devs.length ? `${list.length} / ${devs.length}대 표시 · ` : `${devs.length}대 · `}줄을 누르면 수정 · 운영중이 아닌 장비만 상태 표시${_devOsNote(devs)}</div>`;
}
// 장비 OS 확인(사이트 목록 '장비 OS 확인' 묶음과 같은 기준: OS 미입력은 철수 아닌 서버만) — 장비 탭 아래 한 줄
function _devOsNote(devs){
  const miss = devs.filter(d => d.status !== '철수' && d.dev_type === '서버' && !(d.os || '').trim()).length, unk = devs.filter(d => d.os_unknown).length;
  return miss || unk ? ` · <b>OS 확인</b>: ${[miss && `미입력 서버 ${miss}대`, unk && `버전 확인 ${unk}대`].filter(Boolean).join(', ')}` : '';
}
$('dev-search').addEventListener('input', () => { clearTimeout(window._devT); window._devT = setTimeout(drawDevices, 120); });
async function saveDevice(){
  const name=$('d-name').value.trim();
  if(!name){toast('장비명을 입력해주세요');return}
  let r;   // _apiSend: 서버가 거절하면(404·500 등) 창을 닫지 않고 오류를 보여 준다 (api.* 는 응답 코드를 보지 않음)
  try {
    r = await _apiSend('POST', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/devices`, {
      name,model:$('d-model').value,serial_no:$('d-sn').value,dev_type:$('d-type').value,
      os:$('d-os').value,firmware:$('d-fw').value.trim(),purchase:$('d-purchase').value,warranty:$('d-warranty').value,
      status:$('d-status').value,memo:$('d-memo').value
    });
  } catch(e){ toast(e.message); return; }
  if(r && r.id && $('d-type').value === 'SAN Switch' && _sanPicked('d')){
    try { await _sanSend(r.id, 'd'); } catch(e){ toast('장비는 저장했지만 SAN 설정을 올리지 못했습니다: ' + e.message); }
  }
  closeModal('modal-add-device');
  ['d-name','d-model','d-sn','d-os','d-fw','d-memo','d-purchase','d-warranty','d-san-file','d-san-memo'].forEach(id=>$(id).value='');
  const cntEl=$(`dev-count-${currentSiteId}`);
  if(cntEl&&r.site_device_count!==undefined) cntEl.textContent=r.site_device_count;
  loadDevices(); loadOverview(); toast('장비 추가됨');
}
function openEditDevice(d){
  if(typeof d === 'string') d = _siteDevs.find(x => x.id === d);
  if(!d){ toast('장비를 찾을 수 없습니다'); return; }
  $('ed-id').value=d.id; $('ed-name').value=d.name; $('ed-model').value=d.model||'';
  $('ed-sn').value=d.serial_no||''; $('ed-type').value=d.dev_type; $('ed-os').value=d.os||''; $('ed-fw').value=d.firmware||'';
  $('ed-status').value=d.status; $('ed-purchase').value=d.purchase||''; $('ed-warranty').value=d.warranty||'';
  $('ed-memo').value=d.memo||'';
  $('ed-san-file').value=''; $('ed-san-memo').value=''; $('ed-san-date').value=_ymd(new Date());
  $('ed-san-info').innerHTML = d.config_count
    ? `저장된 설정 <b>${d.config_count}</b>개 · 최근 ${esc(d.config_date)} <button type="button" class="btn btn-sm" onclick="closeModal('modal-edit-device');openSanConfig('${d.id}')">설정 보기</button>`
    : '저장된 설정이 없습니다';
  devTypeChanged('ed');
  openModal('modal-edit-device');
}
async function updateDevice(){
  const id=$('ed-id').value, name=$('ed-name').value.trim();
  if(!name){toast('장비명을 입력해주세요');return}
  try {
    await _apiSend('PATCH', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/devices/${id}`, {
      name,model:$('ed-model').value,serial_no:$('ed-sn').value,dev_type:$('ed-type').value,
      os:$('ed-os').value,firmware:$('ed-fw').value.trim(),purchase:$('ed-purchase').value,warranty:$('ed-warranty').value,
      status:$('ed-status').value,memo:$('ed-memo').value
    });
  } catch(e){ toast(e.message); return; }
  let msg = '장비 수정됨';
  if($('ed-type').value === 'SAN Switch' && _sanPicked('ed')){
    try { const c = await _sanSend(id, 'ed'); msg = c.same_as_prev ? '장비 수정됨 · SAN 설정 저장(이전 버전과 내용이 같음)' : '장비 수정됨 · SAN 설정 저장'; }
    catch(e){ toast('장비는 수정했지만 SAN 설정을 올리지 못했습니다: ' + e.message); closeModal('modal-edit-device'); loadDevices(); return; }
  }
  closeModal('modal-edit-device'); loadDevices(); loadOverview(); toast(msg);
}
async function deleteDevice(id){
  if(!confirm('장비를 삭제하시겠습니까?'))return;
  let r;
  try { r = await _apiSend('DELETE', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/devices/${id}`); }
  catch(e){ toast(e.message); loadDevices(); return; }
  const cntEl=$(`dev-count-${currentSiteId}`);
  if(cntEl&&r.site_device_count!==undefined) cntEl.textContent=r.site_device_count;
  loadDevices(); loadOverview(); toast('삭제됨');
}

// ── Access (비밀번호는 '보기'/'복사' 할 때만 서버에서 받아옴, 로그인 세션 필요) ──
let _siteAccs = [];
async function loadAccesses(){
  const sid = currentSiteId;
  const el=$('access-table');
  let items;
  try { items = await _apiSend('GET', `/api/engineers/${ENG_ID}/sites/${sid}/accesses`); }
  catch(e){ el.innerHTML = `<div class="empty" style="color:#dc2626">${esc(e.message)}</div>`; return; }
  if(sid !== currentSiteId) return;
  _siteAccs = items;
  _siteTabCnt('access', items.length);
  drawAccesses();
}
function drawAccesses(){
  const el = $('access-table'), items = _siteAccs;
  if(!items.length){ el.innerHTML = '<div class="empty">접속 정보가 없습니다</div>'; return; }
  const q = ($('acc-search').value || '').trim().toLowerCase();
  const list = items.filter(a => !q || [a.name, a.ip, a.port, a.protocol, a.username, a.memo].some(v => (v || '').toLowerCase().includes(q)));
  if(!list.length){ el.innerHTML = '<div class="empty">조건에 맞는 접속 정보가 없습니다</div>'; return; }
  const none = '<span class="dev-muted">-</span>';
  el.innerHTML = `<div class="dev-wrap"><table class="dev-tbl acc-tbl">
    <colgroup><col style="width:17%"><col style="width:13%"><col style="width:9%"><col style="width:8%"><col style="width:17%"><col style="width:150px"><col><col style="width:62px"></colgroup>
    <thead><tr><th>구분</th><th>IP</th><th>포트</th><th>프로토콜</th><th>계정</th><th>비밀번호</th><th>메모</th><th class="act-h r">관리</th></tr></thead><tbody>
    ${list.map(a => `<tr class="clickable" onclick="openEditAccess('${a.id}')">
      <td class="dev-name" title="${esc(a.name)}">${esc(a.name)}</td>
      <td class="mono" title="${esc(a.ip||'')}">${a.ip ? esc(a.ip) : none}</td>
      <td title="${esc(a.port||'')}">${a.port ? esc(a.port) : none}</td>
      <td><span class="badge b-blue">${esc(a.protocol)}</span></td>
      <td class="mono" title="${esc(a.username||'')}">${a.username ? esc(a.username) : none}</td>
      <td onclick="event.stopPropagation()">${a.has_password ? `<span class="pw-cell" id="pw-${a.id}">••••••</span>
        <button class="btn btn-sm pw-btn" onclick="togglePw('${a.id}')" id="pwb-${a.id}">보기</button>
        <button class="btn btn-sm pw-btn" onclick="copyPw('${a.id}')">복사</button>` : none}</td>
      <td class="acc-memo">${a.memo ? esc(a.memo) : none}</td>
      <td class="dev-act" onclick="event.stopPropagation()">
        <button class="icon-btn edit" title="수정" onclick="openEditAccess('${a.id}')">${ICO_EDIT}</button>
        <button class="icon-btn del" title="삭제" onclick="deleteAccess('${a.id}')">${ICO_DEL}</button>
      </td></tr>`).join('')}
  </tbody></table></div>
  <div class="dev-foot">${list.length !== items.length ? `${list.length} / ${items.length}건 표시 · ` : `${items.length}건 · `}줄을 누르면 수정 · 비밀번호는 30초 뒤 자동으로 가려집니다</div>`;
}
async function _fetchPw(id){
  const r = await _apiSend('GET', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/accesses/${id}/password`);
  return r.password;
}
const _pwCache = {};
async function togglePw(id){
  const cell = $('pw-'+id), btn = $('pwb-'+id);
  if(!cell) return;
  if(cell.dataset.shown){
    cell.textContent = '••••••'; delete cell.dataset.shown; btn.textContent = '보기'; return;
  }
  try { if(_pwCache[id] === undefined) _pwCache[id] = await _fetchPw(id); }
  catch(e){ toast(e.message); return; }
  cell.textContent = _pwCache[id]; cell.dataset.shown = '1'; btn.textContent = '숨기기';
  clearTimeout(cell._t); cell._t = setTimeout(() => { if(cell.dataset.shown) togglePw(id); }, 30000);   // 30초 후 자동 숨김
}
async function copyPw(id){
  let pw;
  try { pw = _pwCache[id] !== undefined ? _pwCache[id] : await _fetchPw(id); }
  catch(e){ toast(e.message); return; }
  try {
    if(navigator.clipboard && window.isSecureContext) await navigator.clipboard.writeText(pw);
    else {   // http 접속 등 보안 컨텍스트가 아닐 때
      const ta = document.createElement('textarea');
      ta.value = pw; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove();
    }
    toast('비밀번호를 복사했습니다');
  } catch(e){ toast('복사 실패: 브라우저에서 클립보드 사용이 막혀 있습니다'); }
}
function openAddAccess(){
  $('acc-modal-title').textContent = '접속 정보 추가';
  $('a-id').value = '';
  ['a-name','a-ip','a-port','a-user','a-pass','a-memo'].forEach(id => $(id).value = '');
  $('a-proto').value = 'SSH';
  $('a-pass').placeholder = '';
  openModal('modal-add-access');
}
function openEditAccess(id){
  const a = _siteAccs.find(x => x.id === id);
  if(!a){ toast('접속 정보를 찾을 수 없습니다'); return; }
  $('acc-modal-title').textContent = '접속 정보 수정';
  $('a-id').value = a.id;
  $('a-name').value = a.name; $('a-ip').value = a.ip || ''; $('a-port').value = a.port || '';
  $('a-proto').value = a.protocol || 'SSH'; $('a-user').value = a.username || ''; $('a-memo').value = a.memo || '';
  $('a-pass').value = '';
  $('a-pass').placeholder = a.has_password ? '변경할 때만 입력 (비우면 기존 유지)' : '';
  openModal('modal-add-access');
}
async function saveAccess(){
  const name=$('a-name').value.trim();
  if(!name){toast('구분명을 입력해주세요');return}
  const id = $('a-id').value;
  const body = {name, ip:$('a-ip').value, port:$('a-port').value, protocol:$('a-proto').value,
                username:$('a-user').value, memo:$('a-memo').value};
  const pw = $('a-pass').value;
  if(!id || pw) body.password = pw;
  try {
    if(id) await _apiSend('PATCH', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/accesses/${id}`, body);
    else   await _apiSend('POST',  `/api/engineers/${ENG_ID}/sites/${currentSiteId}/accesses`, body);
  } catch(e){ toast(e.message); return; }
  if(id) delete _pwCache[id];
  closeModal('modal-add-access');
  $('a-pass').value = '';
  loadAccesses(); loadOverview(); toast(id ? '접속 정보 수정됨' : '접속 정보 추가됨');
}
async function deleteAccess(id){
  if(!confirm('접속 정보를 삭제하시겠습니까?'))return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/accesses/${id}`); }
  catch(e){ toast(e.message); return; }
  loadAccesses(); loadOverview(); toast('삭제됨');
}

// ── 사이트 파일 (구분: 점검표 / 구성도 / 기타) ──────────
let _siteReps = [], _repCat = '';
const REPORT_CATS = ['점검표', '구성도', '기타'];
const _repInline = n => /\.(png|jpe?g|gif|webp|pdf)$/i.test(n || '');   // 브라우저에서 바로 볼 수 있는 파일
function repSetCat(c){ _repCat = c; drawReports(); }
async function repSetCategory(id, cat){
  try { await _apiSend('PATCH', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/reports/${id}`, {category: cat}); }
  catch(e){ toast(e.message); return; }
  const r = _siteReps.find(x => x.id === id); if(r) r.category = cat;
  drawReports(); toast(`구분을 '${cat}'(으)로 바꿈`);
}
async function loadReports(){
  const sid = currentSiteId;
  const items=await api.get(`/api/engineers/${ENG_ID}/sites/${sid}/reports`);
  if(sid !== currentSiteId) return;
  _siteReps = items;
  _siteTabCnt('reports', items.length);
  drawReports();
}
function drawReports(){
  const el = $('report-table'), items = _siteReps, sid = currentSiteId;
  $('rep-cat-tabs').innerHTML = [['', `전체 ${items.length}`], ...REPORT_CATS.map(c => [c, `${c} ${items.filter(r => r.category === c).length}`])]
    .map(([c, label]) => `<button class="svh-tab ${c === _repCat ? 'active' : ''}" onclick="repSetCat('${c}')">${label}</button>`).join('');
  $('rep-upload-btn').textContent = `↑ ${_repCat || '점검표'} 올리기`;
  if(!items.length){ el.innerHTML = '<div class="empty">올린 파일이 없습니다. 점검표·구성도(이미지·PDF 등)를 올려 두세요</div>'; return; }
  const q = ($('rep-search').value || '').trim().toLowerCase();
  const list = items.filter(r => (!_repCat || r.category === _repCat) && (!q || (r.filename || '').toLowerCase().includes(q)));
  if(!list.length){ el.innerHTML = `<div class="empty">${_repCat && !q ? `${_repCat} 파일이 없습니다` : '조건에 맞는 파일이 없습니다'}</div>`; return; }
  const url = r => `/api/engineers/${ENG_ID}/sites/${sid}/reports/${r.id}/download`;
  el.innerHTML = `<div class="dev-wrap"><table class="dev-tbl">
    <colgroup><col><col style="width:100px"><col style="width:110px"><col style="width:80px"><col style="width:130px"></colgroup>
    <thead><tr><th>파일명</th><th>구분</th><th>올린 날</th><th>크기</th><th class="act-h r">관리</th></tr></thead><tbody>
    ${list.map(r => `<tr>
      <td class="dev-name" title="${esc(r.filename)}${_repInline(r.filename) ? ' — 눌러서 새 탭으로 보기' : ''}">${_repInline(r.filename)
        ? `<a href="${url(r)}?inline=true" target="_blank" rel="noopener">${esc(r.filename)}</a>` : esc(r.filename)}</td>
      <td><select class="rep-cat" onchange="repSetCategory('${r.id}', this.value)" title="구분 바꾸기">${REPORT_CATS.map(c => `<option ${c === r.category ? 'selected' : ''}>${c}</option>`).join('')}</select></td>
      <td>${esc(r.uploaded_at)}</td>
      <td>${esc(r.size)}</td>
      <td class="dev-act">
        <a href="/api/engineers/${ENG_ID}/sites/${sid}/reports/${r.id}/download" class="btn btn-sm" download>↓ 다운로드</a>
        <button class="icon-btn del" title="삭제" onclick="deleteReport('${r.id}')">${ICO_DEL}</button>
      </td></tr>`).join('')}
  </tbody></table></div>
  <div class="dev-foot">${list.length !== items.length ? `${list.length} / ${items.length}개 표시` : `${items.length}개`}</div>`;
}
async function uploadReport(event){
  const file=event.target.files[0]; if(!file)return;
  const fd=new FormData(); fd.append('file',file); fd.append('category', _repCat || '점검표');
  const r = await fetch(`/api/engineers/${ENG_ID}/sites/${currentSiteId}/reports`,{method:'POST',body:fd});
  event.target.value='';
  if(!r.ok){ let d=null; try { d = await r.json(); } catch(e){} toast((d && d.detail) || `올리지 못했습니다 (HTTP ${r.status})`); return; }
  loadReports(); loadOverview(); toast(`${_repCat || '점검표'} 파일을 올렸습니다`);
}
async function deleteReport(id){
  if(!confirm('파일을 삭제하시겠습니까?'))return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/reports/${id}`); }
  catch(e){ toast(e.message); loadReports(); return; }
  loadReports(); loadOverview(); toast('삭제됨');
}

// ── Notes ─────────────────────────────────
let _siteNotes = [];
async function loadNotes(){
  const sid = currentSiteId;
  const items=await api.get(`/api/engineers/${ENG_ID}/sites/${sid}/notes`);
  if(sid !== currentSiteId) return;
  _siteNotes = items;
  _siteTabCnt('notes', items.length);
  drawNotes();
}
function drawNotes(){
  const el = $('notes-list'), items = _siteNotes;
  if(!items.length){ el.innerHTML = '<div class="empty">특이사항이 없습니다</div>'; return; }
  const q = ($('note-search').value || '').trim().toLowerCase();
  const list = items.filter(n => !q || [n.title, n.body].some(v => (v || '').toLowerCase().includes(q)));
  if(!list.length){ el.innerHTML = '<div class="empty">조건에 맞는 특이사항이 없습니다</div>'; return; }
  el.innerHTML = `<div class="dev-wrap"><table class="dev-tbl note-tbl">
    <colgroup><col style="width:100px"><col style="width:24%"><col><col style="width:62px"></colgroup>
    <thead><tr><th>날짜</th><th>제목</th><th>내용</th><th class="act-h r">관리</th></tr></thead><tbody>
    ${list.map(n => `<tr class="clickable" onclick="openEditNote('${n.id}')">
      <td>${n.date ? esc(n.date) : '<span class="dev-muted">-</span>'}</td>
      <td class="dev-name note-wrap">${esc(n.title || '(제목 없음)')}</td>
      <td class="note-wrap">${esc(n.body)}</td>
      <td class="dev-act" onclick="event.stopPropagation()">
        <button class="icon-btn edit" title="수정" onclick="openEditNote('${n.id}')">${ICO_EDIT}</button>
        <button class="icon-btn del" title="삭제" onclick="deleteNote('${n.id}')">${ICO_DEL}</button>
      </td></tr>`).join('')}
  </tbody></table></div>
  <div class="dev-foot">${list.length !== items.length ? `${list.length} / ${items.length}건 표시 · ` : `${items.length}건 · `}줄을 누르면 수정</div>`;
}
function openAddNote(){
  $('note-modal-title').textContent = '특이사항 추가';
  $('n-id').value = ''; $('n-title').value = ''; $('n-body').value = '';
  $('n-date').value = _ymd(new Date());
  openModal('modal-add-note');
}
function openEditNote(id){
  const n = _siteNotes.find(x => x.id === id);
  if(!n){ toast('특이사항을 찾을 수 없습니다'); return; }
  $('note-modal-title').textContent = '특이사항 수정';
  $('n-id').value = n.id; $('n-date').value = n.date || ''; $('n-title').value = n.title || ''; $('n-body').value = n.body || '';
  openModal('modal-add-note');
}
async function saveNote(){
  const body=$('n-body').value.trim(); if(!body){toast('내용을 입력해주세요');return}
  const id = $('n-id').value;
  const data = {date:$('n-date').value, title:$('n-title').value, body};
  try {
    if(id) await _apiSend('PATCH', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/notes/${id}`, data);
    else   await _apiSend('POST',  `/api/engineers/${ENG_ID}/sites/${currentSiteId}/notes`, data);
  } catch(e){ toast(e.message); return; }
  closeModal('modal-add-note');
  loadNotes(); loadOverview(); toast(id ? '특이사항 수정됨' : '특이사항 추가됨');
}
async function deleteNote(id){
  if(!confirm('특이사항을 삭제하시겠습니까?'))return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/notes/${id}`); }
  catch(e){ toast(e.message); loadNotes(); return; }
  loadNotes(); loadOverview(); toast('삭제됨');
}

