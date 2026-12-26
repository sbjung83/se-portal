// SE Portal 화면 스크립트 — 점검·기술지원·장애처리 공통 입력 창
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── 일정 공통 입력 창 (점검 · 기술지원 · 장애처리) ─────────
// 구분 체크박스에 '점검'이 있으면 점검 일정으로, 없으면 기술지원으로 저장된다 (routers/entries.py)
// '장애처리'를 체크하면 "장애처리 보고서" 탭이 생기고 장애 기록(Incident)이 함께 저장된다. 장애처리만 체크하면 장애 기록만 만든다.
const ENTRY_PLAN_IDS = ['wp-prerequisites', 'wp-verification', 'wp-rollback'];
const ENTRY_SITE_MANUAL = '__manual__';   // 사이트 칸의 "직접 입력" — 등록되지 않은 고객사·다른 엔지니어의 사이트 (점검이면 동행 점검: 주 담당 필수)
// 동행 점검: 점검 + 직접 입력이면 주 담당 칸(#wp-lead)을 보인다 (서버 Entry.lead)
function _entryLeadShow(){
  const on = $('wp-site').value === ENTRY_SITE_MANUAL && _entryTypes().includes('점검');
  const pc = $('wp-percall').checked;           // 퍼콜이면 주 담당 없이도 저장 (사이트 없는 단발 점검)
  $('wp-lead-row').style.display = on ? '' : 'none';
  $('wp-lead-req').style.display = pc ? 'none' : '';
  $('wp-lead-hint').textContent = pc ? ' · 퍼콜은 비워 두면 됩니다 (다른 엔지니어 사이트면 적기)' : ' · 다른 엔지니어 사이트 — 작업자에 담당자가 있으면 동행, 없으면 대신';
}
function entrySiteChanged(){
  const manual = $('wp-site').value === ENTRY_SITE_MANUAL;
  $('wp-site-manual').style.display = manual ? '' : 'none';
  if(manual && !$('wp-site-manual').value) $('wp-site-manual').focus();
  _entryLeadShow();
  _entryLoadDevs(manual ? '' : $('wp-site').value);
  // 새 점검: 사이트의 점검 계약이 한 주기뿐이면 점검 유형 기본값을 그 주기로 (월간·분기는 따로 판정 — inspection.py)
  const cy = _entryCycles();
  if(!$('wp-id').value && cy.length === 1) $('wp-sched-type').value = cy[0];
  entryCycleHint();
}
let _entrySites = [];
const _entryCycles = () => ((_entrySites.find(x => x.id === $('wp-site').value) || {}).check_cycles) || [];
// 점검 유형이 사이트의 점검 계약 주기와 다르면 안내 (월간 점검은 월간 계약, 분기 점검은 분기 계약의 이행으로만 셈)
function entryCycleHint(){
  const cy = _entryCycles(), t = $('wp-sched-type').value;
  $('wp-sched-hint').textContent = cy.length && t !== '특별' && !cy.includes(t) ? ` · 이 사이트 점검 계약은 ${cy.join('·')}` : '';
}
// 대상 장비: 고른 사이트의 장비를 눌러서 고른다 (장비별 이력 — routers/sites.py device_history)
let _entryDevs = [], _entryDevSel = new Set(), _entryDevSite = '';
async function _entryLoadDevs(siteId, keep){
  if(!keep) _entryDevSel = new Set();
  _entryDevSite = siteId; _entryDevs = [];
  $('wp-dev-q').value = '';
  if(siteId){
    try { _entryDevs = await api.get(`/api/engineers/${ENG_ID}/sites/${siteId}/devices`); } catch(e){ _entryDevs = []; }
    if(_entryDevSite !== siteId) return;            // 그 사이 다른 사이트를 골랐으면 버림
    _entryDevs.sort((a, b) => (a.name || '').localeCompare(b.name || '', 'ko', {numeric: true}));
  }
  $('wp-dev-row').style.display = _entryDevs.length ? '' : 'none';
  $('wp-dev-pop').style.display = 'none';
  _entryDrawDevs();
}
function _entryDrawDevs(){
  const sel = _entryDevs.filter(d => _entryDevSel.has(d.id));
  $('wp-devs').innerHTML = sel.length ? sel.map(d => `<span class="en-devchip" title="${esc([d.model, d.serial_no && 'S/N ' + d.serial_no, d.os].filter(Boolean).join(' · '))}">${esc(d.name)}<button type="button" title="빼기" onclick="entryDevToggle('${d.id}')">×</button></span>`).join('')
    : '<span class="en-devnone">선택 안 함</span>';
  // 고른 장비의 지원(워런티·백계약·자체 유지보수) — 장애 때 누구에게 연락할지 바로 보이게 (support.py)
  $('wp-dev-sup').style.display = sel.length ? '' : 'none';
  $('wp-dev-sup').innerHTML = sel.map(d => { const sp = d.support;
    if(!sp) return `<div class="en-sup-row"><b>${esc(d.name)}</b><span class="badge b-gray">지원 없음</span><span class="en-sup-t">지원 계약·워런티 정보가 없습니다</span></div>`;
    const n = sp.days, end = n === null || n === undefined ? '' : n < 0 ? `<span class="badge b-red">만료 ${-n}일</span>` : n <= 90 ? `<span class="badge ${n <= 30 ? 'b-red' : 'b-amber'}">D-${n}</span>` : '';
    const info = [sp.vendor, sp.contract_no && '#' + sp.contract_no, sp.sla, sp.end && '~' + sp.end].filter(Boolean).join(' · ');
    return `<div class="en-sup-row" title="${esc(_supTip(sp))}"><b>${esc(d.name)}</b><span class="badge ${SUP_CLS[sp.kind] || 'b-gray'}">${esc(sp.kind)}</span>${end}<span class="en-sup-t">${esc(info || (sp.source === 'device' ? '장비의 워런티 만료일' : ''))}</span></div>`; }).join('');
  $('wp-dev-btn').textContent = `+ 장비 선택 (${_entryDevs.length}대 중)`;
  $('wp-dev-cnt').textContent = sel.length ? `${sel.length}대 선택` : '';
  if($('wp-dev-pop').style.display !== 'none') _entryDrawPop();
}
function _entryDrawPop(){
  const q = $('wp-dev-q').value.trim().toLowerCase();
  const list = _entryDevs.filter(d => !q || [d.name, d.model, d.serial_no, d.os].some(v => (v || '').toLowerCase().includes(q)));
  const groups = {};
  list.forEach(d => (groups[d.dev_type || '기타'] = groups[d.dev_type || '기타'] || []).push(d));
  const keys = Object.keys(groups).sort((a, b) => _devTypeIdx(a) - _devTypeIdx(b) || a.localeCompare(b, 'ko'));
  $('wp-dev-list').innerHTML = keys.length ? keys.map(k => `<div class="en-devgrp">${esc(k)} <span>${groups[k].length}</span></div>`
    + groups[k].map(d => `<label class="en-devitem${_entryDevSel.has(d.id) ? ' on' : ''}"><input type="checkbox" ${_entryDevSel.has(d.id) ? 'checked' : ''} onchange="entryDevToggle('${d.id}')">
        <b>${esc(d.name)}</b><span class="en-devmeta">${esc([d.model, d.serial_no].filter(Boolean).join(' · '))}</span>${d.support ? `<span class="en-devmeta" style="margin-left:auto;flex-shrink:0">${esc(_supShort(d.support.kind))} ~${esc((d.support.end || '').slice(2))}</span>` : ''}</label>`).join('')).join('')
    : '<div class="en-devnone" style="padding:14px">찾는 장비가 없습니다</div>';
}
function entryDevPop(open){
  const pop = $('wp-dev-pop');
  const on = open === undefined ? pop.style.display === 'none' : open;
  pop.style.display = on ? '' : 'none';
  if(on){ $('wp-dev-q').value = ''; _entryDrawPop(); setTimeout(() => $('wp-dev-q').focus(), 0); }
}
function entryDevClear(){ _entryDevSel = new Set(); _entryDrawDevs(); }
document.addEventListener('mousedown', e => {      // 목록 밖을 누르면 접음
  const pop = $('wp-dev-pop');
  if(pop && pop.style.display !== 'none' && !$('wp-devbox').contains(e.target)) pop.style.display = 'none';
});
function entryDevToggle(id){ _entryDevSel.has(id) ? _entryDevSel.delete(id) : _entryDevSel.add(id); _entryDrawDevs(); }
function _entryTypes(){ return [...document.querySelectorAll('#wp-types input:checked')].filter(c => c.value && c.id !== 'wp-percall' && c.id !== 'wp-night').map(c => c.value); }
// 야간·휴일 지원 (결재 문서 '야간·휴일 지원' 보고서, routers/nightwork.py): 체크하면 지원 시간 칸,
// 체크 안 했는데 날짜가 주말·공휴일이거나 시작 시각이 18시 이후·6시 전이면 옆에 알려 준다(공휴일 목록은 서버 holidays_kr)
const _holidays = {};
async function _holidayName(day){
  const y = (day || '').slice(0, 4); if(!y) return '';
  if(!_holidays[y]) _holidays[y] = _apiSend('GET', `/api/engineers/${ENG_ID}/nightwork/holidays?year=${y}`).catch(() => ({}));
  return (await _holidays[y])[day] || '';
}
const _nightH = (a, b) => { if(!a || !b) return null; let m = (+b.slice(0, 2) * 60 + +b.slice(3)) - (+a.slice(0, 2) * 60 + +a.slice(3)); if(m <= 0) m += 1440; return Math.round(m / 60 * 100) / 100; };
function entryNightHours(){ const h = _nightH($('wp-night-from').value, $('wp-night-to').value); $('wp-night-h').textContent = h === null ? '' : `총 ${h}시간`; }
async function entryNightShow(){
  const on = $('wp-night').checked, day = $('wp-day').value, t = $('wp-time').value;
  $('wp-night-row').style.display = on ? '' : 'none';
  if(on && !$('wp-night-from').value && t) $('wp-night-from').value = t;
  // 장애처리면 끝 = 복구 일시 (발생부터 24시간 안일 때만, 서버 nightwork.fill_times 와 같은 규칙) — 끝은 짐작해 넣지 않음
  const occ = $('inc-occurred').value, rec = $('inc-recovered').value;
  if(on && !$('wp-night-to').value && _entryTypes().includes('장애처리') && occ && rec && occ.slice(11, 16) === $('wp-night-from').value){
    const gap = (new Date(rec) - new Date(occ)) / 3600000;
    if(gap > 0 && gap <= 24) $('wp-night-to').value = rec.slice(11, 16);
  }
  entryNightHours();
  let why = '';
  if(day){
    const hn = await _holidayName(day), wd = new Date(day + 'T00:00').getDay();
    why = hn ? `공휴일(${hn})` : wd === 0 ? '일요일' : wd === 6 ? '토요일' : (t && (t >= '18:00' || t < '06:00')) ? `야간 ${t} 시작` : '';
  }
  const sug = $('wp-night-sug');
  sug.textContent = !on && why ? ` · ${why} — 야간·휴일 지원이면 '야간·휴일'을 체크` : '';
  sug.style.display = sug.textContent ? '' : 'none';
}
let _entryTab = '';          // 펼쳐 놓은 탭 ('' = 접힘 | plan | report | docs)
let _entryHadInc = false;    // 직전에 '장애처리'가 체크되어 있었는지
let _entryIncId = '';        // 열 때 이미 저장되어 있던 장애처리 보고서 id
let _entryHasPlan = false;
let _entryPlanMode = '';     // 세부 작업계획 작성 방식: '' = 칸에 직접 입력 | 'doc' = 정리한 문서 첨부 (27-issuedocs.js 의 MOP 문서)
let _entryOccAuto = true;    // 발생 일시를 위의 날짜·시간에 맞춰 따라가게 할지 (직접 고치면 멈춤)
const ENTRY_INC_IDS = ['inc-title', 'inc-device', 'inc-recovered', 'inc-symptom', 'inc-cause', 'inc-action', 'inc-prevention'];
function entryTypesChanged(){
  const types = _entryTypes();
  const isCheck = types.includes('점검'), hasInc = types.includes('장애처리'), incOnly = hasInc && types.length === 1;
  const kind = isCheck ? '점검' : incOnly ? '장애' : hasInc && !types.some(t => t !== '장애처리' && t !== '기술지원') ? '기술지원 · 장애' : '기술지원';
  $('wp-modal-title').textContent = `${kind} ${$('wp-id').value ? '수정' : '등록'}`;
  $('wp-title').placeholder = incOnly ? '예: DB 서버 디스크 장애로 서비스 지연' : isCheck ? '예: 11월 정기점검 (PM)' : '예: vCenter 통합 작업';
  $('wp-site-req').style.display = isCheck ? '' : 'none';
  _entryLeadShow();
  // 숨기는 칸은 display:none — 남은 칸이 줄을 채운다(grid-auto)
  $('wp-sched-type-row').style.display = isCheck ? '' : 'none';
  // 장애처리만 하는 건은 장애 기록 1건만 남으므로 일정 쪽 칸(결재자·메모·세부 작업계획)과 따로 받던 발생 일시는 감춘다
  $('wp-reviewer-row').style.display = incOnly ? 'none' : '';
  $('wp-purpose-row').style.display = incOnly ? 'none' : '';
  $('inc-title-row').style.display = incOnly ? 'none' : '';
  $('inc-occ-row').style.display = incOnly ? 'none' : '';
  $('wp-day-lbl').textContent = incOnly ? '발생 날짜' : '날짜';
  $('wp-end-wrap').style.display = $('wp-end-hint').style.display = incOnly ? 'none' : '';   // 여러 날 일정의 마지막 날 (장애만은 발생 일시라 없음)
  $('wp-time-lbl').textContent = incOnly ? '발생 시간' : '시간';
  _entryStatusOpts(hasInc);
  $('wp-status-hint').textContent = hasInc && !incOnly ? '장애 처리 상태 — 완료하면 일정도 완료' : '';
  $('wp-inc-excel').style.display = _entryIncId && hasInc ? '' : 'none';
  $('wp-tab-plan').style.display = incOnly ? 'none' : '';
  $('wp-tab-report').style.display = hasInc ? '' : 'none';
  $('wp-excel').style.display = $('wp-id').value && _entryHasPlan && !incOnly ? '' : 'none';
  $('wp-tab-hint').textContent = hasInc ? (incOnly ? '장애처리만 하는 건은 보고서만 작성합니다' : '탭을 눌러 펼치고, 한 번 더 누르면 접습니다')
    : '영향도 · 사전 준비 · 상세 절차(MOP) · 확인사항 · 비상 계획 — 필요할 때만 작성';
  if(hasInc && !_entryHadInc){ entrySyncOccurred(); entryTab('report', true); }     // 방금 체크함 → 보고서 탭을 연다
  else if(!hasInc && _entryTab === 'report') entryTab('', true);
  else if(incOnly && _entryTab === 'plan') entryTab('report', true);
  _entryHadInc = hasInc;
}
// 상태는 하나: 장애처리를 체크하면 접수/처리중/완료(일정은 완료일 때만 완료), 아니면 예정/완료
function _entryStatusOpts(hasInc){
  const sel = $('wp-status');
  if(sel.dataset.mode === String(hasInc)) return;
  const cur = sel.value;
  sel.innerHTML = (hasInc ? ['접수', '처리중', '완료'] : ['예정', '완료']).map(o => `<option>${o}</option>`).join('');
  sel.value = cur === '완료' ? '완료' : hasInc ? '접수' : '예정';
  sel.dataset.mode = String(hasInc);
}
// 탭을 누르면 펼치고, 펼쳐진 탭을 다시 누르면 접는다
function entryTab(name, force){
  _entryTab = (!force && _entryTab === name) ? '' : name;
  $('wp-pane-plan').style.display = _entryTab === 'plan' ? '' : 'none';
  $('wp-pane-report').style.display = _entryTab === 'report' ? '' : 'none';
  $('wp-pane-docs').style.display = _entryTab === 'docs' ? '' : 'none';
  $('wp-tab-plan').classList.toggle('active', _entryTab === 'plan');
  $('wp-tab-report').classList.toggle('active', _entryTab === 'report');
  $('wp-tab-docs').classList.toggle('active', _entryTab === 'docs');
  $('wp-plan').classList.toggle('open', !!_entryTab);
  if(_entryTab === 'plan') document.querySelectorAll('#wp-mop textarea, #wp-pane-plan textarea.ta-grow').forEach(mopGrow);
  _entryMarkTabs();
}
// 세부 작업계획 작성 방식 — 바꿔도 다른 쪽 내용은 지우지 않고 숨겨 둔다(직접 입력 칸 내용·올린 문서 모두 남음)
function entryPlanMode(mode){
  _entryPlanMode = mode === 'doc' ? 'doc' : '';
  const doc = _entryPlanMode === 'doc';
  document.querySelectorAll('#wp-plan-mode .svh-tab').forEach(b => b.classList.toggle('active', b.dataset.mode === _entryPlanMode));
  $('wp-plan-direct').style.display = doc ? 'none' : '';
  $('wp-plan-doc').style.display = doc ? '' : 'none';
  $('wp-plan-mode-hint').textContent = doc ? '정리해 둔 작업계획서(워드·PDF·한글 등)를 MOP 로 씁니다 — 직접 입력한 내용은 지우지 않고 숨겨 둡니다'
    : '사전 준비 · 상세 절차(MOP) · 확인사항 · 비상 계획을 칸에 직접 적습니다';
  if(!doc && _entryTab === 'plan') document.querySelectorAll('#wp-mop textarea, #wp-pane-plan textarea.ta-grow').forEach(mopGrow);
  _mopDocsDraw();
}
// 내용이 적힌 탭에 점을 찍어 준다
function _entryMarkTabs(){
  const direct = ENTRY_PLAN_IDS.some(id => $(id).value.trim()) || !!mopGet('wp-mop');
  const plan = (_entryPlanMode === 'doc' ? (_mopDocs.length + _mopPending.length) > 0 : direct) || $('wp-impact').value !== '없음';
  const rep = ['inc-device', 'inc-symptom', 'inc-cause', 'inc-action', 'inc-prevention'].some(id => $(id).value.trim()) || incGetParts().length > 0;
  $('wp-tab-plan').classList.toggle('filled', plan);
  $('wp-tab-report').classList.toggle('filled', rep);
}
// 사용 파트 표 (장애처리 보고서)
const INC_PART_F = ['name', 'part_no', 'qty', 'old_sn', 'new_sn', 'note'];
function _incPartRow(p = {}){
  const t = (f, ph) => `<td><input type="text" class="ip-${f}" value="${esc(p[f] || '')}" placeholder="${ph}" oninput="_entryMarkTabs()"></td>`;
  return `<tr><td class="c ip-no"></td>${t('name', '예: 600GB SAS HDD')}${t('part_no', '예: 00YK013')}
    <td><input type="number" class="ip-qty" min="1" step="1" value="${p.qty || 1}"></td>
    ${t('old_sn', '')}${t('new_sn', '')}${t('note', '예: Slot 3, RMA 번호')}
    <td class="c"><button type="button" class="icon-btn del" title="이 줄 삭제" onclick="incDelPart(this)">${ICO_DEL}</button></td></tr>`;
}
function _incPartsNo(){ [...$('inc-parts').children].forEach((tr, n) => tr.querySelector('.ip-no').textContent = n + 1); }
function incSetParts(list){
  $('inc-parts').innerHTML = (list && list.length ? list : [{}]).map(_incPartRow).join('');
  _incPartsNo();
}
function incAddPart(){
  if($('inc-parts').children.length >= 50){ toast('파트는 50줄까지 넣을 수 있습니다'); return; }
  $('inc-parts').insertAdjacentHTML('beforeend', _incPartRow());
  _incPartsNo();
  $('inc-parts').lastElementChild.querySelector('.ip-name').focus();
}
function incDelPart(btn){
  btn.closest('tr').remove();
  if(!$('inc-parts').children.length) incSetParts([]);
  _incPartsNo(); _entryMarkTabs();
}
function incGetParts(){
  return [...$('inc-parts').children].map(tr => {
    const p = {}; INC_PART_F.forEach(f => p[f] = tr.querySelector('.ip-' + f).value.trim());
    p.qty = Math.max(parseInt(p.qty, 10) || 1, 1);
    return p;
  }).filter(p => p.name || p.part_no || p.old_sn || p.new_sn);
}
function entrySyncOccurred(){
  if(!_entryOccAuto) return;
  const d = $('wp-day').value, t = $('wp-time').value;
  $('inc-occurred').value = d && t ? `${d}T${t}` : '';
}
function openAddWorkPlan(){ return openEntry(null, ['기술지원']); }
function openEditWorkPlan(p){ return openEntry(typeof p === 'string' ? p : p && p.id); }

async function openEntry(id, types = ['기술지원'], tab, preset){
  const newInc = !id && types.includes('장애처리');      // 장애 등록: 지금 시각·본인 이름을 기본값으로
  const now = new Date();
  let e = { id:'', types, title:'', day:_ymd(now), time: newInc ? `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}` : '',
            site_id:'', site_name:'', sched_type:'월간', status:'예정',
            memo:'', worker: ENG_NAME || '', reviewer:'', impact:'', prerequisites:'', mop_content:'', verification:'', rollback_plan:'', plan_mode:'', has_plan:false };
  let sites = [];
  try {
    sites = await api.get(`/api/engineers/${ENG_ID}/sites`);
    if(id) e = await _apiSend('GET', `/api/engineers/${ENG_ID}/entries/${id}`);
  } catch(err) { toast(id ? '일정을 찾을 수 없습니다' : '사이트 목록을 불러오지 못했습니다'); if(id) return; }
  if(!id && preset) Object.assign(e, preset);       // 새 입력의 기본값 (사이트 관리 '점검 이행'의 빈 칸 → 사이트·유형·날짜)
  _entrySites = sites;

  $('wp-modal-title').textContent = id ? '일정 수정' : '일정 등록';
  $('wp-id').value = e.id || '';
  document.querySelectorAll('#wp-types input').forEach(c => c.checked = e.types.includes(c.value));
  const manualName = e.site_id ? '' : (e.site_name || '');
  $('wp-site').innerHTML = '<option value="">— 선택 —</option>'
    + _liveSites(sites, e.site_id).map(x => `<option value="${esc(x.id)}" ${x.id === e.site_id ? 'selected' : ''}>${esc(x.name)}</option>`).join('')
    + `<option value="${ENTRY_SITE_MANUAL}" ${manualName ? 'selected' : ''}>✎ 직접 입력 (목록에 없는 사이트)</option>`;
  $('wp-site-manual').value = manualName;
  $('wp-site-manual').style.display = manualName ? '' : 'none';
  $('wp-lead').value = e.lead || '';
  $('wp-percall').checked = !!e.percall;
  $('wp-night').checked = !!e.night; $('wp-night-from').value = e.night_from || ''; $('wp-night-to').value = e.night_to || '';
  _entryDevSel = new Set(e.device_ids || []);
  _entryLoadDevs(e.site_id || '', true);
  $('wp-title').value = e.title;
  $('wp-review-note').style.display = e.need_review ? '' : 'none';
  $('wp-day').value = e.day; $('wp-time').value = e.time || ''; $('wp-end').value = e.end_date || '';
  $('wp-sched-type').value = e.sched_type || '월간';
  entryCycleHint();
  $('wp-worker').value = e.worker || ''; $('wp-reviewer').value = e.reviewer || '';
  $('wp-purpose').value = e.memo || '';
  $('wp-impact').value = e.impact || '없음';
  if($('wp-impact').selectedIndex < 0) $('wp-impact').value = '없음';
  $('wp-prerequisites').value = e.prerequisites || '';
  mopSet('wp-mop', e.mop_content || '');
  $('wp-verification').value = e.verification || '';
  $('wp-rollback').value = e.rollback_plan || '';
  // 장애처리 보고서
  const hasInc = e.types.includes('장애처리');
  _entryIncId = e.inc_id || '';
  $('inc-title').value = e.inc_title && e.inc_title !== e.title ? e.inc_title : '';
  $('inc-device').value = e.inc_device || '';
  $('inc-severity').value = e.inc_severity || '보통';
  $('wp-status').dataset.mode = ''; _entryStatusOpts(hasInc);
  $('wp-status').value = hasInc ? (e.inc_status || '접수') : (e.status || '예정');
  $('inc-occurred').value = e.inc_occurred_at || ''; $('inc-recovered').value = e.inc_recovered_at || '';
  ['symptom', 'cause', 'action', 'prevention'].forEach(f => $('inc-' + f).value = e[f] || '');
  incSetParts(e.inc_parts || []);
  _entryOccAuto = !e.inc_occurred_at || e.inc_occurred_at === `${e.day}T${e.time}`;
  _entryHasPlan = !!e.has_plan;
  _entryHadInc = hasInc;
  entrySyncOccurred();
  // 탭: 장애 쪽에서 열었으면 보고서, 아니면 내용이 있는 탭만 펼쳐서 보여 준다
  const planFilled = !!(e.plan_mode === 'doc' || e.prerequisites || e.mop_content || e.verification || e.rollback_plan || (e.impact && e.impact !== '없음'));
  _entryTab = '';
  _mopDocs = []; _mopPending = [];
  entryPlanMode(e.plan_mode);
  entryTypesChanged();
  entryNightShow();
  entryTab(tab === 'docs' ? 'docs' : tab === 'plan' ? 'plan' : hasInc && (tab === 'report' || !planFilled) ? 'report' : planFilled ? 'plan' : '', true);
  entryDocsLoad();
  mopDocsLoad();
  openModal('modal-add-workplan');
}

function _entryPayload(){
  const manual = $('wp-site').value === ENTRY_SITE_MANUAL;
  const types = _entryTypes(), hasInc = types.includes('장애처리'), incOnly = hasInc && types.length === 1, st = $('wp-status').value;
  return {
    types: _entryTypes(), title: $('wp-title').value.trim(), day: $('wp-day').value, time: $('wp-time').value,
    end_date: $('wp-end').value > $('wp-day').value ? $('wp-end').value : '',
    site_id: manual ? '' : $('wp-site').value, site_name: manual ? $('wp-site-manual').value.trim() : '',
    lead: manual && types.includes('점검') ? $('wp-lead').value.trim() : '',
    percall: $('wp-percall').checked,
    night: $('wp-night').checked, night_from: $('wp-night-from').value, night_to: $('wp-night-to').value,
    sched_type: $('wp-sched-type').value, status: hasInc ? (st === '완료' ? '완료' : '예정') : st, memo: $('wp-purpose').value,
    worker: $('wp-worker').value.trim(), reviewer: $('wp-reviewer').value.trim(),
    impact: $('wp-impact').value, prerequisites: $('wp-prerequisites').value, mop_content: mopGet('wp-mop'),
    verification: $('wp-verification').value, rollback_plan: $('wp-rollback').value, plan_mode: _entryPlanMode,
    inc_title: $('inc-title').value.trim(), inc_device: $('inc-device').value.trim(),
    inc_severity: $('inc-severity').value, inc_status: hasInc ? st : '접수',
    inc_occurred_at: incOnly ? '' : $('inc-occurred').value, inc_recovered_at: $('inc-recovered').value,     // 장애만이면 발생 = 위의 날짜·시간
    symptom: $('inc-symptom').value, cause: $('inc-cause').value, action: $('inc-action').value, prevention: $('inc-prevention').value,
    inc_parts: incGetParts(),
    device_ids: manual ? [] : [..._entryDevSel],
  };
}

// 저장하고 {id, kind} 를 돌려준다. 실패하면 null (입력 내용은 그대로 둠)
async function _entrySave(){
  const body = _entryPayload();
  if(!body.types.length){ toast('구분을 하나 이상 골라주세요'); return null; }
  if(!body.title){ toast('제목을 입력해주세요'); return null; }
  if(!body.day){ toast('날짜를 입력해주세요'); return null; }
  if(body.types.includes('점검') && !body.site_id && !(body.site_name && (body.lead || body.percall))){
    toast(body.site_name ? '다른 엔지니어 사이트면 주 담당 이름을, 퍼콜이면 \'퍼콜\'을 체크해주세요' : '점검은 사이트를 골라주세요 (목록에 없으면 ✎ 직접 입력)');
    if(body.site_name) $('wp-lead').focus();
    return null;
  }
  if(body.types.includes('장애처리')){
    const occ = body.inc_occurred_at || (body.day + (body.time ? 'T' + body.time : ''));
    if(body.inc_recovered_at && body.inc_recovered_at < occ){ entryTab('report', true); toast('복구 일시가 발생 일시보다 빠릅니다'); return null; }
    // 장애처리만 남기면 서버가 일정 쪽 칸(메모·세부 작업계획)을 비운다 — 적어 둔 내용이 있으면 먼저 묻는다
    const lost = body.types.length > 1 ? [] : [[body.memo, '점검 메모·작업 내용'],
      [[body.prerequisites, body.mop_content, body.verification, body.rollback_plan].join(''), '세부 작업계획']].filter(x => (x[0] || '').trim()).map(x => x[1]);
    if(lost.length && !confirm(`구분을 '장애처리'만으로 저장하면 적어 둔 ${lost.join('과 ')}이(가) 지워집니다. 계속할까요?`)) return null;
  } else if(_entryIncId && !confirm('장애처리 체크를 풀고 저장하면 작성해 둔 장애처리 보고서가 지워집니다. 계속할까요?')) return null;
  const id = $('wp-id').value;
  try {
    return await _apiSend(id ? 'PUT' : 'POST', `/api/engineers/${ENG_ID}/entries${id ? '/' + id : ''}`, body);
  } catch(e) { toast('저장 실패: ' + e.message); return null; }
}

async function _entryRefresh(){
  await loadSchedWorkPlans(true);
  if($('page-schedule-mgmt').classList.contains('active')) renderSchedMgmt();
  if($('page-work-plan').classList.contains('active')) renderWorkPlans();
  if($('page-incidents').classList.contains('active')) renderIncidents();
  else _allIncidents = [];                       // 다음에 열 때 다시 읽는다
  if($('page-weekly-report').classList.contains('active')) renderWeeklyReport();
  _refreshSvcHistory();
}

async function saveEntry(){
  const wasNew = !$('wp-id').value;
  const btn = $('wp-save'); btn.disabled = true;
  const r = await _entrySave();
  if(r) await mopDocsUploadPending(r.id);      // 새 입력에 미리 골라 둔 작업계획 문서 — 저장해서 id 가 생긴 뒤 올린다
  btn.disabled = false;
  if(!r) return;
  closeModal('modal-add-workplan');
  await _entryRefresh();
  toast(`${{schedule:'점검', workplan:'기술지원', incident:'장애처리'}[r.kind]}${r.inc_id && r.kind !== 'incident' ? ' + 장애처리 보고서' : ''} ${wasNew ? '등록됨' : '수정됨'}`);
}

// 창에 적힌 내용을 먼저 저장한 뒤 작업계획서 엑셀을 내려받는다
async function downloadEntryExcel(){
  const r = await _entrySave();
  if(!r) return;
  $('wp-id').value = r.id; _entryIncId = r.inc_id || '';
  await mopDocsUploadPending(r.id); mopDocsLoad();
  _entryRefresh();
  window.location.href = `/api/engineers/${ENG_ID}/workplans/${r.id}/download`;
}

// 창에 적힌 내용을 먼저 저장한 뒤 장애처리 보고서 엑셀을 내려받는다
async function downloadEntryIncReport(){
  const r = await _entrySave();
  if(!r) return;
  $('wp-id').value = r.id; _entryIncId = r.inc_id || '';
  entryTypesChanged(); _entryRefresh();
  if(_entryIncId) downloadIncidentReport(_entryIncId);
}

async function deleteWorkPlan(id) {
  const p = _allWorkPlans.find(x => x.id === id);
  const more = _incByEntry[id] ? '\n함께 등록된 장애 기록은 장애처리에 그대로 남습니다.' : await idocDelWarn(id);      // 장애가 남으면 문서도 그쪽에 남음
  if(!confirm(`${p ? `"${p.site ? p.site + ' - ' : ''}${p.title}" ` : ''}기술지원을 삭제하시겠습니까?${more}`)) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/workplans/${id}`); }
  catch(e){ toast('삭제 실패: ' + e.message); return; }
  renderWorkPlans(); _refreshSvcHistory(); _refreshDash(); toast('삭제됨');
}

function downloadWorkPlanExcel(id) {
  // 백엔드 다운로드 엔드포인트로 리디렉션
  window.location.href = `/api/engineers/${ENG_ID}/workplans/${id}/download`;
}

// ── 서비스 지원 공통 ─────────────────────────
function esc(v){
  return String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
// onclick="fn(${jsq(값)})" 처럼 HTML 속성 안 JS 인자로 넣을 글자 — 따옴표까지 붙여 준다.
// esc 만 쓰면 브라우저가 &#39; 를 ' 로 되돌린 뒤 JS 를 실행해, 파일 이름·장비 유형 같은 사용자 글자의 ' 가
// 문자열을 끝내고 스크립트가 실행됐음(예: x');alert(1);(' ). JSON 으로 JS 문자열을 만든 뒤 HTML 로 한 번 더 감싼다.
function jsq(v){ return esc(JSON.stringify(String(v ?? ''))); }
function fmtDT(v){ return v ? String(v).replace('T', ' ') : '-'; }
function fmtDuration(min){
  if(min === null || min === undefined) return '';
  const d = Math.floor(min / 1440), h = Math.floor(min % 1440 / 60), m = min % 60;
  return [d ? `${d}일` : '', h ? `${h}시간` : '', (m || (!d && !h)) ? `${m}분` : ''].filter(Boolean).join(' ');
}
function _refreshSvcHistory(){
  if($('page-service-history').classList.contains('active')) renderServiceHistory();
  _refreshDash();
}

