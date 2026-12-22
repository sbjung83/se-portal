// SE Portal 화면 스크립트 — 프로젝트 관리 (목록·상세·태스크·제출자료)
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── PROJECTS ─────────────────────────────────
let _currentProjectId = null;
let _projs = [], _projTab = '', _projYearAll = false;   // _projYearAll: 대시보드 '확인할 것'에서 넘어오면 전체 연도로
const PROJ_ST_CLS = {'진행 대기':'b-gray', '진행 중':'b-blue', '보류':'b-amber', '완료':'b-green'};
const TASK_ST_CLS = {'대기':'b-gray', '진행중':'b-blue', '완료':'b-done'};
const TASK_ST_NEXT = {'대기':'진행중', '진행중':'완료', '완료':'대기'};
const _projBase = () => `/api/engineers/${ENG_ID}/projects`;

function _addDays(day, n){ const [y,m,d] = day.split('-').map(Number); return _ymd(new Date(y, m-1, d+n)); }
function _projDone(p){ return p.tasks.filter(t => t.status === '완료').length; }
// 종료일이 지났는데 끝나지 않은 프로젝트의 지연 일수 (해당 없으면 0)
function _projLate(p){
  if(!p.end_date || p.status === '완료' || p.status === '보류') return 0;
  return Math.max(0, _daysBetween(p.end_date, _ymd(new Date())));
}
function _projBar(p, width){
  const n = _projDone(p);
  return `<div class="pj-prog"><div class="prog-wrap" style="${width ? `width:${width}px;` : 'flex:1;'}margin-top:0"><div class="prog-bar" style="width:${p.progress}%;${p.progress === 100 ? 'background:#22c55e' : ''}"></div></div>
    <span class="pj-prog-txt">${p.tasks.length ? `${n}/${p.tasks.length} (${p.progress}%)` : '태스크 없음'}</span></div>`;
}
function _projBadges(p){
  const late = _projLate(p);
  return `<span class="badge ${PROJ_ST_CLS[p.status] || 'b-gray'}">${esc(p.status || '-')}</span>${late ? `<span class="badge b-red" title="종료일 ${esc(p.end_date)}이 지났습니다">지연 D+${late}</span>` : ''}`;
}

const PROJ_DOC_CATS = ['완료보고서', '검수확인서', '구성도', '회의록'];
const PROJ_KIND_CLS = {};   // 종류 배지는 모두 무채색(b-gray)
const _pjDday = (d, done) => {
  if(!d || done) return '';
  const n = _daysBetween(_ymd(new Date()), d);
  return n < 0 ? `<span class="pj-dd late">D+${-n}</span>` : `<span class="pj-dd${n <= 7 ? ' soon' : ''}">${n ? 'D-' + n : 'D-day'}</span>`;
};
const _pjMd = d => d ? `${+d.slice(5, 7)}/${+d.slice(8, 10)}` : '';
// 산출물: 내야 할 것 중 낸 것
function _pjDocsMissing(p){ return p.docs.required.length > p.docs.done.length; }
// 산출물을 챙겨야 할 때: 완료 처리했거나, 종료일이 지났거나, 태스크가 다 끝났는데 아직 다 안 낸 것
function _pjDocsDue(p){ return _pjDocsMissing(p) && (p.status === '완료' || _projLate(p) > 0 || (p.tasks.length && p.progress === 100)); }
function _pjMonthDue(p){ return p.status !== '완료' && p.status !== '보류' && (p.end_date || '').startsWith(_ymd(new Date()).slice(0, 7)); }
function _pjDocChips(p, big){
  if(!p.docs.required.length) return '<span class="pj-muted">-</span>';
  return p.docs.required.map(d => { const ok = p.docs.done.includes(d);
    return `<span class="pj-doc ${ok ? 'ok' : (_pjDocsDue(p) ? 'need' : '')}" title="${ok ? '제출함' : '아직 안 냄'}">${ok ? '✓ ' : ''}${esc(big ? d : d.replace('완료보고서', '완료보고').replace('검수확인서', '검수확인'))}</span>`; }).join('');
}

async function renderProjects(){
  try { _projs = await _apiSend('GET', _projBase()); }
  catch(e){ $('project-list').innerHTML = `<div class="cl-panel"><div class="empty">프로젝트를 불러오지 못했습니다: ${esc(e.message)}</div></div>`; return; }
  drawProjects();
}

function projSetTab(tab){
  _projTab = tab;
  drawProjects();
}

// 프로젝트가 걸쳐 있는 연도 범위 [시작, 끝]. 끝나지 않은 프로젝트는 올해까지 이어지는 것으로 본다.
function _projYears(p){
  const cur = new Date().getFullYear();
  const s = Number((p.start_date || p.end_date || '').slice(0, 4)) || null;
  let e = Number((p.end_date || p.start_date || '').slice(0, 4)) || null;
  if(!s && !e) return null;                                   // 기간 미입력 → 모든 연도에 표시
  if(p.status !== '완료' && e < cur) e = cur;
  return [Math.min(s, e), Math.max(s, e)];
}
function _projInYear(p, y){
  if(!y) return true;
  const r = _projYears(p);
  return !r || (r[0] <= y && y <= r[1]);
}

function drawProjects(){
  // 연도 선택: 프로젝트가 있는 연도 + 올해 (처음에는 올해)
  const ySel = $('proj-year'), curY = new Date().getFullYear();
  const ys = new Set([curY]);
  _projs.forEach(p => { const r = _projYears(p); if(r) for(let y = r[0]; y <= r[1]; y++) ys.add(y); });
  const prevY = _projYearAll ? '' : ySel.options.length ? ySel.value : String(curY);
  _projYearAll = false;
  ySel.innerHTML = `<option value="">전체 연도 (${_projs.length})</option>` + [...ys].sort((a, b) => b - a)
    .map(y => `<option value="${y}">${y}년 (${_projs.filter(p => _projInYear(p, y)).length})</option>`).join('');
  ySel.value = prevY === '' || ys.has(Number(prevY)) ? prevY : String(curY);
  const year = Number(ySel.value) || 0;
  const yearProjs = _projs.filter(p => _projInYear(p, year));

  const inTab = (p, t) => !t || (t === '지연' ? _projLate(p) > 0 : t === '이번 달 마감' ? _pjMonthDue(p) : t === '산출물 미제출' ? _pjDocsDue(p) : p.status === t);
  const cnt = t => yearProjs.filter(p => inTab(p, t)).length;

  // 요약 카드 (누르면 해당 조건만 보기)
  const cards = [['', year ? `${year}년 프로젝트` : '전체 프로젝트', 'm-gray'], ['진행 중', '진행 중', 'm-blue'], ['이번 달 마감', '이번 달 마감', 'm-amber'],
                 ['지연', '지연', 'm-red'], ['산출물 미제출', '산출물 미제출', 'm-red'], ['완료', '완료', 'm-green']];
  $('proj-summary').innerHTML = cards.map(([t, label, cls]) => `
    <div class="metric ${cls} ${_projTab === t ? 'active' : ''}" onclick="projSetTab('${t}')">
      <div class="metric-label">${label}</div>
      <div class="metric-value" style="${(t === '지연' || t === '산출물 미제출') && cnt(t) ? 'color:var(--red-600)' : t === '이번 달 마감' && cnt(t) ? 'color:var(--amber-600)' : ''}">${cnt(t)}<small>건</small></div>
    </div>`).join('');
  $('proj-tabs').innerHTML = ['', '진행 중', '진행 대기', '보류', '완료'].map(t =>
    `<button class="svh-tab ${_projTab === t ? 'active' : ''}" onclick="projSetTab('${t}')">${t || '전체'} ${cnt(t)}</button>`).join('');

  const q = $('project-search').value.trim().toLowerCase();
  const rank = p => _projLate(p) ? 0 : ({'진행 중':1, '진행 대기':2, '보류':3, '완료':4}[p.status] ?? 5);
  const list = yearProjs.filter(p => inTab(p, _projTab))
    .filter(p => !q || [p.name, p.customer, p.pm, p.kind, p.description].some(v => (v || '').toLowerCase().includes(q)))
    .sort((a, b) => rank(a) - rank(b) || (a.end_date || '9999').localeCompare(b.end_date || '9999'));

  const row = p => {
    const desc = _tnPreview(p.description || '');
    const done = p.status === '완료';
    const canFinish = p.tasks.length && p.progress === 100 && !done;
    const nt = p.next_task;
    const site = p.site_id
      ? `<button class="pj-site" title="사이트 상세 보기" onclick="event.stopPropagation();openSiteDetail('${p.site_id}')">${esc(p.site_name || p.customer)}</button>`
      : `<span title="사이트 목록과 연결되지 않은 고객사">${esc(p.customer || '-')}</span>`;
    return `<tr onclick="openProjectDetail('${p.id}')">
      <td><div class="pj-name"><span class="badge ${PROJ_KIND_CLS[p.kind] || 'b-gray'} pj-kind">${esc(p.kind)}</span>${esc(p.name)}</div>${desc ? `<div class="pj-desc" title="${esc(desc)}">${esc(desc)}</div>` : ''}</td>
      <td>${site}${p.pm ? `<div class="pj-desc">PM ${esc(p.pm)}</div>` : ''}</td>
      <td class="pj-period">${esc(p.start_date || '-')}<br>~ ${esc(p.end_date || '-')} ${_pjDday(p.end_date, done)}</td>
      <td>${done ? '<span class="pj-muted">-</span>' : nt ? `<div class="pj-next" title="${esc(nt.name)}">${esc(nt.name)}</div><div class="pj-desc">${nt.end_date ? `${_pjMd(nt.end_date)}까지 ${_pjDday(nt.end_date)}` : '날짜 미정'}</div>` : '<span class="pj-muted">태스크 없음</span>'}</td>
      <td>${_projBar(p)}<div class="pj-badges" style="margin-top:6px">${_projBadges(p)}${canFinish ? `<button class="btn btn-sm pj-finish" title="태스크가 모두 완료되었습니다" onclick="event.stopPropagation();completeProject('${p.id}')">완료 처리</button>` : ''}</div></td>
      <td><div class="pj-docs-cell" onclick="event.stopPropagation();openProjectDetail('${p.id}','files')" title="눌러서 제출자료 보기">${_pjDocChips(p)}</div></td>
      <td class="c cl-act"><button class="icon-btn edit" title="수정" onclick="event.stopPropagation();openEditProject('${p.id}')">${ICO_EDIT}</button><button class="icon-btn del" title="삭제" onclick="event.stopPropagation();deleteProject('${p.id}')">${ICO_DEL}</button></td>
    </tr>`;
  };
  $('project-list').innerHTML = `<div class="cl-panel"><table class="cl-table pj-table">
    <thead><tr><th>프로젝트</th><th style="width:13%">사이트</th><th style="width:112px">기간</th><th style="width:16%">다음 할 일</th><th style="width:160px">진척 · 상태</th><th style="width:132px">산출물</th><th class="c" style="width:92px">관리</th></tr></thead>
    <tbody>${list.length ? list.map(row).join('') : `<tr class="cl-msg"><td colspan="7">${
      !_projs.length ? '등록된 프로젝트가 없습니다' : !yearProjs.length ? `${year}년에 해당하는 프로젝트가 없습니다. 연도를 바꿔 보세요` : '조건에 맞는 프로젝트가 없습니다'}</td></tr>`}</tbody></table></div>`;
}

$('project-search').addEventListener('input', drawProjects);

// 목록과 열려 있는 상세 창을 함께 새로 그림
async function _reloadProj(){
  try { _projs = await _apiSend('GET', _projBase()); } catch(e){ toast('새로고침 실패: ' + e.message); return; }
  if($('page-projects').classList.contains('active')) drawProjects();
  if($('modal-project-detail').classList.contains('open')) drawProjectDetail();
}

// 등록·수정 창: 사이트 목록·산출물 체크
async function _pjFormPrep(p){
  if(!_sites.length){ try { _sites = await api.get(`/api/engineers/${ENG_ID}/sites`); } catch(e){} }
  const sel = $('p-site');
  sel.innerHTML = '<option value="">— 사이트 목록에 없는 고객 (직접 입력) —</option>'
    + _liveSites(_sites, p.site_id).sort((a, b) => a.name.localeCompare(b.name)).map(x => `<option value="${x.id}">${esc(x.name)}</option>`).join('');
  sel.value = p.site_id || '';
  const req = p.req_docs || ['완료보고서', '검수확인서'];
  $('p-docs').innerHTML = PROJ_DOC_CATS.map(d => `<label class="nt-chk"><input type="checkbox" value="${d}" ${req.includes(d) ? 'checked' : ''}> ${d}</label>`).join('');
  pjSiteChanged(true);
}
function pjSiteChanged(init){
  const sid = $('p-site').value;
  $('p-cust-row').style.display = sid ? 'none' : '';
  const site = _sites.find(x => x.id === sid);
  if(site && !init){            // 사이트를 고르면 비어 있는 고객 담당자·연락처를 사이트 정보로 채움
    if(!$('p-cust-contact').value.trim()) $('p-cust-contact').value = site.manager || '';
    if(!$('p-cust-phone').value.trim()) $('p-cust-phone').value = site.contact || '';
  }
}
function _pjFill(p){
  $('p-id').value = p.id || '';
  $('p-name').value = p.name || '';
  $('p-kind').value = p.kind || '구축';
  $('p-status').value = p.status || '진행 대기';
  $('p-customer').value = p.site_id ? '' : (p.customer || '');
  $('p-start').value = p.start_date || '';
  $('p-end').value = p.end_date || '';
  $('p-delivery').value = p.delivery_date || '';
  $('p-accept').value = p.accept_date || '';
  $('p-pm').value = p.pm || '';
  $('p-sales').value = p.sales || '';
  $('p-cust-contact').value = p.cust_contact || '';
  $('p-cust-phone').value = p.cust_phone || '';
  $('p-desc').value = p.description || '';
  $('p-template').value = '';
}
async function openAddProject() {
  $('proj-modal-title').textContent = '프로젝트 등록';
  _pjFill({start_date: _ymd(new Date())});
  $('p-tmpl-row').style.display = '';
  await _pjFormPrep({});
  openModal('modal-add-project');
  setTimeout(() => $('p-name').focus(), 50);
}

async function openEditProject(id) {
  const p = _projs.find(x => x.id === id);
  if(!p) return;
  $('proj-modal-title').textContent = '프로젝트 수정';
  _pjFill(p);
  $('p-tmpl-row').style.display = 'none';
  await _pjFormPrep({site_id: p.site_id, req_docs: p.docs.required});
  openModal('modal-add-project');
}

async function saveProject() {
  const name = $('p-name').value.trim();
  if(!name) { toast('프로젝트명을 입력해주세요'); return; }
  const id = $('p-id').value;
  const payload = {
    name, kind: $('p-kind').value, status: $('p-status').value,
    site_id: $('p-site').value, customer: $('p-site').value ? '' : $('p-customer').value.trim(),
    start_date: $('p-start').value, end_date: $('p-end').value,
    delivery_date: $('p-delivery').value, accept_date: $('p-accept').value,
    pm: $('p-pm').value.trim(), sales: $('p-sales').value.trim(),
    cust_contact: $('p-cust-contact').value.trim(), cust_phone: $('p-cust-phone').value.trim(),
    req_docs: [...document.querySelectorAll('#p-docs input:checked')].map(x => x.value),
    description: $('p-desc').value
  };
  if(!payload.start_date){ toast('시작일을 입력해주세요'); return; }
  if(payload.end_date && payload.end_date < payload.start_date){ toast('종료일이 시작일보다 빠릅니다'); return; }
  if(!id) payload.template = $('p-template').value;
  try {
    if(id) await _apiSend('PATCH', `${_projBase()}/${id}`, payload);
    else   await _apiSend('POST', _projBase(), payload);
  } catch(e){ toast('저장 실패: ' + e.message); return; }
  closeModal('modal-add-project');
  await _reloadProj(); toast(id ? '수정됨' : '등록됨');
}

async function deleteProject(id) {
  const p = _projs.find(x => x.id === id);
  if(!confirm(`프로젝트${p ? ` "${p.name}"` : ''}를 삭제하시겠습니까?\n태스크${p ? ` ${p.tasks.length}개` : ''}${p && p.file_count ? `와 첨부 파일 ${p.file_count}개` : ''}도 모두 삭제됩니다.`)) return;
  try { await _apiSend('DELETE', `${_projBase()}/${id}`); } catch(e){ toast('삭제 실패: ' + e.message); return; }
  await _reloadProj(); toast('삭제됨');
}

async function completeProject(id){
  try { await _apiSend('PATCH', `${_projBase()}/${id}`, {status: '완료'}); } catch(e){ toast('변경 실패: ' + e.message); return; }
  await _reloadProj(); toast('프로젝트 완료 처리됨');
}

// ── PROJECT DETAIL (TASKS) ───────────────────
async function openProjectDetail(id, tab = 'overview') {
  _currentProjectId = id;
  if(!_projs.some(x => x.id === id)){
    try { _projs = await _apiSend('GET', _projBase()); } catch(e){ toast('조회 실패: ' + e.message); return; }
  }
  if(!_projs.some(x => x.id === id)) return;
  _projFiles = null; _pjDevs = []; _pjLogs = [];   // null = 아직 안 받음 → drawProjectDetail 이 '0건·미제출'을 먼저 그리지 않음
  $('pj-dev-list').innerHTML = $('pj-log-list').innerHTML = $('pj-file-list').innerHTML = '<div class="empty">불러오는 중…</div>';
  $('pj-docbar').textContent = '';
  drawProjectDetail();
  pjSwitchTab(tab);
  openModal('modal-project-detail');
  loadProjFiles(); loadPjDevs(); loadPjLogs();
}

// ── 프로젝트 제출자료(첨부 파일) ─────────────────
let _projFiles = [];
const PROJ_FILE_CATS = ['완료보고서', '검수확인서', '구성도', '회의록', '기타'];
const PROJ_FILE_MAX = 50 * 1024 * 1024;

function pjSwitchTab(tab){
  document.querySelectorAll('[data-pjtab]').forEach(t => t.classList.toggle('active', t.dataset.pjtab === tab));
  ['overview', 'tasks', 'devices', 'logs', 'files'].forEach(k => $('pj-pane-' + k).style.display = k === tab ? '' : 'none');
}
function _fmtSize(n){
  return n < 1024 ? `${n} B` : n < 1048576 ? `${Math.round(n / 1024)} KB` : `${(n / 1048576).toFixed(1)} MB`;
}
async function loadProjFiles(){
  const pid = _currentProjectId;
  try {
    const files = await _apiSend('GET', `${_projBase()}/${pid}/files`);
    if(pid !== _currentProjectId) return;
    _projFiles = files;
  } catch(e){ $('pj-file-list').innerHTML = `<div class="empty">제출자료를 불러오지 못했습니다: ${esc(e.message)}</div>`; return; }
  drawProjFiles();
}
function drawProjFiles(){
  $('pj-file-cnt').textContent = _projFiles.length;
  const p = _curProj();
  if(p){
    const have = new Set(_projFiles.map(f => f.category));
    const docs = p.docs.required.map(d => `${esc(d)} ${have.has(d) ? '<b class="pjo-ok">제출</b>' : `<b class="${_pjDocsDue(p) ? 'pjo-ng' : 'pjo-wait'}">미제출</b>`}`).join(' · ');
    $('pj-docbar').innerHTML = `제출자료 <b>${_projFiles.length}</b>건${docs ? ` · 산출물: ${docs}` : ''}`;
  }
  const base = `${_projBase()}/${_currentProjectId}/files`;
  $('pj-file-list').innerHTML = !_projFiles.length ? _pjEmpty('첨부된 제출자료가 없습니다. 오른쪽 위 \'+ 파일 첨부\'를 누르거나 파일을 이 탭에 끌어다 놓으세요.')
    : `<div class="cl-panel pj-panel"><table class="cl-table">
    <thead><tr><th style="width:110px">구분</th><th>파일</th><th style="width:90px">크기</th><th style="width:130px">등록</th><th class="c" style="width:90px">관리</th></tr></thead>
    <tbody>${_projFiles.map(f => `<tr class="clickable" onclick="openPjFile('${f.id}')">
      <td>${esc(f.category)}</td>
      <td onclick="event.stopPropagation()"><a class="pj-file-name" href="${base}/${f.id}/download" download title="내려받기">${esc(f.filename)}</a>${f.note ? `<div class="pj-desc" title="${esc(f.note)}">${esc(f.note)}</div>` : ''}</td>
      <td class="pj-period">${_fmtSize(f.size)}</td>
      <td class="pj-period">${esc(f.uploaded_at)}</td>
      ${_pjActs(`openPjFile('${f.id}')`, `deleteProjFile('${f.id}')`)}
    </tr>`).join('')}</tbody></table></div>`;
}
// 파일 첨부 / 구분·메모 수정 창 (끌어다 놓은 파일은 _pjPicked 로 받아 창을 연다)
let _pjPicked = [];
function _pfDrawPicked(){
  $('pf-picked').textContent = _pjPicked.length ? `고른 파일 ${_pjPicked.length}개: ${_pjPicked.map(f => f.name).join(', ')}` : '';
}
function openPjFile(id, dropped){
  const f = id ? (_projFiles || []).find(x => x.id === id) : null;
  $('pf-title').textContent = f ? '제출자료 수정' : '파일 첨부';
  $('pf-id').value = f ? f.id : '';
  $('pf-file-row').style.display = f ? 'none' : '';
  $('pf-name-row').style.display = f ? '' : 'none';
  $('pf-name').textContent = f ? f.filename : '';
  $('pf-file').value = ''; _pjPicked = dropped ? [...dropped] : []; _pfDrawPicked();
  $('pf-cat').value = f ? f.category : '완료보고서';
  $('pf-note').value = f ? (f.note || '') : '';
  $('pf-btn').disabled = false; $('pf-btn').textContent = f ? '저장' : '올리기';
  openModal('modal-pj-file');
}
async function savePjFile(){
  const id = $('pf-id').value, category = $('pf-cat').value, note = $('pf-note').value.trim();
  if(id){
    try { await _apiSend('PATCH', `${_projBase()}/${_currentProjectId}/files/${id}`, {category, note}); }
    catch(e){ toast('저장 실패: ' + e.message); return; }
    closeModal('modal-pj-file'); await loadProjFiles(); await _reloadProj(); toast('수정됨');
    return;
  }
  if(!_pjPicked.length){ toast('올릴 파일을 골라주세요'); return; }
  const btn = $('pf-btn'); btn.disabled = true;
  const r = await uploadProjFiles(_pjPicked, category, note, n => btn.textContent = `올리는 중... (${n}/${_pjPicked.length})`);
  btn.disabled = false; btn.textContent = '올리기';
  if(r) closeModal('modal-pj-file');
}
async function uploadProjFiles(files, category, note, progress){
  if(!files.length || !_currentProjectId) return false;
  const pid = _currentProjectId;
  let ok = 0; const fails = [];
  for(const [i, file] of files.entries()){
    progress && progress(i + 1);
    if(file.size > PROJ_FILE_MAX){ fails.push(`${file.name}: 50MB를 넘습니다`); continue; }
    if(!file.size){ fails.push(`${file.name}: 빈 파일입니다`); continue; }
    const fd = new FormData(); fd.append('file', file); fd.append('category', category); fd.append('note', note);
    try {
      const r = await fetch(`${_projBase()}/${pid}/files`, {method: 'POST', body: fd});
      if(!r.ok){
        let d = null; try { d = await r.json(); } catch(e) {}
        throw new Error(d && typeof d.detail === 'string' ? d.detail : r.status === 413 ? '파일이 너무 큽니다 (최대 50MB)' : `서버 오류 (HTTP ${r.status})`);
      }
      ok++;
    } catch(e){ fails.push(`${file.name}: ${e.message}`); }
  }
  if(pid === _currentProjectId) await loadProjFiles();
  await _reloadProj();
  if(fails.length) alert(`첨부하지 못한 파일 ${fails.length}개\n\n` + fails.join('\n'));
  if(ok) toast(`파일 ${ok}개 첨부됨`);
  return ok > 0 && !fails.length;
}
async function deleteProjFile(fid){
  const f = (_projFiles || []).find(x => x.id === fid);
  if(!confirm(`"${f ? f.filename : '파일'}"을(를) 삭제하시겠습니까?\n삭제하면 되돌릴 수 없습니다.`)) return;
  try { await _apiSend('DELETE', `${_projBase()}/${_currentProjectId}/files/${fid}`); }
  catch(e){ toast('삭제 실패: ' + e.message); return; }
  await loadProjFiles(); await _reloadProj(); toast('삭제됨');
}
// 제출자료 탭에 파일을 끌어다 놓으면 첨부 창을 그 파일로 연다(구분·메모를 고른 뒤 올림)
(() => {
  const pane = $('pj-pane-files');
  ['dragenter', 'dragover'].forEach(ev => pane.addEventListener(ev, e => { e.preventDefault(); pane.classList.add('drag'); }));
  ['dragleave', 'drop'].forEach(ev => pane.addEventListener(ev, e => { e.preventDefault(); if(ev === 'drop' || !pane.contains(e.relatedTarget)) pane.classList.remove('drag'); }));
  pane.addEventListener('drop', e => { if(e.dataTransfer.files.length) openPjFile('', e.dataTransfer.files); });
})();

function drawProjectDetail(){
  const p = _projs.find(x => x.id === _currentProjectId);
  if(!p){ closeModal('modal-project-detail'); return; }
  const done = p.status === '완료';
  $('detail-proj-name').innerHTML = `<span class="badge ${PROJ_KIND_CLS[p.kind] || 'b-gray'} pj-kind">${esc(p.kind)}</span>${esc(p.name)}`;
  $('pj-task-cnt').textContent = p.tasks.length;
  $('pj-file-cnt').textContent = p.file_count ?? 0;
  $('pj-dev-cnt').textContent = p.device_count || '';
  $('pj-log-cnt').textContent = p.log_count || '';
  const canFinish = p.tasks.length && p.progress === 100 && !done;
  $('proj-detail-info').innerHTML = `
    <div class="pj-info-top">
      <div class="pj-badges">${_projBadges(p)}</div>
      <span class="pj-info-item"><b>사이트</b>${p.site_id ? `<button class="pj-site" onclick="openSiteDetail('${p.site_id}')">${esc(p.site_name || p.customer)}</button>` : esc(p.customer || '-')}</span>
      <span class="pj-info-item"><b>기간</b>${esc(p.start_date || '-')} ~ ${esc(p.end_date || '-')} ${_pjDday(p.end_date, done)}</span>
      <span style="flex:1"></span>
      ${canFinish ? `<button class="btn btn-sm pj-finish" onclick="completeProject('${p.id}')">완료 처리</button>` : ''}
      <button class="btn btn-sm" onclick="openEditProject('${p.id}')">프로젝트 수정</button>
    </div>
    ${_projBar(p)}`;
  drawPjOverview(p);
  renderTasks(p);
  if(_projFiles) drawProjFiles();
}

// ── 프로젝트 상세 탭 공통 형식 ──
// 탭마다: 위 줄 .pj-tbar(왼쪽 요약 글자 · 오른쪽 버튼, 추가 = 파란 버튼) + .cl-panel 표 하나. 줄 클릭 = 수정 창, 관리 칸 = [수정][삭제].
const _pjEmpty = msg => `<div class="cl-panel pj-panel"><div class="empty" style="padding:22px">${msg}</div></div>`;
const _pjActs = (edit, del, delTitle = '삭제') => `<td class="c cl-act" onclick="event.stopPropagation()"><button class="icon-btn edit" title="수정" onclick="${edit}">${ICO_EDIT}</button><button class="icon-btn del" title="${delTitle}" onclick="${del}">${ICO_DEL}</button></td>`;

function drawPjOverview(p){
  // 개요 탭 = 테두리 표 하나(칸 이름 | 값 | 칸 이름 | 값). 개요·범위도 같은 표의 마지막 줄. 수정은 위의 '프로젝트 수정' 하나로.
  const done = p.status === '완료';
  const v = x => x || '<span class="pjo-none">-</span>';
  const day = (d, dd = true) => d ? `${esc(d)} (${_dowKo(d)})${dd ? ' ' + _pjDday(d, done) : ''}` : '';   // 시작일은 마감이 아니라 D-day 없음
  const row = (l1, v1, l2, v2) => `<tr><th>${l1}</th><td>${v(v1)}</td><th>${l2}</th><td>${v(v2)}</td></tr>`;
  const site = p.site_id ? `<button class="pj-site" onclick="openSiteDetail('${p.site_id}')">${esc(p.site_name || p.customer)}</button>` : esc(p.customer);
  const nt = p.next_task;
  const next = done ? '완료된 프로젝트' : nt ? `${esc(nt.name)}${nt.end_date ? ` (${_pjMd(nt.end_date)}까지) ${_pjDday(nt.end_date)}` : ''}` : '';
  const docs = p.docs.required.map(d => `${esc(d)} ${p.docs.done.includes(d) ? '<b class="pjo-ok">제출</b>' : `<b class="${_pjDocsDue(p) ? 'pjo-ng' : 'pjo-wait'}">미제출</b>`}`).join(' · ');
  const hasDesc = !!(p.description || '').trim();
  $('pj-pane-overview').innerHTML = `
    <div class="pj-tbar"><div class="pj-tbar-t">프로젝트 정보 <span class="pjo-none">· 고치려면 위의 '프로젝트 수정'</span></div></div>
    <div class="cl-panel pj-panel"><table class="pjo-tbl">
      <colgroup><col style="width:120px"><col><col style="width:120px"><col></colgroup>
      <tbody>
        ${row('종류', esc(p.kind), '상태', esc(p.status))}
        ${row('사이트', site, '고객사', p.site_id && p.customer === p.site_name ? '' : esc(p.customer))}
        ${row('PM · 작업자', esc(p.pm), '영업 담당', esc(p.sales))}
        ${row('고객 담당자', esc(p.cust_contact), '고객 연락처', esc(p.cust_phone))}
        ${row('시작일', day(p.start_date, false), '종료일', day(p.end_date))}
        ${row('납품일', day(p.delivery_date), '검수(완료) 예정', day(p.accept_date))}
        ${row('다음 할 일', next, '산출물', docs)}
        <tr><th>개요 · 범위</th><td colspan="3">${hasDesc ? '<div class="tn-body pjo-desc" id="pjo-desc"></div>' : v('')}</td></tr>
      </tbody>
    </table></div>`;
  if(hasDesc) _tnRender($('pjo-desc'), p.description);
}
const _dowKo = d => '일월화수목금토'[new Date(d + 'T00:00:00').getDay()];

function renderTasks(p) {
  const tasks = p.tasks || [];
  const el = $('task-list');
  const fin = tasks.filter(t => t.status === '완료').length;
  $('pj-task-sum').innerHTML = `태스크 <b>${tasks.length}</b>건 · 완료 <b>${fin}</b>건`;
  if(!tasks.length) { el.innerHTML = _pjEmpty('등록된 태스크가 없습니다. 오른쪽 위 \'+ 태스크 추가\'를 누르세요.'); return; }

  // 간트 범위: 프로젝트·태스크 날짜 전체를 포함하는 주(월~일) 단위
  const dates = [p.start_date, p.end_date, ...tasks.flatMap(t => [t.start_date, t.end_date])].filter(d => /^\d{4}-\d{2}-\d{2}/.test(d || '')).map(d => d.slice(0, 10)).sort();
  const today = _ymd(new Date());
  let gStart = '', total = 0, weeks = 0;
  if(dates.length){
    const [y, m, d] = dates[0].split('-').map(Number);
    gStart = _addDays(dates[0], -((new Date(y, m-1, d).getDay() + 6) % 7));
    weeks = Math.floor(_daysBetween(gStart, dates[dates.length - 1]) / 7) + 1;
    total = weeks * 7;
  }
  const pct = n => (n / total * 100).toFixed(3);
  const todayOff = gStart ? _daysBetween(gStart, today) : -1;
  const todayLine = todayOff >= 0 && todayOff < total ? `<div class="pj-today" style="left:${pct(todayOff + 0.5)}%"></div>` : '';
  const grid = Array.from({length: weeks}, () => '<div class="pj-wk"></div>').join('');

  const head = Array.from({length: weeks}, (_, i) => {
    const day = _addDays(gStart, i * 7), prev = i ? _addDays(gStart, (i - 1) * 7) : '';
    const mm = Number(day.slice(5, 7)), dd = Number(day.slice(8, 10));
    const label = weeks <= 14 ? `${mm}/${dd}` : (!prev || prev.slice(5, 7) !== day.slice(5, 7) ? `${mm}월` : '');
    return `<div class="pj-wk" title="${day} 주">${label}</div>`;
  }).join('');

  const rows = tasks.map((t, i) => {
    let bar = '';
    const s = (t.start_date || '').slice(0, 10), e = (t.end_date || t.start_date || '').slice(0, 10);
    if(gStart && s && e >= s){
      const left = _daysBetween(gStart, s), len = _daysBetween(s, e) + 1;
      const late = t.status !== '완료' && e < today;
      bar = `<div class="pj-bar st-${t.status === '완료' ? 'done' : t.status === '진행중' ? 'doing' : 'wait'} ${late ? 'late' : ''}" style="left:${pct(left)}%;width:${pct(len)}%" title="${esc(t.name)}\n${s} ~ ${e}${late ? '\n종료일이 지났습니다' : ''}"></div>`;
    }
    const lateTxt = t.status !== '완료' && e && e < today;
    return `<div class="pj-trow clickable ${t.status === '완료' ? 'done' : ''}" onclick="openEditTask('${t.id}')">
      <div onclick="event.stopPropagation()"><button class="badge ${TASK_ST_CLS[t.status] || 'b-gray'} pj-st" title="눌러서 상태 변경 (대기 → 진행중 → 완료)" onclick="cycleTask('${t.id}')">${esc(t.status || '대기')}</button></div>
      <div class="pj-tname"><div class="pj-tname-txt" title="${esc(t.name)}">${esc(t.name)}</div>
        <div class="pj-tdate ${lateTxt ? 'late' : ''}">${s ? `${s.slice(5).replace('-', '/')} ~ ${e.slice(5).replace('-', '/')}` : '날짜 미정'}${lateTxt ? ' · 지연' : ''}</div></div>
      <div class="pj-track">${grid}${bar}${todayLine}</div>
      <div class="pj-tact" onclick="event.stopPropagation()">
        <button class="icon-btn" title="위로" ${i === 0 ? 'disabled' : ''} onclick="moveTask('${t.id}',-1)">▲</button>
        <button class="icon-btn" title="아래로" ${i === tasks.length - 1 ? 'disabled' : ''} onclick="moveTask('${t.id}',1)">▼</button>
        <button class="icon-btn edit" title="수정" onclick="openEditTask('${t.id}')">${ICO_EDIT}</button>
        <button class="icon-btn del" title="삭제" onclick="deleteTask('${t.id}')">${ICO_DEL}</button>
      </div>
    </div>`;
  }).join('');

  el.innerHTML = `<div class="pj-gantt">
    <div class="pj-trow pj-thead"><div>상태</div><div>태스크</div>
      <div class="pj-track">${head}${todayLine ? `<div class="pj-today-label" style="left:${pct(todayOff + 0.5)}%">오늘</div>` : ''}</div><div style="text-align:center">순서 / 관리</div></div>
    ${rows}</div>`;
}

function _curProj(){ return _projs.find(x => x.id === _currentProjectId); }

function openAddTask() {
  $('task-modal-title').textContent = '태스크 추가';
  $('t-id').value = '';
  $('t-name').value = '';
  $('t-status').value = '대기';
  $('t-start').value = '';
  $('t-end').value = '';
  openModal('modal-add-task');
  setTimeout(() => $('t-name').focus(), 50);
}

function openEditTask(tid) {
  const t = (_curProj()?.tasks || []).find(x => x.id === tid);
  if(!t) return;
  $('task-modal-title').textContent = '태스크 수정';
  $('t-id').value = t.id;
  $('t-name').value = t.name;
  $('t-status').value = t.status;
  $('t-start').value = t.start_date || '';
  $('t-end').value = t.end_date || '';
  openModal('modal-add-task');
}

// 태스크가 모두 완료되면 프로젝트도 완료로 바꿀지 물어봄
async function _askFinishProject(){
  const p = _curProj();
  if(p && p.tasks.length && p.progress === 100 && p.status !== '완료'
     && confirm('모든 태스크가 완료되었습니다.\n프로젝트 상태를 "완료"로 바꿀까요?')) await completeProject(p.id);
}

async function saveTask() {
  const name = $('t-name').value.trim();
  if(!name) { toast('태스크명을 입력해주세요'); return; }
  const payload = { name, status: $('t-status').value, start_date: $('t-start').value, end_date: $('t-end').value };
  if(payload.start_date && payload.end_date && payload.end_date < payload.start_date){ toast('종료일이 시작일보다 빠릅니다'); return; }
  const tid = $('t-id').value, base = `${_projBase()}/${_currentProjectId}/tasks`;
  try {
    if(tid) await _apiSend('PATCH', `${base}/${tid}`, payload);
    else    await _apiSend('POST', base, payload);
  } catch(e){ toast('저장 실패: ' + e.message); return; }
  closeModal('modal-add-task');
  await _reloadProj();
  toast(tid ? '태스크 수정됨' : '태스크 추가됨');
  if(payload.status === '완료') await _askFinishProject();
}

async function cycleTask(tid){
  const t = (_curProj()?.tasks || []).find(x => x.id === tid);
  if(!t) return;
  const next = TASK_ST_NEXT[t.status] || '진행중';
  try { await _apiSend('PATCH', `${_projBase()}/${_currentProjectId}/tasks/${tid}`, {status: next}); }
  catch(e){ toast('변경 실패: ' + e.message); return; }
  await _reloadProj();
  if(next === '완료') await _askFinishProject();
}

async function moveTask(tid, dir){
  const ids = (_curProj()?.tasks || []).map(t => t.id);
  const i = ids.indexOf(tid), j = i + dir;
  if(i < 0 || j < 0 || j >= ids.length) return;
  [ids[i], ids[j]] = [ids[j], ids[i]];
  try { await _apiSend('POST', `${_projBase()}/${_currentProjectId}/tasks/reorder`, {ids}); }
  catch(e){ toast('순서 변경 실패: ' + e.message); return; }
  await _reloadProj();
}

async function deleteTask(tid) {
  if(!confirm('태스크를 삭제하시겠습니까?')) return;
  try { await _apiSend('DELETE', `${_projBase()}/${_currentProjectId}/tasks/${tid}`); }
  catch(e){ toast('삭제 실패: ' + e.message); return; }
  await _reloadProj();
  toast('삭제됨');
}

