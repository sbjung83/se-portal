const $ = id => document.getElementById(id);
let ENG_ID='', ENG_NAME='', IS_ADMIN=false, IS_LEAD=false;
let currentSiteId=null, revealedPw={};   // revealedPw: 하위 호환용(미사용)

// 페이지네이션 상태

const PAGE_SIZE = 5;

// 캐시
let _allIssues=[], _allCLItems=[], _devChecklist={};

// SVG 아이콘
const ICO_EDIT = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 013 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>`;
const ICO_HIST = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15.5 14"/></svg>`;
const ICO_SAN  = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><polyline points="14 3 14 8 19 8"/><line x1="9" y1="13" x2="15" y2="13"/><line x1="9" y1="17" x2="13" y2="17"/></svg>`;
const ICO_DEL  = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 01-2 2H8a2 2 0 01-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M9 6V4h6v2"/></svg>`;
const ICO_CLOSE= `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>`;

// 로그인이 풀린 상태(401)로 응답이 오면 로그인 화면으로 돌려보낸다
const _rawFetch = window.fetch.bind(window);
window.fetch = async (...args) => {
  const r = await _rawFetch(...args);
  const u = String((args[0] && args[0].url) || args[0] || '');
  if(r.status === 401 && !u.includes('/api/auth/')) _sessionExpired();
  return r;
};
function _sessionExpired(){
  if(!ENG_ID) return;
  ENG_ID=''; ENG_NAME=''; IS_ADMIN=false; IS_LEAD=false;
  document.querySelectorAll('.overlay.open').forEach(o => o.classList.remove('open'));
  $('main-app').style.display='none'; $('auth-wrap').style.display='flex';
  switchAuth('login');
  $('login-err').style.color='';
  $('login-err').textContent='로그인이 만료되었습니다. 다시 로그인해주세요';
}

const api = {
  get:   url     => fetch(url).then(r=>r.json()),
  post:  (url,d) => fetch(url,{method:'POST',  headers:{'Content-Type':'application/json'},body:JSON.stringify(d)}).then(r=>r.json()),
  patch: (url,d) => fetch(url,{method:'PATCH', headers:{'Content-Type':'application/json'},body:JSON.stringify(d)}).then(r=>r.json()),
  del:   url     => fetch(url,{method:'DELETE'}).then(r=>r.json()),
};

function toast(msg){const e=$('toast');e.textContent=msg;e.classList.add('show');setTimeout(()=>e.classList.remove('show'),2200)}
// 나중에 연 창이 늘 위에 온다(HTML 순서와 무관 — 예: 프로젝트 상세 창에서 '수정' 창). Esc 도 맨 위 창부터.
const _ovZ = o => Number(o.style.zIndex) || 100;
const _ovTop = () => [...document.querySelectorAll('.overlay.open')].sort((a, b) => _ovZ(a) - _ovZ(b)).pop();
function openModal(id){
  const o = $(id), top = _ovTop();
  o.style.zIndex = top && top !== o ? _ovZ(top) + 1 : '';
  o._ov0 = new Map(); o.classList.add('open'); o.querySelectorAll('.mop-grid textarea, textarea.ta-grow').forEach(mopGrow);
}
function closeModal(id){$(id).classList.remove('open')}
// ── 창 닫기 규칙 ──────────────────────────────
// 입력 창(저장 버튼 줄 .form-actions + 입력 칸이 있는 창)은 바깥을 눌러도 닫지 않고 흔들어 알린다 — ✕·취소·Esc 로 닫음.
// 보기 창(상세·이력 등)은 바깥 클릭으로 닫는다. 누른 곳과 뗀 곳이 모두 바깥일 때만(입력 칸에서 드래그하다 밖에서 놓아도 안 닫힘).
// Esc = 맨 위 창 닫기. 사용자가 고친 칸이 있으면(검색 칸 제외) 먼저 확인.
const _ovFields = 'input:not([type=hidden]):not([type=file]),textarea,select';
const _ovIsForm = o => !!(o.querySelector('.form-actions') && o.querySelector(_ovFields));
const _ovSkip = el => el.type === 'search' || /search/i.test(el.id + ' ' + el.className) || /검색/.test(el.placeholder || '');
const _ovVal = el => el.type === 'checkbox' || el.type === 'radio' ? el.checked : el.value;
function _ovDirty(o){
  if(!o._ov0) return false;
  for(const [el, v] of o._ov0) if(el.isConnected && o.contains(el) && _ovVal(el) !== v) return true;
  return false;
}
function _ovShake(o){
  const m = o.querySelector('.modal') || o.firstElementChild; if(!m) return;
  m.classList.remove('ov-shake'); void m.offsetWidth; m.classList.add('ov-shake');
}
function _ovTryClose(o, byKey){
  if(_ovDirty(o) && !confirm('입력한 내용이 저장되지 않았습니다. 창을 닫을까요?')) return;
  o.classList.remove('open');
}
document.querySelectorAll('.overlay').forEach(o => {
  // 사용자가 손대기 직전 값을 기억(처음 손댈 때 한 번) → 닫을 때 바뀌었는지 비교
  o.addEventListener('focusin', e => { const el = e.target;
    if(!el.matches || !el.matches(_ovFields) || _ovSkip(el)) return;
    if(!o._ov0) o._ov0 = new Map();
    if(!o._ov0.has(el)) o._ov0.set(el, _ovVal(el)); });
  o.addEventListener('mousedown', e => { o._ovDown = e.target === o; });
  o.addEventListener('click', e => {
    if(e.target !== o || !o._ovDown) return;
    o._ovDown = false;
    if(_ovIsForm(o)) _ovShake(o); else _ovTryClose(o);
  });
});
document.addEventListener('keydown', e => {
  if(e.key !== 'Escape' || e.isComposing) return;
  const dp = $('wp-dev-pop');                                           // 대상 장비 목록이 펼쳐져 있으면 그것만 접음
  if(dp && dp.style.display !== 'none' && dp.offsetParent){ dp.style.display = 'none'; e.preventDefault(); return; }
  if(typeof _ympEl !== 'undefined' && _ympEl) return;                 // 년도·월 고르기 창이 먼저 닫힘
  if($('sb-user') && $('sb-user').classList.contains('open')) return; // 계정 메뉴가 먼저 닫힘
  const top = _ovTop();
  if(!top) return;
  e.preventDefault();
  _ovTryClose(top, true);
});

// ── 페이지네이션 헬퍼 ──────────────────────
function renderPagination(containerId, total, currentPage, onPageFn, pageSize=PAGE_SIZE){
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const el = $(containerId);
  if(totalPages <= 1){el.innerHTML='';return}
  let html = `<button class="pg-btn" ${currentPage===1?'disabled':''} onclick="${onPageFn}(${currentPage-1})">‹</button>`;
  for(let i=1;i<=totalPages;i++){
    html+=`<button class="pg-btn ${i===currentPage?'active':''}" onclick="${onPageFn}(${i})">${i}</button>`;
  }
  html+=`<button class="pg-btn" ${currentPage===totalPages?'disabled':''} onclick="${onPageFn}(${currentPage+1})">›</button>`;
  html+=`<span class="pg-info">${currentPage}/${totalPages}</span>`;
  el.innerHTML=html;
}

// ── AUTH ──────────────────────────────────
function switchAuth(tab){
  document.querySelectorAll('.auth-tab').forEach((t,i)=>t.classList.toggle('active',i===(tab==='login'?0:1)));
  $('pane-login').classList.toggle('active',tab==='login');
  $('pane-register').classList.toggle('active',tab==='register');
}
async function doLogin(){
  const username=$('login-user').value.trim(), password=$('login-pw').value;
  $('login-err').style.color='';
  if(!username||!password){$('login-err').textContent='아이디와 비밀번호를 입력해주세요';return}
  let r;
  try { r=await api.post('/api/auth/login',{username,password}); }
  catch(e){ $('login-err').textContent='서버에 연결하지 못했습니다'; return }
  if(r.ok){ENG_ID=r.engineer_id;ENG_NAME=r.engineer_name;IS_ADMIN=!!r.is_admin;IS_LEAD=!!r.is_lead;$('login-pw').value='';$('login-err').textContent='';initApp()}
  else $('login-err').textContent=(typeof r.detail==='string'&&r.detail)||'로그인 실패';
}
async function doRegister(){
  const username=$('reg-user').value.trim(),password=$('reg-pw').value,engineer_name=$('reg-eng').value.trim();
  const dept=$('reg-dept').value.trim(),position=$('reg-position').value.trim(),email=$('reg-email').value.trim();
  $('reg-err').style.color='';
  if(!username||!password||!engineer_name||!dept||!position||!email){$('reg-err').textContent='모든 항목을 입력해주세요';return}
  if(password.length<8){$('reg-err').textContent='비밀번호는 8자 이상이어야 합니다';return}
  if(!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)){$('reg-err').textContent='이메일 형식이 올바르지 않습니다';return}
  const r=await api.post('/api/auth/register',{username,password,engineer_name,dept,position,email});
  if(r.ok){$('reg-pw').value='';$('login-err').style.color='#15803d';$('login-err').textContent=r.message||'가입 완료! 로그인해주세요';switchAuth('login')}
  else $('reg-err').textContent=(typeof r.detail==='string'&&r.detail)||'가입 실패';
}
async function doLogout(){
  try { await api.post('/api/auth/logout',{}); } catch(e){}
  ENG_ID='';ENG_NAME='';IS_ADMIN=false;IS_LEAD=false;
  $('login-err').textContent='';
  $('auth-wrap').style.display='flex';$('main-app').style.display='none';
}
function toggleUserMenu(e){ if(e) e.stopPropagation(); $('sb-user').classList.toggle('open'); }
function closeUserMenu(){ $('sb-user').classList.remove('open'); }
document.addEventListener('click', e => { const u=$('sb-user'); if(u && !u.contains(e.target)) u.classList.remove('open'); });
document.addEventListener('keydown', e => { if(e.key==='Escape') closeUserMenu(); });
// ── 계정 관리 (관리자 전용): 가입 승인 · 사용 중지 ─────────
const USER_ST_CLS = {'승인 대기':'b-amber', '사용 중':'b-green', '사용 중지':'b-gray'};
function _usersBadgeSet(n){ const b = $('users-badge'); b.textContent = n; b.style.display = n ? '' : 'none'; }
async function _usersBadge(){
  try { _usersBadgeSet((await api.get('/api/auth/users')).filter(u => u.state === '승인 대기').length); } catch(e) {}
}
async function renderUsers(){
  let list;
  try { list = await _apiSend('GET', '/api/auth/users'); }
  catch(e){ $('users-list').innerHTML = `<div class="empty" style="color:#dc2626">계정 목록을 불러오지 못했습니다: ${esc(e.message)}</div>`; return; }
  const wait = list.filter(u => u.state === '승인 대기').length;
  _usersBadgeSet(wait);
  $('users-info').innerHTML = (wait ? `<span class="sh-mon-cnt late">승인 대기 ${wait}건</span>` : '') + `<span class="sh-mon-cnt">전체 ${list.length}명</span>`;
  const act = u => u.me ? '<span class="en-hint" style="margin:0">본인</span>'
    : u.state === '승인 대기' ? `<button class="btn btn-sm btn-primary" onclick="userAct('${u.id}','approve')">승인</button> <button class="btn btn-sm" style="color:#dc2626" onclick="userAct('${u.id}','delete')">삭제</button>`
    : u.state === '사용 중지' ? `<button class="btn btn-sm" onclick="userAct('${u.id}','approve')">다시 사용</button>`
    : u.is_admin ? '' : `<button class="btn btn-sm" onclick="userAct('${u.id}','suspend')">사용 중지</button>`;
  const row = u => `<tr class="${u.state === '사용 중지' ? 'done' : ''}">
    <td class="c"><span class="badge ${USER_ST_CLS[u.state]}">${u.state}</span></td>
    <td>${esc(u.name)}${u.is_admin ? ' <span class="badge b-blue">관리자</span>' : ''}${u.is_lead ? ' <span class="badge b-purple">팀장</span>' : ''}</td>
    <td>${esc(u.username)}</td><td>${esc(u.dept || '-')}</td><td>${esc(u.position || '-')}</td>
    <td title="${esc(u.email)}" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(u.email || '-')}</td>
    <td>${esc(u.created_at || '-')}</td>
    <td class="c">${u.state === '사용 중' ? `<input type="checkbox" ${u.is_lead ? 'checked' : ''} title="팀장: 팀 주간보고서(제출된 주간보고서 취합)를 봅니다" onchange="userLead('${u.id}', this.checked)">` : '-'}</td>
    <td class="c">${act(u)}</td></tr>`;
  $('users-list').innerHTML = `<table class="cl-table sm-table sh-table sh-inhead">
    <colgroup><col style="width:96px"><col style="width:15%"><col style="width:13%"><col style="width:13%"><col style="width:10%"><col><col style="width:140px"><col style="width:60px"><col style="width:150px"></colgroup>
    <thead><tr><th class="c">상태</th><th>이름</th><th>아이디</th><th>부서</th><th>직급</th><th>이메일</th><th>가입 신청</th><th class="c">팀장</th><th class="c">관리</th></tr></thead>
    <tbody>${list.map(row).join('')}</tbody></table>`;
}
async function userLead(id, on){
  try { await _apiSend('POST', `/api/auth/users/${id}/lead`, {on}); toast(on ? '팀장으로 지정했습니다 (그 계정은 다시 로그인하거나 새로고침하면 메뉴가 보입니다)' : '팀장 지정을 풀었습니다'); }
  catch(e){ toast('처리 실패: ' + e.message); }
  const me = await api.get('/api/auth/me').catch(() => null);
  if(me && IS_LEAD !== !!me.is_lead){ IS_LEAD = !!me.is_lead; document.querySelectorAll('.nav-item[data-lead]').forEach(n => n.style.display = IS_LEAD ? '' : 'none'); }
  renderUsers();
}
async function userAct(id, what){
  const msg = {suspend:'이 계정의 사용을 중지할까요? 로그인이 막히고 지금 로그인된 화면도 끊깁니다. 데이터는 그대로 남습니다.',
               delete:'이 가입 신청을 삭제할까요?'}[what];
  if(msg && !confirm(msg)) return;
  try {
    if(what === 'delete') await _apiSend('DELETE', `/api/auth/users/${id}`);
    else await _apiSend('POST', `/api/auth/users/${id}/${what}`);
    toast({approve:'승인했습니다', suspend:'사용 중지했습니다', delete:'삭제했습니다'}[what]);
  } catch(e){ toast('처리 실패: ' + e.message); }
  renderUsers();
}

// 내 정보 수정 (부서·직급·이메일)
async function openProfile(){
  let p;
  try { p = await _apiSend('GET', '/api/auth/profile'); } catch(e){ toast('내 정보를 불러오지 못했습니다'); return; }
  $('pf-user').value = p.username; $('pf-name').value = p.engineer_name;
  $('pf-dept').value = p.dept; $('pf-position').value = p.position; $('pf-email').value = p.email;
  $('pf-err').textContent = '';
  openModal('modal-profile');
  $('pf-dept').focus();
}
async function saveProfile(){
  const dept=$('pf-dept').value.trim(), position=$('pf-position').value.trim(), email=$('pf-email').value.trim(), err=$('pf-err');
  if(!dept||!position||!email){err.textContent='부서, 직급, 이메일을 모두 입력해주세요';return}
  if(!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)){err.textContent='이메일 형식이 올바르지 않습니다';return}
  try { await _apiSend('PUT','/api/auth/profile',{dept,position,email}); }
  catch(e){ err.textContent=e.message; return }
  closeModal('modal-profile');
  toast('내 정보를 저장했습니다');
}
// ── 아침 알림 설정 (routers/notify.py) ──
const _ntBase = () => `/api/engineers/${ENG_ID}/notify`;
function _ntShow(d){
  $('nt-cur').textContent = d.has_webhook ? `· 저장됨: ${d.kind} (${d.webhook_host})` : '· 저장된 주소 없음';
  $('nt-time').value = d.send_time; $('nt-weekdays').checked = d.weekdays_only; $('nt-enabled').checked = d.enabled;
  $('nt-url').value = ''; $('nt-clear').checked = false; $('nt-mention').value = d.mention || '';
  $('nt-last').textContent = d.last_result ? `마지막 결과: ${d.last_result}` : '';
}
async function openNotify(){
  let d;
  try { d = await _apiSend('GET', _ntBase()); } catch(e){ toast('알림 설정을 불러오지 못했습니다'); return; }
  _ntShow(d); $('nt-err').textContent = '';
  openModal('modal-notify');
  $('nt-prev').textContent = '불러오는 중…';
  try {
    const p = await _apiSend('GET', _ntBase() + '/preview');
    $('nt-prev').innerHTML = `<b>${esc(p.title)}</b>` + p.sections.map(x => `<div class="nt-sec"><b>${esc(x.head)}</b>${x.lines.map(l => `<div>• ${esc(l)}</div>`).join('')}</div>`).join('');
  } catch(e){ $('nt-prev').textContent = '미리보기를 만들지 못했습니다: ' + e.message; }
}
async function saveNotify(silent){
  const body = {send_time: $('nt-time').value || '08:00', weekdays_only: $('nt-weekdays').checked, enabled: $('nt-enabled').checked, mention: $('nt-mention').value.trim()};
  const url = $('nt-url').value.trim();
  if($('nt-clear').checked){ body.webhook = ''; body.enabled = false; }
  else if(url) body.webhook = url;
  try { _ntShow(await _apiSend('PUT', _ntBase(), body)); $('nt-err').textContent = ''; if(!silent) toast('알림 설정을 저장했습니다'); return true; }
  catch(e){ $('nt-err').textContent = e.message; return false; }
}
async function notifyTest(){
  if(!(await saveNotify(true))) return;     // 새로 넣은 주소·멘션을 먼저 저장
  try { await _apiSend('POST', _ntBase() + '/test'); toast('시험 알림을 보냈습니다. 메신저를 확인해 주세요'); $('nt-err').textContent = '';
        _ntShow(await _apiSend('GET', _ntBase())); }
  catch(e){ $('nt-err').textContent = e.message; }
}

function openChangePw(){
  ['cp-cur','cp-new','cp-new2'].forEach(i=>$(i).value='');
  $('cp-err').textContent='';
  openModal('modal-change-pw');
  $('cp-cur').focus();
}
async function saveChangePw(){
  const cur=$('cp-cur').value, nw=$('cp-new').value, nw2=$('cp-new2').value, err=$('cp-err');
  if(!cur||!nw||!nw2){err.textContent='모든 항목을 입력해주세요';return}
  if(nw.length<8){err.textContent='새 비밀번호는 8자 이상이어야 합니다';return}
  if(nw!==nw2){err.textContent='새 비밀번호가 서로 다릅니다';return}
  try { await _apiSend('POST','/api/auth/password',{current_password:cur,new_password:nw}); }
  catch(e){ err.textContent=e.message; return }
  closeModal('modal-change-pw');
  toast('비밀번호를 변경했습니다');
}
// 대시보드 머리말: 제목 + "이름 님 · 오늘 날짜", 오른쪽에 사이트·장비 수
function _dashHead(d){
  const now = new Date();
  const today = `${now.getFullYear()}년 ${now.getMonth()+1}월 ${now.getDate()}일 (${'일월화수목금토'[now.getDay()]})`;
  $('dash-title').innerHTML = `
    <div class="dash-h-main">
      <div class="dash-h-title">대시보드</div>
      <div class="dash-h-sub"><b>${esc(ENG_NAME)}</b> 님<span class="dash-h-dot"></span>${today}</div>
    </div>
    <div class="dash-h-stats">
      <span class="dash-stat"><em>사이트</em><b>${d ? d.site_count : '-'}</b></span>
      <span class="dash-stat"><em>장비</em><b>${d ? d.device_count : '-'}</b></span>
    </div>`;
}
function initApp(){
  $('auth-wrap').style.display='none';$('main-app').style.display='flex';
  $('sidebar-eng-name').textContent=ENG_NAME;
  const av=$('sidebar-avatar'); if(av) av.textContent=ENG_NAME.charAt(0);
  closeUserMenu();
  // 관리자 전용 메뉴(개발 체크리스트)는 관리자에게만 보인다. 서버도 관리자가 아니면 거절한다
  document.querySelectorAll('.nav-item[data-admin]').forEach(n => n.style.display = IS_ADMIN ? '' : 'none');
  if(!IS_ADMIN && document.querySelector('.page.active[data-admin]')){ const n = document.querySelector('.nav-item[data-page="dashboard"]'); if(n) n.click(); }
  // 팀장 메뉴(팀 주간보고서)는 팀장에게만 (계정 관리에서 관리자가 지정, 서버도 팀장이 아니면 거절)
  document.querySelectorAll('.nav-item[data-lead]').forEach(n => n.style.display = IS_LEAD ? '' : 'none');
  if(!IS_LEAD && document.querySelector('.page.active[data-lead]')){ const n = document.querySelector('.nav-item[data-page="dashboard"]'); if(n) n.click(); }
  if(IS_ADMIN) _usersBadge();
  _dashHead();
  // 새로고침해도 보던 화면으로: 주소 끝 #페이지 (없거나 권한 없는 화면이면 대시보드)
  _navTo(_navFromHash() || 'dashboard', true);
}
// 주소의 #페이지 → 열 수 있는 메뉴면 그 이름
function _navFromHash(){
  const page = decodeURIComponent(location.hash.slice(1));
  const n = page && document.querySelector(`.nav-item[data-page="${CSS.escape(page)}"]`);
  return n && n.style.display !== 'none' ? page : '';
}
let _navNoPush = false;
function _navTo(page, replace){
  const n = document.querySelector(`.nav-item[data-page="${CSS.escape(page)}"]`); if(!n) return;
  _navNoPush = replace ? 'replace' : true;
  n.click();
  _navNoPush = false;
}
// 브라우저 뒤로/앞으로 = 화면 이동
window.addEventListener('popstate', () => { if(!ENG_ID) return; const p = _navFromHash(); _navTo(p || 'dashboard', !p); });   // 모르는 #주소면 대시보드로 바꿔 씀

// ── NAV ───────────────────────────────────
document.querySelectorAll('.nav-item').forEach(el=>{
  el.addEventListener('click',()=>{
    document.querySelectorAll('.nav-item').forEach(n=>n.classList.remove('active'));
    document.querySelectorAll('.page').forEach(p=>p.classList.remove('active'));
    el.classList.add('active');
    const page=el.dataset.page;
    $('page-'+page).classList.add('active');
    // 지금 화면을 주소에 남긴다 (새로고침·뒤로 가기용). 메뉴를 누르면 기록 추가, 새로고침·뒤로 가기로 온 것은 바꾸기만
    if(location.hash !== '#' + page){
      if(_navNoPush === true) {}
      else if(_navNoPush === 'replace') history.replaceState(null, '', '#' + page);
      else history.pushState(null, '', '#' + page);
    } 
    if(page==='dashboard')      renderDashboard();
    if(page==='checklist')      renderChecklistPage();
    if(page==='sites')          renderSites();
    if(page==='schedule-mgmt'){ _smYM=_ymd(new Date()).slice(0,7); renderSchedMgmt(); }
    if(page==='projects')       renderProjects();
    if(page==='technotes')      renderTechNotes();
    if(page==='work-plan')      renderWorkPlans();
    if(page==='incidents')      renderIncidents();
    if(page==='service-history') renderServiceHistory();
    if(page==='weekly-report')  renderWeeklyReport();
    if(page==='team-report')    renderTeamReport();
    if(page==='dev-checklist')  loadDevChecklist();
    if(page==='portal-plan')    renderPortalPlan();
    if(page==='users')          renderUsers();
    if(page==='gcal')           renderGcal();
    if(page==='lab')            renderLab();
    if(page==='eos')            renderEos();
    if(page==='license')        renderLicenses();
    if(page==='docs')           renderDocs();
  });
});

// ── DETAIL TABS ───────────────────────────
document.querySelectorAll('.tab[data-dtab]').forEach(t=>{
  t.addEventListener('click',()=>{
    document.querySelectorAll('.tab[data-dtab]').forEach(x=>x.classList.remove('active'));
    document.querySelectorAll('[id^="dtab-"]').forEach(x=>x.classList.remove('active'));
    t.classList.add('active');
    $('dtab-'+t.dataset.dtab).classList.add('active');
  });
});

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
// '할 일' 카드: 확인할 것(자동) / 사이트 이슈 / 체크리스트 탭. 사용자가 탭을 고르기 전에는 건수가 있는 첫 탭을 보여 준다.
let _dashTask = 'todo', _dashTaskPicked = false;
function switchDashTask(tab, picked){
  _dashTask = tab; if(picked) _dashTaskPicked = true;
  document.querySelectorAll('[data-dtask]').forEach(b => b.classList.toggle('active', b.dataset.dtask === tab));
  document.querySelectorAll('[data-dtask-pane]').forEach(p => p.style.display = p.dataset.dtaskPane === tab ? '' : 'none');
  $('dash-task-add').style.display = tab === 'todo' ? 'none' : '';
  $('dash-task-add').title = tab === 'issue' ? '사이트 이슈 추가' : '체크리스트 항목 추가';
}
function dashTaskAdd(){ _dashTask === 'issue' ? $('btn-add-issue').click() : openAddCLItem(); }
function dashTaskShow(tab){ switchDashTask(tab, true); $('dash-task-card').scrollIntoView({behavior:'smooth', block:'center'}); }
function _dashTaskCounts(){   // 탭 옆 건수 + 제목 옆 합계, 기본 탭 고르기
  const n = {todo: (_dashData?.todo || []).length, issue: (_allIssues || []).length, cl: (_allCLItems || []).filter(i => !i.done).length};
  const tag = (id, v) => { $(id).textContent = v || ''; };   // 체크리스트 '할 일 n' 탭과 같은 모양
  tag('dash-todo-cnt', n.todo); tag('dash-issue-cnt', n.issue); tag('dash-cl-cnt', n.cl);
  $('dash-task-cnt').textContent = [n.todo && `확인 ${n.todo}가지`, n.issue && `이슈 ${n.issue}건`, n.cl && `체크 ${n.cl}건`].filter(Boolean).join(' · ');
  if(!_dashTaskPicked) switchDashTask(['todo', 'issue', 'cl'].find(k => n[k]) || 'todo');
  else switchDashTask(_dashTask);
}
// '확인할 것' (routers/dashboard.py _todo): 줄 클릭 = 그 화면으로 (사이트·프로젝트는 그 조건으로 거른 채)
function renderDashTodo(){
  const list = _dashData?.todo || [];
  _dashTaskCounts();
  $('dash-todo').innerHTML = list.length ? '' : '<div class="empty">확인할 것이 없습니다</div>';
  if(list.length) $('dash-todo').innerHTML = list.map((t, i) => `
    <div class="wk-row clickable" onclick="dashTodoGo(${i})" title="눌러서 해당 화면으로 이동">
      <span class="wk-title" title="${esc(t.label + (t.detail ? ' — ' + t.detail : ''))}">${esc(t.label)}${t.detail ? `<span class="wk-note">${esc(t.detail)}</span>` : ''}</span>
      <span class="badge ${/^(late|weekly|team|check)/.test(t.key) ? 'b-red' : 'b-amber'}">${t.count}${t.key.startsWith('weekly') ? '주' : t.key.startsWith('team') ? '명' : '건'}</span>
    </div>`).join('');
}
function dashTodoGo(i){
  const t = (_dashData?.todo || [])[i]; if(!t) return;
  if(t.go === 'entry') return openEntry(t.arg, undefined, t.tab || undefined);   // 캘린더 건: 입력 창을 바로 엶(저장하면 확인 끝)
  if(t.go === 'sites'){ _siteArchived = false; _siteFilter = t.arg; }
  if(t.go === 'projects'){ _projTab = t.arg; _projYearAll = true; }
  if(t.go === 'weekly-report') _wrStart = t.arg;
  if(t.go === 'team-report') _trStart = t.arg;
  document.querySelector(`.nav-item[data-page="${t.go}"]`)?.click();   // 메뉴 클릭과 같게(주소 #화면 남김)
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
  w.schedules.forEach(x => { const done = x.status === '완료'; items.push({kind:'sched', done, day:x.sched_date.slice(0,10), title:x.title, note:note(x.memo), site:x.site_name,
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

// ── 워런티 ────────────────────────────────
// ── 대시보드: 프로젝트 현황 (완료 전 프로젝트의 진행률, 없으면 최근 완료 건) ──
function renderDashProjects(){
  const pj = _dashData?.projects || { active: [], recent_done: [] };
  const today = _ymd(new Date());
  const cnt = st => pj.active.filter(p => p.status === st).length;
  $('dash-proj-cnt').innerHTML = pj.active.length
    ? [['진행 중', '#2563eb'], ['진행 대기', '#64748b'], ['보류', '#d97706']].filter(([st]) => cnt(st))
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
  $('dash-projects').innerHTML = pj.active.length ? pj.active.map(p => row(p, false)).join('')
    : `<div class="empty" style="padding:10px 4px 12px">진행 중인 프로젝트가 없습니다</div>`
      + (pj.recent_done.length ? `<div class="dp-sub">최근 완료</div>${pj.recent_done.map(p => row(p, true)).join('')}` : '');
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
  $('dash-eos-card').style.display = all.length ? '' : 'none';
  $('dash-eos-cnt').innerHTML = all.length
    ? [`<span style="color:var(--slate-600)">${new Set(all.map(x=>x.site_id)).size}곳</span>`, n('end') + n('ext') ? `<span style="color:var(--red-600)">종료 ${n('end') + n('ext')}</span>` : '', n('soon') ? `<span style="color:var(--amber-600)">1년 이내 ${n('soon')}</span>` : '']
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
  $('dash-warranty-cnt').innerHTML = all.length
    ? `<span style="color:#d97706">90일 이내 ${soon.length}</span><span class="sep">·</span><span style="color:#dc2626">만료 ${expired.length}</span>` : '';
  const row = w => {
    const dd = w.warranty_days;
    const bc = dd <= 30 ? 'b-red' : 'b-amber';
    return `<div class="w-alert ${dd<=0?'expired':''}" style="cursor:pointer" title="사이트 장비 보기" onclick="openSiteDetail('${w.site_id}','devices')">
      <div style="flex:1;min-width:0"><div style="font-weight:500;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(w.name)}</div>
      <div style="font-size:11px;opacity:.8">${esc(w.site_name)} · ${esc(w.kind || '워런티')} ${esc(w.warranty)}</div></div>
      <span class="badge ${dd<=0?'b-red':bc}">${dd<=0 ? `만료 ${-dd}일` : 'D-'+dd}</span></div>`;
  };
  const el = $('dash-warranty');
  if(!all.length){ el.innerHTML = '<div class="empty" style="padding:14px">지원 만료 임박 장비 없음</div>'; return; }
  el.innerHTML = (soon.length ? soon.map(row).join('') : '<div class="empty" style="padding:8px">90일 이내 만료 예정 장비 없음</div>')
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
  // 한 줄 높이의 낮은 카드: 왼쪽에 이름·보조 설명, 오른쪽에 숫자
  const pct = ss.total ? Math.round(ss.done / ss.total * 100) : 0;
  $('dash-metrics').innerHTML = `
    <div class="metric m-blue" style="cursor:pointer" title="점검 일정 메뉴로 이동" onclick="document.querySelector('.nav-item[data-page=\\'schedule-mgmt\\']').click()">
      <div class="dm-text"><div class="metric-label">이번 달 점검</div>
        <div class="dm-sub"><span class="prog-wrap"><span class="prog-bar" style="width:${pct}%"></span></span>${pct}%</div></div>
      <div class="metric-value">${ss.done}<small>/${ss.total}</small></div></div>
    <div class="metric m-amber" style="cursor:pointer" title="체크리스트 할 일 보기" onclick="switchDashCL('todo');dashTaskShow('cl')">
      <div class="dm-text"><div class="metric-label">체크리스트 남은 항목</div>
        <div class="dm-sub">월간 ${byCat('월간')} · 분기 ${byCat('분기')} · 일반 ${byCat('일반')}</div></div>
      <div class="metric-value" style="${todo.length?'color:#d97706':''}">${todo.length}<small>건</small></div></div>
    <div class="metric m-red" style="cursor:pointer" title="사이트 이슈 보기" onclick="dashTaskShow('issue')">
      <div class="dm-text"><div class="metric-label">미해결 이슈</div>
        <div class="dm-sub">긴급·높음 ${hot}건</div></div>
      <div class="metric-value" style="${hot?'color:#dc2626':''}">${issues.length}<small>건</small></div></div>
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
  if($('dash-task-cnt')) _dashTaskCounts();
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

// ── SITE CHECKLIST ────────────────────────
let _clData = [], _clCat = '', _clNoSiteOpen = false;
const CL_BADGE = {'월간':'b-blue', '분기':'b-purple', '일반':'b-gray'};

async function renderChecklistPage(){
  try {
    _clData = (await api.get(`/api/engineers/${ENG_ID}/site-checklist`))
      .sort((x, y) => x.site_name.localeCompare(y.site_name, 'ko'));
  } catch(e) {
    console.error('체크리스트 조회 실패:', e);
    $('cl-content').innerHTML = '<div class="empty">체크리스트를 불러오지 못했습니다</div>';
    return;
  }
  const sel = $('cl-site-sel'), prev = sel.value;
  sel.innerHTML = '<option value="">전체 사이트</option>' + _clData.map(s =>
    `<option value="${s.site_id}">${esc(s.site_name)}${s.items.length ? ` (${s.items.filter(i => !i.done).length}/${s.items.length})` : ''}</option>`).join('');
  if([...sel.options].some(o => o.value === prev)) sel.value = prev;
  drawChecklist();
}
const renderChecklist = renderChecklistPage;

function clSetCat(cat){
  _clCat = cat;
  document.querySelectorAll('[data-clcat]').forEach(b => b.classList.toggle('active', b.dataset.clcat === cat));
  drawChecklist();
}

function drawChecklist(){
  const el = $('cl-content');
  const siteId = $('cl-site-sel').value, todoOnly = $('cl-todo-only').checked;
  const groups = _clData.filter(s => !siteId || s.site_id === siteId);
  const all = groups.flatMap(s => s.items);

  // 주기별 요약 카드 (누르면 해당 주기만 보기)
  const now = new Date();
  const sample = {'월간':`${now.getMonth()+1}월`, '분기':`${Math.ceil((now.getMonth()+1)/3)}분기`, '일반':'상시'};
  const note = {'월간':'매월 1일 자동 초기화', '분기':'분기 첫날 자동 초기화', '일반':'한 번 완료하면 유지'};
  $('cl-summary').innerHTML = CL_CATS.map(c => {
    const its = all.filter(i => i.category === c), done = its.filter(i => i.done).length;
    const p = its[0];
    const left = its.length - done;
    const due = p && p.due ? `${p.due.slice(5).replace('-', '/')} 마감${left ? ` - ${p.days_left <= 0 ? '오늘' : 'D-' + p.days_left}` : ''}` : (c === '일반' ? '기한 없음' : note[c]);
    const state = !its.length ? '' : left ? (p.days_left !== null && p.days_left <= 7 ? 'warn' : '') : 'ok';
    return `<div class="cl-sum ${state} ${_clCat === c ? 'active' : ''}" onclick="clSetCat(_clCat==='${c}'?'':'${c}')" title="${note[c]}">
      <div class="cl-sum-top"><span class="cl-sum-name">${c} - ${esc(p?.period || sample[c])}</span><span class="cl-sum-due">${due}</span></div>
      <div class="cl-sum-val">${its.length ? `${done}<small> / ${its.length} 완료</small>` : '<small>항목 없음</small>'}</div>
      <div class="prog-wrap"><div class="prog-bar" style="width:${its.length ? Math.round(done / its.length * 100) : 0}%"></div></div>
    </div>`;
  }).join('');

  const order = i => CL_CATS.indexOf(i.category) + (i.done ? 10 : 0);
  // 마감 날짜는 위 요약 카드에 있으므로 칸에는 남은 날만 (7일 이내 주황, 3일 이내 빨강). 날짜는 마우스를 올리면 보인다
  const status = i => i.done
    ? `<span class="cl-st ok">✓ ${i.period ? esc(i.period) + ' ' : ''}완료</span>`
    : i.due ? `<span title="${i.due.slice(5).replace('-', '/')} 마감">${_clDue(i)}</span>`
    : `<span class="cl-st mute">기한 없음</span>`;
  const row = i => `
    <tr class="${i.done ? 'done' : ''}">
      <td class="c"><input type="checkbox" ${i.done ? 'checked' : ''} onchange="toggleCL('${i.id}',this.checked)"></td>
      <td><span class="badge ${CL_BADGE[i.category] || 'b-gray'}">${esc(i.category)}</span></td>
      <td class="cl-text">${esc(i.text)}</td>
      <td class="cl-due-cell">${status(i)}</td>
      <td class="c cl-act"><button class="icon-btn edit" title="수정" onclick="openEditCL('${i.id}')">${ICO_EDIT}</button><button class="icon-btn del" title="삭제" onclick="deleteCL('${i.id}')">${ICO_DEL}</button></td>
    </tr>`;
  const msgRow = html => `<tr class="cl-msg"><td colspan="5">${html}</td></tr>`;

  const body = groups.map(s => {
    const inCat = s.items.filter(i => !_clCat || i.category === _clCat);
    if(!inCat.length && !siteId) return '';
    const done = inCat.filter(i => i.done).length;
    const show = inCat.filter(i => !todoOnly || !i.done).sort((x, y) => order(x) - order(y));
    if(!show.length && !siteId) return '';
    const prog = !inCat.length ? '' : done === inCat.length
      ? `<span class="cl-site-prog ok">✓ 모두 완료 (${done}/${inCat.length})</span>`
      : `<span class="cl-site-prog">${inCat.length - done}건 남음 (${done}/${inCat.length})</span>`;
    return `<tr class="cl-grp"><td colspan="5"><div class="cl-site-head">
        <span class="cl-site-name">${esc(s.site_name)}</span>${prog}
        <button class="btn btn-sm" onclick="openAddCLItem('${s.site_id}')">+ 추가</button>
      </div></td></tr>
      ${show.length ? show.map(row).join('')
        : msgRow(!inCat.length ? (_clCat ? `${_clCat} 항목이 없습니다` : '등록된 항목이 없습니다') : '✓ 남은 항목이 없습니다')}`;
  }).join('');

  const table = `<div class="cl-panel"><table class="cl-table">
    <thead><tr><th class="c" style="width:52px">완료</th><th style="width:64px">주기</th><th>항목</th><th style="width:110px">마감</th><th class="c" style="width:86px">관리</th></tr></thead>
    <tbody>${body || msgRow(!all.length
      ? '등록된 체크리스트가 없습니다. 매월·분기마다 반복하는 일을 등록해 두면 주기가 바뀔 때 자동으로 다시 할 일이 됩니다.'
      : todoOnly ? '✓ 남은 항목이 없습니다' : '조건에 맞는 항목이 없습니다')}</tbody></table></div>`;

  // 체크리스트가 하나도 없는 사이트는 아래 상자에 모아서 표시
  const emptySites = siteId ? [] : groups.filter(s => !s.items.length);
  // 체크리스트가 없는 사이트: 한 줄로 접어 두고 누르면 펼친다 (펼침 상태는 다시 그려도 유지)
  const emptyBox = emptySites.length ? `<details class="cl-panel cl-nosite" ${_clNoSiteOpen ? 'open' : ''} ontoggle="_clNoSiteOpen=this.open">
    <summary class="cl-nosite-title">체크리스트가 없는 사이트 - ${emptySites.length}곳 <span>펼쳐서 이름을 누르면 항목을 추가합니다</span></summary>
    <div class="cl-nosite-list">${emptySites.map(s => `<button class="cl-chip" onclick="openAddCLItem('${s.site_id}')">+ ${esc(s.site_name)}</button>`).join('')}</div></details>` : '';

  el.innerHTML = table + emptyBox;
}

async function _fillCLSiteSel(selected=''){
  try {
    const sites = await api.get(`/api/engineers/${ENG_ID}/sites`);
    $('cl-item-site').innerHTML = '<option value="">— 사이트 선택 —</option>' +
      _liveSites(sites, selected).map(s => `<option value="${s.id}" ${s.id===selected?'selected':''}>${esc(s.name)}</option>`).join('');
  } catch(e) {
    $('cl-item-site').innerHTML = '<option value="">사이트 로딩 실패</option>';
  }
}
async function openAddCLItem(siteId){
  $('cl-modal-title').textContent='체크리스트 항목 추가';
  $('cl-item-id').value=''; $('cl-text').value='';
  const onPage = $('page-checklist').classList.contains('active');
  $('cl-cat').value = (onPage && _clCat) || '월간';
  // 체크리스트 화면에서는 선택된 사이트, 대시보드에서는 사이트 필터 값을 기본으로
  const pre = (typeof siteId === 'string' && siteId) || (onPage ? $('cl-site-sel').value : $('dcl-site').value);
  await _fillCLSiteSel(pre);
  $('cl-item-site').disabled = false;
  openModal('modal-cl-item');
  setTimeout(() => $('cl-text').focus(), 50);
}
async function openEditCL(item){
  if(typeof item === 'string') item = _clData.flatMap(s => s.items).find(i => i.id === item);
  if(!item) return;
  $('cl-modal-title').textContent='항목 수정';
  $('cl-item-id').value=item.id; $('cl-text').value=item.text; $('cl-cat').value=item.category;
  await _fillCLSiteSel(item.site_id);
  $('cl-item-site').disabled = true;   // 사이트 이동은 지원하지 않음
  openModal('modal-cl-item');
}
function _refreshCL(){
  if($('page-checklist').classList.contains('active')) renderChecklist();
  if($('page-dashboard').classList.contains('active')) loadDashCL();
}
async function saveCLItem(){
  const text=$('cl-text').value.trim(), siteId=$('cl-item-site').value;
  if(!siteId){toast('사이트를 선택해주세요');return}
  if(!text){toast('내용을 입력해주세요');return}
  const id=$('cl-item-id').value;
  const url = id ? `/api/engineers/${ENG_ID}/site-checklist/${id}` : `/api/engineers/${ENG_ID}/site-checklist`;
  const body = id ? {text, category:$('cl-cat').value} : {site_id:siteId, text, category:$('cl-cat').value};
  try {
    const r = await fetch(url, {method: id ? 'PATCH' : 'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
    if(!r.ok) throw new Error(`HTTP ${r.status}`);
  } catch(e) {
    console.error('체크리스트 저장 실패:', e);
    toast('저장 실패: 서버 오류가 발생했습니다.');
    return;
  }
  closeModal('modal-cl-item');
  _refreshCL(); toast(id?'항목 수정됨':'항목 추가됨');
}
async function toggleCL(id,checked){
  try {
    const res = await _apiSend('PATCH', `/api/engineers/${ENG_ID}/site-checklist/${id}`, {done:checked});
    const item = _clData.flatMap(s => s.items).find(i => i.id === id);
    if(item) Object.assign(item, res);
    toast(checked ? '완료 처리됨' : '완료 취소됨');
  } catch(e) { toast('변경 실패: ' + e.message); }
  renderChecklistPage();
}
async function deleteCL(id){
  if(!confirm('항목을 삭제하시겠습니까?'))return;
  await api.del(`/api/engineers/${ENG_ID}/site-checklist/${id}`);
  _refreshCL(); toast('삭제됨');
}

// ── SITES ─────────────────────────────────
let _sites = [];
async function renderSites(){
  try { _sites = await api.get(`/api/engineers/${ENG_ID}/sites`); }
  catch(e){ $('site-list').innerHTML = '<div class="empty" style="color:#dc2626">사이트 목록을 불러오지 못했습니다</div>'; return; }
  drawSites();
}
let _siteFilter = '';      // 요약 칸을 눌러 고른 조건: '' | open_issues | late_sched | check_missing | contract_due | checklist_todo | expiring_count | eos_count | os_missing | os_unknown
let _siteArchived = false; // 보관한 사이트 보기
function siteFilter(k){ _siteFilter = _siteFilter === k ? '' : k; drawSites(); }
function siteShowArchived(on){ _siteArchived = on; _siteFilter = ''; drawSites(); }
// 사이트 선택 칸: 보관한 사이트는 빼되 지금 고른 사이트는 남긴다
const _liveSites = (sites, keep = '') => sites.filter(s => !s.archived || s.id === keep);
function exportSites(){ location.href = `/api/engineers/${ENG_ID}/sites/export/all${_siteArchived ? '?archived=true' : ''}`; }
function _contractTxt(s){
  if(!s.contract_start && !s.contract_end) return '';
  return `계약 ${s.contract_start || '?'} ~ ${s.contract_end || ''}${s.check_cycle ? ` · ${s.check_cycle} 점검` : ''}`;
}
function drawSites(){
  const q = ($('site-search').value || '').trim().toLowerCase();
  const el = $('site-list');
  const live = _sites.filter(s => !s.archived), nArch = _sites.length - live.length;
  const base = _siteArchived ? _sites.filter(s => s.archived) : live;
  const sum = k => base.reduce((a, s) => a + (s[k] || 0), 0);
  const FILTERS = [['open_issues','미해결 이슈','red'], ['late_sched','점검 지연','red'], ['check_missing','점검 누락','red'], ['contract_due','계약 만료·임박','amber'],
                   ['checklist_todo','체크리스트','amber'], ['expiring_count','지원 만료·임박','amber'], ['eos_count','OS 지원 종료','red'], ['os_missing','OS 미입력','amber'], ['os_unknown','OS 버전 확인','amber']];
  $('site-summary').innerHTML =
      `<div class="wr-sum-i"><span>사이트</span><b>${base.length}</b></div>`
    + `<div class="wr-sum-i"><span>장비</span><b>${sum('device_count')}</b></div>`
    + FILTERS.map(([k, name, cls]) => { const v = _siteArchived ? 0 : sum(k), n = base.filter(s => s[k]).length;   // 보관한 사이트는 확인할 것을 세지 않음
        return `<div class="wr-sum-i st-f ${v ? cls : 'zero'}${_siteFilter === k ? ' on' : ''}" ${v ? `onclick="siteFilter('${k}')" title="눌러서 해당 사이트만 보기 (다시 누르면 해제)"` : ''}>
          <span>${name}${v ? ` <em>${n}곳</em>` : ''}</span><b>${v}</b></div>`; }).join('');
  const list = base.filter(s => (!q || [s.name, s.location, s.manager, s.contact, s.memo].some(v => (v || '').toLowerCase().includes(q)))
                               && (!_siteFilter || s[_siteFilter]));
  const fname = (FILTERS.find(f => f[0] === _siteFilter) || [])[1];
  $('site-list-sub').innerHTML = `${_siteArchived ? '<b>보관한 사이트</b> ' : ''}${list.length}곳${fname ? ` · <b>${fname}</b> 있는 사이트만 <a href="#" onclick="siteFilter('');return false">전체 보기</a>` : ''} · 줄을 누르면 상세 화면을 엽니다`
    + (_siteArchived ? ` · <a href="#" onclick="siteShowArchived(false);return false">사용 중인 사이트 보기</a>`
                     : nArch ? ` · <a href="#" onclick="siteShowArchived(true);return false">보관한 사이트 ${nArch}곳</a>` : '');
  if(!list.length){ el.innerHTML = `<div class="empty">${base.length ? '조건에 맞는 사이트가 없습니다' : _siteArchived ? '보관한 사이트가 없습니다' : '사이트가 없습니다. [+ 사이트 추가]로 등록해주세요'}</div>`; return; }
  const none = '<span class="lab-none">-</span>';
  el.innerHTML = `<div class="svh-table-wrap"><table class="wr-tbl st-tbl">
    <thead><tr><th style="width:19%">사이트</th><th>위치</th><th style="width:9%">담당자</th><th style="width:13%">연락처</th>
      <th class="c" style="width:56px">장비</th><th class="c" style="width:92px" title="이번 달 점검 일정 완료 / 전체">이번 달 점검</th><th style="width:17%">확인할 것</th><th class="act-h" style="width:84px">관리</th></tr></thead>
    <tbody>${list.map(s => {
      const badges = [
        s.open_issues ? `<span class="badge b-red" title="미해결 이슈">이슈 ${s.open_issues}</span>` : '',
        s.late_sched ? `<span class="badge b-red" title="날짜가 지난 미완료 점검">점검 지연 ${s.late_sched}</span>` : '',
        s.check_missing ? `<span class="badge b-red" title="${s.check_cycle} 점검 계약인데 ${esc(s.check_missing_label)} 점검 일정이 없습니다">${esc(s.check_missing_label)} 점검 없음</span>` : '',
        s.contract_due ? `<span class="badge ${s.contract_days < 0 ? 'b-red' : 'b-amber'}" title="유지보수 계약 종료 ${esc(s.contract_end)}">${s.contract_days < 0 ? '계약 만료' : '계약 D-' + s.contract_days}</span>` : '',
        s.checklist_todo ? `<span class="badge b-amber" title="이번 주기에 남은 체크리스트">체크 ${s.checklist_todo}</span>` : '',
        s.expiring_count ? `<span class="badge b-amber" title="지원(워런티·백계약·자체 유지보수)이 끝났거나 90일 안에 끝나는 장비 (철수 제외)">지원 ${s.expiring_count}</span>` : '',
        s.eos_count ? `<span class="badge b-red" title="OS 지원 종료(EOL)·1년 안에 종료되는 장비 (OS별 EOS 현황 기준)">OS ${s.eos_count}</span>` : '',
        s.os_missing ? `<span class="badge b-gray" title="OS 칸이 비어 있는 서버 (철수 제외, SAN·스토리지·네트워크·기타는 세지 않음) — 장비 리스트의 엑셀 올리기로 한 번에 채울 수 있습니다">OS 미입력 ${s.os_missing}</span>` : '',
        s.os_unknown ? `<span class="badge b-gray" title="OS 는 적었지만 버전을 알 수 없어 지원 종료를 확인하지 못하는 장비 — 'Windows Server 2019', 'RHEL 8.6', 'AIX 7.2 TL05'처럼 버전까지 적어 주세요">OS 버전 확인 ${s.os_unknown}</span>` : '',
      ].filter(Boolean).join(' ');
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
  return ms.done === ms.total
    ? `<span class="st-ms ok" title="이번 달 점검 ${ms.total}건 모두 완료">✓ 완료</span>`
    : `<span class="st-ms" title="이번 달 점검 ${ms.total}건 중 ${ms.done}건 완료">${ms.done} / ${ms.total}</span>`;
}
$('site-search').addEventListener('input', () => { clearTimeout(window._siteT); window._siteT = setTimeout(drawSites, 150); });

function openAddSite(){
  $('site-modal-title').textContent = '사이트 추가';
  $('s-id').value = '';
  ['s-name','s-loc','s-mgr','s-contact','s-memo','s-cstart','s-cend','s-cycle'].forEach(id => $(id).value = '');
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
  $('s-cstart').value = s.contract_start || ''; $('s-cend').value = s.contract_end || ''; $('s-cycle').value = s.check_cycle || '';
  $('s-archived').checked = !!s.archived; $('s-archived-row').style.display = '';
  $('s-name-note').style.display = '';
  openModal('modal-add-site');
}
async function _apiSend(method, url, body){
  const r = await fetch(url, {method, headers:{'Content-Type':'application/json'}, body: body === undefined ? undefined : JSON.stringify(body)});
  let data = null; try { data = await r.json(); } catch(e) {}
  if(!r.ok){
    const msg = (data && typeof data.detail === 'string') ? data.detail
      : r.status === 401 ? '로그인이 필요합니다. 다시 로그인해주세요.' : `서버 오류 (HTTP ${r.status})`;
    throw new Error(msg);
  }
  return data;
}
async function saveSite(){
  const name = $('s-name').value.trim();
  if(!name){ toast('사이트명을 입력해주세요'); return; }
  const id = $('s-id').value;
  const body = {name, location:$('s-loc').value, manager:$('s-mgr').value, contact:$('s-contact').value, memo:$('s-memo').value,
                contract_start:$('s-cstart').value, contract_end:$('s-cend').value, check_cycle:$('s-cycle').value};
  if(body.contract_start && body.contract_end && body.contract_start > body.contract_end){ toast('계약 종료일이 시작일보다 빠릅니다'); return; }
  if(id) body.archived = $('s-archived').checked;
  try {
    if(id) await _apiSend('PATCH', `/api/engineers/${ENG_ID}/sites/${id}`, body);
    else   await _apiSend('POST',  `/api/engineers/${ENG_ID}/sites`, body);
  } catch(e){ toast(e.message); return; }
  closeModal('modal-add-site');
  await renderSites();
  if(id && id === currentSiteId && $('modal-site-detail').classList.contains('open')){ _drawSiteHead(); loadOverview(); }
  toast(id ? '사이트 정보 수정됨' : '사이트 추가됨');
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
    ? ([s.location, s.manager ? `담당 ${s.manager}` : '', s.contact, _contractTxt(s)].filter(Boolean).map(esc).join(' · ') || '<span style="color:#cbd5e1">위치·담당자 미입력</span>')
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
  ['devices','contracts','racks','access','reports','notes'].forEach(k => _siteTabCnt(k, ''));
  _ctData = {contracts: [], no_support: [], site_contract: {}}; _ctKind = ''; $('ct-search').value = ''; $('contract-table').innerHTML = '';
  _rkData = {racks: [], rooms: [], unplaced: []}; _rkRoom = ''; _rkSel = ''; $('rk-q').value = '';
  $('rk-racks').innerHTML = ''; $('rk-unplaced').innerHTML = ''; $('rk-sum').textContent = ''; $('rk-floor-panel').style.display = 'none'; $('rk-room-tabs').innerHTML = '';
  if(!_sites.some(s => s.id === siteId)){ try { _sites = await api.get(`/api/engineers/${ENG_ID}/sites`); } catch(e){} }
  _drawSiteHead();
  _siteTab(tab);
  $('site-overview').innerHTML = '<div class="empty">불러오는 중...</div>';
  openModal('modal-site-detail');
  await Promise.all([loadOverview(), loadDevices(), loadAccesses(), loadReports(), loadNotes()]);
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
    const day = x.sched_date.slice(0,10), late = day < today;
    return `<div class="ov-row clickable" onclick="openEditSched('${x.id}')">
      <span class="ov-date ${late?'late':day===today?'today':''}">${esc(day.slice(5).replace('-','/'))}</span>
      <span class="ov-text">${esc(x.title)}</span>
      ${x.sched_type!=='월간'?`<span class="badge b-gray">${esc(x.sched_type)}</span>`:''}
      ${late?`<span class="ov-late">${_daysBetween(day, today)}일 지남</span>`:''}</div>`;
  }).join('') || empty('예정된 점검 없음');
  const schedDone = d.schedules_done.length
    ? `<div class="ov-sub">최근 완료: ${d.schedules_done.map(x => `${esc(x.sched_date.slice(5,10).replace('-','/'))} ${esc(x.title)}`).join(', ')}</div>` : '';

  const issues = d.issues.map(i => {
    const age = _issAge(i);
    return `<div class="ov-row clickable" onclick="showIssuePopup(_ovData.issues.find(x=>x.id==='${i.id}'))">
      <span class="badge ${ISS_SEV_CLS[i.severity]||'b-gray'}">${esc(i.severity)}</span>
      <span class="badge ${ISS_ST_CLS[i.status]||'b-gray'}">${esc(i.status)}</span>
      <span class="ov-text">${esc(i.title)}</span>
      ${age!==null?`<span class="iss-age ${age>=30?'old':''}">D+${age}</span>`:''}</div>`;
  }).join('') || empty('미해결 이슈 없음');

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
      <span class="ov-text">${esc(w.name)}</span><span class="badge ${SUP_CLS[w.kind] || 'b-gray'}">${esc(_supShort(w.kind))}</span><span style="font-size:11px;color:#94a3b8">${esc(w.warranty)}</span>
      <span class="badge ${w.warranty_days<=30?'b-red':'b-amber'}">${w.warranty_days<=0?`만료 ${-w.warranty_days}일`:'D-'+w.warranty_days}</span></div>`).join('');

  const eos = (d.eos || []).map(x => `<div class="ov-row" style="cursor:pointer" onclick="_siteTab('devices')" title="${esc(_eosTip(x))}">
      <span class="ov-text">${esc(x.name)}</span><span style="font-size:11px;color:var(--slate-400)">${esc(x.product_label)} ${esc(x.label)}</span>
      ${_eosBadge(x)}</div>`).join('');

  const stat = (tab, label, n, warn='') => `<button class="ov-stat" onclick="_siteTab('${tab}')"><b>${n}</b>${label}${warn}</button>`;
  el.innerHTML = `
    <div class="ov-stats">
      ${stat('devices','장비', c.devices, c.no_warranty ? `<span class="ov-warn" title="지원 계약도 워런티 만료일도 없는 장비 (철수 제외) — 지원 계약 탭에서 연결">지원 미입력 ${c.no_warranty}</span>` : '')}
      ${stat('access','접속 정보', c.accesses)}
      ${stat('reports','파일', c.reports)}
      ${stat('notes','특이사항', c.notes)}
    </div>
    ${d.site.memo ? `<div class="ov-memo">${esc(d.site.memo)}</div>` : ''}
    <div class="ov-grid">
      <div>
        ${card('dc-week', '점검 일정', sched + schedDone, _ovMonthSched())}
        ${card('dc-issue', '미해결 이슈', issues, d.issues.length ? ` <span class="ov-cnt">${d.issues.length}</span>` : '')}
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
    ${it.map(x => `<tr class="clickable" onclick="closeModal('modal-dev-history');${x.open_project ? `openProjectDetail('${x.open_project}','devices')` : `openEntry('${x.open_id}', undefined, ${x.kinds.includes('장애처리') ? "'report'" : 'undefined'})`}" title="눌러서 열기${x.legacy ? ' · 예전 기록: 장애 장비 칸의 이름·S/N 으로 찾음' : ''}">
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
  <div class="dev-foot">${list.length !== devs.length ? `${list.length} / ${devs.length}대 표시 · ` : `${devs.length}대 · `}줄을 누르면 수정 · 운영중이 아닌 장비만 상태 표시</div>`;
}
$('dev-search').addEventListener('input', () => { clearTimeout(window._devT); window._devT = setTimeout(drawDevices, 120); });
async function saveDevice(){
  const name=$('d-name').value.trim();
  if(!name){toast('장비명을 입력해주세요');return}
  const r=await api.post(`/api/engineers/${ENG_ID}/sites/${currentSiteId}/devices`,{
    name,model:$('d-model').value,serial_no:$('d-sn').value,dev_type:$('d-type').value,
    os:$('d-os').value,firmware:$('d-fw').value.trim(),purchase:$('d-purchase').value,warranty:$('d-warranty').value,
    status:$('d-status').value,memo:$('d-memo').value
  });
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
  await api.patch(`/api/engineers/${ENG_ID}/sites/${currentSiteId}/devices/${id}`,{
    name,model:$('ed-model').value,serial_no:$('ed-sn').value,dev_type:$('ed-type').value,
    os:$('ed-os').value,firmware:$('ed-fw').value.trim(),purchase:$('ed-purchase').value,warranty:$('ed-warranty').value,
    status:$('ed-status').value,memo:$('ed-memo').value
  });
  let msg = '장비 수정됨';
  if($('ed-type').value === 'SAN Switch' && _sanPicked('ed')){
    try { const c = await _sanSend(id, 'ed'); msg = c.same_as_prev ? '장비 수정됨 · SAN 설정 저장(이전 버전과 내용이 같음)' : '장비 수정됨 · SAN 설정 저장'; }
    catch(e){ toast('장비는 수정했지만 SAN 설정을 올리지 못했습니다: ' + e.message); closeModal('modal-edit-device'); loadDevices(); return; }
  }
  closeModal('modal-edit-device'); loadDevices(); loadOverview(); toast(msg);
}
async function deleteDevice(id){
  if(!confirm('장비를 삭제하시겠습니까?'))return;
  const r=await api.del(`/api/engineers/${ENG_ID}/sites/${currentSiteId}/devices/${id}`);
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
  await api.del(`/api/engineers/${ENG_ID}/sites/${currentSiteId}/reports/${id}`);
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
  await api.del(`/api/engineers/${ENG_ID}/sites/${currentSiteId}/notes/${id}`);
  loadNotes(); loadOverview(); toast('삭제됨');
}

// ── MOP 표 입력기 ───────────────────────────
// 저장 형식: JSON 배열 [{task, detail, time, worker, note}, ...]
// 기존 '작업내용 # 상세 # 소요시간 # 작업자 # 비고' 줄 형식도 읽어서 표로 변환한다.
const MOP_COLS = [
  {key:'task',   label:'작업 내용', width:'28%', multi:true},
  {key:'detail', label:'작업 상세 (CLI 및 상세 내용)', width:'42%', multi:true, mono:true},
  {key:'time',   label:'소요시간', width:'9%'},
  {key:'worker', label:'작업자', width:'9%'},
  {key:'note',   label:'비고', width:'12%', multi:true},
];

function mopParse(content){
  const s = (content || '').trim();
  if(!s) return [];
  if(s.startsWith('[')){
    try {
      const arr = JSON.parse(s);
      if(Array.isArray(arr)) return arr.map(r => Object.fromEntries(MOP_COLS.map(c => [c.key, String((r||{})[c.key] ?? '')])));
    } catch(e) {}
  }
  return s.split('\n').filter(l => l.trim()).map(l => {
    const p = l.replace(/^\s*#/, '').split('#');  // 줄 맨 앞 '#'은 머리표로 간주
    const parts = [...p.slice(0, 4), p.slice(4).join('#')].map(x => (x || '').trim());
    return Object.fromEntries(MOP_COLS.map((c, i) => [c.key, parts[i] || '']));
  });
}

function mopGrow(ta){
  if(!ta || !ta.offsetParent) return;
  ta.style.height = 'auto';
  ta.style.height = ta.scrollHeight + 'px';
}
// 내용 길이에 맞춰 늘어나는 입력 칸(class ta-grow, 세부 작업계획의 사전 준비·확인·롤백): 창을 열 때·탭을 펼칠 때·입력할 때
document.addEventListener('input', e => { if(e.target.matches && e.target.matches('textarea.ta-grow')) mopGrow(e.target); });

function _mopBody(id){ return $(id).querySelector('tbody'); }

function _mopRenumber(id){
  _mopBody(id).querySelectorAll('tr').forEach((tr, i) => tr.querySelector('.mop-no').textContent = i + 1);
}

function _mopNewRow(id, data = {}, beforeTr = null){
  const tr = document.createElement('tr');
  const no = document.createElement('td'); no.className = 'mop-no'; tr.appendChild(no);
  MOP_COLS.forEach(c => {
    const td = document.createElement('td');
    const ta = document.createElement('textarea');
    ta.rows = 1;
    ta.className = 'mop-cell' + (c.mono ? ' mono' : '');
    ta.dataset.key = c.key;
    ta.value = data[c.key] || '';
    td.appendChild(ta); tr.appendChild(td);
  });
  const act = document.createElement('td'); act.className = 'mop-act';
  act.innerHTML = '<button type="button" tabindex="-1" title="위로" data-act="up">▲</button>'
                + '<button type="button" tabindex="-1" title="아래로" data-act="down">▼</button>'
                + '<button type="button" tabindex="-1" title="행 삭제" class="del" data-act="del">✕</button>';
  tr.appendChild(act);
  _mopBody(id).insertBefore(tr, beforeTr);
  tr.querySelectorAll('textarea').forEach(mopGrow);
  return tr;
}

function mopAddRow(id, focus = true){
  const rows = _mopBody(id).querySelectorAll('tr');
  const last = rows[rows.length - 1];
  // 작업자는 바로 윗 행 값을 기본으로 이어받음
  const worker = last ? last.querySelector('[data-key="worker"]').value : '';
  const tr = _mopNewRow(id, {worker});
  _mopRenumber(id);
  if(focus) tr.querySelector('textarea').focus();
  return tr;
}

function _parseTSV(text){
  text = text.replace(/\r\n?/g, '\n').replace(/\n$/, '');
  const rows = []; let row = [], cell = '', q = false;
  for(let i = 0; i < text.length; i++){
    const ch = text[i];
    if(q){
      if(ch === '"'){ if(text[i+1] === '"'){ cell += '"'; i++; } else q = false; }
      else cell += ch;
    }
    else if(ch === '"' && cell === '') q = true;
    else if(ch === '\t'){ row.push(cell); cell = ''; }
    else if(ch === '\n'){ row.push(cell); rows.push(row); row = []; cell = ''; }
    else cell += ch;
  }
  row.push(cell); rows.push(row);
  return rows;
}

function _mopInit(id){
  const box = $(id);
  if(box.dataset.ready) return;
  box.dataset.ready = '1';
  const cols = MOP_COLS.map(c => `<col style="width:${c.width}">`).join('');
  const ths = MOP_COLS.map(c => `<th>${c.label}</th>`).join('');
  box.innerHTML = `<table><colgroup><col style="width:42px">${cols}<col style="width:78px"></colgroup>
    <thead><tr><th>No.</th>${ths}<th></th></tr></thead><tbody></tbody></table>
    <div class="mop-foot"><span>Enter: 아래 칸 · Shift+Enter: 줄바꿈 · Tab: 다음 칸 · 엑셀 복사/붙여넣기 가능</span>
    <button type="button" class="btn btn-sm">+ 행 추가</button></div>`;
  box.querySelector('.mop-foot button').addEventListener('click', () => mopAddRow(id));

  box.addEventListener('input', e => { if(e.target.matches('textarea')) mopGrow(e.target); });

  box.addEventListener('click', e => {
    const b = e.target.closest('button[data-act]'); if(!b) return;
    const tr = b.closest('tr'), body = _mopBody(id);
    if(b.dataset.act === 'up' && tr.previousElementSibling) body.insertBefore(tr, tr.previousElementSibling);
    if(b.dataset.act === 'down' && tr.nextElementSibling) body.insertBefore(tr.nextElementSibling, tr);
    if(b.dataset.act === 'del'){
      tr.remove();
      if(!body.children.length) mopAddRow(id, false);
    }
    _mopRenumber(id);
  });

  box.addEventListener('keydown', e => {
    const ta = e.target; if(!ta.matches('textarea.mop-cell') || e.isComposing) return;
    const tr = ta.closest('tr'), key = ta.dataset.key;
    if(e.key === 'Enter' && !e.shiftKey && !e.altKey){
      // 엑셀처럼 Enter = 아래 칸 이동 (마지막 행이면 행 추가)
      e.preventDefault();
      const next = tr.nextElementSibling || mopAddRow(id, false);
      next.querySelector(`[data-key="${key}"]`).focus();
    } else if(e.key === 'Enter' && e.altKey){
      e.preventDefault();
      const p = ta.selectionStart;
      ta.setRangeText('\n', p, ta.selectionEnd, 'end'); mopGrow(ta);
    } else if(e.key === 'Tab' && !e.shiftKey && key === MOP_COLS[MOP_COLS.length-1].key && !tr.nextElementSibling){
      e.preventDefault();
      mopAddRow(id);
    }
  });

  box.addEventListener('paste', e => {
    const ta = e.target; if(!ta.matches('textarea.mop-cell')) return;
    const text = (e.clipboardData || window.clipboardData).getData('text');
    if(_mopPasteText(id, ta, text)) e.preventDefault();
  });
}

// 엑셀/표 형태(탭 구분) 텍스트를 현재 칸부터 여러 행/열로 채운다. 처리했으면 true.
function _mopPasteText(id, ta, text){
  const colIdx = MOP_COLS.findIndex(c => c.key === ta.dataset.key);
  const single = !MOP_COLS[colIdx].multi;
  if(!text || (!text.includes('\t') && !(single && text.includes('\n')))) return false;  // 일반 붙여넣기
  let data = _parseTSV(text);
  // 엑셀 계획서에서 No. 열까지 복사한 경우 첫 열 제거
  if(colIdx === 0 && data.every(r => r.length > MOP_COLS.length && /^\d*$/.test(r[0].trim()))) data = data.map(r => r.slice(1));
  let tr = ta.closest('tr');
  data.forEach((vals, ri) => {
    if(ri > 0) tr = tr.nextElementSibling || _mopNewRow(id);
    vals.forEach((v, ci) => {
      const c = MOP_COLS[colIdx + ci]; if(!c) return;
      const cell = tr.querySelector(`[data-key="${c.key}"]`);
      cell.value = v.trim(); mopGrow(cell);
    });
  });
  _mopRenumber(id);
  return true;
}

function mopSet(id, content){
  _mopInit(id);
  _mopBody(id).innerHTML = '';
  const rows = mopParse(content);
  (rows.length ? rows : [{}, {}, {}]).forEach(r => _mopNewRow(id, r));
  _mopRenumber(id);
}

function mopGet(id){
  const rows = [..._mopBody(id).querySelectorAll('tr')].map(tr =>
    Object.fromEntries(MOP_COLS.map(c => [c.key, tr.querySelector(`[data-key="${c.key}"]`).value.trim()])))
    .filter(r => MOP_COLS.some(c => r[c.key]));
  return rows.length ? JSON.stringify(rows) : '';
}

// ── 서비스 지원 목록 공통 (점검 일정 · 기술지원 · 장애처리) ──────────
// 세 목록은 열 구성(날짜 / 사이트 / 제목+상세 / 구분 / 작업자 / [장애 시간] / 상태 / 관리)·너비·버튼 자리를 같게 쓴다.
function _svcCols(extra = ''){
  return `<colgroup><col style="width:165px"><col style="width:15%"><col><col style="width:140px"><col style="width:10%">${extra}<col style="width:64px"><col style="width:136px"></colgroup>`;
}
// 관리 칸: [Excel] [수정] [삭제] — 없는 버튼도 자리를 비워 두어 줄마다 위치가 같다
function _svcActs(xls, edit, del){
  const ph = '<button class="btn btn-sm sm-xls ph" tabindex="-1" aria-hidden="true">Excel</button>';
  return `<td class="c cl-act" onclick="event.stopPropagation()">${xls ? `<button class="btn btn-sm sm-xls" title="${xls.title}" onclick="${xls.fn}">Excel</button>` : ph}`
    + `<button class="icon-btn edit" title="수정" onclick="${edit}">${ICO_EDIT}</button>`
    + (del ? `<button class="icon-btn del" title="삭제" onclick="${del}">${ICO_DEL}</button>` : `<button class="icon-btn del ph" tabindex="-1" aria-hidden="true">${ICO_DEL}</button>`) + '</td>';
}
// 날짜 칸: "11/18 (수)" + 오늘 / 지연 D+n — 시간은 목록에 넣지 않고(줄마다 있다 없다 해서 어수선) 마우스를 올리면 보인다. 입력 창에는 그대로 있다.
function _svcDate(day, time, isDone, today, lateWord = '지연'){
  const late = !isDone && day && day < today ? _daysBetween(day, today) : 0;
  return `<td class="sm-d"${time && time !== '00:00' ? ` title="${day} ${time}"` : ''}>${day ? _smDateLabel(day) : '-'}`
    + `${day === today && !isDone ? '<span class="badge b-blue">오늘</span>' : ''}${late ? `<span class="badge b-red">${lateWord} D+${late}</span>` : ''}</td>`;
}
// 구분 배지: 점검 / 기술지원·납품·유선원격·이전·기타 / 장애처리 — 세 목록에서 같은 이름·색
const SVC_KIND_CLS = {'점검': 'b-k-check', '장애처리': 'b-k-inc', '프로젝트': 'b-blue'};
const _svcKind = (t, title = '') => `<span class="badge ${SVC_KIND_CLS[t] || 'b-purple'}"${title ? ` title="${esc(title)}"` : ''}>${esc(t)}</span>`;
// 툴바의 "다른 달 지연 n건 →" — 보고 있는 달 밖에 남은 미완료 건, 누르면 가장 오래된 달로 이동
function _svcOthers(days, ym, goFn, word, what){
  const others = days.filter(d => d && !d.startsWith(ym)).sort();
  return others.length ? `<button class="btn btn-sm inc-others" onclick="${goFn}('${others[0].slice(0, 7)}')" title="가장 오래된 ${word} ${what}이(가) 있는 달로 이동">다른 달 ${word} ${others.length}건 →</button>` : '';
}
const _svcCheck = (isDone, fn) => `<td class="c" onclick="event.stopPropagation()"><button class="ds-check-btn ${isDone ? 'checked' : ''}" onclick="${fn}" title="${isDone ? '완료 취소' : '완료 처리'}">
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" width="14" height="14" ${isDone ? '' : 'style="opacity:.3"'}><polyline points="20 6 9 17 4 12"/></svg></button></td>`;
// 점검 일정·기술지원에 함께 등록된 장애 (일정 id → 장애) — 구분 칸의 '장애처리' 표시용
let _incByEntry = {};
async function _loadIncLinks(){
  try {
    const [list] = await Promise.all([api.get(`/api/engineers/${ENG_ID}/incidents`), _loadReview()]);
    _incByEntry = {}; list.forEach(i => { if(i.entry_id) _incByEntry[i.entry_id] = i; });
  } catch(e){}
}
// 구글 캘린더에서 가져와 아직 내용을 확인(공통 입력 창에서 저장)하지 않은 기술지원·장애처리
let _reviewIds = new Set();
async function _loadReview(){
  try { _reviewIds = new Set((await api.get(`/api/engineers/${ENG_ID}/calendar/review`)).ids || []); } catch(e){}
}
const _svcReview = id => _reviewIds.has(id) ? '<span class="badge b-review" title="구글 캘린더에서 가져온 내용 — 눌러서 제목·내용을 확인하고 저장하면 주간보고서에 그대로 들어갑니다">내용 확인</span>' : '';
const _svcIncLink = id => { const i = _incByEntry[id]; return i ? _svcKind('장애처리', `함께 등록된 장애: ${i.title} (${i.status})`) : ''; };

// ── WORK PLANS ──────────────────────────────
// _allWorkPlans  : 기술지원 (scope=support, id "wp-*")
// _schedWorkPlans: 점검일정 모달의 작업자/결재자/MOP 보관 레코드 (scope=schedule, id = 일정 id) — 기술지원 실적 제외
let _allWorkPlans = [];
let _schedWorkPlans = [], _schedWpLoaded = false;
const isSupportPlan = p => String(p.id || '').startsWith('wp-') || !!p.from_schedule;   // from_schedule: 점검 일정에 지원 구분을 함께 체크한 건
async function loadSchedWorkPlans(force = false){
  if(_schedWpLoaded && !force) return;
  try {
    _schedWorkPlans = (await api.get(`/api/engineers/${ENG_ID}/workplans?scope=schedule`)).filter(p => !isSupportPlan(p));
    _schedWpLoaded = true;
  } catch(e){}
}
let _wpPage = 1;
const WP_PAGE_SIZE = 10;
const WP_ST_CLS = {'예정':'b-gray', '완료':'b-green'};
const WP_STATUSES = ['예정', '완료'];
const WP_ACTIVE = ['예정'];

function _ymd(d){ return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`; }
function _wpDates(){
  const now = new Date();
  // 이번 주 = 오늘 ~ 이번 주 일요일 (weekEnd 는 다음 주 월요일, 미포함)
  const toMon = (8 - now.getDay()) % 7 || 7;
  return { today: _ymd(now), weekEnd: _ymd(new Date(now.getFullYear(), now.getMonth(), now.getDate() + toMon)) };
}
const _wpDay = p => (p.work_date || '').slice(0, 10);
const _wpIsOverdue = (p, today) => p.status !== '완료' && !!_wpDay(p) && _wpDay(p) < today;
const _wpIsThisWeek = (p, today, weekEnd) => p.status !== '완료' && _wpDay(p) >= today && _wpDay(p) < weekEnd;

function _wpImpactBadge(impact){
  const v = (impact || '').trim();
  if(!v || v === '없음') return '';
  const lv = v.split(' ')[0];
  const cls = {'낮음':'b-gray', '중간':'b-amber', '높음':'b-red'}[lv] || 'b-gray';
  return `<span class="badge ${cls}" title="${esc(v)}">영향도 ${esc(lv)}</span>`;
}

// 화면 구성은 점검 일정 관리와 같다: 달 이동 → 이 달 요약 → 12개월 띠 → 표(구분 탭·사이트·검색)
let _wpYM = _ymd(new Date()).slice(0, 7);   // 보고 있는 달 "YYYY-MM"
let _wpType = '';                            // 구분 탭 ('' = 전체)
let _wpOnly = '';                            // 요약 카드로 고른 조건 ('' | done | todo | late)
const WP_TYPES = ['기술지원', '납품', '유선원격', '이전', '기타'];
const _wpTypes = p => { const t = (p.support_type || '').split(',').filter(Boolean); return t.length ? t : ['기술지원']; };
function wpMove(delta){ const [y, m] = _wpYM.split('-').map(Number); wpGo(_ymd(new Date(y, m - 1 + delta, 1)).slice(0, 7)); }
function wpGo(ym){ _wpYM = ym; _wpOnly = ''; drawWorkPlans(); }
function wpToday(){ wpGo(_ymd(new Date()).slice(0, 7)); }
function wpSetType(t){ _wpType = t; drawWorkPlans(); }
function wpSetOnly(k){ _wpOnly = _wpOnly === k ? '' : k; drawWorkPlans(); }

async function renderWorkPlans() {
  try {
    [_allWorkPlans] = await Promise.all([api.get(`/api/engineers/${ENG_ID}/workplans`), _loadIncLinks()]);
    _allWorkPlans = _allWorkPlans.filter(isSupportPlan);
  } catch (e) {
    console.error("Failed to load work plans:", e);
    $('wp-list').innerHTML = '<div class="empty" style="color:#dc2626">기술지원 목록을 불러오지 못했습니다</div>';
    return;
  }
  drawWorkPlans();
}

function drawWorkPlans() {
  const year = _wpYM.slice(0, 4), mon = Number(_wpYM.slice(5, 7));
  const today = _ymd(new Date()), nowYM = today.slice(0, 7);
  const all = _allWorkPlans;
  const isLate = p => _wpIsOverdue(p, today);
  const month = all.filter(p => (p.work_date || '').startsWith(_wpYM));
  $('wp-label').textContent = `${year}년 ${mon}월`;
  $('wp-ym').value = _wpYM;
  $('wp-today-btn').style.visibility = _wpYM === nowYM ? 'hidden' : 'visible';
  $('wp-others').innerHTML = _svcOthers(all.filter(isLate).map(_wpDay), _wpYM, 'wpGo', '지연', '기술지원');

  // 이 달 요약 (카드를 누르면 그 조건만 표시)
  const done = month.filter(p => p.status === '완료').length, late = month.filter(isLate).length;
  const pct = month.length ? Math.round(done / month.length * 100) : 0;
  const act = k => _wpOnly === k ? ' active' : '';
  $('wp-summary').innerHTML = `
    <div class="metric m-gray${act('')}" onclick="wpSetOnly('')" title="전체 보기"><div class="metric-label">${mon}월 전체</div><div class="metric-value">${month.length}<small>건</small></div></div>
    <div class="metric m-green${act('done')}" onclick="wpSetOnly('done')" title="완료한 건만 보기"><div class="metric-label">완료</div><div class="metric-value">${done}<small>건 (${pct}%)</small></div>
      <div class="prog-wrap"><div class="prog-bar" style="width:${pct}%;background:#22c55e"></div></div></div>
    <div class="metric m-blue${act('todo')}" onclick="wpSetOnly('todo')" title="남은 건만 보기"><div class="metric-label">남음</div><div class="metric-value">${month.length - done}<small>건</small></div></div>
    <div class="metric m-red${act('late')}" onclick="wpSetOnly('late')" title="작업일이 지났는데 완료하지 않은 건만 보기"><div class="metric-label">지연</div><div class="metric-value" style="${late ? 'color:#dc2626' : ''}">${late}<small>건</small></div></div>`;

  // 12개월 띠
  $('wp-months').innerHTML = Array.from({length: 12}, (_, i) => {
    const ym = `${year}-${String(i + 1).padStart(2, '0')}`;
    const its = all.filter(p => (p.work_date || '').startsWith(ym)), dn = its.filter(p => p.status === '완료').length;
    const cls = [ym === _wpYM ? 'active' : '', ym === nowYM ? 'cur' : '', !its.length ? 'none' : dn === its.length ? 'full' : its.some(isLate) ? 'late' : ''].join(' ');
    return `<button class="sm-mon ${cls}" onclick="wpGo('${ym}')" title="${i + 1}월${its.length ? ` · 완료 ${dn}/${its.length}` : ' · 기술지원 없음'}">
      <span class="sm-mon-name">${i + 1}월</span><span class="sm-mon-cnt">${its.length ? `${dn}/${its.length}` : '-'}</span></button>`;
  }).join('');

  // 구분 탭 · 사이트 선택 · 검색
  $('wp-types').innerHTML = ['', ...WP_TYPES].map(t =>
    `<button class="svh-tab ${_wpType === t ? 'active' : ''}" onclick="wpSetType('${t}')">${t || '전체'} ${month.filter(p => !t || _wpTypes(p).includes(t)).length}</button>`).join('');
  const sel = $('wp-site-filter'), prev = sel.value;
  const sites = [...new Set(month.map(p => (p.site || '').trim()).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'ko'));
  sel.innerHTML = '<option value="">전체 사이트</option>' + sites.map(n => `<option value="${esc(n)}">${esc(n)}</option>`).join('');
  if(sites.includes(prev)) sel.value = prev;
  const q = $('wp-search').value.toLowerCase().trim();

  const list = month.filter(p => (!_wpType || _wpTypes(p).includes(_wpType)) && (!sel.value || (p.site || '').trim() === sel.value)
      && (!q || [p.title, p.site, p.worker, p.reviewer, p.purpose, ..._wpTypes(p), p.from_schedule ? '점검' : '', _incByEntry[p.id] ? '장애처리' : ''].some(v => (v || '').toLowerCase().includes(q)))
      && (!_wpOnly || (_wpOnly === 'done' ? p.status === '완료' : _wpOnly === 'late' ? isLate(p) : p.status !== '완료')))
    .sort((a, b) => (a.work_date || '').localeCompare(b.work_date || '') || (a.site || '').localeCompare(b.site || '', 'ko'));

  const row = p => {
    const isDone = p.status === '완료', day = _wpDay(p), time = (p.work_date || '').slice(11, 16);
    return `<tr class="${isDone ? 'done' : ''} ${day === today ? 'today' : ''}" onclick="openEditWorkPlan('${p.id}')" style="cursor:pointer">
      ${_svcDate(day, time, isDone, today)}
      <td class="sm-s" title="${esc(p.site)}">${esc(p.site || '-')}</td>
      <td class="sm-t">${esc(p.title)}${_svcReview(p.id)}${_wpImpactBadge(p.impact) ? ' ' + _wpImpactBadge(p.impact) : ''}
        ${p.purpose ? `<div class="wp-purpose" title="${esc(p.purpose)}">${esc(p.purpose)}</div>` : ''}</td>
      <td class="c"><div class="svc-kind">${p.from_schedule ? _svcKind('점검', '점검 일정에 함께 등록된 건 — 삭제는 점검 일정에서') : ''}${_wpTypes(p).map(t => _svcKind(t)).join('')}${_svcIncLink(p.id)}</div></td>
      <td class="wp-worker" title="${esc(p.worker)}">${esc(p.worker || '-')}</td>
      ${_svcCheck(isDone, `changeWorkPlanStatus('${p.id}', '${isDone ? '예정' : '완료'}')`)}
      ${_svcActs(p.has_plan ? {title: '작업계획서 엑셀 내려받기', fn: `downloadWorkPlanExcel('${p.id}')`} : null, `openEditWorkPlan('${p.id}')`, p.from_schedule ? '' : `deleteWorkPlan('${p.id}')`)}
    </tr>`;
  };
  const emptyMsg = !month.length ? `${mon}월에 등록된 기술지원이 없습니다` : '조건에 맞는 기술지원이 없습니다';
  const cols = _svcCols();
  $('wp-panel-title').textContent = `${mon}월 기술지원`;
  $('wp-panel-info').innerHTML = (list.length !== month.length ? `<span class="sh-mon-note">${list.length}건 표시 중</span>` : '')
    + (late ? `<span class="sh-mon-cnt late">지연 ${late}건</span>` : '')
    + (month.length ? `<span class="sh-mon-cnt">${done}/${month.length} 완료</span>` : '');
  $('wp-list').innerHTML = `<table class="cl-table sm-table sh-table sh-inhead">${cols}
    <thead><tr><th>날짜</th><th>사이트</th><th>제목</th><th class="c">구분</th><th>작업자</th><th class="c">완료</th><th class="c">관리</th></tr></thead>
    <tbody>${list.length ? list.map(row).join('') : `<tr class="cl-msg"><td colspan="7">${emptyMsg}</td></tr>`}</tbody></table>`;
}
async function changeWorkPlanStatus(id, status){
  const p = _allWorkPlans.find(x => x.id === id);
  if(!p) return;
  try {
    // 점검 일정에 함께 등록된 건은 점검 일정의 상태를 바꾼다
    await _apiSend('PATCH', `/api/engineers/${ENG_ID}/${p.from_schedule ? 'schedules' : 'workplans'}/${id}`, { status });
    p.status = status;
    if(_incByEntry[id]) await _loadIncLinks();     // 함께 등록된 장애의 상태도 바뀐다
    toast(status === '완료' ? '완료 처리됨' : '완료 취소됨');
  } catch(e) {
    toast('변경 실패: ' + e.message);
  }
  drawWorkPlans();
  _refreshSvcHistory(); _refreshDash();
}
$('wp-search').addEventListener('input', () => { clearTimeout(window._wpT); window._wpT = setTimeout(drawWorkPlans, 200); });

// ── 일정 공통 입력 창 (점검 · 기술지원 · 장애처리) ─────────
// 구분 체크박스에 '점검'이 있으면 점검 일정으로, 없으면 기술지원으로 저장된다 (routers/entries.py)
// '장애처리'를 체크하면 "장애처리 보고서" 탭이 생기고 장애 기록(Incident)이 함께 저장된다. 장애처리만 체크하면 장애 기록만 만든다.
const ENTRY_PLAN_IDS = ['wp-prerequisites', 'wp-verification', 'wp-rollback'];
const ENTRY_SITE_MANUAL = '__manual__';   // 사이트 칸의 "직접 입력" — 등록되지 않은 고객사·다른 엔지니어의 사이트 (점검은 불가)
function entrySiteChanged(){
  const manual = $('wp-site').value === ENTRY_SITE_MANUAL;
  $('wp-site-manual').style.display = manual ? '' : 'none';
  if(manual && !$('wp-site-manual').value) $('wp-site-manual').focus();
  _entryLoadDevs(manual ? '' : $('wp-site').value);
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
function _entryTypes(){ return [...document.querySelectorAll('#wp-types input:checked')].map(c => c.value); }
let _entryTab = '';          // 펼쳐 놓은 탭 ('' = 접힘 | plan | report)
let _entryHadInc = false;    // 직전에 '장애처리'가 체크되어 있었는지
let _entryIncId = '';        // 열 때 이미 저장되어 있던 장애처리 보고서 id
let _entryHasPlan = false;
let _entryOccAuto = true;    // 발생 일시를 위의 날짜·시간에 맞춰 따라가게 할지 (직접 고치면 멈춤)
const ENTRY_INC_IDS = ['inc-title', 'inc-device', 'inc-recovered', 'inc-symptom', 'inc-cause', 'inc-action', 'inc-prevention'];
function entryTypesChanged(){
  const types = _entryTypes();
  const isCheck = types.includes('점검'), hasInc = types.includes('장애처리'), incOnly = hasInc && types.length === 1;
  const kind = isCheck ? '점검' : incOnly ? '장애' : hasInc && !types.some(t => t !== '장애처리' && t !== '기술지원') ? '기술지원 · 장애' : '기술지원';
  $('wp-modal-title').textContent = `${kind} ${$('wp-id').value ? '수정' : '등록'}`;
  $('wp-title').placeholder = incOnly ? '예: DB 서버 디스크 장애로 서비스 지연' : isCheck ? '예: 11월 정기점검 (PM)' : '예: vCenter 통합 작업';
  $('wp-site-req').style.display = isCheck ? '' : 'none';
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
  $('wp-tab-plan').classList.toggle('active', _entryTab === 'plan');
  $('wp-tab-report').classList.toggle('active', _entryTab === 'report');
  $('wp-plan').classList.toggle('open', !!_entryTab);
  if(_entryTab === 'plan') document.querySelectorAll('#wp-mop textarea, #wp-pane-plan textarea.ta-grow').forEach(mopGrow);
  _entryMarkTabs();
}
// 내용이 적힌 탭에 점을 찍어 준다
function _entryMarkTabs(){
  const plan = ENTRY_PLAN_IDS.some(id => $(id).value.trim()) || !!mopGet('wp-mop') || $('wp-impact').value !== '없음';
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

async function openEntry(id, types = ['기술지원'], tab){
  const newInc = !id && types.includes('장애처리');      // 장애 등록: 지금 시각·본인 이름을 기본값으로
  const now = new Date();
  let e = { id:'', types, title:'', day:_ymd(now), time: newInc ? `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}` : '',
            site_id:'', site_name:'', sched_type:'월간', status:'예정',
            memo:'', worker: ENG_NAME || '', reviewer:'', impact:'', prerequisites:'', mop_content:'', verification:'', rollback_plan:'', has_plan:false };
  let sites = [];
  try {
    sites = await api.get(`/api/engineers/${ENG_ID}/sites`);
    if(id) e = await _apiSend('GET', `/api/engineers/${ENG_ID}/entries/${id}`);
  } catch(err) { toast(id ? '일정을 찾을 수 없습니다' : '사이트 목록을 불러오지 못했습니다'); if(id) return; }

  $('wp-modal-title').textContent = id ? '일정 수정' : '일정 등록';
  $('wp-id').value = e.id || '';
  document.querySelectorAll('#wp-types input').forEach(c => c.checked = e.types.includes(c.value));
  const manualName = e.site_id ? '' : (e.site_name || '');
  $('wp-site').innerHTML = '<option value="">— 선택 —</option>'
    + _liveSites(sites, e.site_id).map(x => `<option value="${esc(x.id)}" ${x.id === e.site_id ? 'selected' : ''}>${esc(x.name)}</option>`).join('')
    + `<option value="${ENTRY_SITE_MANUAL}" ${manualName ? 'selected' : ''}>✎ 직접 입력 (목록에 없는 사이트)</option>`;
  $('wp-site-manual').value = manualName;
  $('wp-site-manual').style.display = manualName ? '' : 'none';
  _entryDevSel = new Set(e.device_ids || []);
  _entryLoadDevs(e.site_id || '', true);
  $('wp-title').value = e.title;
  $('wp-review-note').style.display = e.need_review ? '' : 'none';
  $('wp-day').value = e.day; $('wp-time').value = e.time || ''; $('wp-end').value = e.end_date || '';
  $('wp-sched-type').value = e.sched_type || '월간';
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
  const planFilled = !!(e.prerequisites || e.mop_content || e.verification || e.rollback_plan || (e.impact && e.impact !== '없음'));
  _entryTab = '';
  entryTypesChanged();
  entryTab(hasInc && (tab === 'report' || !planFilled) ? 'report' : planFilled ? 'plan' : '', true);
  openModal('modal-add-workplan');
}

function _entryPayload(){
  const manual = $('wp-site').value === ENTRY_SITE_MANUAL;
  const types = _entryTypes(), hasInc = types.includes('장애처리'), incOnly = hasInc && types.length === 1, st = $('wp-status').value;
  return {
    types: _entryTypes(), title: $('wp-title').value.trim(), day: $('wp-day').value, time: $('wp-time').value,
    end_date: $('wp-end').value > $('wp-day').value ? $('wp-end').value : '',
    site_id: manual ? '' : $('wp-site').value, site_name: manual ? $('wp-site-manual').value.trim() : '',
    sched_type: $('wp-sched-type').value, status: hasInc ? (st === '완료' ? '완료' : '예정') : st, memo: $('wp-purpose').value,
    worker: $('wp-worker').value.trim(), reviewer: $('wp-reviewer').value.trim(),
    impact: $('wp-impact').value, prerequisites: $('wp-prerequisites').value, mop_content: mopGet('wp-mop'),
    verification: $('wp-verification').value, rollback_plan: $('wp-rollback').value,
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
  if(body.types.includes('점검') && !body.site_id){ toast('점검은 목록에 등록된 사이트를 골라주세요'); return null; }
  if(body.types.includes('장애처리')){
    const occ = body.inc_occurred_at || (body.day + (body.time ? 'T' + body.time : ''));
    if(body.inc_recovered_at && body.inc_recovered_at < occ){ entryTab('report', true); toast('복구 일시가 발생 일시보다 빠릅니다'); return null; }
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
  if(!confirm(`${p ? `"${p.site ? p.site + ' - ' : ''}${p.title}" ` : ''}기술지원을 삭제하시겠습니까?${_incByEntry[id] ? '\n함께 등록된 장애 기록은 장애처리에 그대로 남습니다.' : ''}`)) return;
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
function fmtDT(v){ return v ? String(v).replace('T', ' ') : '-'; }
function fmtDuration(min){
  if(min === null || min === undefined) return '';
  const d = Math.floor(min / 1440), h = Math.floor(min % 1440 / 60), m = min % 60;
  return [d ? `${d}일` : '', h ? `${h}시간` : '', (m || (!d && !h)) ? `${m}분` : ''].filter(Boolean).join(' ');
}
function _svcMetric(d){
  // 대시보드 요약 칸: 미처리 장애(접수·처리중) — 눌러서 장애처리 화면으로
  const o = d.open_incidents || {total:0, hot:0, received:0};
  return `<div class="metric m-red" style="cursor:pointer" title="장애처리 화면으로 이동" onclick="document.querySelector('.nav-item[data-page=\\'incidents\\']').click()">
    <div class="dm-text"><div class="metric-label">미처리 장애</div>
      <div class="dm-sub">긴급·높음 ${o.hot} · 접수 ${o.received}</div></div>
    <div class="metric-value" style="${o.total?'color:#dc2626':''}">${o.total}<small>건</small></div></div>`;
}
function _refreshSvcHistory(){
  if($('page-service-history').classList.contains('active')) renderServiceHistory();
  _refreshDash();
}

// ── 장애처리 ─────────────────────────────────
const INC_SEV_CLS = {'긴급':'b-red', '높음':'b-amber', '보통':'b-blue', '낮음':'b-gray'};
const INC_ST_CLS  = {'접수':'b-purple', '처리중':'b-amber', '완료':'b-green'};
let _allIncidents = [];

// 화면 구성은 점검 일정·기술지원과 같다: 달 이동 → 이 달 요약 → 12개월 띠 → 표(상태 탭·사이트·검색)
let _incYM = _ymd(new Date()).slice(0, 7);   // 보고 있는 달 "YYYY-MM" (발생 일시 기준)
let _incSt = '';                              // 상태 탭 ('' = 전체)
let _incOnly = '';                            // 요약 카드로 고른 조건 ('' | done | open | high)
function incMove(delta){ const [y, m] = _incYM.split('-').map(Number); incGo(_ymd(new Date(y, m - 1 + delta, 1)).slice(0, 7)); }
function incGo(ym){ _incYM = ym; _incOnly = ''; drawIncidents(); }
function incToday(){ incGo(_ymd(new Date()).slice(0, 7)); }
function incSetSt(t){ _incSt = t; drawIncidents(); }
function incSetOnly(k){ _incOnly = _incOnly === k ? '' : k; drawIncidents(); }

async function renderIncidents(){
  try {
    [_allIncidents] = await Promise.all([api.get(`/api/engineers/${ENG_ID}/incidents`), _loadReview()]);
  } catch(e) {
    console.error('장애 목록 조회 실패:', e);
    $('inc-list').innerHTML = '<div class="empty" style="color:#dc2626">장애 목록을 불러오지 못했습니다.</div>';
    return;
  }
  drawIncidents();
}

function drawIncidents(){
  const year = _incYM.slice(0, 4), mon = Number(_incYM.slice(5, 7));
  const nowYM = _ymd(new Date()).slice(0, 7);
  const all = _allIncidents;
  const today = _ymd(new Date());
  const isOpen = i => i.status !== '완료', isHigh = i => i.severity === '긴급' || i.severity === '높음';
  const isLate = i => isOpen(i) && (i.occurred_at || '').slice(0, 10) < today;     // 발생일이 지났는데 아직 처리 중
  const month = all.filter(i => (i.occurred_at || '').startsWith(_incYM));
  $('inc-label').textContent = `${year}년 ${mon}월`;
  $('inc-ym').value = _incYM;
  $('inc-today-btn').style.visibility = _incYM === nowYM ? 'hidden' : 'visible';

  // 다른 달에 남아 있는 미완료 장애 (가장 오래된 달로 이동)
  $('inc-others').innerHTML = _svcOthers(all.filter(isOpen).map(i => i.occurred_at || ''), _incYM, 'incGo', '미완료', '장애');

  // 이 달 요약 (카드를 누르면 그 조건만 표시)
  const done = month.filter(i => !isOpen(i)).length, open = month.length - done, high = month.filter(isHigh).length;
  const pct = month.length ? Math.round(done / month.length * 100) : 0;
  const downSum = month.reduce((a, i) => a + (i.downtime_min || 0), 0);
  const act = k => _incOnly === k ? ' active' : '';
  $('inc-summary').innerHTML = `
    <div class="metric m-gray${act('')}" onclick="incSetOnly('')" title="전체 보기"><div class="metric-label">${mon}월 전체</div><div class="metric-value">${month.length}<small>건</small></div></div>
    <div class="metric m-green${act('done')}" onclick="incSetOnly('done')" title="처리를 끝낸 건만 보기"><div class="metric-label">완료</div><div class="metric-value">${done}<small>건 (${pct}%)</small></div>
      <div class="prog-wrap"><div class="prog-bar" style="width:${pct}%;background:#22c55e"></div></div></div>
    <div class="metric m-blue${act('open')}" onclick="incSetOnly('open')" title="접수·처리중인 건만 보기"><div class="metric-label">미완료 (접수·처리중)</div><div class="metric-value" style="${open ? 'color:#d97706' : ''}">${open}<small>건</small></div></div>
    <div class="metric m-red${act('high')}" onclick="incSetOnly('high')" title="등급이 긴급·높음인 건만 보기"><div class="metric-label">긴급·높음</div><div class="metric-value" style="${high ? 'color:#dc2626' : ''}">${high}<small>건</small></div></div>`;

  // 12개월 띠
  $('inc-months').innerHTML = Array.from({length: 12}, (_, n) => {
    const ym = `${year}-${String(n + 1).padStart(2, '0')}`;
    const its = all.filter(i => (i.occurred_at || '').startsWith(ym)), dn = its.filter(i => !isOpen(i)).length;
    const cls = [ym === _incYM ? 'active' : '', ym === nowYM ? 'cur' : '', !its.length ? 'none' : dn === its.length ? 'full' : its.some(isLate) ? 'late' : ''].join(' ');
    return `<button class="sm-mon ${cls}" onclick="incGo('${ym}')" title="${n + 1}월${its.length ? ` · 완료 ${dn}/${its.length}` : ' · 장애 없음'}">
      <span class="sm-mon-name">${n + 1}월</span><span class="sm-mon-cnt">${its.length ? `${dn}/${its.length}` : '-'}</span></button>`;
  }).join('');

  // 상태 탭 · 사이트 선택 · 검색
  $('inc-sts').innerHTML = ['', '접수', '처리중', '완료'].map(t =>
    `<button class="svh-tab ${_incSt === t ? 'active' : ''}" onclick="incSetSt('${t}')">${t || '전체'} ${month.filter(i => !t || i.status === t).length}</button>`).join('');
  const sel = $('inc-site-filter'), prev = sel.value;
  const sites = [...new Set(month.map(i => (i.site || '').trim()).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'ko'));
  sel.innerHTML = '<option value="">전체 사이트</option>' + sites.map(n => `<option value="${esc(n)}">${esc(n)}</option>`).join('');
  if(sites.includes(prev)) sel.value = prev;
  const q = $('inc-search').value.toLowerCase().trim();

  const list = month.filter(i => (!_incSt || i.status === _incSt) && (!sel.value || (i.site || '').trim() === sel.value)
      && (!q || [i.title, i.site, i.device, i.worker, i.symptom, i.cause, i.action, i.severity, ...(i.entry_types || []),
          ...(i.parts || []).flatMap(p => [p.name, p.part_no, p.old_sn, p.new_sn])].some(v => (v || '').toLowerCase().includes(q)))
      && (!_incOnly || (_incOnly === 'done' ? !isOpen(i) : _incOnly === 'open' ? isOpen(i) : isHigh(i))))
    .sort((a, b) => (a.occurred_at || '').localeCompare(b.occurred_at || '') || (a.site || '').localeCompare(b.site || '', 'ko'));
  const late = month.filter(isLate).length;

  const row = i => {
    const day = (i.occurred_at || '').slice(0, 10), time = (i.occurred_at || '').slice(11, 16);
    const kinds = i.entry_id ? (i.entry_types && i.entry_types.length ? i.entry_types : [i.entry_id.startsWith('wp-') ? '기술지원' : '점검']) : [];
    const link = kinds.map(t => _svcKind(t, '이 일정과 함께 등록된 장애 — 누르면 그 일정이 함께 열립니다')).join('');
    const parts = i.parts || [];
    const partTxt = parts.length ? `파트: ${parts.map(p => (p.name || p.part_no) + (p.qty > 1 ? ` ×${p.qty}` : '')).join(', ')}` : '';
    const sub = [i.device ? `장비: ${i.device}` : '', partTxt, i.cause ? `원인: ${i.cause}` : ''].filter(Boolean).join(' · ');
    return `<tr class="${isOpen(i) ? '' : 'done'} ${day === today ? 'today' : ''}" onclick="openEditIncident('${i.id}')" style="cursor:pointer">
      ${_svcDate(day, time, !isOpen(i), today, '미처리')}
      <td class="sm-s" title="${esc(i.site)}">${esc(i.site || '-')}</td>
      <td class="sm-t">${esc(i.title)}${_svcReview(i.id)}${sub ? `<div class="wp-purpose" title="${esc(sub)}">${esc(sub)}</div>` : ''}</td>
      <td class="c"><div class="svc-kind"><span class="badge ${INC_SEV_CLS[i.severity] || 'b-gray'}" title="장애 등급">${esc(i.severity)}</span>${link}</div></td>
      <td class="wp-worker" title="${esc(i.worker)}">${esc(i.worker || '-')}</td>
      <td class="inc-down" title="${i.recovered_at ? `복구 ${esc(fmtDT(i.recovered_at))}` : '복구 일시가 아직 없습니다'}">${i.downtime_min !== null && i.downtime_min !== undefined ? fmtDuration(i.downtime_min) : '<span class="inc-nodown">복구 전</span>'}</td>
      <td class="c"><span class="badge ${INC_ST_CLS[i.status] || 'b-gray'}">${esc(i.status)}</span></td>
      ${_svcActs({title: '장애처리 보고서 엑셀 내려받기', fn: `downloadIncidentReport('${i.id}')`}, `openEditIncident('${i.id}')`, `deleteIncident('${i.id}')`)}
    </tr>`;
  };
  const emptyMsg = !month.length ? `${mon}월에 발생한 장애가 없습니다` : '조건에 맞는 장애가 없습니다';
  const cols = _svcCols('<col style="width:96px">');
  $('inc-panel-title').textContent = `${mon}월 장애처리`;
  $('inc-panel-info').innerHTML = (list.length !== month.length ? `<span class="sh-mon-note">${list.length}건 표시 중</span>` : '')
    + (late ? `<span class="sh-mon-cnt late">미처리 ${late}건</span>` : '')
    + (downSum ? `<span class="sh-mon-cnt late">장애 시간 ${fmtDuration(downSum)}</span>` : '')
    + (month.length ? `<span class="sh-mon-cnt">${done}/${month.length} 완료</span>` : '');
  $('inc-list').innerHTML = `<table class="cl-table sm-table sh-table sh-inhead">${cols}
    <thead><tr><th>발생일</th><th>사이트</th><th>장애명</th><th class="c">등급 · 구분</th><th>작업자</th><th>장애 시간</th><th class="c">상태</th><th class="c">관리</th></tr></thead>
    <tbody>${list.length ? list.map(row).join('') : `<tr class="cl-msg"><td colspan="8">${emptyMsg}</td></tr>`}</tbody></table>`;
}
$('inc-search').addEventListener('input', () => { clearTimeout(window._incT); window._incT = setTimeout(drawIncidents, 200); });
$('sm-search').addEventListener('input', () => { clearTimeout(window._smT); window._smT = setTimeout(drawSchedMgmt, 200); });

// 장애 등록·수정은 일정 공통 입력 창을 쓴다 (구분 '장애처리' + "장애처리 보고서" 탭).
// 점검/기술지원과 함께 등록된 장애는 그 일정을 열어 보고서 탭을 보여 준다.
function openAddIncident(){ return openEntry(null, ['장애처리']); }
function openEditIncident(id){ return openEntry(id, undefined, 'report'); }

async function deleteIncident(id){
  const i = _allIncidents.find(x => x.id === id);
  if(!confirm(`${i ? `"${i.site ? i.site + ' - ' : ''}${i.title}" ` : ''}장애 기록을 삭제하시겠습니까?${i && i.entry_id ? '\n함께 등록된 점검 일정/기술지원은 그대로 남습니다.' : ''}`)) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/incidents/${id}`); }
  catch(e){ toast('삭제 실패: ' + e.message); return; }
  renderIncidents(); _refreshSvcHistory(); _refreshDash(); toast('삭제됨');
}
function downloadIncidentReport(id){ window.location.href = `/api/engineers/${ENG_ID}/incidents/${id}/report`; }

// ── 서비스 지원 이력 (점검·기술지원·장애처리를 월 단위로, 검색은 그 해 전체) ─────────────
let _svhTab = 'all';

function _ym(d){ return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}`; }

function svhMove(delta){
  if(delta === 0){ $('svh-month').value = _ym(new Date()); }
  else {
    const [y, m] = ($('svh-month').value || _ym(new Date())).split('-').map(Number);
    $('svh-month').value = _ym(new Date(y, m - 1 + delta, 1));
  }
  renderServiceHistory();
}
$('svh-month').addEventListener('change', renderServiceHistory);
// 제목 옆 "2026년 11월"을 누르면 달 고르는 창을 연다. 달 고르기를 지원하지 않는 브라우저(Firefox)에서는 ◀ ▶ 로만 이동
if($('svh-month').type !== 'month') $('svh-month').style.display = 'none';
else $('svh-month').addEventListener('click', () => { try { $('svh-month').showPicker(); } catch(e){} });
// 점검·기술지원·장애처리 제목 옆 '년도 월'도 같은 방식 (지원하지 않는 브라우저는 ◀ ▶ 로만)
['sm-ym','wp-ym','inc-ym'].forEach(id => { if($(id).type !== 'month') $(id).style.display = 'none'; });
// 월별 이력의 탭만 대상으로 한다 (.svh-tab 모양은 대시보드·체크리스트 등 다른 화면의 탭도 같이 쓴다)
document.querySelectorAll('.svh-tab[data-svh]').forEach(t => t.addEventListener('click', () => {
  document.querySelectorAll('.svh-tab[data-svh]').forEach(x => x.classList.toggle('active', x === t));
  _svhTab = t.dataset.svh;
  renderServiceHistory();
}));

let _svhCache = null;       // 마지막으로 불러온 자료 (검색어를 칠 때는 다시 불러오지 않는다)
$('svh-q').addEventListener('input', () => { clearTimeout(window._svhT); window._svhT = setTimeout(() => renderServiceHistory(true), 200); });
async function renderServiceHistory(reuse){
  if(!$('svh-month').value) $('svh-month').value = _ym(new Date());
  const ym = $('svh-month').value;
  const [ty, tm] = ym.split('-');
  const isNow = ym === _ym(new Date());
  $('svh-label').innerHTML = `${ty}년 ${Number(tm)}월${isNow ? ' <span class="wr-now">이번 달</span>' : ''}`;
  $('svh-today').disabled = isNow;
  const el = $('svh-list');
  let plans, incs, sites, scheds, schedPlans;
  if(reuse === true && _svhCache && _svhCache.year === ty && _svhCache.eng === ENG_ID) ({plans, incs, sites, scheds, schedPlans} = _svhCache);
  else {
    try {
      [plans, incs, sites, scheds, schedPlans] = await Promise.all([
        api.get(`/api/engineers/${ENG_ID}/workplans`),
        api.get(`/api/engineers/${ENG_ID}/incidents`),
        api.get(`/api/engineers/${ENG_ID}/sites`).catch(() => []),
        api.get(`/api/engineers/${ENG_ID}/schedules/all?year=${ty}`).catch(() => []),
        api.get(`/api/engineers/${ENG_ID}/workplans?scope=schedule`).catch(() => []),   // 점검 작업자(연동 레코드)
      ]);
    } catch(e) {
      console.error('서비스 지원 이력 조회 실패:', e);
      el.innerHTML = '<div class="empty" style="color:#dc2626">이력을 불러오지 못했습니다.</div>';
      return;
    }
    _svhCache = {year: ty, eng: ENG_ID, plans, incs, sites, scheds, schedPlans};
  }
  plans = plans.filter(isSupportPlan);
  scheds = Array.isArray(scheds) ? scheds : [];
  _allWorkPlans = plans;
  _allIncidents = incs;
  renderSvhSiteStats(plans, incs, scheds, ym, (sites || []).map(x => (x.name || '').trim()).filter(Boolean));
  // 검색어가 있으면 목록은 그 해 전체에서 찾는다 (요약 줄은 계속 고른 달 기준)
  const q = $('svh-q').value.trim().toLowerCase();
  const hit = txt => q.split(/\s+/).every(w => txt.includes(w));
  incs = incs.filter(i => (i.occurred_at || '').startsWith(ym));
  const sup = plans.filter(p => (p.work_date || '').startsWith(ym));
  const chk = scheds.filter(x => (x.sched_date || '').startsWith(ym));

  // 입력 1건 = 1줄: 점검 일정 / 기술지원(wp-*) / 장애처리만 한 건. 함께 등록한 장애(entry_id)와 점검에 함께 체크한 지원은 그 줄에 합친다.
  const entries = buildSvcEntries(scheds, plans.filter(p => (p.work_date || '').startsWith(ty)), (_svhCache.incs || []).filter(i => (i.occurred_at || '').startsWith(ty)), schedPlans || []);
  const monthRows = entries.filter(r => (r.date || '').startsWith(ym));

  const downMin = incs.reduce((a, i) => a + (i.downtime_min || 0), 0);
  const openInc = incs.filter(i => i.status !== '완료').length;
  const done = list => list.filter(x => x.status === '완료').length;
  const item = (name, val, sub, cls) => `<div class="wr-sum-i ${cls || ''}"><span>${name}${sub ? ` <em>${sub}</em>` : ''}</span><b>${val}</b></div>`;
  $('svh-summary').innerHTML =
      item('점검', chk.length, chk.length ? `완료 ${done(chk)}` : '', chk.length ? '' : 'zero')
    + item('기술지원', sup.length, sup.length ? `완료 ${done(sup)}` : '', sup.length ? '' : 'zero')
    + item('장애처리', incs.length, incs.length ? `긴급·높음 ${incs.filter(i => i.severity==='긴급'||i.severity==='높음').length}` : '', incs.length ? '' : 'zero')
    + item('미완료 장애', openInc, '', openInc ? 'red' : 'zero')
    + item('장애 시간 합계', downMin ? fmtDuration(downMin) : '-', '', downMin ? 'sm' : 'zero sm')
    + item('합계', `${monthRows.length}건`, '함께 한 구분은 1건', 'total');

  const tabName = {all:'전체', check:'점검', support:'기술지원', incident:'장애처리'}[_svhTab];
  $('svh-list-title').textContent = q ? `${ty}년 ${tabName} 검색 결과` : `${Number(tm)}월 ${tabName} 이력`;

  const inTab = r => _svhTab === 'all' || (_svhTab === 'check' ? r.kinds.includes('점검')
    : _svhTab === 'incident' ? r.kinds.includes('장애처리') : r.kinds.some(k => k !== '점검' && k !== '장애처리'));
  const rows = (q ? entries.filter(r => hit(r.text)) : monthRows).filter(inTab);
  $('svh-list-sub').textContent = rows.length ? `${rows.length}건${q ? ` · ${ty}년 전체에서 찾음` : ''} · 함께 등록한 구분은 한 줄 · 줄을 누르면 입력 창이 열립니다` : '';

  if(!rows.length){ el.innerHTML = `<div class="empty">${q ? `${ty}년에 "${esc($('svh-q').value.trim())}"(으)로 찾은 이력이 없습니다` : `${ty}년 ${Number(tm)}월에 등록된 ${{all:'', check:'점검 ', support:'기술지원 ', incident:'장애처리 '}[_svhTab]}이력이 없습니다`}</div>`; return; }
  const day = v => { const d = String(v || ''); if(d.length < 10) return '-';
    const w = '일월화수목금토'[new Date(Number(d.slice(0,4)), Number(d.slice(5,7)) - 1, Number(d.slice(8,10))).getDay()];
    return `${Number(d.slice(5,7))}/${Number(d.slice(8,10))} (${w})`; };   // 시간은 목록에 넣지 않음 (기술지원·장애처리 목록과 같게)
  el.innerHTML = `<div class="svh-table-wrap"><table class="wr-tbl sv-list">
    <thead><tr><th style="width:250px">구분</th><th style="width:100px">일자</th><th style="width:16%">사이트</th><th>제목</th><th style="width:100px">작업자</th><th style="width:200px">상태</th></tr></thead>
    <tbody>${rows.map(r => `<tr onclick="openEntry('${r.id}')">
      <td><div class="svc-kind">${r.kinds.map(k => _svcKind(k)).join('')}</div></td>
      <td class="wr-date">${day(r.date)}</td>
      <td class="wr-site">${esc(r.site || '-')}</td>
      <td>${esc(r.title)}${r.sub ? `<div class="wp-purpose" title="${esc(r.sub)}">${esc(r.sub)}</div>` : ''}</td>
      <td>${esc(r.worker || '-')}</td>
      <td><span class="badge ${r.stCls}">${esc(r.status)}</span>${r.inc ? ` <span class="badge ${INC_SEV_CLS[r.inc.severity] || 'b-gray'}">${esc(r.inc.severity)}</span>${r.inc.downtime_min !== null && r.inc.downtime_min !== undefined ? ` <span class="sv-down">장애 ${fmtDuration(r.inc.downtime_min)}</span>` : ''}` : ''}</td>
    </tr>`).join('')}</tbody></table></div>`;
}

// 서비스 지원 이력의 줄 목록 — 공통 입력 창 1건이 1줄. kinds = 함께 등록한 구분(점검·지원 구분·장애처리), 상태는 하나(장애가 있으면 장애 처리 상태).
function buildSvcEntries(scheds, plans, incs, schedPlans = []){
  const rows = [], byId = {};
  const add = r => { rows.push(r); byId[r.id] = r; };
  const planOf = {}; [...schedPlans, ...plans].forEach(p => { planOf[p.id] = p; });   // 점검 작업자 = 연동 레코드(id = 일정 id)
  scheds.forEach(c => {
    const extra = (Array.isArray(c.extra_types) ? c.extra_types : String(c.extra_types || '').split(',')).filter(Boolean);
    const lp = planOf[c.id];                          // 점검에 함께 체크한 지원(작업자·작업 내용)
    add({id: c.id, kinds: ['점검', ...extra], date: c.sched_date, site: c.site_name, title: c.title, sub: '',
         worker: lp ? lp.worker : '', status: c.status, stCls: WP_ST_CLS[c.status] || 'b-gray', inc: null,
         text: [c.site_name, c.title, c.memo, lp && lp.purpose, lp && lp.worker].join(' ')});
  });
  plans.forEach(p => {
    if(p.from_schedule || byId[p.id]) return;          // 점검 줄에 이미 합쳐짐
    add({id: p.id, kinds: _wpTypes(p), date: p.work_date, site: p.site, title: p.title, sub: '',
         worker: p.worker, status: p.status, stCls: WP_ST_CLS[p.status] || 'b-gray', inc: null,
         text: [p.site, p.title, p.purpose, p.worker].join(' ')});
  });
  incs.forEach(i => {
    const itext = [i.site, i.title, i.device, i.symptom, i.cause, i.action, i.worker, ...(i.parts || []).flatMap(x => [x.name, x.part_no, x.old_sn, x.new_sn])].join(' ');
    const r = i.entry_id && byId[i.entry_id];
    if(r){                                             // 일정과 함께 등록한 장애 → 그 줄에 합친다 (상태는 장애 처리 상태 하나)
      if(!r.kinds.includes('장애처리')) r.kinds.push('장애처리');
      r.inc = i; r.status = i.status; r.stCls = INC_ST_CLS[i.status] || 'b-gray';
      if(i.title && i.title !== r.title) r.sub = `장애: ${i.title}`;
      if(!r.worker) r.worker = i.worker;
      r.text += ' ' + itext;
      return;
    }
    add({id: i.id, kinds: ['장애처리'], date: i.occurred_at, site: i.site, title: i.title, sub: i.device ? `장비: ${i.device}` : '',
         worker: i.worker, status: i.status, stCls: INC_ST_CLS[i.status] || 'b-gray', inc: i, text: itext});
  });
  rows.forEach(r => { r.text = r.text.toLowerCase(); });
  return rows.sort((a, b) => (a.date || '').localeCompare(b.date || ''));
}

// 사이트별 월별/연간 점검·기술지원·장애처리 투입 횟수 (선택 월의 연도 기준)
// 점검 = 완료된 점검일정(Schedule) 건수, 기술지원 = WorkPlan(wp-*)+점검과 함께 한 지원, 장애처리 = Incident
function renderSvhSiteStats(plans, incs, scheds, ym, siteNames){
  const year = ym.slice(0, 4);
  const selM = Number(ym.slice(5, 7));
  const months = Array.from({ length: 12 }, (_, i) => i + 1);
  const showChk = _svhTab === 'all' || _svhTab === 'check', showSup = _svhTab === 'all' || _svhTab === 'support', showInc = _svhTab === 'all' || _svhTab === 'incident';
  const blank = () => ({ chk: Array(13).fill(0), sup: Array(13).fill(0), inc: Array(13).fill(0) });

  // { site: { chk:[연간,1월..12월], sup:[...], inc:[...] } }
  const by = {};
  const tot = blank();
  const add = (list, dateKey, kind, siteKey = 'site') => list.forEach(x => {
    const d = x[dateKey] || '';
    if(d.slice(0, 4) !== year) return;
    const m = Number(d.slice(5, 7));
    if(!(m >= 1 && m <= 12)) return;
    const site = (x[siteKey] || '').trim() || '(미지정)';
    const r = by[site] || (by[site] = blank());
    r[kind][m]++; r[kind][0]++; tot[kind][m]++; tot[kind][0]++;
  });
  add(plans, 'work_date', 'sup');
  add(incs, 'occurred_at', 'inc');
  add(scheds.filter(x => x.status === '완료'), 'sched_date', 'chk', 'site_name');   // 점검은 완료 건만

  // 등록된 사이트 순서 + 등록되지 않은(직접 입력) 사이트
  const sites = [...siteNames];
  Object.keys(by).sort((a, b) => a.localeCompare(b, 'ko')).forEach(n => { if(!sites.includes(n)) sites.push(n); });

  // 달 칸 = 그 달 합계 숫자 하나(마우스를 올리면 구분별), 연간은 구분마다 열 하나 + 합계. 0 은 비운다.
  const kinds = [showChk && 'chk', showSup && 'sup', showInc && 'inc'].filter(Boolean);
  const TIP = {chk:'점검', sup:'기술지원', inc:'장애처리'};
  const sum = (r, i) => kinds.reduce((a, k) => a + r[k][i], 0);
  const cell = (r, i) => { const n = sum(r, i); return n ? `<span title="${kinds.filter(k => r[k][i]).map(k => `${TIP[k]} ${r[k][i]}`).join(' · ')}">${n}</span>` : ''; };
  const yearCells = r => kinds.map(k => `<td class="sv-year${k === kinds[0] ? ' sv-ystart' : ''}">${r[k][0] || ''}</td>`).join('')
    + (kinds.length > 1 ? `<td class="sv-year sv-ysum">${sum(r, 0) || ''}</td>` : '');
  const sel = m => m === selM ? ' svh-sel' : '';
  const empty = blank();
  const active = r => kinds.some(k => r[k][0]);

  $('svh-site-stats').innerHTML = `<div class="wr-box">
    <div class="wr-box-head"><span>${year}년 사이트별 투입 횟수</span>
      <span class="wr-box-sub">달 이름을 누르면 그 달 이력으로 이동 · 점검은 완료 건만 · 달 칸 숫자에 마우스를 올리면 구분별 건수</span>
    </div>
    <div class="svh-table-wrap"><table class="wr-tbl sv-stat">
      <thead><tr><th class="sv-site">사이트</th>${months.map(m =>
        `<th class="sv-m${sel(m)}" title="${m}월 이력 보기" onclick="svhGoMonth(${year},${m})">${m}월</th>`).join('')}${kinds.map(k => `<th class="sv-year${k === kinds[0] ? ' sv-ystart' : ''}">${TIP[k]}</th>`).join('')}${kinds.length > 1 ? '<th class="sv-year sv-ysum">합계</th>' : ''}</tr></thead>
      <tbody>${sites.map(site => { const r = by[site] || empty; return `<tr class="${active(r) ? '' : 'sv-idle'}">
        <td class="sv-site" title="${esc(site)}">${esc(site)}</td>
        ${months.map(m => `<td class="${sel(m)}">${cell(r, m)}</td>`).join('')}
        ${yearCells(r)}</tr>`; }).join('')}</tbody>
      <tfoot><tr><td class="sv-site">합계</td>
        ${months.map(m => `<td class="${sel(m)}">${cell(tot, m)}</td>`).join('')}
        ${yearCells(tot)}</tr></tfoot>
    </table></div></div>`;
}

function svhGoMonth(y, m){
  $('svh-month').value = `${y}-${String(m).padStart(2,'0')}`;
  renderServiceHistory();
}

// ── 주간보고서 ─────────────────────────────
let _wrStart = '', _wrData = null;
function _wrMonday(d){ const x = new Date(d.getFullYear(), d.getMonth(), d.getDate()); x.setDate(x.getDate() - ((x.getDay() + 6) % 7)); return x; }
function wrMove(delta){
  if(delta === 0 || !_wrStart) _wrStart = _ymd(_wrMonday(new Date()));
  else { const [y,m,d] = _wrStart.split('-').map(Number); _wrStart = _ymd(new Date(y, m-1, d + 7*delta)); }
  renderWeeklyReport();
}
// 비고는 자동으로 채우지 않고 직접 입력 → 입력을 멈추면(0.6초) 서버에 저장 (weekly_remarks, 비우면 지움)
const _wrRemarkT = {};
function _wrRemark(r){ return r.remark || ''; }
function _wrRemarkPut(start, key, text){
  return _apiSend('PUT', `/api/engineers/${ENG_ID}/reports/weekly/remark`, {start, key, text})
    .then(() => { $('wr-remark-st').textContent = '비고 저장됨'; })
    .catch(e => { $('wr-remark-st').textContent = ''; toast('비고 저장 실패: ' + e.message); });
}
function wrSaveRemark(el){
  const key = el.dataset.key, start = _wrStart, text = el.value;
  const r = _wrData && _wrData.rows.find(x => x.key === key); if(r) r.remark = text;
  $('wr-remark-st').textContent = '저장 중…';
  clearTimeout(_wrRemarkT[key]);
  _wrRemarkT[key] = setTimeout(() => _wrRemarkPut(start, key, text), 600);
}
// 예전에 이 브라우저(localStorage)에만 저장해 둔 비고는 처음 열 때 서버로 옮긴다
async function _wrRemarkMigrate(d){
  let all; try { all = JSON.parse(localStorage.getItem('wrRemarks') || '{}'); } catch(e){ return; }
  const m = all[d.start]; if(!m) return;
  const todo = d.rows.filter(r => !r.remark && (m[r.key] || '').trim());
  for(const r of todo){ r.remark = m[r.key]; await _wrRemarkPut(d.start, r.key, m[r.key]); }
  delete all[d.start];
  try { Object.keys(all).length ? localStorage.setItem('wrRemarks', JSON.stringify(all)) : localStorage.removeItem('wrRemarks'); } catch(e){}
  return todo.length;
}
// 특이사항·확정사항도 고쳐 쓰면 주별로 기억 (자동 내용과 같아지면 지움)
function _wrTextStore(){ try { return JSON.parse(localStorage.getItem('wrTexts') || '{}'); } catch(e){ return {}; } }
function _wrText(which){ const m = _wrTextStore()[_wrStart] || {}; return which in m ? m[which] : null; }
function wrSaveText(which){
  const el = $('wr-' + which), all = _wrTextStore(), cur = all[_wrStart] = all[_wrStart] || {};
  if(_wrData && el.value === _wrData[which]) delete cur[which]; else cur[which] = el.value;
  if(!Object.keys(cur).length) delete all[_wrStart];
  const out = {}; Object.keys(all).sort().slice(-12).forEach(k => out[k] = all[k]);
  try { localStorage.setItem('wrTexts', JSON.stringify(out)); } catch(e){}
  $(`wr-${which}-ed`).classList.toggle('on', which in cur);
}
// 주차: 월요일 기준 — 그 주 월요일이 든 달의 n번째 월요일 = n주차
function _wrWeekNo(start){ const [y, m, d] = start.split('-').map(Number); return {y, m, no: Math.ceil(d / 7)}; }
// '2026년 11월 3주차'를 누르면 여는 주차 고르기 창 (해 ◀ ▶ / 12개월 / 그 달 주차 목록 + 건수)
let _wrPickY = 0, _wrPickM = 0, _wrPickSeq = 0;
function wrPickToggle(){
  const p = $('wr-pick');
  if(!p.hidden){ p.hidden = true; return; }
  const wk = _wrWeekNo(_wrStart || _ymd(_wrMonday(new Date())));
  _wrPickY = wk.y; _wrPickM = wk.m; p.hidden = false; wrPickDraw();
}
function wrPickYear(delta){ _wrPickY += delta; wrPickDraw(); }
function wrPickMonth(m){ _wrPickM = m; wrPickDraw(); }
function wrPickGo(start){ $('wr-pick').hidden = true; _wrStart = start; renderWeeklyReport(); }
async function wrPickDraw(){
  const now = new Date(), nowY = now.getFullYear(), nowM = now.getMonth() + 1, thisMon = _ymd(_wrMonday(now));
  const cur = _wrStart ? _wrWeekNo(_wrStart) : null;
  $('wr-pick').innerHTML = `
    <div class="wr-pick-y"><button class="btn btn-sm" onclick="wrPickYear(-1)">◀</button><b>${_wrPickY}년</b><button class="btn btn-sm" onclick="wrPickYear(1)">▶</button></div>
    <div class="wr-pick-m">${Array.from({length: 12}, (_, i) => i + 1).map(m =>
      `<button class="${m === _wrPickM ? 'on' : ''}${_wrPickY === nowY && m === nowM ? ' cur' : ''}" onclick="wrPickMonth(${m})">${m}월</button>`).join('')}</div>
    <div class="wr-pick-w" id="wr-pick-w"><div class="wr-pick-load">불러오는 중…</div></div>`;
  const seq = ++_wrPickSeq, ym = `${_wrPickY}-${String(_wrPickM).padStart(2, '0')}`;
  let weeks;
  try { weeks = await _apiSend('GET', `/api/engineers/${ENG_ID}/reports/weekly/weeks?month=${ym}`); }
  catch(e){ if(seq === _wrPickSeq) $('wr-pick-w').innerHTML = `<div class="wr-pick-load" style="color:var(--red-600)">${esc(e.message)}</div>`; return; }
  if(seq !== _wrPickSeq) return;      // 그 사이 다른 달을 눌렀으면 버림
  const fmt = x => `${Number(x.slice(5,7))}/${Number(x.slice(8,10))}`, texts = _wrTextStore();
  $('wr-pick-w').innerHTML = weeks.map(w => `
    <button class="${w.start === _wrStart ? 'on' : ''}${w.total ? '' : ' zero'}" onclick="wrPickGo('${w.start}')">
      <span class="n">${_wrPickM}월 ${w.no}주차</span><span class="d">${fmt(w.start)} ~ ${fmt(w.end)}</span>
      ${w.start === thisMon ? '<span class="wr-now">이번 주</span>' : ''}${texts[w.start] ? '<span class="ed" title="특이사항·확정사항을 직접 고친 주">✎</span>' : ''}
      <span class="c">${w.total ? w.total + '건' : '-'}</span></button>`).join('');
}
document.addEventListener('click', e => {
  const w = $('wr-pick-wrap'); if(w && !$('wr-pick').hidden && !w.contains(e.target)) $('wr-pick').hidden = true;
});
function wrGrow(el){ el.style.height = 'auto'; el.style.height = Math.max(34, el.scrollHeight + 2) + 'px'; }
async function renderWeeklyReport(){
  if(!_wrStart) _wrStart = _ymd(_wrMonday(new Date()));
  const el = $('wr-rows');
  let d;
  try { d = await _apiSend('GET', `/api/engineers/${ENG_ID}/reports/weekly?start=${_wrStart}`); }
  catch(e){ el.innerHTML = `<div class="empty" style="color:#dc2626">${esc(e.message)}</div>`; return; }
  _wrData = d;
  await _wrRemarkMigrate(d);
  const fmt = x => `${Number(x.slice(5,7))}/${Number(x.slice(8,10))}`;
  const thisWeek = d.start === _ymd(_wrMonday(new Date()));
  const wk = _wrWeekNo(d.start);
  $('wr-range').innerHTML = `${wk.y}년 ${wk.m}월 ${wk.no}주차 <span class="wr-dates">${fmt(d.start)} (월) ~ ${fmt(d.end)} (일)</span>${thisWeek ? ' <span class="wr-now">이번 주</span>' : ''}<span class="wr-caret">▾</span>`;
  $('wr-today').disabled = thisWeek;
  ['notes', 'confirmed'].forEach(w => {
    const saved = _wrText(w);
    $('wr-' + w).value = saved === null ? d[w] : saved;
    $(`wr-${w}-ed`).classList.toggle('on', saved !== null);
  });
  _wrSubLoad();
  $('wr-download').disabled = !d.template_ok;
  $('wr-download').title = d.template_ok ? '' : '양식 파일(data/report_templates/weekly_report.xlsx)이 없습니다';

  const t = d.totals, COLS = [['F','정기점검'],['G','장애지원'],['H','기술지원'],['I','납품'],['J','원격'],['K','이전'],['L','기타']];
  $('wr-summary').innerHTML = COLS.map(([c, name]) =>
      `<div class="wr-sum-i${t[c] ? '' : ' zero'}${c === 'G' && t[c] ? ' red' : ''}"><span>${name}</span><b>${t[c]}</b></div>`).join('')
    + `<div class="wr-sum-i total"><span>합계</span><b>${d.total}건</b></div>`;
  $('wr-rows-sub').innerHTML = d.rows.length ? `${d.rows.length}줄${d.rows.length > 9 ? ' · 양식 9줄을 넘는 만큼 엑셀에 행이 추가됩니다' : ''} · 비고는 직접 입력(자동 저장) <span id="wr-remark-st" class="wr-dates" style="margin-left:4px"></span>` : '<span id="wr-remark-st"></span>';

  const pend = d.pending || [];
  $('wr-pending').innerHTML = !pend.length ? '' : `<div class="wr-pend">
    <div class="wr-pend-head">아직 '완료'가 아니라 보고서에서 빠진 일정 ${pend.length}건</div>
    <table><tbody>${pend.map(x => `<tr>
      <td class="k">${esc(x.kind)}</td><td class="d">${fmt(x.date)} (${x.weekday})</td>
      <td class="s">${esc(x.site || '-')}</td><td>${esc(x.title)}</td>
      <td class="b"><button class="btn btn-sm" onclick="wrComplete('${x.kind}','${x.id}')">완료 처리</button></td>
    </tr>`).join('')}</tbody></table></div>`;

  const rev = d.review || [];
  if(rev.length) $('wr-pending').insertAdjacentHTML('beforeend', `<div class="wr-pend">
    <div class="wr-pend-head">구글 캘린더에서 가져와 아직 내용을 확인하지 않은 일정 ${rev.length}건 — 확인·수정해 저장하면 그 제목이 지원요약에 들어갑니다</div>
    <table><tbody>${rev.map(x => `<tr>
      <td class="k">${esc(x.kind)}</td><td class="d">${fmt(x.date)}</td>
      <td class="s">${esc(x.site || '-')}</td><td>${esc(x.title)}</td>
      <td class="b"><button class="btn btn-sm" onclick="openEntry('${x.id}')">내용 확인</button></td>
    </tr>`).join('')}</tbody></table></div>`);

  if(!d.rows.length){
    el.innerHTML = `<div class="empty">이 주에 집계된 지원 내역이 없습니다${pend.length ? ' — 위의 일정을 완료 처리하면 여기에 들어옵니다' : ''}</div>`;
    return;
  }
  const n = v => v ? `<b>${v}</b>` : '';
  el.innerHTML = `<div class="svh-table-wrap"><table class="wr-tbl">
    <thead><tr><th style="width:14%">고객사</th><th class="tr-cc" style="width:92px">지원일자</th><th style="min-width:220px">지원요약</th><th style="width:150px">교체파트</th>
      ${COLS.map(([c, name]) => `<th class="c">${name.length === 4 ? name.slice(0,2) + '<br>' + name.slice(2) : name}</th>`).join('')}
      <th class="tr-cc" style="width:76px;min-width:76px">지원<br>엔지니어</th><th style="width:22%">비고</th></tr></thead>
    <tbody>${d.rows.map(r => `<tr${r.review ? ' class="wr-review-row"' : ''}>
      <td class="wr-site">${esc(r.site)}</td>
      <td class="wr-date tr-cc">${_wrDay(r, fmt)}${r.planned ? '<br><span class="badge b-amber" title="아직 완료 처리하지 않은 주말 일정입니다. 엑셀에는 그대로 들어갑니다">완료 전</span>' : ''}</td>
      <td class="wr-pre${r.review ? ' wr-sum-cell' : ''}">${r.summary.map(x => '- ' + esc(x)).join('<br>')}${r.review ? '<div><span class="badge b-review" style="margin:4px 0 0" title="구글 캘린더에서 가져와 아직 확인하지 않은 일정이 들어 있습니다">내용 확인 필요</span></div>' : ''}</td>
      <td class="wr-pre wr-parts">${(r.parts || []).map(esc).join('<br>')}</td>
      ${COLS.map(([c]) => `<td class="c${r.counts[c] ? ' on' : ''}">${n(r.counts[c])}</td>`).join('')}
      <td class="tr-cc">${esc(r.workers)}</td>
      <td class="wr-remark"><textarea class="wr-remark-in" data-key="${esc(r.key)}" rows="1" placeholder="직접 입력" oninput="wrSaveRemark(this); wrGrow(this)">${esc(_wrRemark(r))}</textarea></td>
    </tr>`).join('')}</tbody>
    <tfoot><tr><td colspan="4">합계</td>${COLS.map(([c]) => `<td class="c">${t[c] || ''}</td>`).join('')}<td colspan="2">총 ${d.total}건</td></tr></tfoot>
  </table></div>`;
  el.querySelectorAll('.wr-remark-in').forEach(wrGrow);
}
async function wrComplete(kind, id){
  try { await _apiSend('PATCH', `/api/engineers/${ENG_ID}/${kind === '점검' ? 'schedules' : 'workplans'}/${id}`, {status: '완료'}); }
  catch(e){ toast('변경 실패: ' + e.message); return; }
  toast(`${kind} 완료 처리됨 — 보고서에 반영했습니다`);
  renderWeeklyReport();
}
function wrReset(which){
  if(!_wrData) return;
  $('wr-' + which).value = _wrData[which];
  wrSaveText(which);
}
// 화면의 지금 내용 (엑셀 다운로드·제출 공통)
const _wrBody = () => ({ start: _wrStart, notes: $('wr-notes').value, confirmed: $('wr-confirmed').value,
  remarks: Object.fromEntries([...document.querySelectorAll('#wr-rows .wr-remark-in')].map(t => [t.dataset.key, t.value])) });
// 제출 상태: 미제출 / 제출함(시각) / 제출 뒤 포털 내용이 바뀜 → 다시 제출
function _wrSubShow(st){
  const el = $('wr-sub-st'), btn = $('wr-submit');
  if(!st || !st.submitted){ el.innerHTML = '<span class="badge b-gray" title="팀장에게 아직 제출하지 않았습니다">미제출</span>'; btn.textContent = '제출'; return; }
  const t = st.submitted_at.slice(5).replace('-', '/');
  el.innerHTML = st.changed
    ? `<span class="badge b-amber" title="제출한 뒤 일정·제목 등 포털 내용이 바뀌었습니다. 다시 제출하면 팀장 화면에 반영됩니다">제출 후 바뀜</span> <span class="wr-dates">${t} 제출</span>`
    : `<span class="badge b-green">제출함</span> <span class="wr-dates">${t}</span>`;
  btn.textContent = '다시 제출';
}
async function _wrSubLoad(){
  const start = _wrStart;
  try { const st = await _apiSend('GET', `/api/engineers/${ENG_ID}/reports/weekly/submission?start=${start}`); if(start === _wrStart) _wrSubShow(st); }
  catch(e){ $('wr-sub-st').textContent = ''; }
}
async function submitWeeklyReport(){
  if(!_wrData) return;
  if(!_wrData.rows.length && !confirm('이 주에 집계된 지원 내역이 없습니다. 그래도 제출할까요?')) return;
  const btn = $('wr-submit'); btn.disabled = true;
  try { _wrSubShow(await _apiSend('POST', `/api/engineers/${ENG_ID}/reports/weekly/submit`, _wrBody())); toast('주간보고서를 제출했습니다'); }
  catch(e){ toast('제출 실패: ' + e.message); }
  finally { btn.disabled = false; }
}
async function downloadWeeklyReport(){
  const btn = $('wr-download');
  btn.disabled = true; const label = btn.textContent; btn.textContent = '생성 중...';
  try {
    const r = await fetch(`/api/engineers/${ENG_ID}/reports/weekly/xlsx`, {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify(_wrBody()) });
    if(!r.ok){ let m = `HTTP ${r.status}`; try { m = (await r.json()).detail || m; } catch(e){} throw new Error(m); }
    const blob = await r.blob();
    const cd = r.headers.get('Content-Disposition') || '';
    const m = cd.match(/filename\*=UTF-8''([^;]+)/);
    const name = m ? decodeURIComponent(m[1]) : `서비스지원본부_${ENG_NAME}_주간보고-${_ymd(new Date()).slice(2).replace(/-/g,"")}.xlsx`;
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    toast('주간보고서를 내려받았습니다');
  } catch(e) {
    console.error('주간보고서 생성 실패:', e);
    toast('생성 실패: ' + e.message);
  } finally {
    btn.disabled = false; btn.textContent = label;
  }
}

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
  const isLate = s => s.status !== '완료' && s.sched_date.slice(0, 10) < today;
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
  const sites = [...new Map(month.map(s => [s.site_id, s.site_name])).entries()].sort((a, b) => a[1].localeCompare(b[1], 'ko'));
  sel.innerHTML = '<option value="">전체 사이트</option>' + sites.map(([id, name]) => `<option value="${id}">${esc(name)}</option>`).join('');
  if(sites.some(([id]) => id === prev)) sel.value = prev;

  const plans = {}; _schedWorkPlans.forEach(p => { plans[p.id] = p; });     // 일정 id → 작업자·작업계획 보관 레코드
  const q = $('sm-search').value.toLowerCase().trim();
  const list = month.filter(s => (!_smType || s.sched_type === _smType) && (!sel.value || s.site_id === sel.value)
      && (!q || [s.title, s.site_name, s.memo, (plans[s.id] || {}).worker, ...(s.extra_types || []), _incByEntry[s.id] ? '장애처리' : ''].some(v => (v || '').toLowerCase().includes(q)))
      && (!_smOnly || (_smOnly === 'done' ? s.status === '완료' : _smOnly === 'late' ? isLate(s) : s.status !== '완료')))
    .sort((a, b) => a.sched_date.localeCompare(b.sched_date) || a.site_name.localeCompare(b.site_name, 'ko'));

  const row = s => {
    const isDone = s.status === '완료', day = s.sched_date.slice(0, 10), time = s.sched_date.slice(11, 16);
    const plan = plans[s.id], worker = plan ? plan.worker : '';
    return `<tr class="${isDone ? 'done' : ''} ${day === today ? 'today' : ''}" onclick="openEditSched('${s.id}')" style="cursor:pointer">
      ${_svcDate(day, time, isDone, today)}
      <td class="sm-s" title="${esc(s.site_name)}">${esc(s.site_name)}</td>
      <td class="sm-t">${esc(s.title)}${_svcReview(s.id)}${s.memo ? `<div class="wp-purpose" title="${esc(s.memo)}">${esc(s.memo)}</div>` : ''}</td>
      <td class="c"><div class="svc-kind"><span class="badge ${SCHED_TYPE_CLS[s.sched_type] || 'b-gray'}" title="점검 유형">${esc(s.sched_type || '-')}</span>${(s.extra_types || []).map(t => _svcKind(t)).join('')}${_svcIncLink(s.id)}</div></td>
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
  if(!confirm(`${s ? `"${s.site_name} - ${s.title}" ` : ''}점검 일정을 삭제하시겠습니까?${_incByEntry[id] ? '\n함께 등록된 장애 기록은 장애처리에 그대로 남습니다.' : ''}`)) return;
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

// ── Init ──────────────────────────────────
$('n-date').value=new Date().toISOString().slice(0,10);

(async()=>{
  const me=await api.get('/api/auth/me').catch(()=>null);
  if(me&&me.engineer_id){ENG_ID=me.engineer_id;ENG_NAME=me.engineer_name;IS_ADMIN=!!me.is_admin;IS_LEAD=!!me.is_lead;initApp()}
})();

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
const PROJ_KIND_CLS = {'구축':'b-blue', '증설':'b-purple', '이전':'b-amber', '교체':'b-amber', '구매':'b-gray', '기타':'b-gray'};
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
      : `<span title="사이트 관리와 연결되지 않은 고객사">${esc(p.customer || '-')}</span>`;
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
  sel.innerHTML = '<option value="">— 사이트 관리에 없는 고객 (직접 입력) —</option>'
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
  _projFiles = []; _pjDevs = []; _pjLogs = [];
  $('pj-dev-list').innerHTML = $('pj-log-list').innerHTML = '<div class="empty">불러오는 중…</div>';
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
  const f = id ? _projFiles.find(x => x.id === id) : null;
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
  const f = _projFiles.find(x => x.id === fid);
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

// ── TECH NOTES ──────────────────────────────
const TN_CATS = ['OS/서버구축', 'HW장애/교체', '펌웨어/패치', 'Storage/SAN', '네트워크/케이블', '기타'];
const TN_CAT_CLS = {'OS/서버구축':'b-blue', 'HW장애/교체':'b-red', '펌웨어/패치':'b-amber', 'Storage/SAN':'b-purple', '네트워크/케이블':'b-green', '기타':'b-gray'};
const TN_PAGE_SIZE = 20;
let _allTechNotes = [];
let _tnPage = 1;
let _tnViewId = '';

function _tnTags(n){ return (n.tags || '').split(',').map(x => x.trim()).filter(Boolean); }
// 저장 시각은 UTC — 화면에는 이곳 날짜로 표시
function _tnDate(v){
  if(!v) return '-';
  const d = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(v) ? v : v + 'Z');
  return isNaN(d) ? String(v).slice(0, 10) : _ymd(d);
}
// 목록 미리보기: 마크다운 기호를 걷어낸 한 줄
function _tnPreview(body){
  return (body || '').replace(/```\w*/g, ' ').replace(/[#>*`_~|]/g, '').replace(/\s+/g, ' ').trim().slice(0, 160);
}
// 마크다운 → HTML (스크립트·이벤트 속성 제거)
function _tnRender(el, body){
  if(!window.marked){ el.textContent = body || ''; return; }
  const tpl = document.createElement('template');
  tpl.innerHTML = marked.parse(body || '', {breaks: true, gfm: true});   // 줄바꿈은 쓴 그대로 유지
  tpl.content.querySelectorAll('script,iframe,object,embed,style,link,form').forEach(x => x.remove());
  tpl.content.querySelectorAll('*').forEach(x => [...x.attributes].forEach(at => {
    if(/^on/i.test(at.name) || (/^(href|src)$/i.test(at.name) && /^\s*javascript:/i.test(at.value))) x.removeAttribute(at.name);
  }));
  tpl.content.querySelectorAll('a').forEach(x => { x.target = '_blank'; x.rel = 'noopener'; });
  el.innerHTML = ''; el.appendChild(tpl.content);
  if(window.hljs) el.querySelectorAll('pre code').forEach(c => hljs.highlightElement(c));
}

async function renderTechNotes(){
  try {
    const res = await api.get(`/api/engineers/${ENG_ID}/technotes`);
    _allTechNotes = Array.isArray(res) ? res : [];
  } catch(e) {
    $('technote-list').innerHTML = '<table class="cl-table"><tbody><tr class="cl-msg"><td>기술 노트를 불러오지 못했습니다</td></tr></tbody></table>';
    return;
  }
  drawTechNotes(1);
}

function tnSetTag(tag){ $('tn-tag').dataset.want = tag; drawTechNotes(1); }

function drawTechNotes(page){
  if(page) _tnPage = page;
  const q = $('tn-search').value.toLowerCase().trim();
  const base = _allTechNotes.filter(n => !q || (n.title || '').toLowerCase().includes(q)
    || (n.body || '').toLowerCase().includes(q) || (n.tags || '').toLowerCase().includes(q));

  // 분류 선택: 이름 옆에 건수 (고른 값 유지)
  const cSel = $('tn-cat'), pc = cSel.value;
  const cc = c => base.filter(n => (n.category || '기타') === c).length;
  cSel.innerHTML = `<option value="">전체 분류 (${base.length})</option>` + TN_CATS.map(c => `<option value="${esc(c)}">${esc(c)} (${cc(c)})</option>`).join('');
  cSel.value = TN_CATS.includes(pc) ? pc : '';
  const cat = cSel.value;
  const inCat = base.filter(n => !cat || (n.category || '기타') === cat);

  // 태그 선택: 쓰인 태그만, 많이 쓴 순
  const tSel = $('tn-tag'), pt = tSel.dataset.want ?? tSel.value;
  delete tSel.dataset.want;
  const tc = new Map();
  inCat.forEach(n => _tnTags(n).forEach(g => tc.set(g, (tc.get(g) || 0) + 1)));
  const tags = [...tc.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'ko'));
  tSel.innerHTML = '<option value="">전체 태그</option>' + tags.map(([g, c]) => `<option value="${esc(g)}">#${esc(g)} (${c})</option>`).join('');
  tSel.value = tc.has(pt) ? pt : '';
  const tag = tSel.value;

  const list = inCat.filter(n => !tag || _tnTags(n).includes(tag));
  $('tn-count').textContent = `노트 ${list.length}건`;

  const pages = Math.max(1, Math.ceil(list.length / TN_PAGE_SIZE));
  if(_tnPage > pages) _tnPage = pages;
  const rows = list.slice((_tnPage - 1) * TN_PAGE_SIZE, _tnPage * TN_PAGE_SIZE);

  const cols = '<colgroup><col style="width:136px"><col><col style="width:22%"><col style="width:112px"><col style="width:96px"></colgroup>';
  const body = rows.map(n => {
    const c = n.category || '기타', pv = _tnPreview(n.body);
    return `<tr onclick="openViewTechNote('${n.id}')">
      <td class="c"><span class="badge ${TN_CAT_CLS[c] || 'b-gray'}">${esc(c)}</span></td>
      <td class="tn-t"><div class="tn-title">${esc(n.title)}</div>${pv ? `<div class="tn-pv">${esc(pv)}</div>` : ''}</td>
      <td class="tn-tags">${_tnTags(n).map(g => `<span class="tn-tag" title="이 태그만 보기" onclick="event.stopPropagation();tnSetTag(this.dataset.t)" data-t="${esc(g)}">#${esc(g)}</span>`).join('') || '<span class="tn-none">-</span>'}</td>
      <td class="sm-d">${_tnDate(n.created_at)}</td>
      <td class="c cl-act"><button class="icon-btn edit" title="수정" onclick="event.stopPropagation();openEditTechNote('${n.id}')">${ICO_EDIT}</button><button class="icon-btn del" title="삭제" onclick="event.stopPropagation();deleteTechNote('${n.id}')">${ICO_DEL}</button></td>
    </tr>`;
  }).join('');
  $('technote-list').innerHTML = `<table class="cl-table sm-table sh-table sh-inhead tn-table">${cols}
    <thead><tr><th class="c">분류</th><th>제목 / 내용</th><th>태그</th><th>작성일</th><th class="c">관리</th></tr></thead>
    <tbody>${body || `<tr class="cl-msg"><td colspan="5">${_allTechNotes.length ? '조건에 맞는 기술 노트가 없습니다' : '등록된 기술 노트가 없습니다. 오른쪽 위 "+ 노트 추가"로 첫 노트를 남겨보세요'}</td></tr>`}</tbody></table>`;
  renderPagination('tn-page', list.length, _tnPage, 'drawTechNotes', TN_PAGE_SIZE);
}

function tnEditTab(tab){
  const pv = tab === 'preview';
  $('tn-tab-edit').classList.toggle('active', !pv);
  $('tn-tab-preview').classList.toggle('active', pv);
  $('tn-body').style.display = pv ? 'none' : '';
  $('tn-preview').style.display = pv ? '' : 'none';
  if(pv) _tnRender($('tn-preview'), $('tn-body').value || '_내용이 없습니다_');
}

function openAddTechNote() {
  $('tn-modal-title').textContent = '기술 노트 작성';
  $('tn-id').value = '';
  $('tn-title').value = '';
  $('tn-category').value = TN_CATS.includes($('tn-cat').value) ? $('tn-cat').value : 'OS/서버구축';
  $('tn-tags').value = '';
  $('tn-body').value = '';
  tnEditTab('edit');
  openModal('modal-add-technote');
}

function openEditTechNote(id) {
  const n = _allTechNotes.find(x => x.id === id);
  if(!n) return;
  $('tn-modal-title').textContent = '기술 노트 수정';
  $('tn-id').value = n.id;
  $('tn-title').value = n.title;
  $('tn-category').value = TN_CATS.includes(n.category) ? n.category : '기타';
  $('tn-tags').value = n.tags || '';
  $('tn-body').value = n.body || '';
  tnEditTab('edit');
  openModal('modal-add-technote');
}

function openViewTechNote(id) {
  const n = _allTechNotes.find(x => x.id === id);
  if(!n) return;
  _tnViewId = id;
  const c = n.category || '기타';
  $('view-tn-title').textContent = n.title;
  $('view-tn-category').textContent = c;
  $('view-tn-category').className = 'badge ' + (TN_CAT_CLS[c] || 'b-gray');
  $('view-tn-date').textContent = '작성일 ' + _tnDate(n.created_at);
  $('view-tn-tags').innerHTML = _tnTags(n).map(g => `<span class="tn-tag static">#${esc(g)}</span>`).join('');
  _tnRender($('view-tn-body'), n.body);
  openModal('modal-view-technote');
}

function editViewedTechNote(){
  closeModal('modal-view-technote');
  openEditTechNote(_tnViewId);
}

async function copyTechNote(){
  const n = _allTechNotes.find(x => x.id === _tnViewId);
  if(!n) return;
  try {
    if(navigator.clipboard && window.isSecureContext) await navigator.clipboard.writeText(n.body || '');
    else {
      const ta = document.createElement('textarea');
      ta.value = n.body || ''; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select();
      const ok = document.execCommand('copy'); ta.remove();
      if(!ok) throw new Error();
    }
    toast('본문을 복사했습니다');
  } catch(e) { toast('복사하지 못했습니다. 본문을 직접 선택해 복사해주세요'); }
}

async function saveTechNote() {
  const title = $('tn-title').value.trim();
  if(!title) { toast('제목을 입력해주세요'); return; }
  if(!$('tn-body').value.trim()) { toast('내용을 입력해주세요'); return; }
  const tags = [...new Set($('tn-tags').value.split(',').map(x => x.trim().replace(/^#/, '')).filter(Boolean))].join(', ');
  const payload = { title, category: $('tn-category').value, tags, body: $('tn-body').value };
  const id = $('tn-id').value;
  try {
    if(id) await _apiSend('PATCH', `/api/engineers/${ENG_ID}/technotes/${id}`, payload);
    else   await _apiSend('POST', `/api/engineers/${ENG_ID}/technotes`, payload);
  } catch (e) { toast('저장 실패: ' + e.message); return; }
  closeModal('modal-add-technote');
  toast(id ? '수정되었습니다' : '저장되었습니다');
  await renderTechNotes();
}

async function deleteTechNote(id) {
  const n = _allTechNotes.find(x => x.id === id);
  if(!confirm(`"${n ? n.title : '이 노트'}"\n노트를 삭제하시겠습니까? 되돌릴 수 없습니다.`)) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/technotes/${id}`); }
  catch (e) { toast('삭제 실패: ' + e.message); return; }
  toast('삭제되었습니다');
  await renderTechNotes();
}

// ── GOOGLE CALENDAR ───────────────────────
let _gcal = null, _gcalSites = [];
const GC_SCHED = ['월간', '분기', '특별'], GC_SUPPORT = ['기술지원', '납품', '유선원격', '이전', '기타'];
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
  const siteOpts = `<option value="">사이트 선택</option>` + _liveSites(_gcalSites).map(s => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('');
  const stCls = { '등록': 'ok', '무시': 'off', '포털에서 삭제': 'off' };

  $('gcal-content').innerHTML = `
  <div class="dv-panel gc-gap">
    <div class="dv-panel-head">
      <span class="dv-panel-title">연동 설정</span>
      <span class="gc-state ${g.linked ? (failed ? 'bad' : 'ok') : 'off'}">${g.linked ? (failed ? '가져오기 실패' : '연동 중') : '연동 안 됨'}</span>
      ${g.linked ? `<span class="gc-last">마지막 확인 ${esc(g.last_sync || '-')} · ${esc(g.last_result || '')}</span>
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
  const site_id = $('gc-site-' + id).value || null;
  if(kind === '점검' && !site_id){ toast('점검 일정은 사이트를 골라주세요'); return; }
  try { await _apiSend('POST', `${_gcalUrl()}/events/${id}/register`, {kind, sub_type, site_id}); toast('등록했습니다'); }
  catch (e) { toast(e.message); }
  await renderGcal();
}
async function gcalEvent(id, action){
  try { await _apiSend('POST', `${_gcalUrl()}/events/${id}/${action}`); }
  catch (e) { toast(e.message); }
  await renderGcal();
}

// ── DEVELOPMENT CHECKLIST ─────────────────
let _currentDevTab = 'all';
let _devCat = null;          // 선택한 분야('' = 전체, null = 아직 안 고름)
let _devOpen = new Set();    // 설명을 펼친 항목 id
let _devOpenAll = false;
const _devName = c => String(c || '').replace(/^[^0-9A-Za-z가-힣]+/, '');   // 분야 이름 앞의 그림 문자 제거
function devSetCat(cat){ _devCat = cat; renderDevChecklist(); const m = document.querySelector('.main'); if(m) m.scrollTop = 0; }
function devToggle(id){ _devOpen.has(id) ? _devOpen.delete(id) : _devOpen.add(id); renderDevChecklist(); }
function devToggleAll(){ _devOpenAll = !_devOpenAll; _devOpen.clear(); renderDevChecklist(); }

// ── 포털 기획서 (관리자만, /api/dev/plan) ──
let _planText = '';
async function renderPortalPlan(){
  try {
    const d = await api.get('/api/dev/plan');
    _planText = d.text || '';
    $('plan-updated').textContent = d.updated ? `수정 ${d.updated}` : '';
    if(_planText) _tnRender($('plan-body'), _planText);
    else $('plan-body').innerHTML = '<div class="empty">작성된 기획서가 없습니다</div>';
  } catch(e) {
    $('plan-body').innerHTML = '<div class="empty">기획서를 불러오지 못했습니다</div>';
  }
}
function openPlanEdit(){
  $('plan-text').value = _planText;
  openModal('modal-portal-plan');
}
async function savePlan(){
  const r = await fetch('/api/dev/plan', {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({text: $('plan-text').value})});
  if(!r.ok){ toast((await r.json().catch(() => ({}))).detail || '저장하지 못했습니다'); return; }
  closeModal('modal-portal-plan'); toast('저장했습니다');
  renderPortalPlan();
}

async function loadDevChecklist() {
  try {
    _devChecklist = await api.get('/api/dev/checklist');
    renderDevChecklist();
  } catch (e) {
    console.error('체크리스트 로드 실패:', e);
  }
}

function switchDevTab(tab) { _currentDevTab = tab; renderDevChecklist(); }

function renderDevChecklist() {
  const sections = _devChecklist.sections || [];
  const content = $('dev-checklist-content');
  const statusMap = { completed: '완료', 'in-progress': '진행중', planned: '예정' };
  const byStatus = items => _currentDevTab === 'all' ? items : items.filter(i => i.status === statusMap[_currentDevTab]);
  const cnt = (items, st) => items.filter(i => i.status === st).length;

  if (_devCat === null || (_devCat !== '' && !sections.some(s => s.category === _devCat))) _devCat = sections.length ? sections[0].category : '';
  const allItems = sections.flatMap(s => s.items || []);
  const scope = _devCat ? ((sections.find(s => s.category === _devCat) || {}).items || []) : allItems;

  // 맨 위 한 줄 요약: 전체 진행률
  const tDone = cnt(allItems, '완료'), tPct = allItems.length ? Math.round(tDone / allItems.length * 100) : 0;
  $('dev-summary').innerHTML = `<span class="dv-sum-text">전체 <b>${allItems.length}</b>개 중 <b>${tDone}</b>개 완료</span>
    <span class="dv-sum-bar"><i style="width:${tPct}%"></i></span><span class="dv-sum-pct">${tPct}%</span>`;

  // 왼쪽 분야 목록
  const catRow = (key, label, items) => {
    const done = cnt(items, '완료'), pct = items.length ? Math.round(done / items.length * 100) : 0;
    return `<button type="button" class="dv-cat ${_devCat === key ? 'active' : ''} ${byStatus(items).length ? '' : 'none'} ${items.length && done === items.length ? 'full' : ''}" data-cat="${esc(key)}" onclick="devSetCat(this.dataset.cat)">
      <span class="dv-cat-name">${esc(label)}</span>
      <span class="dv-cat-bar"><i style="width:${pct}%"></i></span>
      <span class="dv-cat-cnt">${done}/${items.length}</span>
    </button>`;
  };
  $('dev-cats').innerHTML = `<div class="dv-cats-title">분야</div>` + catRow('', '전체', allItems) + sections.map(s => catRow(s.category, _devName(s.category), s.items || [])).join('');

  // 오른쪽 표
  const tabs = [['all', '전체', scope.length], ['completed', '완료', cnt(scope, '완료')], ['in-progress', '진행중', cnt(scope, '진행중')], ['planned', '예정', cnt(scope, '예정')]];
  const stCls = { '완료': 'done', '진행중': 'doing', '예정': 'todo' };
  const prCls = { '필수': 'must', '권장': 'rec', '선택': 'opt' };
  const rowHtml = item => {
    const open = _devOpenAll || _devOpen.has(item.id);
    return `<tr class="dv-row ${open ? 'open' : ''}" data-id="${esc(item.id)}" onclick="devToggle(this.dataset.id)">
      <td class="dv-c-st"><select class="dv-st ${stCls[item.status] || 'todo'}" data-id="${esc(item.id)}" onclick="event.stopPropagation()" onchange="changeDevItemStatus(this.dataset.id, this.value)">
        ${['완료', '진행중', '예정'].map(v => `<option ${v === item.status ? 'selected' : ''}>${v}</option>`).join('')}</select></td>
      <td class="dv-c-task"><div class="dv-task">${esc(item.task)}</div>${item.desc ? `<div class="dv-desc">${esc(item.desc)}</div>` : ''}
        ${open ? `<div class="dv-more">
          ${item.why ? `<div><span>왜 필요한가</span>${esc(item.why)}</div>` : ''}
          ${item.notes ? `<div class="memo"><span>개발 메모</span>${esc(item.notes)}</div>` : ''}
          ${!item.why && !item.notes ? '<div class="memo">추가 설명이 없습니다</div>' : ''}</div>` : ''}</td>
      <td class="dv-c-pr"><span class="dv-pr ${prCls[item.priority] || 'opt'}">${esc(item.priority || '-')}</span></td>
      <td class="dv-c-arrow">${open ? '▴' : '▾'}</td>
    </tr>`;
  };
  let body = '';
  sections.forEach(sec => {
    if (_devCat && sec.category !== _devCat) return;
    const items = byStatus(sec.items || []);
    if (!items.length) return;
    if (!_devCat) body += `<tr class="dv-group"><td colspan="4">${esc(_devName(sec.category))}<span>${cnt(sec.items || [], '완료')}/${(sec.items || []).length} 완료</span></td></tr>`;
    body += items.map(rowHtml).join('');
  });

  content.innerHTML = `<div class="dv-panel">
    <div class="dv-panel-head">
      <span class="dv-panel-title">${esc(_devCat ? _devName(_devCat) : '전체 분야')}</span>
      <span class="dv-panel-sub">${cnt(scope, '완료')}/${scope.length} 완료</span>
      <div class="svh-tabs dv-tabs">${tabs.map(([k, l, n]) => `<button class="svh-tab ${_currentDevTab === k ? 'active' : ''}" onclick="switchDevTab('${k}')">${l} ${n}</button>`).join('')}</div>
      <button class="btn btn-sm" onclick="devToggleAll()">${_devOpenAll ? '설명 접기' : '설명 모두 펼치기'}</button>
    </div>
    ${body ? `<table class="dv-tbl"><thead><tr><th class="dv-c-st">상태</th><th>항목</th><th class="dv-c-pr">중요도</th><th class="dv-c-arrow"></th></tr></thead><tbody>${body}</tbody></table>
      <div class="dv-foot">항목을 누르면 필요한 이유와 개발 메모가 펼쳐집니다 · 상태는 왼쪽 칸에서 바로 바꿀 수 있습니다</div>`
      : '<div class="dv-empty">해당 상태의 항목이 없습니다</div>'}
  </div>`;
}

async function changeDevItemStatus(itemId, newStatus) {
  try {
    await api.patch(`/api/dev/checklist/item/${itemId}`, { status: newStatus });
    await loadDevChecklist();
    toast(`상태가 변경되었습니다: ${newStatus}`);
  } catch (e) {
    toast('업데이트 실패');
    console.error(e);
  }
}


// ── 사내 테스트서버 (routers/lab.py) ─────────────────────────
let _labItems = [];
const _labPw = {};
async function renderLab(){
  const el = $('lab-content');
  try { _labItems = await _apiSend('GET', `/api/engineers/${ENG_ID}/lab`); }
  catch(e){ el.innerHTML = `<div class="empty" style="color:#dc2626">${esc(e.message)}</div>`; return; }
  drawLab();
}
function _labHit(s, q){
  if(!q) return true;
  const hay = [s.group_name, s.name, s.os, s.address, s.memo, ...s.accounts.map(a => a.label + ' ' + a.username),
               ...s.conns.map(c => c.kind + ' ' + c.label + ' ' + c.host)].join(' ').toLowerCase();
  return q.split(/\s+/).every(w => hay.includes(w));
}
function drawLab(){
  const el = $('lab-content');
  const q = $('lab-q').value.trim().toLowerCase();
  const items = _labItems.filter(s => _labHit(s, q));
  const groups = [];
  items.forEach(s => {
    const g = s.group_name || '미분류';
    let grp = groups.find(x => x.name === g);
    if(!grp){ grp = {name: g, rows: []}; groups.push(grp); }
    grp.rows.push(s);
  });
  $('lab-summary').textContent = _labItems.length ? `서버 ${_labItems.length}대 · 계정 ${_labItems.reduce((n, s) => n + s.accounts.length, 0)}개` : '';
  $('lab-groups').innerHTML = [...new Set(_labItems.map(s => s.group_name).filter(Boolean))].map(g => `<option value="${esc(g)}">`).join('');
  if(!items.length){
    el.innerHTML = `<div class="empty">${_labItems.length ? '검색 결과가 없습니다' : '등록된 서버가 없습니다. [+ 서버 추가]로 내 테스트 서버를 등록해주세요 (여기 등록한 정보는 본인에게만 보입니다)'}</div>`;
    return;
  }
  const acc = a => `<div class="lab-acc">
      ${a.label ? `<span class="lab-acc-label">${esc(a.label)}</span>` : ''}
      <span class="lab-copy mono" title="눌러서 복사" onclick="labCopy(this)">${esc(a.username || '-')}</span>
      ${a.has_password ? `<span class="pw-cell" id="lpw-${a.id}">••••••</span>
        <button class="btn btn-sm pw-btn" onclick="labTogglePw('${a.id}')" id="lpwb-${a.id}">보기</button>
        <button class="btn btn-sm pw-btn" onclick="labCopyPw('${a.id}')">복사</button>` : ''}
    </div>`;
  const addr = t => t.split('\n').filter(x => x.trim()).map(l => {
    const m = l.match(/^(.*?[:：]\s+)(\S.*)$/);          // "설명 : 값" 형태면 값만 복사 대상
    return `<div>${m ? `<span class="lab-addr-k">${esc(m[1])}</span>` : ''}<span class="lab-copy mono" title="눌러서 복사" onclick="labCopy(this)">${esc(m ? m[2] : l.trim())}</span></div>`;
  }).join('') || '<span class="lab-none">-</span>';
  const go = (s, c) => {
    const tip = esc(c.kind === '웹' ? c.host : `${c.host}:${c.port || (c.kind === 'RDP' ? 3389 : 22)}`);
    const text = esc(c.kind) + (c.label ? ` <span>${esc(c.label)}</span>` : '');
    if(c.kind === '웹') return `<a class="lab-go web" href="${esc(c.host)}" target="_blank" rel="noopener noreferrer" title="${tip} 새 탭으로 열기">${text}</a>`;
    return `<button class="lab-go ${c.kind === 'RDP' ? 'rdp' : 'ssh'}" title="${tip} 접속" onclick="labConnect('${s.id}','${c.id}')">${text}</button>`;
  };
  el.innerHTML = `<table class="lab-tbl">
    <colgroup><col style="width:12%"><col style="width:11%"><col style="width:14%"><col style="width:15%"><col><col style="width:13%"><col style="width:84px"></colgroup>
    <thead><tr><th>이름</th><th>OS / 버전</th><th>주소</th><th>접속</th><th>계정 / 비밀번호</th><th>메모</th><th class="act-h">관리</th></tr></thead>
    <tbody>${groups.map(g => `
      <tr class="lab-grp"><td colspan="7">${esc(g.name)} <span>${g.rows.length}</span></td></tr>
      ${g.rows.map(s => `<tr>
        <td class="lab-name">${esc(s.name)}</td>
        <td class="lab-os">${esc(s.os) || '<span class="lab-none">-</span>'}</td>
        <td>${addr(s.address)}</td>
        <td class="lab-gos">${s.conns.map(c => go(s, c)).join('') || '<span class="lab-none">-</span>'}</td>
        <td>${s.accounts.map(acc).join('') || '<span class="lab-none">-</span>'}</td>
        <td class="lab-memo">${esc(s.memo) || '<span class="lab-none">-</span>'}</td>
        <td class="lab-act">
          <button class="icon-btn edit" title="수정" onclick="openEditLab('${s.id}')">${ICO_EDIT}</button>
          <button class="icon-btn del" title="삭제" onclick="deleteLab('${s.id}')">${ICO_DEL}</button>
        </td>
      </tr>`).join('')}`).join('')}
    </tbody></table>
    <details class="lab-logs" id="lab-logs" ontoggle="if(this.open) labLoadLogs()">
      <summary>접속·비밀번호 보기 기록 <span id="lab-logs-span">최근 100건</span></summary><div id="lab-logs-body"></div>
    </details>`;
}
// 원격 접속: SSH·RDP 는 새 탭의 접속 화면(/remote)에서 포털이 대신 접속한다
function labConnect(srvId, connId){
  const s = _labItems.find(x => x.id === srvId), c = s && s.conns.find(x => x.id === connId);
  if(!c) return;
  if(!c.account_id){ toast('접속에 쓸 계정이 지정되지 않았습니다. 수정 창에서 계정을 골라주세요'); return; }
  const q = new URLSearchParams({c: c.id, k: c.kind.toLowerCase(), n: s.name + (c.label ? ` (${c.label})` : ''),
                                 t: `${c.host}:${c.port || (c.kind === 'RDP' ? 3389 : 22)}`});
  window.open('/remote?' + q.toString(), '_blank');
}
let _labLogAll = false;     // 관리자: 모든 엔지니어 기록 보기
function labLogAll(on){ _labLogAll = on; labLoadLogs(); }
async function labLoadLogs(){
  const el = $('lab-logs-body');
  let rows;
  try { rows = await _apiSend('GET', `/api/engineers/${ENG_ID}/lab/logs${IS_ADMIN && _labLogAll ? '/all' : ''}`); }
  catch(e){ el.innerHTML = `<div class="empty" style="color:#dc2626">${esc(e.message)}</div>`; return; }
  const all = IS_ADMIN && _labLogAll;
  $('lab-logs-span').textContent = all ? '모든 엔지니어 · 최근 300건' : '최근 100건';
  const bar = IS_ADMIN ? `<label class="lab-log-all"><input type="checkbox" ${all ? 'checked' : ''} onchange="labLogAll(this.checked)"> 모든 엔지니어의 기록 보기 (관리자)</label>` : '';
  if(!rows.length){ el.innerHTML = bar + '<div class="empty">기록이 없습니다</div>'; return; }
  el.innerHTML = bar + `<table class="lab-tbl lab-log-tbl">
    <thead><tr><th>시작</th><th>종료</th>${all ? '<th>엔지니어</th>' : ''}<th>서버</th><th>방식</th><th>대상</th><th>계정</th><th>접속한 PC</th><th>결과</th></tr></thead>
    <tbody>${rows.map(r => `<tr>
      <td class="mono">${esc(r.started_at)}</td><td class="mono">${esc(r.ended_at ? r.ended_at.slice(11) : '-')}</td>${all ? `<td>${esc(r.engineer)}</td>` : ''}
      <td class="lab-name">${esc(r.server_name)}</td><td>${r.kind === '비밀번호 보기' ? '<span class="badge b-amber">비밀번호 보기</span>' : esc(r.kind)}</td><td class="mono">${esc(r.target)}</td>
      <td class="mono">${esc(r.username)}</td><td class="mono">${esc(r.client_ip || '-')}</td>
      <td class="${r.result.startsWith('실패') ? 'lab-log-bad' : r.result === '접속 중' ? 'lab-log-on' : ''}">${esc(r.result)}</td>
    </tr>`).join('')}</tbody></table>`;
}
function labAddConnRow(c){
  c = c || {kind: 'SSH'};
  const row = document.createElement('div');
  row.className = 'lab-conn-row';
  row.dataset.id = c.id || '';
  row.dataset.acc = c.account_id || '';
  row.innerHTML = `<select class="lc-kind" onchange="labConnKind(this.parentNode)">${['웹', 'SSH', 'RDP'].map(k => `<option${k === c.kind ? ' selected' : ''}>${k}</option>`).join('')}</select>
    <input type="text" class="lc-label" placeholder="구분 (선택)" value="${esc(c.label || '')}">
    <input type="text" class="lc-host" value="${esc(c.host || '')}">
    <input type="number" class="lc-port" min="1" max="65535" value="${c.port || ''}">
    <select class="lc-acc" onfocus="labFillConnAcc(this.parentNode)"></select>
    <button class="icon-btn del" title="접속 대상 삭제" onclick="this.parentNode.remove()">${ICO_DEL}</button>`;
  $('lab-conns').appendChild(row);
  labConnKind(row);
  labFillConnAcc(row);
}
function labConnKind(row){
  const k = row.querySelector('.lc-kind').value, web = k === '웹';
  row.querySelector('.lc-host').placeholder = web ? 'https://10.10.10.10' : 'IP 또는 호스트 이름';
  row.querySelector('.lc-port').placeholder = web ? '-' : (k === 'RDP' ? '3389' : '22');
  row.querySelector('.lc-port').disabled = web;
  row.querySelector('.lc-acc').disabled = web;
}
// 계정 고르는 칸: 지금 창에 적힌 계정 줄을 그대로 보여 준다 (값 = 줄 번호)
function labFillConnAcc(row){
  const sel = row.querySelector('.lc-acc');
  const accs = [...$('lab-accs').querySelectorAll('.lab-acc-row')];
  let cur = sel.value;
  if(sel.options.length === 0 && row.dataset.acc) cur = String(accs.findIndex(r => r.dataset.id === row.dataset.acc));
  sel.innerHTML = '<option value="">계정 선택</option>' + accs.map((r, i) => {
    const u = r.querySelector('.la-user').value.trim(), l = r.querySelector('.la-label').value.trim();
    return u ? `<option value="${i}">${esc((l ? l + ' · ' : '') + u)}</option>` : '';
  }).join('');
  if(cur !== '' && cur !== '-1' && sel.querySelector(`option[value="${cur}"]`)) sel.value = cur;
  else if(sel.options.length === 2 && sel.options.length - 1 === accs.length && !row.dataset.id) sel.selectedIndex = 1;   // 계정이 하나뿐이면 새 줄은 그 계정으로
}
async function _labCopyText(text, msg){
  try {
    if(navigator.clipboard && window.isSecureContext) await navigator.clipboard.writeText(text);
    else {
      const ta = document.createElement('textarea');
      ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove();
    }
    toast(msg);
  } catch(e){ toast('복사 실패: 브라우저에서 클립보드 사용이 막혀 있습니다'); }
}
function labCopy(el){ const t = el.textContent.trim(); if(t && t !== '-') _labCopyText(t, `복사했습니다: ${t}`); }
async function _labFetchPw(id){
  if(_labPw[id] === undefined) _labPw[id] = (await _apiSend('GET', `/api/engineers/${ENG_ID}/lab/accounts/${id}/password`)).password;
  return _labPw[id];
}
async function labTogglePw(id){
  const cell = $('lpw-'+id), btn = $('lpwb-'+id);
  if(!cell) return;
  if(cell.dataset.shown){ cell.textContent = '••••••'; delete cell.dataset.shown; btn.textContent = '보기'; return; }
  let pw;
  try { pw = await _labFetchPw(id); } catch(e){ toast(e.message); return; }
  cell.textContent = pw; cell.dataset.shown = '1'; btn.textContent = '숨기기';
  clearTimeout(cell._t); cell._t = setTimeout(() => { if(cell.dataset.shown) labTogglePw(id); }, 30000);   // 30초 후 자동 숨김
}
async function labCopyPw(id){
  let pw;
  try { pw = await _labFetchPw(id); } catch(e){ toast(e.message); return; }
  _labCopyText(pw, '비밀번호를 복사했습니다');
}
function labAddAccRow(a){
  a = a || {};
  const row = document.createElement('div');
  row.className = 'lab-acc-row';
  row.dataset.id = a.id || '';
  row.innerHTML = `<input type="text" class="la-label" placeholder="용도 (OS, 웹 콘솔 ...)" value="${esc(a.label || '')}">
    <input type="text" class="la-user" placeholder="계정" value="${esc(a.username || '')}">
    <input type="password" class="la-pass" autocomplete="new-password" placeholder="${a.has_password ? '변경 시에만 입력' : '비밀번호'}">
    <button class="icon-btn del" title="계정 삭제" onclick="this.parentNode.remove()">${ICO_DEL}</button>`;
  $('lab-accs').appendChild(row);
}
function _labOpen(s){
  $('lab-modal-title').textContent = s ? '서버 수정' : '서버 추가';
  $('lab-id').value = s ? s.id : '';
  $('lab-group').value = s ? s.group_name : '';
  $('lab-name').value = s ? s.name : '';
  $('lab-os').value = s ? s.os : '';
  $('lab-addr').value = s ? s.address : '';
  $('lab-addr').style.height = Math.max(34, 20 * ((s ? s.address : '').split('\n').length) + 14) + 'px';
  $('lab-memo').value = s ? s.memo : '';
  $('lab-accs').innerHTML = '';
  (s && s.accounts.length ? s.accounts : [{}]).forEach(labAddAccRow);
  $('lab-conns').innerHTML = '';
  (s ? s.conns : []).forEach(labAddConnRow);
  openModal('modal-lab');
}
function openAddLab(){ _labOpen(null); }
function openEditLab(id){ const s = _labItems.find(x => x.id === id); if(s) _labOpen(s); }
async function saveLab(){
  const name = $('lab-name').value.trim();
  if(!name){ toast('이름을 입력해주세요'); return; }
  const id = $('lab-id').value;
  const accounts = [...$('lab-accs').querySelectorAll('.lab-acc-row')].map(r => {
    const a = {label: r.querySelector('.la-label').value, username: r.querySelector('.la-user').value};
    const pw = r.querySelector('.la-pass').value;
    if(r.dataset.id) a.id = r.dataset.id;
    if(pw || !r.dataset.id) a.password = pw;      // 기존 계정은 비워 두면 그대로 유지
    return a;
  });
  const conns = [];
  for(const r of $('lab-conns').querySelectorAll('.lab-conn-row')){
    labFillConnAcc(r);
    const kind = r.querySelector('.lc-kind').value, host = r.querySelector('.lc-host').value.trim();
    if(!host) continue;
    const port = r.querySelector('.lc-port').value, acc = r.querySelector('.lc-acc').value;
    if(kind !== '웹' && acc === ''){ toast(`${kind} 접속(${host})에 쓸 계정을 골라주세요`); return; }
    conns.push({id: r.dataset.id || null, kind, label: r.querySelector('.lc-label').value, host,
                port: kind === '웹' || !port ? null : parseInt(port), account_idx: kind === '웹' ? null : parseInt(acc)});
  }
  const body = {group_name: $('lab-group').value, name, os: $('lab-os').value, address: $('lab-addr').value, memo: $('lab-memo').value, accounts, conns};
  try {
    if(id) await _apiSend('PUT', `/api/engineers/${ENG_ID}/lab/${id}`, body);
    else   await _apiSend('POST', `/api/engineers/${ENG_ID}/lab`, body);
  } catch(e){ toast(e.message); return; }
  accounts.forEach(a => { if(a.id) delete _labPw[a.id]; });
  closeModal('modal-lab');
  $('lab-accs').innerHTML = '';
  toast(id ? '서버 정보 수정됨' : '서버 추가됨');
  renderLab();
}
async function deleteLab(id){
  const s = _labItems.find(x => x.id === id);
  if(!s || !confirm(`'${s.name}' 접속 정보를 삭제하시겠습니까?`)) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/lab/${id}`); }
  catch(e){ toast(e.message); return; }
  toast('삭제됨'); renderLab();
}

// ── 문서 양식: 휴가원 · 차량 운행 일지 · 개인 경비 (양식 파일은 서버의 data/doc_templates/ 에 둔다) ─────────────

const DOC_TABS = {leave: () => renderLeaves(), car: () => renderCarLog(), repair: () => renderCarRepairs(), expense: () => renderExpenses()};   // 문서 종류가 늘면 여기에 탭을 추가
function docTab(k){
  document.querySelectorAll('#doc-tabs .svh-tab').forEach(t => t.classList.toggle('active', t.dataset.doc === k));
  Object.keys(DOC_TABS).forEach(x => { $('doc-pane-' + x).style.display = x === k ? '' : 'none'; });
  DOC_TABS[k]();
}
function renderDocs(){ docTab((document.querySelector('#doc-tabs .svh-tab.active') || {dataset: {doc: 'leave'}}).dataset.doc); }

// ── 휴가원: 간단히 입력 → 연차 사용 내역에 기록 → 목록에서 휴가원 문서 내려받기 ─────────
let _lvYear = String(new Date().getFullYear()), _lvData = null;
const _lvBase = () => `/api/engineers/${ENG_ID}/leaves`;
const _lvNum = v => String(Math.round(Number(v || 0) * 100) / 100);
function _lvWeekdays(a, b){          // 시작~종료 사이 평일 수 (공휴일은 모르므로 필요하면 일수를 직접 고친다)
  if(!a) return 0;
  const s = new Date(a + 'T00:00:00'), e = new Date((b || a) + 'T00:00:00');
  let n = 0;
  for(const d = new Date(s); d <= e && n < 400; d.setDate(d.getDate() + 1)) if(d.getDay() % 6) n++;
  return n;
}
// 제목의 '2026년' / '2026년 11월'을 누르면 여는 작은 고르기 창 (브라우저와 상관없이 동작)
// cur 가 'YYYY' 면 년도만, 'YYYY-MM' 이면 년도·월을 고른다. 고르면 cb(같은 형식의 값)
let _ympEl = null;
function ymPick(anchor, cur, cb){
  if(_ympEl){ const same = _ympEl._anchor === anchor; _ympClose(); if(same) return; }
  const monthMode = String(cur).length > 4, now = new Date();
  let y = Number(String(cur).slice(0, 4)), page = y - 5;     // 년도 모드: 12년씩
  const pop = document.createElement('div');
  pop.className = 'wr-pick ym-pop'; pop._anchor = anchor;
  const draw = () => {
    if(monthMode){
      const cm = Number(String(cur).slice(5, 7)), cy = Number(String(cur).slice(0, 4));
      pop.innerHTML = `<div class="wr-pick-y"><button class="btn btn-sm" data-d="-1">◀</button><b>${y}년</b><button class="btn btn-sm" data-d="1">▶</button></div>
        <div class="wr-pick-m" style="border:none;margin:0;padding:0">${Array.from({length: 12}, (_, i) => i + 1).map(m =>
          `<button data-v="${y}-${String(m).padStart(2, '0')}" class="${y === cy && m === cm ? 'on' : ''}${y === now.getFullYear() && m === now.getMonth() + 1 ? ' cur' : ''}">${m}월</button>`).join('')}</div>`;
    } else {
      pop.innerHTML = `<div class="wr-pick-y"><button class="btn btn-sm" data-d="-1">◀</button><b>${page}년 ~ ${page + 11}년</b><button class="btn btn-sm" data-d="1">▶</button></div>
        <div class="wr-pick-m" style="border:none;margin:0;padding:0;grid-template-columns:repeat(4,1fr)">${Array.from({length: 12}, (_, i) => page + i).map(v =>
          `<button data-v="${v}" class="${v === Number(cur) ? 'on' : ''}${v === now.getFullYear() ? ' cur' : ''}">${v}</button>`).join('')}</div>`;
    }
  };
  pop.addEventListener('click', e => {
    e.stopPropagation();
    const b = e.target.closest('button'); if(!b) return;
    if(b.dataset.d){ if(monthMode) y += Number(b.dataset.d); else page += 12 * Number(b.dataset.d); draw(); }
    else if(b.dataset.v){ _ympClose(); cb(b.dataset.v); }
  });
  draw();
  document.body.appendChild(pop);
  const r = anchor.getBoundingClientRect();
  pop.style.width = monthMode ? '300px' : '280px';
  pop.style.top = (r.bottom + 6) + 'px';
  pop.style.left = Math.max(8, Math.min(r.left + r.width / 2 - pop.offsetWidth / 2, innerWidth - pop.offsetWidth - 8)) + 'px';
  _ympEl = pop;
}
function _ympClose(){ if(_ympEl){ _ympEl.remove(); _ympEl = null; } }
document.addEventListener('mousedown', e => { if(_ympEl && !_ympEl.contains(e.target) && !_ympEl._anchor.contains(e.target)) _ympClose(); });
document.addEventListener('keydown', e => { if(e.key === 'Escape') _ympClose(); });
window.addEventListener('resize', _ympClose);

function lvMove(d){ _lvYear = String(Number(_lvYear) + d); renderLeaves(); }

async function renderLeaves(){
  $('lv-year').textContent = `${_lvYear}년`;
  try { _lvData = await _apiSend('GET', `${_lvBase()}?year=${_lvYear}`); }
  catch(e) { $('lv-list').innerHTML = `<div class="empty" style="color:#dc2626">연차 사용 내역을 불러오지 못했습니다 (${esc(e.message)})</div>`; return; }
  const d = _lvData;
  const item = (label, val, sub, cls, extra = '') => `<div class="wr-sum-i ${cls}" ${extra}><span>${label}${sub ? `<em>${sub}</em>` : ''}</span><b>${val}</b></div>`;
  $('lv-summary').innerHTML =
      item('총 연차', `${_lvNum(d.total)}일`, d.total_is_default ? '기본값 · 눌러서 수정' : '눌러서 수정', 'st-f', 'onclick="lvSetQuota()" title="이 해의 총 연차 일수 바꾸기"')
    + item('사용', `${_lvNum(d.used)}일`, d.deduct_types.join(' · '), d.used ? '' : 'zero')
    + item('그 밖의 휴가', `${_lvNum(d.other)}일`, '연차에서 빼지 않음', d.other ? '' : 'zero')
    + item('남은 연차', `${_lvNum(d.remain)}일`, '', 'total');
  $('lv-sub').innerHTML = (d.records.length ? `${d.records.length}건 · 기간 시작일이 ${_lvYear}년인 휴가원` : '')
    + (d.has_template ? '' : ' <span class="doc-warn">휴가원 양식 파일이 서버에 없어 문서를 내려받을 수 없습니다</span>');
  $('lv-list').innerHTML = !d.records.length ? `<div class="empty">${_lvYear}년에 작성한 휴가원이 없습니다. <b>+ 휴가원 작성</b>을 눌러 주세요.</div>`
    : `<table class="wr-tbl doc-tbl lv-tbl"><colgroup><col style="width:120px"><col style="width:230px"><col style="width:100px"><col style="width:80px"><col><col style="width:210px"></colgroup>
      <thead><tr><th>신청일</th><th>기간</th><th>종류</th><th>일수</th><th>사유</th><th>관리</th></tr></thead><tbody>${d.records.map(r => `
      <tr onclick="openEditLeave('${r.id}')" title="눌러서 수정">
        <td class="wr-date">${esc(r.apply_date)}</td>
        <td class="wr-date">${esc(r.start_date)}${r.end_date && r.end_date !== r.start_date ? ` ~ ${esc(r.end_date)}` : ''}</td>
        <td><span class="badge ${r.deduct ? 'b-blue' : 'b-gray'}">${esc(r.leave_type)}</span></td>
        <td><b>${_lvNum(r.days)}</b>일</td>
        <td class="lv-reason">${esc(r.reason || '-')}</td>
        <td class="doc-act" onclick="event.stopPropagation()"><button class="btn btn-sm sm-xls" title="이 내용이 채워진 휴가원 문서(워드) 내려받기" onclick="downloadLeaveDoc('${r.id}')">휴가원 받기</button><button class="icon-btn edit" title="수정" onclick="openEditLeave('${r.id}')">${ICO_EDIT}</button><button class="icon-btn del" title="삭제" onclick="deleteLeave('${r.id}')">${ICO_DEL}</button></td>
      </tr>`).join('')}</tbody></table>`;
}
function downloadLeaveDoc(id){ location.href = `${_lvBase()}/${id}/document`; }

async function lvSetQuota(){
  const v = prompt(`${_lvYear}년 총 연차 일수`, _lvData ? _lvNum(_lvData.total) : '15');
  if(v === null) return;
  const n = Number(v);
  if(!(n >= 0) || v.trim() === ''){ toast('숫자로 넣어주세요'); return; }
  try { await _apiSend('PUT', `${_lvBase()}/quota`, {year: _lvYear, total_days: n}); } catch(e) { toast('저장 실패: ' + e.message); }
  renderLeaves();
}
function lvAutoDays(){
  if($('lv-end').value && $('lv-end').value < $('lv-start').value) $('lv-end').value = $('lv-start').value;
  $('lv-days').value = _lvWeekdays($('lv-start').value, $('lv-end').value) || '';
}
function _lvOpen(r){
  const today = _ymd(new Date());
  $('lv-modal-title').textContent = r ? '휴가원 수정' : '휴가원 작성';
  $('lv-type').innerHTML = ((_lvData && _lvData.types) || ['연차']).map(x => `<option>${esc(x)}</option>`).join('');
  $('lv-id').value = r ? r.id : '';
  $('lv-type').value = r ? r.leave_type : '연차';
  $('lv-apply').value = r ? r.apply_date : today;
  $('lv-start').value = r ? r.start_date : today;
  $('lv-end').value = r ? r.end_date : today;
  $('lv-reason').value = r ? r.reason : '';
  if(r) $('lv-days').value = r.days; else lvAutoDays();
  const p = (_lvData && _lvData.profile) || {};
  $('lv-modal-hint').textContent = `저장하면 연차 사용 내역에 기록되고, 목록의 '휴가원 받기'로 문서를 내려받습니다. (신청인: ${p.name || '-'})`;
  openModal('modal-leave');
}
function openAddLeave(){ _lvOpen(null); }
function openEditLeave(id){ const r = _lvData && _lvData.records.find(x => x.id === id); if(r) _lvOpen(r); }
async function saveLeave(){
  const id = $('lv-id').value;
  const body = {leave_type: $('lv-type').value, start_date: $('lv-start').value, end_date: $('lv-end').value || $('lv-start').value,
                days: Number($('lv-days').value), reason: $('lv-reason').value.trim(), apply_date: $('lv-apply').value};
  if(!body.start_date){ toast('기간 시작일을 넣어주세요'); return; }
  if(!(body.days > 0)){ toast('일수를 넣어주세요'); return; }
  try { await _apiSend(id ? 'PATCH' : 'POST', `${_lvBase()}${id ? '/' + id : ''}`, body); }
  catch(e) { toast('저장 실패: ' + e.message); return; }
  closeModal('modal-leave');
  toast(id ? '수정했습니다' : "휴가원을 작성했습니다. 목록의 '휴가원 받기'로 내려받으세요");
  _lvYear = body.start_date.slice(0, 4);
  renderLeaves();
}
async function deleteLeave(id){
  if(!confirm('이 휴가원 기록을 삭제하시겠습니까? 사용한 연차에서도 빠집니다.')) return;
  try { await _apiSend('DELETE', `${_lvBase()}/${id}`); toast('삭제됨'); } catch(e) { toast('삭제 실패: ' + e.message); }
  renderLeaves();
}
function openLeaveProfile(){
  const p = (_lvData && _lvData.profile) || {};
  $('lp-dept').value = p.dept || ''; $('lp-position').value = p.position || ''; $('lp-name').value = p.name || '';
  openModal('modal-leave-profile');
}
async function saveLeaveProfile(){
  try { await _apiSend('PUT', `${_lvBase()}/profile`, {dept: $('lp-dept').value, position: $('lp-position').value, name: $('lp-name').value}); }
  catch(e) { toast('저장 실패: ' + e.message); return; }
  closeModal('modal-leave-profile'); toast('저장됨');
  renderLeaves();
}

// ── 차량 운행 일지: 일정에서 운행 줄을 가져오고, 첫 출발·마지막 도착 km 만 넣으면 줄마다 나눠 채운다 ─────────
let _carYM = _ymd(new Date()).slice(0, 7), _carData = null;
const _carBase = () => `/api/engineers/${ENG_ID}/carlog`;
const _carKm = v => v === null || v === undefined ? '' : Number(v).toLocaleString('ko-KR');
function carMove(d){ const [y, m] = _carYM.split('-').map(Number); _carYM = _ymd(new Date(y, m - 1 + d, 1)).slice(0, 7); renderCarLog(); }

async function renderCarLog(){
  try { _carData = await _apiSend('GET', `${_carBase()}?month=${_carYM}`); }
  catch(e) { $('car-list').innerHTML = `<div class="empty" style="color:#dc2626">운행 일지를 불러오지 못했습니다 (${esc(e.message)})</div>`; return; }
  if(_carData.imported) toast(`일정에서 운행 ${_carData.imported}건을 가져왔습니다`);
  drawCarLog();
}
function drawCarLog(){
  const d = _carData, [y, m] = d.month.split('-');
  $('car-month').textContent = `${y}년 ${Number(m)}월`;
  if(document.activeElement !== $('car-model')) $('car-model').value = d.profile.car_model;
  if(document.activeElement !== $('car-no')) $('car-no').value = d.profile.car_no;
  if(document.activeElement !== $('car-place')) $('car-place').value = d.profile.start_place;
  if(document.activeElement !== $('car-driver')) $('car-driver').value = d.profile.driver_name || d.login_name;
  if(document.activeElement !== $('car-biz')) $('car-biz').value = d.profile.biz_no;
  const item = (label, val, sub, cls) => `<div class="wr-sum-i ${cls}"><span>${label}${sub ? `<em>${sub}</em>` : ''}</span><b>${val}</b></div>`;
  $('car-summary').innerHTML =
      item('운행', `${d.trips.length}건`, d.empty_count ? `거리 미입력 ${d.empty_count}건` : '', d.trips.length ? (d.empty_count ? 'amber' : '') : 'zero')
    + item('첫 출발 때', d.start_km === null ? '-' : _carKm(d.start_km) + ' km', d.start_km_is_carried ? '지난달 마지막 값' : '', d.start_km === null ? 'zero sm' : 'sm')
    + item('마지막 도착 때', d.end_km === null ? '-' : _carKm(d.end_km) + ' km', '', d.end_km === null ? 'zero sm' : 'sm')
    + item('이 달 주행 거리', `${_carKm(d.total_km)} km`, '', 'total');
  if(document.activeElement !== $('car-start')) $('car-start').value = d.start_km === null ? '' : d.start_km;
  if(document.activeElement !== $('car-end')) $('car-end').value = d.total_km && d.end_km !== null && !d.empty_count ? d.end_km : '';
  $('car-keep').checked = d.trips.some(t => t.km) && d.empty_count > 0;
  $('car-title').textContent = `${Number(m)}월 운행 내역`;
  $('car-sub').innerHTML = (d.trips.length ? '칸을 고치면 바로 저장됩니다 · 출발·도착 km 는 거리를 이어 붙여 자동으로 계산됩니다' : '')
    + (d.has_template ? '' : ' <span class="doc-warn">양식 파일이 서버에 없어 엑셀을 내려받을 수 없습니다</span>');
  $('car-list').innerHTML = !d.trips.length ? `<div class="empty doc-empty">${Number(m)}월 운행 내역이 없습니다.<br><b>일정에서 가져오기</b> 또는 <b>+ 운행 추가</b>를 눌러 주세요.</div>`
    : `<table class="wr-tbl doc-tbl car-tbl"><colgroup><col style="width:150px"><col style="width:90px"><col style="width:12%"><col style="width:120px"><col><col style="width:100px"><col style="width:120px"><col style="width:16%"><col style="width:56px"></colgroup>
      <thead><tr><th>일자</th><th>성명</th><th>출발지명</th><th class="r">출발시 주행km</th><th>운행목적(거래처명)</th><th class="r">거리 km</th><th class="r">도착시 주행km</th><th>비고</th><th></th></tr></thead><tbody>${d.trips.map(t => `
      <tr data-id="${t.id}">
        <td><input type="date" value="${esc(t.trip_date)}" onchange="carEdit('${t.id}', 'trip_date', this.value)"></td>
        <td><input type="text" value="${esc(t.driver || d.name)}"${t.driver && t.driver !== d.name ? ' class="car-diff"' : ''} title="이 줄만 다른 사람이 운전했으면 고칩니다 (비우면 기본 성명)" onchange="carEdit('${t.id}', 'driver', this.value.trim() === _carData.name ? '' : this.value)"></td>
        <td><input type="text" value="${esc(t.start_place)}" onchange="carEdit('${t.id}', 'start_place', this.value)"></td>
        <td class="r car-ro">${_carKm(t.start_km)}</td>
        <td><input type="text" value="${esc(t.purpose)}" onchange="carEdit('${t.id}', 'purpose', this.value)"${t.from_schedule ? ' title="일정에서 가져온 운행"' : ''}></td>
        <td><input type="number" class="r${t.km ? '' : ' car-miss'}" min="0" value="${t.km || ''}" placeholder="-" onchange="carEdit('${t.id}', 'km', this.value)"></td>
        <td class="r car-ro">${_carKm(t.end_km)}</td>
        <td><input type="text" value="${esc(t.note)}" onchange="carEdit('${t.id}', 'note', this.value)"></td>
        <td class="c"><button class="icon-btn del" title="이 운행 삭제" onclick="carDelete('${t.id}')">${ICO_DEL}</button></td>
      </tr>`).join('')}</tbody></table>`;
}
async function carSaveProfile(){
  try { await _apiSend('PUT', `${_carBase()}/profile`, {car_model: $('car-model').value, car_no: $('car-no').value, start_place: $('car-place').value || '회사',
      driver_name: $('car-driver').value.trim() === (_carData && _carData.login_name) ? '' : $('car-driver').value, biz_no: $('car-biz').value}); toast('기본 정보를 저장했습니다 (다음부터 그대로 씁니다)'); }
  catch(e) { toast('저장 실패: ' + e.message); }
  renderCarLog();
}
async function carEdit(id, field, value){
  const body = {[field]: field === 'km' ? (Number(value) || 0) : value};
  try { await _apiSend('PATCH', `${_carBase()}/trips/${id}`, body); }
  catch(e) { toast('저장 실패: ' + e.message); }
  if(field === 'trip_date' && value) _carYM = value.slice(0, 7);
  renderCarLog();
}
async function carAdd(){
  const today = _ymd(new Date());
  const last = _carData && _carData.trips.length ? _carData.trips[_carData.trips.length - 1].trip_date : '';
  const day = today.startsWith(_carYM) ? today : (last || `${_carYM}-01`);
  try { _carData = await _apiSend('POST', `${_carBase()}/trips`, {trip_date: day}); drawCarLog(); }
  catch(e) { toast('추가 실패: ' + e.message); }
}
async function carDelete(id){
  if(!confirm('이 운행 줄을 삭제하시겠습니까?')) return;
  try { await _apiSend('DELETE', `${_carBase()}/trips/${id}`); } catch(e) { toast('삭제 실패: ' + e.message); }
  renderCarLog();
}
async function carImport(){
  try { _carData = await _apiSend('POST', `${_carBase()}/import?month=${_carYM}`); }
  catch(e) { toast('가져오기 실패: ' + e.message); return; }
  toast(_carData.imported ? `일정에서 운행 ${_carData.imported}건을 가져왔습니다` : '새로 가져올 일정이 없습니다');
  _carData.imported = 0; drawCarLog();
}
async function carDistribute(){
  const s = $('car-start').value, e = $('car-end').value;
  if(s === '' || e === ''){ toast('첫 출발 때 km 와 마지막 도착 때 km 를 넣어주세요'); return; }
  try {
    _carData = await _apiSend('POST', `${_carBase()}/distribute`, {month: _carYM, start_km: Number(s), end_km: Number(e), keep_filled: $('car-keep').checked});
    toast(_carData.used_history ? '거래처별 평소 거리 비율로 나눠 채웠습니다' : '참고할 예전 기록이 없어 똑같이 나눴습니다. 거리를 고쳐 두면 다음 달부터 그 비율을 씁니다');
    drawCarLog();
  } catch(err) { toast('자동 계산 실패: ' + err.message); }
}
function carDownload(){
  if(!_carData || !_carData.trips.length){ toast('운행 내역이 없습니다'); return; }
  if(!_carData.profile.car_model || !_carData.profile.car_no){ toast('차종과 차량번호를 먼저 넣어주세요'); return; }
  if(_carData.empty_count && !confirm(`거리를 넣지 않은 운행이 ${_carData.empty_count}건 있습니다. 그 줄은 km 가 빈 채로 내려받습니다. 계속할까요?`)) return;
  location.href = `${_carBase()}/download?month=${_carYM}`;
}

// ── 법인차량 점검 품의서: 정비 내용 입력 → 정비 이력에 기록 → 목록에서 품의서(엑셀) 내려받기 (routers/carrepair.py) ─────────
let _crYear = String(new Date().getFullYear()), _crData = null;
const _crBase = () => `/api/engineers/${ENG_ID}/carrepairs`;
const _won = n => Number(n || 0).toLocaleString('ko-KR');
function crMove(d){ _crYear = String(Number(_crYear) + d); renderCarRepairs(); }

async function renderCarRepairs(){
  $('cr-year').textContent = `${_crYear}년`;
  try { _crData = await _apiSend('GET', `${_crBase()}?year=${_crYear}`); }
  catch(e) { $('cr-list').innerHTML = `<div class="empty" style="color:#dc2626">정비 이력을 불러오지 못했습니다 (${esc(e.message)})</div>`; return; }
  const d = _crData, last = d.records[0];
  const item = (label, val, sub, cls) => `<div class="wr-sum-i ${cls}"><span>${label}${sub ? `<em>${sub}</em>` : ''}</span><b>${val}</b></div>`;
  $('cr-summary').innerHTML = item('정비', `${d.count}건`, `${_crYear}년`, d.count ? '' : 'zero')
    + item('최근 정비', last ? esc(last.doc_date) : '-', last ? esc(last.vendor) : '', last ? 'sm' : 'zero')
    + item('최근 주행거리', last && last.odometer != null ? `${_won(last.odometer)} km` : '-', '', last && last.odometer != null ? 'sm' : 'zero')
    + item('정비 금액 합계', `${_won(d.total)}원`, '부가세 포함', 'total');
  $('cr-sub').innerHTML = (d.count ? `${d.count}건 · 작성일이 ${_crYear}년인 품의서` : '')
    + (d.has_template ? '' : ' <span class="doc-warn">품의서 양식 파일이 서버에 없어 문서를 내려받을 수 없습니다</span>');
  $('cr-list').innerHTML = !d.count ? `<div class="empty">${_crYear}년 정비 이력이 없습니다. <b>+ 품의서 작성</b>을 눌러 주세요.</div>`
    : `<table class="wr-tbl doc-tbl lv-tbl"><colgroup><col style="width:112px"><col style="width:120px"><col style="width:17%"><col><col style="width:110px"><col style="width:120px"><col style="width:200px"></colgroup>
      <thead><tr><th>작성일</th><th>차량번호</th><th>정비처</th><th>정비 내용</th><th>주행거리</th><th>금액(부가세 포함)</th><th>관리</th></tr></thead><tbody>${d.records.map(r => `
      <tr onclick="openEditCarRepair('${r.id}')" title="눌러서 수정">
        <td class="wr-date">${esc(r.doc_date)}</td>
        <td>${esc(r.car_no || '-')}</td>
        <td>${esc(r.vendor)}</td>
        <td class="lv-reason">${r.items.map(i => esc(i.name) + (i.qty !== 1 ? ` ×${i.qty}` : '')).join(', ')}</td>
        <td class="cr-amt">${r.odometer != null ? _won(r.odometer) + ' km' : '-'}</td>
        <td class="cr-amt"><b>${_won(r.total)}</b>원</td>
        <td class="doc-act" onclick="event.stopPropagation()"><button class="btn btn-sm sm-xls" title="이 내용이 채워진 품의서(엑셀) 내려받기" onclick="downloadCarRepairDoc('${r.id}')">품의서 받기</button><button class="icon-btn edit" title="수정" onclick="openEditCarRepair('${r.id}')">${ICO_EDIT}</button><button class="icon-btn del" title="삭제" onclick="deleteCarRepair('${r.id}')">${ICO_DEL}</button></td>
      </tr>`).join('')}</tbody></table>`;
}
function downloadCarRepairDoc(id){ location.href = `${_crBase()}/${id}/document`; }

// 품목 줄
function _crItemRow(it = {}){
  return `<tr><td class="c cr-no"></td>
    <td><input type="text" class="cr-name" value="${esc(it.name || '')}" placeholder="예: 엔진오일 교체"></td>
    <td><input type="number" class="cr-price" min="0" step="100" value="${it.price ?? ''}" oninput="crCalc()"></td>
    <td><input type="number" class="cr-qty" min="0" step="1" value="${it.qty ?? 1}" oninput="crCalc()"></td>
    <td class="cr-amt cr-line">0</td>
    <td class="c"><button class="icon-btn del" title="이 줄 삭제" onclick="crDelItem(this)">${ICO_DEL}</button></td></tr>`;
}
function crAddItem(it){
  const max = (_crData && _crData.max_items) || 6;
  if($('cr-items').children.length >= max){ toast(`품목은 양식에 ${max}줄까지 들어갑니다`); return; }
  $('cr-items').insertAdjacentHTML('beforeend', _crItemRow(it));
  crCalc();
}
function crDelItem(btn){
  btn.closest('tr').remove();
  if(!$('cr-items').children.length) crAddItem();
  crCalc();
}
function _crItems(){
  return [...$('cr-items').children].map(tr => ({ name: tr.querySelector('.cr-name').value.trim(),
    price: Number(tr.querySelector('.cr-price').value || 0), qty: Number(tr.querySelector('.cr-qty').value || 0) }));
}
function crCalc(){
  let sub = 0;
  [...$('cr-items').children].forEach((tr, n) => {
    const p = Number(tr.querySelector('.cr-price').value || 0), q = Number(tr.querySelector('.cr-qty').value || 0);
    tr.querySelector('.cr-no').textContent = n + 1;
    tr.querySelector('.cr-line').textContent = _won(p * q);
    sub += p * q;
  });
  $('cr-subtotal').textContent = _won(sub);
  $('cr-total').textContent = _won(Math.round(sub * 1.1)) + '원';
  $('cr-add-item').style.display = $('cr-items').children.length >= ((_crData && _crData.max_items) || 6) ? 'none' : '';
}
// 거래내역·특기사항 칸에 "비우면 이렇게 들어갑니다"를 보여 준다
function crAutoText(){
  const no = $('cr-carno').value.trim();
  $('cr-title').placeholder = no ? `법인차량(${no}) 정비` : '법인차량 정비';
  $('cr-note').placeholder = no ? `법인차량(${no}) 점검.정비` : '법인차량 점검.정비';
}
function _crOpen(r){
  const df = (_crData && _crData.defaults) || {}, p = (_crData && _crData.profile) || {};
  $('cr-modal-title').textContent = r ? '법인차량 점검 품의서 수정' : '법인차량 점검 품의서 작성';
  $('cr-id').value = r ? r.id : '';
  $('cr-date').value = r ? r.doc_date : _ymd(new Date());
  $('cr-carno').value = r ? r.car_no : (df.car_no || '');
  $('cr-odo').value = r && r.odometer != null ? r.odometer : '';
  $('cr-vendor').value = r ? r.vendor : (df.vendor || '');
  $('cr-title').value = r && r.title !== `법인차량(${r.car_no}) 정비` && r.title !== '법인차량 정비' ? r.title : '';   // 자동으로 들어간 값은 비워 두어 차량번호를 따라가게
  $('cr-note').value = r ? r.note : '';
  $('cr-items').innerHTML = (r && r.items.length ? r.items : [{}]).map(_crItemRow).join('');
  $('cr-modal-hint').innerHTML = `품의서의 담당 칸에는 <b>${esc([p.dept, p.position, p.name].filter(Boolean).join(' · ') || '(내 정보 없음)')}</b> 이(가) 들어갑니다. 바꾸려면 휴가원 탭의 <b>내 정보</b>에서 고칩니다.`
    + (_crData && !_crData.has_template ? ' <span class="doc-warn">양식 파일이 서버에 없어 저장만 됩니다</span>' : '');
  $('cr-save-dl').style.display = _crData && _crData.has_template ? '' : 'none';
  crAutoText(); crCalc();
  openModal('modal-car-repair');
}
function openAddCarRepair(){ _crOpen(null); }
function openEditCarRepair(id){ const r = _crData && _crData.records.find(x => x.id === id); if(r) _crOpen(r); }

async function saveCarRepair(download){
  const no = $('cr-carno').value.trim();
  const body = { doc_date: $('cr-date').value, car_no: no, title: $('cr-title').value.trim(), vendor: $('cr-vendor').value.trim(),
    odometer: $('cr-odo').value === '' ? null : Number($('cr-odo').value),
    note: $('cr-note').value.trim() || (no ? `법인차량(${no}) 점검.정비` : '법인차량 점검.정비'),
    items: _crItems().filter(i => i.name) };
  if(!body.doc_date){ toast('작성일을 입력해주세요'); return; }
  if(!body.vendor){ toast('정비처를 입력해주세요'); return; }
  if(!body.items.length){ toast('정비 품목을 하나 이상 입력해주세요'); return; }
  if(body.items.some(i => !(i.qty > 0))){ toast('수량을 확인해주세요'); return; }
  const id = $('cr-id').value;
  let r;
  try { r = await _apiSend(id ? 'PUT' : 'POST', `${_crBase()}${id ? '/' + id : ''}`, body); }
  catch(e) { toast('저장 실패: ' + e.message); return; }
  closeModal('modal-car-repair');
  _crYear = body.doc_date.slice(0, 4);
  await renderCarRepairs();
  toast(id ? '정비 이력을 수정했습니다' : '정비 이력에 기록했습니다');
  if(download) downloadCarRepairDoc(r.id);
}
async function deleteCarRepair(id){
  if(!confirm('이 정비 이력(품의서)을 삭제할까요?')) return;
  try { await api.del(`${_crBase()}/${id}`); } catch(e) { toast('삭제 실패'); }
  renderCarRepairs(); toast('삭제됨');
}

// ── 개인 경비 정산 내역서 (월 단위, routers/expenses.py): 칸을 고치면 바로 저장 → 엑셀 내려받기 ─────────
let _exYM = _ymd(new Date()).slice(0, 7), _exData = null;
const _exBase = () => `/api/engineers/${ENG_ID}/expenses`;
function exMove(delta){ const [y, m] = _exYM.split('-').map(Number); _exYM = _ymd(new Date(y, m - 1 + delta, 1)).slice(0, 7); renderExpenses(); }

async function renderExpenses(){
  try { _exData = await _apiSend('GET', `${_exBase()}?month=${_exYM}`); }
  catch(e) { $('ex-list').innerHTML = `<div class="empty" style="color:#dc2626">개인 경비를 불러오지 못했습니다 (${esc(e.message)})</div>`; return; }
  drawExpenses();
}
function drawExpenses(){
  const d = _exData, [y, m] = d.month.split('-');
  $('ex-month').textContent = `${y}년 ${Number(m)}월`;
  [['ex-title', d.title], ['ex-applicant', d.applicant], ['ex-card', d.card_no]].forEach(([id, v]) => { if(document.activeElement !== $(id)) $(id).value = v; });
  const item = (label, val, sub, cls) => `<div class="wr-sum-i ${cls}"><span>${label}${sub ? `<em>${sub}</em>` : ''}</span><b>${val}</b></div>`;
  $('ex-summary').innerHTML = item('지출', `${d.items.length}건`, `최대 ${d.max_rows}줄`, d.items.length ? '' : 'zero')
    + item('법인카드', `${_won(d.card_total)}원`, '', d.card_total ? 'sm' : 'zero sm')
    + item('현금(개인카드)', `${_won(d.cash_total)}원`, '', d.cash_total ? 'sm' : 'zero sm')
    + item('총계', `${_won(d.total)}원`, '', 'total');
  $('ex-box-title').textContent = `${Number(m)}월 지출 내역`;
  $('ex-sub').innerHTML = (d.items.length ? '칸을 고치면 바로 저장됩니다 · 날짜순으로 정렬됩니다' : '')
    + (d.has_template ? '' : ' <span class="doc-warn">양식 파일이 서버에 없어 엑셀을 내려받을 수 없습니다</span>');
  $('ex-list').innerHTML = !d.items.length ? `<div class="empty doc-empty">${Number(m)}월 지출 내역이 없습니다.<br><b>+ 지출 추가</b>를 눌러 주세요.</div>`
    : `<table class="wr-tbl doc-tbl car-tbl"><colgroup><col style="width:150px"><col style="width:22%"><col style="width:15%"><col style="width:120px"><col style="width:120px"><col><col style="width:50px"></colgroup>
      <thead><tr><th>날짜</th><th>거래처</th><th>지출내용</th><th class="r">법인카드</th><th class="r">현금(개인카드)</th><th>비고</th><th></th></tr></thead><tbody>${d.items.map(t => `
      <tr>
        <td><input type="date" value="${esc(t.spend_date)}" min="${d.month}-01" max="${d.month}-31" onchange="exEdit('${t.id}', 'spend_date', this.value)"></td>
        <td><input type="text" value="${esc(t.vendor)}" placeholder="가게 이름" onchange="exEdit('${t.id}', 'vendor', this.value)"></td>
        <td><input type="text" value="${esc(t.content)}" list="ex-contents" placeholder="식대 외 2명" onchange="exEdit('${t.id}', 'content', this.value)"></td>
        <td><input type="number" class="r" min="0" step="100" value="${t.card_amount || ''}" onchange="exEdit('${t.id}', 'card_amount', this.value)"></td>
        <td><input type="number" class="r" min="0" step="100" value="${t.cash_amount || ''}" onchange="exEdit('${t.id}', 'cash_amount', this.value)"></td>
        <td><input type="text" value="${esc(t.note)}" placeholder="작업 사이트 · 함께한 사람" onchange="exEdit('${t.id}', 'note', this.value)"></td>
        <td class="c"><button class="icon-btn del" title="이 줄 삭제" onclick="exDel('${t.id}')">${ICO_DEL}</button></td>
      </tr>`).join('')}</tbody>
      <tfoot><tr class="ex-foot"><td colspan="3" style="text-align:right">합계</td><td class="r">${_won(d.card_total)}</td><td class="r">${_won(d.cash_total)}</td><td colspan="2">총계 <b>${_won(d.total)}</b>원</td></tr></tfoot></table>`;
}
async function _exCall(method, url, body){
  try { _exData = await _apiSend(method, url, body); drawExpenses(); return true; }
  catch(e) { toast('저장 실패: ' + e.message); renderExpenses(); return false; }
}
function exSaveHeader(){
  _exCall('PUT', `${_exBase()}/header`, {month: _exYM, title: $('ex-title').value, applicant: $('ex-applicant').value, card_no: $('ex-card').value})
    .then(ok => ok && toast('저장됨'));
}
async function exAdd(){
  if(await _exCall('POST', `${_exBase()}/items`, {month: _exYM})){
    const rows = $('ex-list').querySelectorAll('tbody tr');
    const last = [...rows].find(tr => !tr.querySelector('input[type=text]').value) || rows[rows.length - 1];
    if(last) last.querySelector('input[type=text]').focus();
  }
}
function exEdit(id, field, value){
  const v = (field === 'card_amount' || field === 'cash_amount') ? Math.max(0, Math.round(Number(value) || 0)) : value;
  _exCall('PATCH', `${_exBase()}/items/${id}`, {[field]: v});
}
function exDel(id){
  if(!confirm('이 지출 줄을 삭제할까요?')) return;
  _exCall('DELETE', `${_exBase()}/items/${id}`);
}
function exDownload(){
  if(_exData && !_exData.has_template){ toast('양식 파일이 서버에 없습니다'); return; }
  // 고치던 칸이 있으면 먼저 저장되도록 포커스를 뺀 뒤 내려받는다
  if(document.activeElement) document.activeElement.blur();
  setTimeout(() => { location.href = `${_exBase()}/download?month=${_exYM}`; }, 300);
}

// ── OS별 EOS 현황 (routers/eos.py) ─────────────────────────────
// 날짜 칸 값: "YYYY-MM-DD" / "Y"(종료, 날짜 모름) / "N"(미발표) / ""(해당 없음)
let _eos = null, _eosCat = '전체', _eosSt = '', _eosUpAll = false;
const EOS_ST = {
  end:   {t: '지원 종료',     cls: 'b-red',    tip: '보안 업데이트까지 끝난 버전'},
  ext:   {t: '연장 지원만',   cls: 'b-purple', tip: '일반 지원은 끝났고 유료 연장 지원 계약으로만 업데이트를 받는 버전'},
  soon:  {t: '종료 임박',     cls: 'b-amber',  tip: '1년 안에 지원(EOL)이 끝나는 버전'},
  maint: {t: '유지보수 단계', cls: 'b-blue',   tip: '일반 지원은 끝나고 보안·중요 업데이트만 나오는 버전'},
  ok:    {t: '지원 중',       cls: 'b-green',  tip: '일반 지원 중인 버전'},
};
const EOS_F = {eoas: '일반 지원 종료', eol: '지원 종료 (EOL)', eoes: '연장 지원 종료'};
const _eosIsDate = v => /^\d{4}-\d{2}-\d{2}$/.test(v || '');
function _eosDays(d){ return Math.round((new Date(d + 'T00:00:00') - new Date(_ymd(new Date()) + 'T00:00:00')) / 86400000); }
function _eosSpan(days){
  const m = Math.round(days / 30.44);
  if(m < 1) return `${days}일`;
  const y = Math.floor(m / 12), mo = m % 12;
  return y ? `${y}년${mo ? ' ' + mo + '개월' : ''}` : `${mo}개월`;
}
function eosStatus(r){
  const today = _ymd(new Date());
  const ended = r.eol === 'Y' || (_eosIsDate(r.eol) && r.eol < today);
  if(ended) return _eosIsDate(r.eoes) && r.eoes >= today ? 'ext' : 'end';
  if(_eosIsDate(r.eol) && _eosDays(r.eol) <= 365) return 'soon';
  if(r.eoas === 'Y' || (_eosIsDate(r.eoas) && r.eoas < today)) return 'maint';
  return 'ok';
}
function _eosLeft(r){
  if(r.eol === 'N') return '<span class="eos-muted">미발표</span>';
  if(r.eol === 'Y') return '<span class="eos-muted">종료</span>';
  if(!_eosIsDate(r.eol)) return '<span class="eos-muted">-</span>';
  const d = _eosDays(r.eol);
  if(d < 0) return `<span class="eos-muted">${_eosSpan(-d)} 전 종료</span>`;
  return d <= 90 ? `<b class="eos-dday">D-${d}</b>` : _eosSpan(d);
}
function _eosRecent(at){ return at && _eosDays(at) >= -30; }
function _eosDate(r, f){
  const v = r[f] || '', ch = (r.changes || {})[f];
  const today = _ymd(new Date());
  let html = v === '' ? '<span class="eos-muted">-</span>' : v === 'N' ? '<span class="eos-muted">미발표</span>'
           : v === 'Y' ? '<span class="eos-muted">종료</span>' : `<span class="${v < today ? 'eos-past' : ''}">${esc(v)}</span>`;
  if(ch && _eosRecent(ch.at)) html += ` <span class="eos-chg" title="${esc(ch.at)} 변경 · 이전 값: ${esc(ch.old)}">변경</span>`;
  return html;
}
function _eosLink(u){ return /^https:\/\//.test(u || '') ? u : ''; }
async function renderEos(){
  try { _eos = await _apiSend('GET', '/api/eos'); }
  catch(e){ $('eos-list').innerHTML = `<div class="empty" style="color:#dc2626">${esc(e.message)}</div>`; return; }
  $('eos-tabs').innerHTML = ['전체', ..._eos.categories].map(c =>
    `<button class="svh-tab${c === _eosCat ? ' active' : ''}" onclick="eosCat('${c}')">${c}</button>`).join('');
  drawEos();
}
function eosCat(c){ _eosCat = c; _eosSt = ''; renderEos(); }
function eosSt(k){ _eosSt = _eosSt === k ? '' : k; drawEos(); }
function eosUpToggle(){ _eosUpAll = !_eosUpAll; drawEos(); }
async function eosRefresh(btn){
  btn.disabled = true; btn.textContent = '갱신 중…';
  try {
    const r = await _apiSend('POST', '/api/eos/refresh');
    toast(r.failed.length ? `${r.ok}개 제품 갱신 · 실패: ${r.failed.join(', ')}` : `${r.ok}개 제품을 모두 갱신했습니다`);
  } catch(e){ toast(e.message); }
  renderEos();
}
function drawEos(){
  const d = _eos; if(!d) return;
  const today = _ymd(new Date());
  const q = ($('eos-q').value || '').trim().toLowerCase();
  const scope = $('eos-scope').value;
  const prods = d.products.filter(p => _eosCat === '전체' || p.category === _eosCat);
  const failed = d.products.filter(p => p.error);
  $('eos-info').innerHTML = `
    <div class="eos-info-t">
      <b>제조사 공식 지원 종료일</b> · 매일 1회 자동 갱신 ·
      마지막 갱신 <b>${esc(d.last_refresh ? d.last_refresh.slice(0, 16) : '없음')}</b>
      ${failed.length ? `<span class="eos-err" title="${esc(failed.map(p => p.label + ': ' + p.error).join('\n'))}">갱신 실패 ${failed.length}개 제품 — 마지막으로 받은 값을 표시 중</span>` : ''}
      <div class="eos-info-s">자료: endoflife.date 오픈 데이터(제조사 발표 기준) · Microsoft 수명 주기 페이지(Hyper-V) · IBM FLRT(HMC·PowerVM VIOS) · IBM 수명 주기 페이지(PowerVC) · HPE 발표(HP-UX, 수동). 제품마다 <b>공식 정책 ↗</b> 링크로 원문을 확인할 수 있습니다.</div>
    </div>
    <button class="btn" onclick="eosRefresh(this)"${d.refreshing ? ' disabled' : ''}>${d.refreshing ? '갱신 중…' : '지금 갱신'}</button>`;
  if(!d.products.length){
    $('eos-sum').innerHTML = ''; $('eos-up').innerHTML = '';
    $('eos-list').innerHTML = '<div class="empty doc-empty">아직 받은 정보가 없습니다.<br><b>지금 갱신</b>을 누르면 바로 받아 옵니다.</div>';
    return;
  }
  // 검색 + 표시 범위 (상태 필터 전)
  const base = [];
  prods.forEach(p => p.releases.forEach(r => {
    const st = eosStatus(r);
    if(q && ![p.label, p.key, r.label, r.cycle, r.latest].some(v => (v || '').toLowerCase().includes(q))
         && !(p.label + ' ' + r.cycle).toLowerCase().includes(q)) return;
    if(scope === 'active' && st === 'end') return;
    if(scope === 'recent' && st === 'end'){
      const last = [r.eol, r.eoes].filter(_eosIsDate).sort().pop();
      if(!last || _eosDays(last) < -365 * 3) return;
    }
    base.push({p, r, st});
  }));
  const cnt = k => base.filter(x => x.st === k).length;
  $('eos-sum').innerHTML = ['end', 'ext', 'soon', 'maint', 'ok'].map(k => {
    const n = cnt(k);
    return `<div class="wr-sum-i st-f${n ? '' : ' zero'}${_eosSt === k ? ' on' : ''}${k === 'end' ? ' red' : k === 'soon' ? ' amber' : ''}"
      title="${EOS_ST[k].tip} — 누르면 이 상태만 봅니다" onclick="${n || _eosSt === k ? `eosSt('${k}')` : ''}"><span>${EOS_ST[k].t}</span><b>${n}</b></div>`;
  }).join('');
  // 앞으로 12개월 안의 지원 종료 (분류만 반영)
  const ev = [];
  prods.forEach(p => p.releases.forEach(r => ['eoas', 'eol', 'eoes'].forEach(f => {
    const v = r[f];
    if(!_eosIsDate(v) || v < today || _eosDays(v) > 365) return;
    if(f === 'eoas' && v === r.eol) return;            // 일반·EOL 이 같은 날이면 EOL 만
    ev.push({v, f, p, r});
  })));
  ev.sort((a, b) => a.v.localeCompare(b.v) || a.p.label.localeCompare(b.p.label));
  const evShow = _eosUpAll ? ev : ev.slice(0, 6);
  $('eos-up').innerHTML = `
    <div class="eos-up-h">앞으로 12개월 안에 끝나는 지원 <span>${ev.length}건</span>
      ${ev.length > 6 ? `<button class="eos-more" onclick="eosUpToggle()">${_eosUpAll ? '접기' : `모두 보기 (${ev.length})`}</button>` : ''}</div>
    ${ev.length ? `<table class="lab-tbl eos-up-tbl"><colgroup><col style="width:110px"><col style="width:80px"><col style="width:26%"><col><col style="width:150px"></colgroup>
      <thead><tr><th>날짜</th><th>남은 날</th><th>제품</th><th>버전</th><th>구분</th></tr></thead><tbody>
      ${evShow.map(e => { const n = _eosDays(e.v); return `<tr>
        <td class="mono">${esc(e.v)}</td><td class="${n <= 90 ? 'eos-dday' : ''}">D-${n}</td>
        <td>${esc(e.p.label)}</td><td>${esc(e.r.label)}</td>
        <td><span class="badge ${e.f === 'eol' ? 'b-red' : e.f === 'eoes' ? 'b-purple' : 'b-blue'}">${EOS_F[e.f]}</span></td></tr>`; }).join('')}
      </tbody></table>` : '<div class="eos-up-none">12개월 안에 지원이 끝나는 버전이 없습니다</div>'}`;
  // 제품별 표
  const rows = _eosSt ? base.filter(x => x.st === _eosSt) : base;
  const byP = new Map();
  rows.forEach(x => { if(!byP.has(x.p)) byP.set(x.p, []); byP.get(x.p).push(x); });
  if(!byP.size){ $('eos-list').innerHTML = '<div class="empty doc-empty">조건에 맞는 버전이 없습니다</div>'; return; }
  const srcTxt = p => p.source === 'manual' ? '수동 입력 · 자동 갱신 안 됨'
    : `${({microsoft: 'Microsoft 공식 페이지', flrt: 'IBM FLRT', ibm: 'IBM 공식 페이지'})[p.source] || 'endoflife.date'} · ${esc((p.fetched_at || '').slice(5, 16))} 갱신`;
  $('eos-list').innerHTML = [...byP.entries()].map(([p, list]) => {
    const t = p.terms || {}, link = _eosLink(p.policy_link);
    const terms = ['eoas', 'eol', 'eoes'].filter(f => t[f]).map(f => `${EOS_F[f]} = ${esc(t[f])}`).join(' · ');
    return `<div class="eos-prod">
      <div class="eos-ph">
        <span class="eos-pn">${esc(p.label)}</span><span class="badge b-gray">${esc(p.category)}</span>
        <span class="eos-cnt">${list.length} / ${p.releases.length}개 버전</span>
        <span style="flex:1"></span>
        ${p.error ? `<span class="eos-err" title="${esc(p.error)}">갱신 실패 — 이전 값</span>` : ''}
        <span class="eos-src">${srcTxt(p)}</span>
        ${link ? `<a class="eos-link" href="${esc(link)}" target="_blank" rel="noopener noreferrer">공식 정책 ↗</a>` : ''}
      </div>
      <div class="eos-tw"><table class="lab-tbl eos-tbl">
        <colgroup><col><col style="width:104px"><col style="width:150px"><col style="width:132px"><col style="width:132px"><col style="width:132px"><col style="width:120px"><col style="width:112px"></colgroup>
        <thead><tr><th>버전</th><th>출시일</th><th>최신 릴리스</th><th>${EOS_F.eoas}</th><th class="eos-key">${EOS_F.eol}</th><th>${EOS_F.eoes}</th><th>남은 기간 (EOL)</th><th>상태</th></tr></thead>
        <tbody>${list.map(({r, st}) => { const ll = _eosLink(r.link); return `<tr class="eos-r-${st}">
          <td><span class="eos-ver">${esc(r.label)}</span>${r.lts && !/LTS/i.test(r.label) ? ' <span class="badge b-gray">LTS</span>' : ''}${_eosRecent(r.added_at) ? ' <span class="eos-new">신규</span>' : ''}
            ${r.note ? `<div class="eos-note">${esc(r.note)}</div>` : ''}</td>
          <td class="mono">${esc(r.release_date) || '<span class="eos-muted">-</span>'}</td>
          <td class="mono">${r.latest ? (ll ? `<a href="${esc(ll)}" target="_blank" rel="noopener noreferrer">${esc(r.latest)}</a>` : esc(r.latest)) : '<span class="eos-muted">-</span>'}</td>
          <td class="mono">${_eosDate(r, 'eoas')}</td>
          <td class="mono eos-key">${_eosDate(r, 'eol')}</td>
          <td class="mono">${_eosDate(r, 'eoes')}</td>
          <td>${_eosLeft(r)}</td>
          <td><span class="badge ${EOS_ST[st].cls}" title="${EOS_ST[st].tip}">${EOS_ST[st].t}</span></td>
        </tr>`; }).join('')}</tbody></table></div>
      ${terms || p.note ? `<div class="eos-legend">${terms ? '제조사 용어: ' + terms : ''}${terms && p.note ? '<br>' : ''}${esc(p.note)}</div>` : ''}
    </div>`;
  }).join('');
}


// ── 라이선스 정책 (지식 창고) — routers/licenses.py ──────────────
let _lic = null, _licCat = 'basic', _licEditKey = '';
const _licMdInline = t => esc(t || '').replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
const _licTime = t => t ? `${+t.slice(5,7)}/${+t.slice(8,10)} ${t.slice(11,16)}` : '';
async function renderLicenses(){
  try { _lic = await _apiSend('GET', '/api/licenses'); }
  catch(e){ $('lic-list').innerHTML = `<div class="empty" style="color:var(--red-600)">${esc(e.message)}</div>`; return; }
  if(!_lic.categories.some(c => c.key === _licCat)) _licCat = _lic.categories[0].key;
  $('lic-tabs').innerHTML = _lic.categories.map(c => {
    const n = _lic.items.filter(i => i.category === c.key && i.changed).length;
    return `<button class="svh-tab${c.key === _licCat ? ' active' : ''}" onclick="licCat('${c.key}')">${esc(c.label)}${n ? ` <span class="lic-tabdot" title="변경 감지 ${n}">${n}</span>` : ''}</button>`;
  }).join('');
  const watched = _lic.items.flatMap(i => i.sources).filter(s => s.state).length;
  const changed = _lic.items.filter(i => i.changed);
  $('lic-info').innerHTML = `<div class="eos-info-t">제조사 공식 문서를 기준으로 <b>세는 방법과 예시</b>를 쉽게 정리했습니다 (마지막 검토 ${esc(_lic.reviewed)}).
      가격·세부 조건은 계약·리셀러·시점마다 달라 <b>견적 전에 꼭 확인</b>하세요.<br>
      <span class="eos-info-s">매일 한 번 근거 페이지 ${watched}곳을 읽어 내용이 바뀌면 <b style="color:var(--amber-700)">변경 감지</b>로 표시합니다
      (설명 글은 자동으로 고치지 않음) · 마지막 확인 ${_lic.last_check ? esc(_licTime(_lic.last_check)) : '아직 없음'}
      ${changed.length ? ` · <b style="color:var(--amber-700)">확인 안 한 변경 ${changed.length}개 항목</b>` : ''}</span></div>
    <button class="btn btn-sm" onclick="licCheck(this)" ${_lic.checking ? 'disabled' : ''}>${_lic.checking ? '확인 중…' : '지금 확인'}</button>`;
  drawLicenses();
}
function licCat(k){ _licCat = k; renderLicenses(); }
function _licSrc(s){
  const link = `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.label)} ↗</a>`;
  const st = s.state;
  let tag;
  if(!st) tag = '<span class="lic-st muted">링크만 (자동 확인 안 함)</span>';
  else if(!st.acked) tag = `<span class="lic-st chg">변경 감지 ${esc(_licTime(st.changed_at))}</span>
      <button class="btn btn-sm" onclick="licDiff('${st.id}')">바뀐 부분</button><button class="btn btn-sm" onclick="licAck('${st.id}')">확인함</button>`;
  else if(st.error && !st.ok_at) tag = `<span class="lic-st muted" title="${esc(st.error)}">자동 확인 불가 · ${esc(st.error)}</span>`;
  else if(!st.checked_at) tag = '<span class="lic-st muted">확인 대기</span>';
  else tag = `<span class="lic-st ok" title="마지막 성공 ${esc(st.ok_at)}">✓ ${esc(_licTime(st.ok_at))}</span>`
      + (st.error ? `<span class="lic-st muted" title="${esc(st.error)}">· 최근 시도 실패</span>` : '')
      + (st.changed_at ? `<span class="lic-st muted">· ${esc(st.changed_at.slice(0,10))} 변경 확인${st.acked_by ? '(' + esc(st.acked_by) + ')' : ''}</span>` : '');
  return `<li>${link} ${tag}</li>`;
}
function drawLicenses(){
  const cat = _lic.categories.find(c => c.key === _licCat);
  const items = _lic.items.filter(i => i.category === _licCat);
  $('lic-list').innerHTML = `${cat.intro ? `<div class="lic-intro">${_licMdInline(cat.intro)}</div>` : ''}`
    + items.map((it, n) => `<details class="lic-card${it.changed ? ' changed' : ''}"${items.length === 1 || it.changed ? ' open' : ''}>
      <summary class="lic-head">
        <div class="lic-title"><b>${esc(it.name)}</b>${it.vendor ? `<span class="lic-vendor">${esc(it.vendor)}</span>` : ''}
          ${it.changed ? '<span class="badge b-amber">근거 변경 감지</span>' : ''}
          ${it.edited ? `<span class="badge b-gray" title="${esc(it.updated_at)} ${esc(it.updated_by)}">화면에서 수정됨</span>` : ''}
          <span class="lic-toggle"></span></div>
        <div class="lic-sum">${_licMdInline(it.summary)}</div>
      </summary>
      <div class="tn-body lic-body" data-lic="${esc(it.key)}"></div>
      <div class="lic-foot">
        <div class="lic-srcs">${it.sources.length ? `<div class="lic-src-h">근거 (공식 문서)</div><ul class="lic-src">${it.sources.map(_licSrc).join('')}</ul>` : '<div class="lic-src-h">근거: 제조사 공식 자료를 서버에서 읽을 수 없어 자동 확인 대상이 아닙니다</div>'}</div>
        ${IS_ADMIN ? `<button class="btn btn-sm lic-edit" onclick="licEdit('${esc(it.key)}')">설명 고치기</button>` : ''}
      </div>
    </details>`).join('');
  items.forEach(it => _tnRender(document.querySelector(`.lic-body[data-lic="${it.key}"]`), it.body));
}
async function licCheck(btn){
  btn.disabled = true; btn.textContent = '확인 중…';
  try {
    const r = await _apiSend('POST', '/api/licenses/check');
    toast(`근거 페이지 ${r.ok}곳 확인${r.changed ? ` · 바뀐 곳 ${r.changed}` : ' · 바뀐 곳 없음'}${r.failed ? ` · 읽기 실패 ${r.failed}` : ''}`);
  } catch(e){ toast(e.message); }
  renderLicenses();
}
async function licDiff(id){
  let d;
  try { d = await _apiSend('GET', `/api/licenses/watch/${id}/diff`); } catch(e){ toast(e.message); return; }
  $('ld-title').textContent = `바뀐 부분 — ${d.label}`;
  const list = (arr, cls) => arr.length ? arr.map(l => `<div class="ld-line ${cls}">${esc(l)}</div>`).join('') : '<div class="ld-none">없음</div>';
  $('ld-body').innerHTML = `<div class="cp-note" style="margin:0 0 10px">${esc(d.changed_at)} 에 감지 ·
      <a href="${esc(d.url)}" target="_blank" rel="noopener">원문 열기 ↗</a> — 메뉴·광고 문구만 바뀐 경우도 있으니, 라이선스 내용이 실제로 바뀌었는지 보고 '확인함'을 누르세요.
      설명 글을 고쳐야 하면 관리자가 '설명 고치기'로 고칩니다.</div>`
    + (d.pdf ? '<div class="ld-none">PDF 파일이 바뀌었습니다. 줄 단위 비교는 할 수 없으니 원문을 열어 확인하세요.</div>'
      : `<div class="ld-cols"><div><div class="ld-h del">없어진 줄</div>${list(d.removed, 'del')}</div>
          <div><div class="ld-h add">새로 생긴 줄</div>${list(d.added, 'add')}</div></div>
         ${d.more ? '<div class="ld-none">너무 많아 앞의 120줄만 보여 줍니다.</div>' : ''}`);
  $('ld-ack').onclick = async () => { closeModal('modal-lic-diff'); await licAck(id); };
  openModal('modal-lic-diff');
}
async function licAck(id){
  try { await _apiSend('POST', `/api/licenses/watch/${id}/ack`); toast('확인함으로 표시했습니다'); }
  catch(e){ toast(e.message); }
  renderLicenses();
}
function licEdit(key){
  const it = _lic.items.find(i => i.key === key); if(!it) return;
  _licEditKey = key;
  $('le-title').textContent = `설명 고치기 — ${it.name}`;
  $('le-sum').value = it.summary; $('le-body').value = it.body;
  $('le-reset').style.display = it.edited ? '' : 'none';
  openModal('modal-lic-edit');
}
async function licSave(){
  try {
    await _apiSend('PUT', `/api/licenses/items/${_licEditKey}`, {summary: $('le-sum').value, body: $('le-body').value});
    closeModal('modal-lic-edit'); toast('저장했습니다'); renderLicenses();
  } catch(e){ toast(e.message); }
}
async function licReset(){
  if(!confirm('화면에서 고친 내용을 버리고 기본 내용으로 되돌릴까요?')) return;
  try {
    await _apiSend('POST', `/api/licenses/items/${_licEditKey}/reset`);
    closeModal('modal-lic-edit'); toast('기본 내용으로 되돌렸습니다'); renderLicenses();
  } catch(e){ toast(e.message); }
}


// ── 프로젝트 장비 · 작업 기록 (상세 창 탭) ─────────────────
let _pjDevs = [], _pjLogs = [], _pjSiteDevs = [];
async function loadPjDevs(){
  const pid = _currentProjectId;
  try { const r = await _apiSend('GET', `${_projBase()}/${pid}/devices`); if(pid !== _currentProjectId) return; _pjDevs = r; }
  catch(e){ $('pj-dev-list').innerHTML = `<div class="empty">장비를 불러오지 못했습니다: ${esc(e.message)}</div>`; return; }
  drawPjDevs();
}
function drawPjDevs(){
  const p = _curProj(); if(!p) return;
  const unreg = _pjDevs.filter(d => !d.device_id).length;
  $('pj-dev-cnt').textContent = _pjDevs.length || '';
  $('pj-dev-hint').innerHTML = `장비 <b>${_pjDevs.length}</b>대${_pjDevs.length ? ` · 사이트 장비 미등록 <b>${unreg}</b>대` : ''}${p.site_id ? '' : ' · <span class="pjo-none">사이트가 연결되지 않음</span>'}`;
  $('pj-dev-reg').disabled = !p.site_id || !unreg;
  $('pj-dev-reg').title = !p.site_id ? '사이트가 연결되지 않아 등록할 수 없습니다 (프로젝트 수정 → 사이트)'
    : '미등록 장비를 사이트 장비 리스트에 넣습니다 — 같은 S/N(없으면 같은 이름) 장비는 연결하고, 없으면 새로 등록. 장비 이력에 이 프로젝트가 남습니다';
  if(!_pjDevs.length){ $('pj-dev-list').innerHTML = _pjEmpty('등록된 장비가 없습니다. 오른쪽 위 \'+ 장비 추가\'를 누르세요.'); return; }
  $('pj-dev-list').innerHTML = `<div class="cl-panel pj-panel"><table class="cl-table pj-dev-tbl">
    <thead><tr><th>장비명</th><th style="width:80px">유형</th><th style="width:16%">모델</th><th style="width:13%">S/N</th><th style="width:13%">OS</th><th style="width:100px">워런티</th><th style="width:150px">사이트 장비</th><th class="c" style="width:90px">관리</th></tr></thead>
    <tbody>${_pjDevs.length ? _pjDevs.map(d => `<tr onclick="openPjDev('${d.id}')" class="clickable">
      <td><b>${esc(d.name)}</b>${d.memo ? `<div class="pj-desc" title="${esc(d.memo)}">${esc(_tnPreview(d.memo))}</div>` : ''}</td>
      <td>${esc(d.dev_type)}</td><td>${esc(d.model || '-')}</td><td class="pj-period">${esc(d.serial_no || '-')}</td><td>${esc(d.os || '-')}</td>
      <td class="pj-period">${esc(d.warranty || '-')}</td>
      <td onclick="event.stopPropagation()">${d.device_id ? `<button class="pj-doc ok pj-link" title="사이트 장비 이력 보기" onclick="openDeviceHistory('${d.device_id}','${p.site_id}')">✓ 등록됨 · 이력</button>` : '<span class="pj-doc">미등록</span>'}</td>
      ${_pjActs(`openPjDev('${d.id}')`, `deletePjDev('${d.id}')`, '프로젝트에서 빼기')}
    </tr>`).join('') : ''}</tbody></table></div>`;
}
async function openPjDev(id){
  const p = _curProj(); if(!p) return;
  const d = _pjDevs.find(x => x.id === id) || {};
  _pjSiteDevs = [];
  if(p.site_id){ try { _pjSiteDevs = await api.get(`/api/engineers/${ENG_ID}/sites/${p.site_id}/devices`); } catch(e){} }
  $('pd-link-row').style.display = p.site_id ? '' : 'none';
  $('pd-link').innerHTML = '<option value="">— 새 장비 (아직 사이트 장비 리스트에 없음) —</option>'
    + _pjSiteDevs.map(x => `<option value="${x.id}">${esc(x.name)}${x.serial_no ? ' · ' + esc(x.serial_no) : ''}${x.model ? ' · ' + esc(x.model) : ''}</option>`).join('');
  $('pd-title').textContent = id ? '장비 수정' : '장비 추가';
  $('pd-id').value = id || '';
  $('pd-link').value = d.device_id || '';
  $('pd-name').value = d.name || ''; $('pd-type').value = d.dev_type || '서버'; $('pd-model').value = d.model || '';
  $('pd-sn').value = d.serial_no || ''; $('pd-os').value = d.os || ''; $('pd-warranty').value = d.warranty || ''; $('pd-memo').value = d.memo || '';
  openModal('modal-pj-dev');
}
function pjDevLinkChanged(){
  const x = _pjSiteDevs.find(v => v.id === $('pd-link').value); if(!x) return;
  $('pd-name').value = x.name || ''; $('pd-type').value = DEV_TYPES.includes(x.dev_type) ? x.dev_type : '기타';
  $('pd-model').value = x.model || ''; $('pd-sn').value = x.serial_no || ''; $('pd-os').value = x.os || '';
  $('pd-warranty').value = /^\d{4}-\d{2}-\d{2}$/.test(x.warranty || '') ? x.warranty : '';
}
async function savePjDev(){
  const name = $('pd-name').value.trim();
  if(!name){ toast('장비명을 입력해주세요'); return; }
  const id = $('pd-id').value, base = `${_projBase()}/${_currentProjectId}/devices`;
  const body = {name, dev_type: $('pd-type').value, model: $('pd-model').value.trim(), serial_no: $('pd-sn').value.trim(),
                os: $('pd-os').value.trim(), warranty: $('pd-warranty').value, memo: $('pd-memo').value, device_id: $('pd-link').value};
  try { id ? await _apiSend('PATCH', `${base}/${id}`, body) : await _apiSend('POST', base, body); }
  catch(e){ toast('저장 실패: ' + e.message); return; }
  closeModal('modal-pj-dev'); toast(id ? '수정됨' : '추가됨');
  await loadPjDevs(); await _reloadProj();
}
async function deletePjDev(id){
  const d = _pjDevs.find(x => x.id === id);
  if(!confirm(`"${d ? d.name : '장비'}"을(를) 프로젝트에서 뺄까요?${d && d.device_id ? '\n사이트 장비 리스트에 등록된 장비는 그대로 남습니다.' : ''}`)) return;
  try { await _apiSend('DELETE', `${_projBase()}/${_currentProjectId}/devices/${id}`); } catch(e){ toast('삭제 실패: ' + e.message); return; }
  await loadPjDevs(); await _reloadProj(); toast('뺐습니다');
}
async function registerPjDevs(){
  const p = _curProj(); const n = _pjDevs.filter(d => !d.device_id).length;
  if(!p || !n || !confirm(`미등록 장비 ${n}대를 "${p.site_name}" 장비 리스트에 등록할까요?\n같은 S/N(S/N 이 없으면 같은 이름) 장비가 이미 있으면 새로 만들지 않고 연결합니다.`)) return;
  try {
    const r = await _apiSend('POST', `${_projBase()}/${_currentProjectId}/devices/register`);
    toast(`새로 등록 ${r.created}대 · 기존 장비와 연결 ${r.linked}대`);
  } catch(e){ toast(e.message); return; }
  await loadPjDevs(); await _reloadProj();
}

const PJ_LOG_CLS = {'회의':'b-blue', '협의':'b-purple', '이슈':'b-red', '결정':'b-green', '작업':'b-amber', '메모':'b-gray'};
async function loadPjLogs(){
  const pid = _currentProjectId;
  try {
    const logs = await _apiSend('GET', `${_projBase()}/${pid}/logs`);
    if(pid !== _currentProjectId) return;
    _pjLogs = logs;
  } catch(e){ $('pj-log-list').innerHTML = `<div class="empty">작업 기록을 불러오지 못했습니다: ${esc(e.message)}</div>`; return; }
  drawPjLogs();
}
function drawPjLogs(){
  $('pj-log-cnt').textContent = _pjLogs.length || '';
  $('pj-log-sum').innerHTML = `작업 기록 <b>${_pjLogs.length}</b>건`;
  $('pj-log-list').innerHTML = !_pjLogs.length ? _pjEmpty('작업 기록이 없습니다. 오른쪽 위 \'+ 기록 추가\'로 회의·협의 내용, 이슈, 결정 사항을 남겨 두세요.')
    : `<div class="cl-panel pj-panel"><table class="cl-table">
    <thead><tr><th style="width:130px">날짜</th><th style="width:80px" class="c">구분</th><th>내용</th><th class="c" style="width:90px">관리</th></tr></thead>
    <tbody>${_pjLogs.map(l => `<tr class="clickable" onclick="openPjLog('${l.id}')">
      <td class="pj-period">${esc(l.log_date)} (${_dowKo(l.log_date)})</td>
      <td class="c"><span class="badge ${PJ_LOG_CLS[l.kind] || 'b-gray'}">${esc(l.kind)}</span></td>
      <td class="pj-log-txt">${esc(l.content)}</td>
      ${_pjActs(`openPjLog('${l.id}')`, `deletePjLog('${l.id}')`)}
    </tr>`).join('')}</tbody></table></div>`;
}
function openPjLog(id){
  const l = id ? _pjLogs.find(x => x.id === id) : null;
  $('pl-title').textContent = l ? '작업 기록 수정' : '작업 기록 추가';
  $('pl-id').value = l ? l.id : '';
  $('pl-date').value = l ? l.log_date : _ymd(new Date());
  $('pl-kind').value = l ? l.kind : '메모';
  $('pl-content').value = l ? l.content : '';
  openModal('modal-pj-log');
  setTimeout(() => $('pl-content').focus(), 50);
}
async function savePjLog(){
  const content = $('pl-content').value.trim();
  if(!content){ toast('내용을 입력해주세요'); return; }
  const id = $('pl-id').value;
  const body = {log_date: $('pl-date').value || _ymd(new Date()), kind: $('pl-kind').value, content};
  const base = `${_projBase()}/${_currentProjectId}/logs`;
  try { id ? await _apiSend('PATCH', `${base}/${id}`, body) : await _apiSend('POST', base, body); }
  catch(e){ toast('저장 실패: ' + e.message); return; }
  closeModal('modal-pj-log');
  toast(id ? '수정됨' : '기록했습니다');
  await loadPjLogs(); await _reloadProj();
}
async function deletePjLog(id){
  if(!confirm('이 기록을 삭제할까요?')) return;
  try { await _apiSend('DELETE', `${_projBase()}/${_currentProjectId}/logs/${id}`); } catch(e){ toast('삭제 실패: ' + e.message); return; }
  await loadPjLogs(); await _reloadProj();
}
$('pl-content').addEventListener('keydown', e => { if(e.key === 'Enter' && (e.ctrlKey || e.metaKey)){ e.preventDefault(); savePjLog(); } });


// ── SAN Switch 설정 (장비별 버전: Brocade configupload / Cisco running-config) ──
const _devHasSan = d => d.dev_type === 'SAN Switch' || d.config_count > 0;
function devTypeChanged(pre){
  const on = $(pre + '-type').value === 'SAN Switch';
  $(pre + '-san-row').style.display = on ? '' : 'none';
  if(on && !$(pre + '-san-date').value) $(pre + '-san-date').value = _ymd(new Date());
}
const _sanPicked = pre => $(pre + '-san-file').files.length > 0;
async function _sanPost(devId, fd){
  const r = await fetch(`/api/engineers/${ENG_ID}/sites/${currentSiteId}/devices/${devId}/configs`, {method: 'POST', body: fd});
  let data = null; try { data = await r.json(); } catch(e){}
  if(!r.ok) throw new Error(data && typeof data.detail === 'string' ? data.detail : `서버 오류 (HTTP ${r.status})`);
  return data;
}
function _sanSend(devId, pre){
  const fd = new FormData();
  fd.append('file', $(pre + '-san-file').files[0]);
  fd.append('taken_date', $(pre + '-san-date').value || _ymd(new Date()));
  fd.append('memo', $(pre + '-san-memo').value.trim());
  return _sanPost(devId, fd);
}

let _sanDev = '', _sanVers = [], _sanSel = '', _sanTab = 'zones', _sanCache = {}, _sanFound = null, _sanDiffBase = '';
const SAN_VENDOR = {brocade: 'Brocade', cisco: 'Cisco MDS'};
async function openSanConfig(devId){
  _sanDev = devId; _sanSel = ''; _sanTab = 'zones'; _sanCache = {}; _sanFound = null; _sanDiffBase = '';
  const d = _siteDevs.find(x => x.id === devId) || {};
  $('san-title').textContent = `SAN 설정 - ${d.name || ''}`;
  $('san-sub').textContent = [d.model, 'Brocade: configupload 결과 파일 · Cisco MDS: copy running-config 로 받은 파일 (또는 출력 붙여넣기)'].filter(Boolean).join(' · ');
  $('san-file').value = ''; $('san-memo').value = ''; $('san-date').value = _ymd(new Date());
  $('san-paste').value = ''; $('san-paste').style.display = 'none'; $('san-q').value = '';
  $('san-vers').innerHTML = $('san-view').innerHTML = '<div class="empty">불러오는 중…</div>'; $('san-tabs').innerHTML = '';
  openModal('modal-san');
  await sanLoad();
}
async function sanLoad(selectId){
  let r;
  try { r = await _apiSend('GET', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/devices/${_sanDev}/configs`); }
  catch(e){ $('san-vers').innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  _sanVers = r.items;
  if(selectId) _sanSel = selectId;
  if(!_sanVers.some(v => v.id === _sanSel)) _sanSel = _sanVers[0] ? _sanVers[0].id : '';
  drawSanVers();
  await sanShow();
}
function drawSanVers(){
  $('san-vers').innerHTML = _sanVers.length ? _sanVers.map((v, i) => {
    const sm = v.summary || {};
    return `<div class="san-ver ${v.id === _sanSel ? 'on' : ''}" onclick="sanPick('${v.id}')">
      <div class="san-ver-top"><b>${esc(v.taken_date)}</b>${i === 0 ? '<span class="badge b-blue">최신</span>' : ''}<span style="flex:1"></span>
        <button class="icon-btn edit" title="날짜·메모 고치기" onclick="event.stopPropagation();sanEditVer('${v.id}')">${ICO_EDIT}</button>
        <button class="icon-btn del" title="이 버전 삭제" onclick="event.stopPropagation();sanDelVer('${v.id}')">${ICO_DEL}</button></div>
      ${v.memo ? `<div class="san-ver-memo">${esc(v.memo)}</div>` : ''}
      <div class="san-ver-meta">${esc(SAN_VENDOR[v.vendor] || '형식 모름')} · ${sm.ok ? `존 ${sm.zones}(활성 ${sm.active_zones}) · 별칭 ${sm.aliases}` : '존 정보 없음'}</div>
      <div class="san-ver-meta" title="${esc(v.filename)}">${esc(v.filename || '붙여넣기')} · ${(v.size / 1024).toFixed(1)}KB</div>
    </div>`; }).join('')
    : '<div class="empty" style="padding:18px 10px">저장된 설정이 없습니다.<br>위에서 파일을 골라 올리세요.</div>';
}
function sanPick(id){ _sanSel = id; _sanDiffBase = ''; if(_sanTab === 'found') _sanTab = 'zones'; drawSanVers(); sanShow(); }
function sanSetTab(t){ _sanTab = t; sanShow(); }
async function _sanGet(id, raw){
  const k = id + (raw ? ':raw' : '');
  if(!_sanCache[k]) _sanCache[k] = await _apiSend('GET', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/devices/${_sanDev}/configs/${id}${raw ? '?raw=1' : ''}`);
  return _sanCache[k];
}
async function sanShow(){
  const tabs = [['zones', '존'], ['aliases', '별칭'], ['restore', '복구 매뉴얼'], ['raw', '원문'], ['diff', '이전과 비교']];
  if(_sanFound) tabs.push(['found', `검색 결과 ${_sanFound.items.length}`]);
  $('san-tabs').innerHTML = tabs.map(([k, l]) => `<div class="tab ${k === _sanTab ? 'active' : ''}" onclick="sanSetTab('${k}')">${l}</div>`).join('');
  const el = $('san-view');
  if(_sanTab === 'found'){ drawSanFound(); return; }
  if(!_sanSel){ el.innerHTML = '<div class="empty">저장된 설정이 없습니다</div>'; return; }
  el.innerHTML = '<div class="empty">불러오는 중…</div>';
  const sel = _sanSel, tab = _sanTab;
  try {
    if(tab === 'diff'){ await drawSanDiff(); return; }
    if(tab === 'restore'){ await drawSanRestore(); return; }
    const c = await _sanGet(sel, tab === 'raw');
    if(sel !== _sanSel || tab !== _sanTab) return;
    if(tab === 'raw'){
      el.innerHTML = `<div class="san-rawbar"><span class="pj-hint">${esc(c.filename || '붙여넣기')} · ${c.text.split('\n').length}줄</span><span style="flex:1"></span>
        <a class="btn btn-sm" href="/api/engineers/${ENG_ID}/sites/${currentSiteId}/devices/${_sanDev}/configs/${sel}/download">파일 받기</a></div><pre class="san-raw">${esc(c.text)}</pre>`;
      return;
    }
    if(!c.ok){ el.innerHTML = '<div class="empty">존·별칭 정보를 찾지 못했습니다. 원문 탭에서 내용을 확인하세요.<br><span class="pj-hint">Brocade 는 configupload 파일의 [Zoning] 부분이나 cfgshow 출력, Cisco 는 running-config 의 zone / zoneset / device-alias 를 읽습니다.</span></div>'; return; }
    const wchip = w => `<span class="san-wwn">${esc(w)}</span>`;
    if(tab === 'zones'){
      el.innerHTML = `<div class="san-act">활성 ${c.vendor === 'cisco' ? 'zoneset' : 'cfg'}: ${c.active.length ? c.active.map(a => `<b>${esc(a)}</b>`).join(', ') : '<span class="pj-muted">없음</span>'}
          <span style="flex:1"></span><input type="search" class="san-filter" placeholder="이 표에서 찾기" oninput="sanFilter(this)"></div>
        <div class="cl-panel" style="margin-bottom:0"><table class="cl-table san-tbl"><thead><tr><th style="width:26%">존</th>${c.vendor === 'cisco' ? '<th style="width:60px">VSAN</th>' : ''}<th style="width:64px">활성</th><th>멤버 → WWN</th></tr></thead>
        <tbody>${c.zones.map(z => `<tr data-q="${esc((z.name + ' ' + z.members.map(m => m.name + ' ' + m.wwns.join(' ')).join(' ')).toLowerCase())}">
          <td><b>${esc(z.name)}</b>${z.cfgs.length ? `<div class="pj-desc">${esc(z.cfgs.join(', '))}</div>` : '<div class="pj-desc">어느 cfg 에도 없음</div>'}</td>
          ${c.vendor === 'cisco' ? `<td>${esc(z.vsan)}</td>` : ''}<td>${z.active ? '<span class="badge b-green">활성</span>' : '<span class="pj-muted">-</span>'}</td>
          <td>${z.members.map(m => `<div class="san-mem">${m.kind === 'wwn' ? wchip(m.name) : `<span class="san-mname">${esc(m.name)}</span> ${m.wwns.map(wchip).join(' ') || (m.kind === 'other' ? '<span class="pj-muted">(포트/기타)</span>' : '<span class="pj-muted">(WWN 없음)</span>')}`}</div>`).join('')}</td></tr>`).join('')}</tbody></table></div>`;
    } else {
      el.innerHTML = `<div class="san-act">별칭 ${c.aliases.length}개<span style="flex:1"></span><input type="search" class="san-filter" placeholder="이 표에서 찾기" oninput="sanFilter(this)"></div>
        <div class="cl-panel" style="margin-bottom:0"><table class="cl-table san-tbl"><thead><tr><th style="width:28%">별칭</th>${c.vendor === 'cisco' ? '<th style="width:60px">VSAN</th>' : ''}<th style="width:34%">WWN</th><th>들어간 존</th></tr></thead>
        <tbody>${c.aliases.map(a => `<tr data-q="${esc((a.name + ' ' + a.wwns.join(' ') + ' ' + a.zones.join(' ')).toLowerCase())}"><td><b>${esc(a.name)}</b></td>${c.vendor === 'cisco' ? `<td>${esc(a.vsan || '-')}</td>` : ''}
          <td>${a.wwns.map(wchip).join(' ') || '<span class="pj-muted">-</span>'}</td><td>${a.zones.length ? esc(a.zones.join(', ')) : '<span class="badge b-amber">존에 없음</span>'}</td></tr>`).join('')}</tbody></table></div>`;
    }
  } catch(e){ el.innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
}
// 복구 매뉴얼: 활성 cfg(zoneset) 에 든 존·별칭만으로 alias → zone → cfg → save/enable 명령 (단계별 복사)
let _sanPlan = null;
async function drawSanRestore(){
  const el = $('san-view'), sel = _sanSel;
  const k = sel + ':restore';
  if(!_sanCache[k]) _sanCache[k] = await _apiSend('GET', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/devices/${_sanDev}/configs/${sel}/restore`);
  if(sel !== _sanSel || _sanTab !== 'restore') return;
  const p = _sanPlan = _sanCache[k], u = p.used, sk = p.skipped, cisco = p.vendor === 'cisco';
  const cfgW = cisco ? 'zoneset' : 'cfg';
  const box = (b, i, idx) => `<div class="wr-box san-step">
      <div class="wr-box-head"><span>${idx}${esc(b.title)}</span><span class="wr-box-sub">${esc(b.desc || '')}</span>
        <button class="btn btn-sm" onclick="sanCopyStep(${i})">복사</button></div>
      <pre class="san-raw san-cmd">${esc(b.lines.join('\n'))}</pre></div>`;
  const skipN = sk.zones.length + sk.aliases.length + sk.cfgs.length;
  el.innerHTML = `<div class="san-act">기준: 활성 ${cfgW} ${u.cfgs.map(c => `<b>${esc(c)}</b>`).join(', ') || '<span class="pj-muted">없음</span>'}
      · 존 ${u.zones.length} · 별칭 ${u.aliases.length}${skipN ? ` · <span class="pj-muted">안 쓰는 것 ${skipN}개 제외</span>` : ''}
      <span style="flex:1"></span><button class="btn btn-sm" onclick="sanCopyStep(-1)" title="1단계부터 끝까지 (작업 전 확인 제외)">전체 복사</button>
      <a class="btn btn-sm" href="/api/engineers/${ENG_ID}/sites/${currentSiteId}/devices/${_sanDev}/configs/${sel}/restore?txt=1">텍스트로 받기</a></div>
    ${p.warnings.map(w => `<div class="san-warn"><span class="badge b-amber">주의</span> ${esc(w)}</div>`).join('')}
    <details class="san-opt"><summary>작업 전 확인 (선택)${cisco ? '' : ' — 기존 zoning 을 지우는 명령(cfgclear) 포함, 필요할 때만'}</summary>${box(p.pre, -2, '')}</details>
    ${p.steps.map((b, i) => box(b, i, `${i + 1}. `)).join('')}
    ${skipN ? `<details class="san-opt"><summary>제외한 것 — 활성 ${cfgW} 에서 쓰지 않는 ${cfgW} ${sk.cfgs.length} · 존 ${sk.zones.length} · 별칭 ${sk.aliases.length}</summary>
      <div class="san-skip">${[['cfgs', cfgW], ['zones', '존'], ['aliases', '별칭']].filter(([k2]) => sk[k2].length)
        .map(([k2, l]) => `<div><b>${l}</b> ${sk[k2].map(esc).join(', ')}</div>`).join('')}</div></details>` : ''}`;
}
function sanCopyStep(i){
  const p = _sanPlan; if(!p) return;
  const text = i === -1 ? p.steps.map(b => b.lines.join('\n')).join('\n') : (i === -2 ? p.pre : p.steps[i]).lines.join('\n');
  _labCopyText(text + '\n', i === -1 ? '복구 명령 전체를 복사했습니다' : `복사했습니다: ${(i === -2 ? p.pre : p.steps[i]).title}`);
}
function sanFilter(inp){
  const q = inp.value.trim().toLowerCase(), qh = q.replace(/[:\-\s]/g, '');
  inp.closest('.san-view').querySelectorAll('tbody tr').forEach(tr => {
    const t = tr.dataset.q || '';
    tr.style.display = !q || t.includes(q) || (qh.length >= 4 && t.replace(/:/g, '').includes(qh)) ? '' : 'none';
  });
}
async function drawSanDiff(){
  const el = $('san-view');
  const i = _sanVers.findIndex(v => v.id === _sanSel);
  const others = _sanVers.filter(v => v.id !== _sanSel);
  if(!others.length){ el.innerHTML = '<div class="empty">비교할 다른 버전이 없습니다</div>'; return; }
  if(!_sanDiffBase || _sanDiffBase === _sanSel) _sanDiffBase = (_sanVers[i + 1] || others[0]).id;
  const d = await _apiSend('GET', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/devices/${_sanDev}/configs/${_sanSel}/diff?base=${_sanDiffBase}`);
  if(_sanTab !== 'diff') return;
  const nm = x => esc(x.name) + (x.vsan ? ` <span class="pj-muted">VSAN ${esc(x.vsan)}</span>` : '');
  const sec = (title, g) => {
    const n = g.added.length + g.removed.length + g.changed.length;
    if(!n) return `<div class="san-dsec"><b>${title}</b> <span class="pj-muted">변경 없음</span></div>`;
    return `<div class="san-dsec"><b>${title}</b> <span class="pj-muted">추가 ${g.added.length} · 삭제 ${g.removed.length} · 변경 ${g.changed.length}</span>
      ${g.added.map(x => `<div class="san-d add">+ ${nm(x)} <span class="san-dm">${esc(x.members.join(', '))}</span></div>`).join('')}
      ${g.removed.map(x => `<div class="san-d rem">− ${nm(x)} <span class="san-dm">${esc(x.members.join(', '))}</span></div>`).join('')}
      ${g.changed.map(x => `<div class="san-d chg">~ ${nm(x)} ${x.added.map(m => `<span class="san-dm add">+${esc(m)}</span>`).join(' ')} ${x.removed.map(m => `<span class="san-dm rem">−${esc(m)}</span>`).join(' ')}</div>`).join('')}</div>`;
  };
  const actSame = JSON.stringify(d.active.before) === JSON.stringify(d.active.after);
  el.innerHTML = `<div class="san-act">비교 기준(이전): <select onchange="_sanDiffBase=this.value;drawSanDiff()">${others.map(v => `<option value="${v.id}" ${v.id === _sanDiffBase ? 'selected' : ''}>${esc(v.taken_date)}${v.memo ? ' · ' + esc(v.memo) : ''}</option>`).join('')}</select>
      → <b>${esc(d.to.taken_date)}</b>${d.to.memo ? ' · ' + esc(d.to.memo) : ''}</div>
    <div class="san-dsec"><b>활성 cfg</b> ${actSame ? `<span class="pj-muted">변경 없음 (${esc(d.active.after.join(', ') || '없음')})</span>` : `<span class="san-dm rem">${esc(d.active.before.join(', ') || '없음')}</span> → <span class="san-dm add">${esc(d.active.after.join(', ') || '없음')}</span>`}</div>
    ${sec('존', d.zones)}${sec('별칭', d.aliases)}
    <details class="san-lines"><summary>줄 단위 비교 (없어진 줄 ${d.lines.removed.length} · 새 줄 ${d.lines.added.length}${d.lines.more ? ', 일부만 표시' : ''})</summary>
      ${d.lines.removed.map(l => `<div class="san-d rem">− ${esc(l)}</div>`).join('')}${d.lines.added.map(l => `<div class="san-d add">+ ${esc(l)}</div>`).join('')}</details>`;
}
function sanTogglePaste(){
  const t = $('san-paste'); t.style.display = t.style.display === 'none' ? '' : 'none';
  if(t.style.display === '') t.focus();
}
async function sanUpload(){
  const fd = new FormData();
  const f = $('san-file').files[0], txt = $('san-paste').style.display === 'none' ? '' : $('san-paste').value;
  if(!f && !txt.trim()){ toast('설정 파일을 고르거나 붙여넣기 칸에 내용을 넣어 주세요'); return; }
  if(f) fd.append('file', f); else fd.append('text', txt);
  fd.append('taken_date', $('san-date').value || _ymd(new Date()));
  fd.append('memo', $('san-memo').value.trim());
  let c;
  try { c = await _sanPost(_sanDev, fd); } catch(e){ toast('올리기 실패: ' + e.message); return; }
  $('san-file').value = ''; $('san-memo').value = ''; $('san-paste').value = ''; $('san-paste').style.display = 'none';
  const o = $('modal-san'); o._ov0 = new Map();
  toast(c.same_as_prev ? '저장했습니다 (가장 최근 버전과 내용이 같습니다)' : c.parsed ? '저장했습니다' : '저장했습니다 — 존 정보는 찾지 못했습니다');
  _sanTab = 'zones';
  await sanLoad(c.id); loadDevices();
}
async function sanEditVer(id){
  const v = _sanVers.find(x => x.id === id); if(!v) return;
  const date = prompt('설정을 받은 날 (YYYY-MM-DD)', v.taken_date); if(date === null) return;
  const memo = prompt('메모', v.memo); if(memo === null) return;
  try { await _apiSend('PATCH', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/devices/${_sanDev}/configs/${id}`, {taken_date: date.trim(), memo}); }
  catch(e){ toast(e.message); return; }
  delete _sanCache[id]; delete _sanCache[id + ':raw'];
  await sanLoad(id); loadDevices();
}
async function sanDelVer(id){
  const v = _sanVers.find(x => x.id === id);
  if(!confirm(`${v ? v.taken_date : ''} 설정을 삭제할까요? 되돌릴 수 없습니다.`)) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/devices/${_sanDev}/configs/${id}`); }
  catch(e){ toast(e.message); return; }
  await sanLoad(); loadDevices(); toast('삭제됨');
}
async function sanSearch(){
  const q = $('san-q').value.trim();
  if(q.length < 3){ toast('세 글자 이상 입력해주세요 (WWN 일부·별칭·존 이름)'); return; }
  try { _sanFound = await _apiSend('GET', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/san/search?q=${encodeURIComponent(q)}`); }
  catch(e){ toast(e.message); return; }
  _sanFound.q = q; _sanTab = 'found'; sanShow();
}
function drawSanFound(){
  const r = _sanFound;
  $('san-view').innerHTML = `<div class="san-act">"${esc(r.q)}" — 이 사이트 SAN 스위치들의 <b>최신</b> 설정에서 찾은 결과${r.more ? ' (300건까지만 표시)' : ''}</div>
    ${r.items.length ? `<div class="cl-panel" style="margin-bottom:0"><table class="cl-table san-tbl"><thead><tr><th style="width:20%">스위치</th><th style="width:24%">존</th><th style="width:64px">활성</th><th>별칭</th><th style="width:30%">WWN</th></tr></thead>
    <tbody>${r.items.map(x => `<tr class="clickable" onclick="${x.device_id === _sanDev ? `sanPick('${x.cfg_id}')` : `openSanConfig('${x.device_id}')`}" title="${esc(x.date)} 설정">
      <td><b>${esc(x.device)}</b><div class="pj-desc">${esc(x.date)}</div></td><td>${x.zone ? esc(x.zone) + (x.vsan ? ` <span class="pj-muted">VSAN ${esc(x.vsan)}</span>` : '') : '<span class="badge b-amber">존에 없음</span>'}</td>
      <td>${x.active ? '<span class="badge b-green">활성</span>' : '<span class="pj-muted">-</span>'}</td><td>${esc(x.member || '-')}</td><td>${x.wwn ? `<span class="san-wwn">${esc(x.wwn)}</span>` : '-'}</td></tr>`).join('')}</tbody></table></div>`
    : '<div class="empty">찾은 것이 없습니다</div>'}`;
}


// ── 팀 주간보고서 (팀장, routers/team.py): 엔지니어가 제출한 주간보고서를 일자별로 합쳐 본다 ──
let _trStart = '', _trData = null, _trEng = '';
function trMove(delta){
  if(delta === 0 || !_trStart) _trStart = _ymd(_wrMonday(new Date()));
  else { const [y,m,d] = _trStart.split('-').map(Number); _trStart = _ymd(new Date(y, m-1, d + 7*delta)); }
  _trEng = ''; renderTeamReport();
}
function trSetEng(id){ _trEng = _trEng === id ? '' : id; _trDraw(); }
async function renderTeamReport(){
  if(!_trStart) _trStart = _ymd(_wrMonday(new Date()));
  let d;
  try { d = await _apiSend('GET', `/api/team/weekly?start=${_trStart}`); }
  catch(e){ $('tr-rows').innerHTML = `<div class="empty" style="color:var(--red-600)">${esc(e.message)}</div>`; return; }
  _trData = d; _trDraw();
}
function _trDraw(){
  const d = _trData; if(!d) return;
  const fmt = x => `${Number(x.slice(5,7))}/${Number(x.slice(8,10))}`;
  const thisWeek = d.start === _ymd(_wrMonday(new Date())), wk = _wrWeekNo(d.start);
  $('tr-range').innerHTML = `${wk.y}년 ${wk.m}월 ${wk.no}주차 <span class="wr-dates">${fmt(d.start)} (월) ~ ${fmt(d.end)} (일)</span>${thisWeek ? ' <span class="wr-now">이번 주</span>' : ''}`;
  $('tr-today').disabled = thisWeek;
  $('tr-download').disabled = !d.submitted || !d.template_ok;
  $('tr-download').title = !d.template_ok ? '양식 파일(data/report_templates/weekly_report.xlsx)이 없습니다' : d.submitted ? '제출된 보고서를 일자별로 합쳐 양식에 채웁니다' : '이 주에 제출한 엔지니어가 없습니다';
  const COLS = [['F','정기점검'],['G','장애지원'],['H','기술지원'],['I','납품'],['J','원격'],['K','이전'],['L','기타']];
  const engs = d.engineers, nm = Object.fromEntries(engs.map(e => [e.id, e.name]));
  // 한 엔지니어만 볼 때는 합친 줄 대신 그 사람이 제출한 내용(r.by)으로 — 같은 날·사이트를 함께 간 다른 사람 내용이 섞이지 않게
  const rows = _trEng ? d.rows.filter(r => r.engineers.includes(_trEng)).map(r => ({...r, ...(r.by && r.by[_trEng] || {})})) : d.rows;
  const t = _trEng ? Object.fromEntries(COLS.map(([c]) => [c, rows.reduce((a, r) => a + r.counts[c], 0)])) : d.totals;
  const total = Object.values(t).reduce((a, b) => a + b, 0);
  $('tr-summary').innerHTML = `<div class="wr-sum-i${d.submitted < engs.length ? ' amber' : ''}"><span>제출</span><b>${d.submitted} / ${engs.length}</b></div>`
    + COLS.map(([c, name]) => `<div class="wr-sum-i${t[c] ? '' : ' zero'}${c === 'G' && t[c] ? ' red' : ''}"><span>${name}</span><b>${t[c]}</b></div>`).join('')
    + `<div class="wr-sum-i total"><span>합계</span><b>${total}건</b></div>`;
  const n = v => v ? `<b>${v}</b>` : '';
  $('tr-eng-sub').innerHTML = `${d.submitted}명 제출 · ${engs.length - d.submitted}명 미제출 · 줄을 누르면 그 엔지니어가 들어간 지원 내역만 봅니다`
    + (_trEng ? ` · <b>${esc(nm[_trEng])}</b>만 보는 중 <a href="#" onclick="trSetEng('');return false">전체 보기</a>` : '');
  $('tr-engs').innerHTML = `<div class="svh-table-wrap"><table class="wr-tbl">
    <thead><tr><th style="width:16%">엔지니어</th><th class="tr-cc" style="width:150px">제출</th>${COLS.map(([, name]) => `<th class="c">${name.length === 4 ? name.slice(0,2) + '<br>' + name.slice(2) : name}</th>`).join('')}
      <th class="c">합계</th><th style="width:40%">특이사항</th></tr></thead>
    <tbody>${engs.map(e => `<tr class="${e.submitted ? 'clickable' : 'tr-none'}${_trEng === e.id ? ' tr-on' : ''}" ${e.submitted ? `onclick="trSetEng('${e.id}')"` : ''}>
      <td class="wr-site">${esc(e.name)}${e.position ? ` <span class="wr-dates">${esc(e.position)}</span>` : ''}</td>
      <td class="tr-cc">${e.submitted ? `<span class="badge b-green">제출</span> <span class="wr-dates">${esc(e.submitted_at.slice(5).replace('-', '/'))}</span>` : '<span class="badge b-gray">미제출</span>'}</td>
      ${COLS.map(([c]) => `<td class="c${e.totals[c] ? ' on' : ''}">${e.submitted ? n(e.totals[c]) : ''}</td>`).join('')}
      <td class="c">${e.submitted ? `<b>${e.total}</b>` : ''}</td>
      <td class="wr-pre tr-note">${e.notes ? esc(e.notes).replace(/\n/g, '<br>') : e.submitted ? '<span class="lab-none">-</span>' : ''}</td></tr>`).join('')}</tbody></table></div>`;
  $('tr-rows-sub').innerHTML = (rows.length ? `${rows.length}줄${!_trEng && rows.length > 9 ? ' · 양식 9줄을 넘는 만큼 엑셀에 행이 추가됩니다' : ''}` : '')
    + (_trEng ? ` · <b>${esc(nm[_trEng])}</b>이 제출한 내용만 (엑셀은 팀 전체) <a href="#" onclick="trSetEng('');return false">전체 보기</a>` : '');
  $('tr-rows').innerHTML = !rows.length ? `<div class="empty">${d.submitted ? '제출된 지원 내역이 없습니다' : '이 주에 제출한 엔지니어가 없습니다'}</div>`
    : `<div class="svh-table-wrap"><table class="wr-tbl">
    <thead><tr><th style="width:14%">고객사</th><th class="tr-cc" style="width:92px">지원일자</th><th style="min-width:220px">지원요약</th><th style="width:150px">교체파트</th>
      ${COLS.map(([, name]) => `<th class="c">${name.length === 4 ? name.slice(0,2) + '<br>' + name.slice(2) : name}</th>`).join('')}
      <th class="tr-cc" style="width:96px">지원<br>엔지니어</th><th style="width:20%">비고</th></tr></thead>
    <tbody>${rows.map(r => `<tr>
      <td class="wr-site">${esc(r.site)}</td><td class="wr-date tr-cc">${_wrDay(r, fmt)}</td>
      <td class="wr-pre">${r.summary.map(x => '- ' + esc(x)).join('<br>')}</td>
      <td class="wr-pre wr-parts">${(r.parts || []).map(esc).join('<br>')}</td>
      ${COLS.map(([c]) => `<td class="c${r.counts[c] ? ' on' : ''}">${n(r.counts[c])}</td>`).join('')}
      <td class="tr-cc">${esc(r.workers)}</td><td class="wr-pre">${esc(r.remark).replace(/\n/g, '<br>')}</td></tr>`).join('')}</tbody>
    <tfoot><tr><td colspan="4">합계</td>${COLS.map(([c]) => `<td class="c">${t[c] || ''}</td>`).join('')}<td colspan="2">총 ${total}건</td></tr></tfoot>
  </table></div>`;
  const txt = (v, empty) => v ? esc(v).replace(/\n/g, '<br>') : `<span class="lab-none">${empty}</span>`;
  if(document.activeElement !== $('tr-notes')) $('tr-notes').value = d.notes || '';   // 팀장이 직접 쓰는 특이사항
  $('tr-notes-st').textContent = d.notes_by ? `마지막 저장: ${d.notes_by}` : '';
  // 확정사항도 고른 엔지니어 것만 (줄 끝 '— 이름, 이름')
  const conf = !_trEng ? d.confirmed : (d.confirmed || '').split('\n')
    .filter(l => (l.split(' — ').pop() || '').split(', ').includes(nm[_trEng])).join('\n');
  $('tr-confirmed').innerHTML = txt(conf, _trEng ? `${esc(nm[_trEng])}의 확정사항이 없습니다` : '제출된 확정사항이 없습니다');
}
// 팀 특이사항: 입력을 멈추면 0.6초 뒤 서버에 저장 (주마다, 비우면 지움)
let _trNotesT = 0;
function trSaveNotes(){
  const start = _trStart, text = $('tr-notes').value;
  if(_trData && _trData.start === start) _trData.notes = text;
  $('tr-notes-st').textContent = '저장 중…';
  clearTimeout(_trNotesT);
  _trNotesT = setTimeout(() => _apiSend('PUT', '/api/team/weekly/notes', {start, text})
    .then(() => { $('tr-notes-st').textContent = text.trim() ? '저장됨' : ''; })
    .catch(e => { $('tr-notes-st').textContent = ''; toast('특이사항 저장 실패: ' + e.message); }), 600);
}
async function downloadTeamReport(){
  const btn = $('tr-download'); btn.disabled = true;
  try {
    const r = await fetch(`/api/team/weekly/xlsx?start=${_trStart}`);
    if(!r.ok){ let m = `HTTP ${r.status}`; try { m = (await r.json()).detail || m; } catch(e){} throw new Error(m); }
    const blob = await r.blob(), m = (r.headers.get('Content-Disposition') || '').match(/filename\*=UTF-8''([^;]+)/);
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob);
    a.download = m ? decodeURIComponent(m[1]) : '서비스지원본부_팀_주간보고.xlsx';
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    toast('팀 주간보고서를 내려받았습니다');
  } catch(e){ toast('생성 실패: ' + e.message); }
  finally { btn.disabled = false; }
}

// ── 랙 실장도 (사이트 상세 '랙 실장도' 탭, routers/racks.py) ──────────────
// 장비 앞면은 모델명으로 그린다(RACK_PROFILES → RACK_FACES, 19인치 폭 480 × 1U 44 기준 SVG).
// 왼쪽 '랙에 없는 장비'를 끌어다 놓고, 놓인 장비도 끌어서 옮긴다.
const RK_W = 480, RK_U = 44, RK_EAR = 16;
let _rkData = {racks: [], rooms: [], unplaced: []}, _rkDrag = null, _rkFDrag = null, _rkLoading = null;
let _rkRoom = '', _rkSel = '';   // 보고 있는 전산실 ('_none' = 전산실 미지정 랙), 배치도에서 누른 랙
let _rkZoom = (() => { try { return Number(localStorage.getItem('rkZoom')) || 0.5; } catch(e){ return 0.5; } })();
const _rkS = (tag, a, inner='') => `<${tag} ${Object.entries(a).map(([k, v]) => `${k}="${v}"`).join(' ')}>${inner}</${tag}>`;
const RK_DEFS = `<svg width="0" height="0" style="position:absolute"><defs>
  <linearGradient id="rk-metal" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#d7dce2"/><stop offset=".5" stop-color="#aeb6bf"/><stop offset="1" stop-color="#8a939c"/></linearGradient>
  <linearGradient id="rk-black" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3a3f45"/><stop offset=".55" stop-color="#23272b"/><stop offset="1" stop-color="#16191c"/></linearGradient>
  <linearGradient id="rk-carrier" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#2c3137"/><stop offset="1" stop-color="#1b1f23"/></linearGradient>
  <linearGradient id="rk-grey" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#5b636c"/><stop offset="1" stop-color="#3b4249"/></linearGradient>
  <pattern id="rk-hex" width="7" height="12" patternUnits="userSpaceOnUse"><path d="M3.5 0 L7 2 L7 6 L3.5 8 L0 6 L0 2Z" fill="#0d0f11" stroke="#3a4047" stroke-width=".8"/></pattern>
  <pattern id="rk-holes" width="6" height="6" patternUnits="userSpaceOnUse"><rect width="6" height="6" fill="#1d2125"/><circle cx="3" cy="3" r="1.7" fill="#07080a"/></pattern>
  <pattern id="rk-slots" width="5" height="10" patternUnits="userSpaceOnUse"><rect width="5" height="10" fill="#262a2f"/><rect x="1.5" y="1" width="2" height="8" rx="1" fill="#0a0b0d"/></pattern>
</defs></svg>`;
const RK = {
  led: (x, y, c='#22c55e', r=1.8) => _rkS('circle', {cx:x, cy:y, r, fill:c}) + _rkS('circle', {cx:x, cy:y, r:r+1.6, fill:c, opacity:.18}),
  ears(h, col='url(#rk-metal)'){
    const e = x => _rkS('rect', {x, y:1, width:RK_EAR, height:h-2, rx:2, fill:col, stroke:'#5b636c', 'stroke-width':.6})
      + [h/2 - (h > RK_U ? RK_U/2 : 0), h/2 + (h > RK_U ? RK_U/2 : 0)].map(y => _rkS('circle', {cx:x+RK_EAR/2, cy:y, r:3, fill:'#4b535b', stroke:'#c5ccd3', 'stroke-width':.8})).join('');
    return e(0) + e(RK_W-RK_EAR);
  },
  body: (h, fill='url(#rk-black)') => _rkS('rect', {x:RK_EAR, y:1, width:RK_W-2*RK_EAR, height:h-2, fill, stroke:'#0b0c0e', 'stroke-width':1}),
  label: (x, y, t, c='#cbd5e1', sz=8.5) => _rkS('text', {x, y, 'font-size':sz, fill:c, 'font-family':'Arial,sans-serif', 'font-weight':700}, esc(t)),
  sff(x, y, w, h, n, latch='#9aa4ae'){   // 2.5인치 세로 디스크 칸
    const dw = w / n; let s = '';
    for(let i = 0; i < n; i++){
      const dx = x + i*dw;
      s += _rkS('rect', {x:dx+.6, y, width:dw-1.2, height:h, rx:1.2, fill:'url(#rk-carrier)', stroke:'#0b0c0e', 'stroke-width':.6})
        + _rkS('rect', {x:dx+dw*.22, y:y+h*.12, width:dw*.56, height:h*.5, fill:'url(#rk-slots)', opacity:.9})
        + _rkS('rect', {x:dx+dw*.2, y:y+h*.7, width:dw*.6, height:h*.22, rx:1, fill:latch})
        + RK.led(dx+dw*.35, y+h*.06+1, '#22c55e', 1.1) + RK.led(dx+dw*.65, y+h*.06+1, '#38bdf8', 1.1);
    }
    return s;
  },
  lff(x, y, w, h, cols, rows, latch='#9aa4ae'){   // 3.5인치 가로 디스크 칸
    const cw = w/cols, rh = h/rows; let s = '';
    for(let r = 0; r < rows; r++) for(let c = 0; c < cols; c++){
      const dx = x + c*cw, dy = y + r*rh;
      s += _rkS('rect', {x:dx+.8, y:dy+.8, width:cw-1.6, height:rh-1.6, rx:1.5, fill:'url(#rk-carrier)', stroke:'#0b0c0e', 'stroke-width':.6})
        + _rkS('rect', {x:dx+cw*.08, y:dy+rh*.22, width:cw*.62, height:rh*.56, fill:'url(#rk-slots)'})
        + _rkS('rect', {x:dx+cw*.74, y:dy+rh*.2, width:cw*.18, height:rh*.6, rx:1.5, fill:latch})
        + RK.led(dx+cw*.82, dy+rh*.12+1, '#22c55e', 1.1);
    }
    return s;
  },
  sfp(x, y, n, rows, group, pw=13, ph=9){   // SFP 포트
    let s = ''; const per = n/rows;
    for(let r = 0; r < rows; r++) for(let i = 0; i < per; i++){
      const gx = x + i*(pw+2) + Math.floor(i/group)*7, gy = y + r*(ph+5);
      s += _rkS('rect', {x:gx, y:gy, width:pw, height:ph, rx:.8, fill:'#0a0b0d', stroke:'#9aa4ae', 'stroke-width':.8})
        + _rkS('rect', {x:gx+2, y:gy+2, width:pw-4, height:ph-4, fill:'#1d2228'})
        + RK.led(gx+pw/2, r ? gy+ph+2.3 : gy-2.3, (i*7+r*3) % 5 ? '#22c55e' : '#334155', .9);
    }
    return s;
  },
  rj45(x, y, n, rows, group, pw=13){
    let s = ''; const per = n/rows;
    for(let r = 0; r < rows; r++) for(let i = 0; i < per; i++){
      const gx = x + i*(pw+2) + Math.floor(i/group)*6, gy = y + r*13;
      s += _rkS('rect', {x:gx, y:gy, width:pw, height:11, rx:1, fill:'#0a0b0d', stroke:'#7c858f', 'stroke-width':.7})
        + _rkS('rect', {x:gx+3, y:gy+7, width:pw-6, height:3, fill:'#7c858f'});
    }
    return s;
  },
  ctrl(x, y, h, accent){   // 전원 버튼·상태 LED·USB
    return _rkS('rect', {x, y, width:22, height:h, rx:2, fill:'#15181b', stroke:'#3a4047', 'stroke-width':.6})
      + _rkS('circle', {cx:x+11, cy:y+9, r:4.2, fill:'#0b0c0e', stroke:accent, 'stroke-width':1.4})
      + RK.led(x+6, y+20, '#22c55e', 1.3) + RK.led(x+16, y+20, '#38bdf8', 1.3)
      + (h > 34 ? _rkS('rect', {x:x+5, y:y+h-12, width:12, height:5, rx:1, fill:'#0b0c0e', stroke:'#6b7480', 'stroke-width':.6}) : '');
  },
};
// 모양별 앞면 (m = 모델명, u = 높이). 모양을 늘리면 RACK_PROFILES 에 모델 규칙도 넣는다.
const RACK_FACES = {
  dell2u: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-black)') + RK.body(h) + RK.ctrl(RK_EAR+4, 6, h-12, '#4ba3e3')
    + RK.sff(RK_EAR+30, 6, RK_W-2*RK_EAR-66, h-12, 24, '#8d99a6') + _rkS('rect', {x:RK_W-RK_EAR-32, y:6, width:28, height:h-12, rx:2, fill:'url(#rk-hex)'})
    + RK.label(RK_EAR+3, h-3, m, '#9fb3c8', 7); },
  dell1u: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-black)') + RK.body(h) + RK.ctrl(RK_EAR+4, 4, h-8, '#4ba3e3')
    + RK.sff(RK_EAR+30, 4, 260, h-8, 10, '#8d99a6') + _rkS('rect', {x:RK_EAR+296, y:4, width:RK_W-2*RK_EAR-300, height:h-8, rx:2, fill:'url(#rk-hex)'})
    + RK.label(RK_W-RK_EAR-70, h-5, m, '#9fb3c8', 7); },
  dell4u: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-black)') + RK.body(h) + RK.ctrl(RK_EAR+4, 6, 60, '#4ba3e3')
    + RK.sff(RK_EAR+30, 6, RK_W-2*RK_EAR-36, 80, 24, '#8d99a6') + _rkS('rect', {x:RK_EAR+4, y:94, width:RK_W-2*RK_EAR-8, height:h-100, rx:2, fill:'url(#rk-hex)'})
    + RK.label(RK_EAR+8, h-8, m, '#9fb3c8', 9); },
  lenovo2u: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-black)') + RK.body(h) + RK.sff(RK_EAR+6, 6, 190, h-12, 8, '#e0823a')
    + _rkS('rect', {x:RK_EAR+202, y:6, width:170, height:h-12, fill:'url(#rk-holes)'}) + RK.ctrl(RK_W-RK_EAR-28, 6, h-12, '#4ba3e3')
    + _rkS('rect', {x:RK_EAR+202, y:h-16, width:170, height:10, fill:'#111'}) + RK.label(RK_EAR+206, h-8, m, '#e5e7eb', 7.5); },
  lenovo1u: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-black)') + RK.body(h) + RK.sff(RK_EAR+6, 4, 240, h-8, 10, '#e0823a')
    + _rkS('rect', {x:RK_EAR+252, y:4, width:RK_W-2*RK_EAR-286, height:h-8, fill:'url(#rk-holes)'}) + RK.ctrl(RK_W-RK_EAR-28, 4, h-8, '#4ba3e3')
    + RK.label(RK_EAR+256, h-6, m, '#e5e7eb', 7); },
  hpe2u: (m, u) => { const h = u*RK_U; return RK.ears(h) + RK.body(h, 'url(#rk-metal)')
    + _rkS('rect', {x:RK_EAR+4, y:6, width:RK_W-2*RK_EAR-8, height:h-12, rx:2, fill:'url(#rk-holes)', opacity:.45})
    + RK.sff(RK_EAR+120, 8, 210, h-16, 8, '#7b2445') + RK.ctrl(RK_EAR+8, 8, h-16, '#22c55e')
    + _rkS('rect', {x:RK_W-RK_EAR-120, y:h/2-7, width:96, height:14, rx:2, fill:'#d9dee4', stroke:'#7c858f', 'stroke-width':.6})
    + RK.label(RK_W-RK_EAR-114, h/2+3, m, '#334155', 7.5); },
  hpe1u: (m, u) => { const h = u*RK_U; return RK.ears(h) + RK.body(h, 'url(#rk-metal)') + RK.ctrl(RK_EAR+6, 4, h-8, '#22c55e')
    + RK.sff(RK_EAR+34, 4, 250, h-8, 10, '#7b2445') + _rkS('rect', {x:RK_EAR+290, y:4, width:RK_W-2*RK_EAR-294, height:h-8, rx:2, fill:'url(#rk-holes)', opacity:.45})
    + RK.label(RK_EAR+296, h-6, m, '#1e293b', 7); },
  power2u: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-black)') + RK.body(h)
    + _rkS('rect', {x:RK_EAR+4, y:6, width:RK_W-2*RK_EAR-120, height:h-12, fill:'url(#rk-holes)'})
    + RK.sff(RK_W-RK_EAR-112, 8, 82, h-16, 4, '#3b82f6') + RK.ctrl(RK_W-RK_EAR-28, 8, h-16, '#3b82f6')
    + _rkS('rect', {x:RK_EAR+4, y:h-14, width:130, height:8, fill:'#0b0c0e'}) + RK.label(RK_EAR+8, h-7.5, 'Power ' + m, '#93c5fd', 7); },
  power4u: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-black)') + RK.body(h)
    + _rkS('rect', {x:RK_EAR+4, y:6, width:RK_W-2*RK_EAR-8, height:h-56, fill:'url(#rk-holes)'})
    + RK.sff(RK_EAR+8, h-46, 160, 38, 8, '#3b82f6') + RK.ctrl(RK_W-RK_EAR-28, h-46, 38, '#3b82f6')
    + _rkS('rect', {x:RK_EAR+180, y:h-40, width:220, height:26, fill:'#0b0c0e'}) + RK.label(RK_EAR+188, h-23, 'Power ' + m, '#93c5fd', 10); },
  stor2u: (m, u) => { const h = u*RK_U;   // 24×2.5" 디스크 앞면 (V7000·FlashSystem 등), 양쪽 귀 상태 LED
    const el = x => RK.led(x, 16, '#22c55e', 1.6) + RK.led(x, 28, '#38bdf8', 1.6) + RK.led(x, 40, '#f59e0b', 1.6);
    return RK.ears(h, 'url(#rk-black)') + RK.body(h) + el(RK_EAR/2) + el(RK_W-RK_EAR/2)
      + RK.sff(RK_EAR+4, 5, RK_W-2*RK_EAR-8, h-10, 24, '#6b7480') + RK.label(RK_EAR+6, h-2.5, m, '#9fb3c8', 6.5); },
  storlff: (m, u) => { const h = u*RK_U;   // 3.5" 디스크 선반 (12칸/2U)
    return RK.ears(h, 'url(#rk-black)') + RK.body(h) + RK.lff(RK_EAR+4, 4, RK_W-2*RK_EAR-8, h-8, 4, Math.max(1, Math.round(u*1.5)), '#6b7480')
      + RK.label(RK_EAR+6, h-2, m, '#9fb3c8', 6.5); },
  san24: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-grey)') + RK.body(h, 'url(#rk-grey)')
    + _rkS('rect', {x:RK_EAR+6, y:8, width:44, height:h-16, rx:2, fill:'#2a2f35'})
    + RK.rj45(RK_EAR+10, 11, 1, 1, 1) + _rkS('rect', {x:RK_EAR+28, y:12, width:16, height:9, rx:1, fill:'#0a0b0d', stroke:'#7c858f', 'stroke-width':.6})
    + RK.label(RK_EAR+9, h-9, 'MGMT', '#9aa4ae', 6) + RK.sfp(RK_EAR+70, 9, 24, 2, 4) + RK.label(RK_W-RK_EAR-96, h-6, m, '#e5e7eb', 7)
    + RK.led(RK_W-RK_EAR-14, 12, '#22c55e', 1.6) + RK.led(RK_W-RK_EAR-14, 22, '#22c55e', 1.6); },
  san48: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-metal)') + RK.body(h, 'url(#rk-metal)')
    + _rkS('rect', {x:RK_EAR+4, y:5, width:RK_W-2*RK_EAR-8, height:h-10, rx:2, fill:'#3b4249'})
    + RK.sfp(RK_EAR+10, 8, 48, 2, 8, 11, 8.5) + RK.label(RK_W-RK_EAR-82, h-7.5, m, '#e5e7eb', 7); },
  net48: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-black)') + RK.body(h)
    + RK.rj45(RK_EAR+8, 8, 48, 2, 8, 11.5) + RK.sfp(RK_W-RK_EAR-62, 8, 4, 2, 2, 12, 9)
    + RK.label(RK_W-RK_EAR-62, h-3, m, '#cbd5e1', 6.5); },
  tape3u: (m, u) => { const h = u*RK_U;
    const mag = x => _rkS('rect', {x, y:6, width:170, height:h-12, rx:3, fill:'url(#rk-black)', stroke:'#0b0c0e'})
      + _rkS('rect', {x:x+10, y:16, width:150, height:h-50, fill:'url(#rk-slots)', opacity:.7}) + _rkS('rect', {x:x+60, y:h-30, width:50, height:12, rx:5, fill:'#4b535b'});
    return RK.ears(h, 'url(#rk-black)') + RK.body(h) + mag(RK_EAR+4) + mag(RK_W-RK_EAR-174)
      + _rkS('rect', {x:RK_EAR+180, y:16, width:72, height:50, rx:3, fill:'#0b1220', stroke:'#3b82f6', 'stroke-width':1})
      + _rkS('rect', {x:RK_EAR+186, y:22, width:60, height:30, fill:'#1e3a5f'}) + RK.label(RK_EAR+190, 40, m.split(/[\s(]/)[0], '#93c5fd', 8)
      + RK.led(RK_EAR+200, 60, '#22c55e', 2) + RK.led(RK_EAR+216, 60, '#f59e0b', 2) + _rkS('rect', {x:RK_EAR+186, y:84, width:60, height:8, rx:2, fill:'#0a0b0d'}); },
  tape2u: (m, u) => { const h = u*RK_U;
    const mag = x => _rkS('rect', {x, y:5, width:150, height:h-10, rx:2, fill:'url(#rk-grey)', stroke:'#22262a'}) + _rkS('rect', {x:x+55, y:h-20, width:40, height:9, rx:4, fill:'#2a2f35'});
    return RK.ears(h) + RK.body(h, 'url(#rk-metal)') + mag(RK_EAR+4) + mag(RK_W-RK_EAR-154)
      + _rkS('rect', {x:RK_EAR+160, y:10, width:116, height:26, rx:2, fill:'#0b1220'}) + RK.label(RK_EAR+166, 27, m.split(/[\s(]/).slice(0, 2).join(' '), '#86efac', 8)
      + _rkS('rect', {x:RK_EAR+170, y:50, width:96, height:10, rx:2, fill:'#0a0b0d'}) + RK.led(RK_EAR+176, 72, '#22c55e', 1.6); },
  server: (m, u) => { const h = u*RK_U;   // 모르는 서버
    return RK.ears(h, 'url(#rk-black)') + RK.body(h) + RK.ctrl(RK_EAR+4, 4, Math.min(h-8, 76), '#94a3b8')
      + RK.sff(RK_EAR+30, 4, 200, Math.min(h-8, 80), 8, '#7c858f') + _rkS('rect', {x:RK_EAR+236, y:4, width:RK_W-2*RK_EAR-240, height:h-8, fill:'url(#rk-holes)', opacity:.8})
      + _rkS('rect', {x:RK_EAR+246, y:h/2-8, width:190, height:16, rx:2, fill:'#0b0c0e', stroke:'#475569'}) + RK.label(RK_EAR+252, h/2+3.5, m || '서버', '#e2e8f0', 8.5); },
  iodrawer: (m, u) => { const h = u*RK_U;   // PCIe I/O 드로어 (IBM Power EMX0 등): 좌우 팬·전원 모듈 두 묶음 + 가운데 상태 패널
    const fan = (x, w) => { let f = _rkS('rect', {x, y:6, width:w, height:h-12, rx:2, fill:'#1b1f23', stroke:'#0b0c0e', 'stroke-width':.6});
      const n = 3, cw = w / n, r = Math.min(cw, h-16) * .38;
      for(let i = 0; i < n; i++){ const cx = x + cw*(i+.5), cy = h/2;
        f += _rkS('circle', {cx, cy, r, fill:'url(#rk-slots)', stroke:'#4b535b', 'stroke-width':1}) + _rkS('circle', {cx, cy, r:r*.25, fill:'#3a3f45'}); }
      return f; };
    const mid = RK_W/2, pw = 54;
    return RK.ears(h, 'url(#rk-black)') + RK.body(h) + fan(RK_EAR+6, mid-RK_EAR-pw/2-10) + fan(mid+pw/2+4, mid-RK_EAR-pw/2-10)
      + _rkS('rect', {x:mid-pw/2, y:6, width:pw, height:h-12, rx:2, fill:'#2c3137'})
      + RK.led(mid-12, 16, '#22c55e', 1.8) + RK.led(mid, 16, '#38bdf8', 1.8) + RK.led(mid+12, 16, '#f59e0b', 1.8)
      + RK.label(mid-pw/2+5, h-10, (m || 'I/O').slice(0, 9), '#9fb3c8', 7); },
  generic: (m, u) => { const h = u*RK_U;
    return RK.ears(h, 'url(#rk-black)') + RK.body(h) + _rkS('rect', {x:RK_EAR+4, y:5, width:RK_W-2*RK_EAR-8, height:h-10, fill:'url(#rk-holes)', opacity:.6})
      + _rkS('rect', {x:RK_W/2-100, y:h/2-9, width:200, height:18, rx:3, fill:'#0b0c0e', stroke:'#475569'}) + RK.label(RK_W/2-94, h/2+4, m, '#e2e8f0', 9); },
  // 장비가 아닌 것
  patch: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-black)') + RK.body(h) + RK.rj45(RK_EAR+40, 10, 24, 1, 6) + RK.label(RK_EAR+6, h/2+3, 'PATCH', '#9aa4ae', 7); },
  blank: (m, u) => { const h = u*RK_U; let s = RK.ears(h, 'url(#rk-black)') + RK.body(h, '#1b1e22');
    for(let i = 0; i < u; i++) s += _rkS('rect', {x:RK_EAR+4, y:i*RK_U + RK_U/2 - 1, width:RK_W-2*RK_EAR-8, height:2, fill:'#2c3137'});
    return s; },
  shelf: (m, u) => { const h = u*RK_U; return _rkS('rect', {x:RK_EAR, y:h-8, width:RK_W-2*RK_EAR, height:7, fill:'url(#rk-metal)', stroke:'#5b636c'})
    + RK.ears(h, 'url(#rk-metal)') + (m ? RK.label(RK_EAR+10, h-14, m, '#cbd5e1', 9) : ''); },
  pdu: (m, u) => { const h = u*RK_U; let s = RK.ears(h, 'url(#rk-black)') + RK.body(h);
    for(let i = 0; i < 8; i++) s += _rkS('rect', {x:RK_EAR+90 + i*40, y:h/2-9, width:26, height:18, rx:3, fill:'#0a0b0d', stroke:'#7c858f', 'stroke-width':.8})
      + _rkS('rect', {x:RK_EAR+98 + i*40, y:h/2-3, width:3, height:7, fill:'#7c858f'}) + _rkS('rect', {x:RK_EAR+105 + i*40, y:h/2-3, width:3, height:7, fill:'#7c858f'});
    return s + RK.label(RK_EAR+8, h/2+3, 'PDU', '#fca5a5', 9) + RK.led(RK_EAR+50, h/2, '#22c55e', 2); },
};
// 모델명 → [모양, 높이U]. 위에서부터 먼저 맞는 것 (Lenovo SR650 안에 R650 이 들어 있으므로 Lenovo 를 먼저)
const RACK_PROFILES = [
  [/SR6[0-9]{2}|SR[78][0-9]{2}|x3650|x3550/i, m => /SR63|SR25|x3550/i.test(m) ? ['lenovo1u', 1] : /SR8[0-9]{2}/i.test(m) ? ['lenovo2u', 4] : ['lenovo2u', 2]],
  [/SR63[0-9]|SR25[0-9]|x3250/i, ['lenovo1u', 1]],
  [/\bR[4-9][0-9]0(xs|xd)?\b/i, m => /\bR[46][0-9]0/i.test(m) ? ['dell1u', 1] : /\bR9[0-9]0/i.test(m) ? ['dell4u', 4] : ['dell2u', 2]],
  [/\bT[3-6][0-9]0\b/i, ['server', 5]],   // Dell 타워 (랙 변환 5U)
  [/DL3[68]0|DL38[05]|StoreEasy/i, m => /DL36/i.test(m) ? ['hpe1u', 1] : ['hpe2u', 2]],
  [/S10[0-9]{2}|S9[0-9]{2}|S8[0-9]{2}|9105-|9009-|8286-|8284-|9223-/i, m => /S8[0-9]4\b|S9[0-9]4\b|S1024|8286-42A|9009-42A|9105-42A/i.test(m) ? ['power4u', 4] : ['power2u', 2]],
  [/E9[0-9]0|E10[0-9]{2}|9040-|9080-|9117-|9119-|9179-/i, ['power4u', 4]],
  [/V[357]000|V5[01]00|FlashSystem|FS[579][0-9]{2,3}|2076-|4664-|DS[3-9][0-9]{3}|Unity|PowerStore|MSA\s?[12][0-9]{3}/i, ['stor2u', 2]],
  [/MDS-?9148|MDS-?9396|2498-F48|G620|SAN48B|DS-6620|6510|2498-F96/i, ['san48', 1]],
  [/G6[01]0|G7[0-9]0|SAN24B|2498-F24|2498-B24|BR-?300|DS-?300B|2005-B16|2496-|AM869A|AM868A|B16|6505/i, ['san24', 1]],
  [/TS4300|TS3100|3555-|3573-/i, ['tape3u', 3]],
  [/MSL20|MSL3040|MSL40|LTO/i, ['tape2u', 2]],
  [/Catalyst|Nexus|C9[23]00|N[3579]K|S5[0-9]{3}|S6[0-9]{3}|Aruba|EX[234][0-9]{3}/i, ['net48', 1]],
];
const RACK_TYPE_DEFAULT = {'서버': ['server', 2], '스토리지': ['storlff', 2], 'SAN Switch': ['san24', 1], '네트워크': ['net48', 1], '기타': ['generic', 1]};
// 확장 장치(본체에 딸린 드로어·셸프): 종류·모델 글자로 앞면 고르기, 기본 높이
const RK_EXT_TYPES = ['I/O 드로어', '디스크 인클로저', 'NVMe 드로어', '확장 셸프', '기타'];
const RK_EXT_MODELS = [   // [모델, 종류, 높이] — 고르면 종류·높이를 채움
  ['EMX0 PCIe Gen3 I/O Drawer', 'I/O 드로어', 4], ['EXP24SX SFF 디스크 드로어', '디스크 인클로저', 2],
  ['EXP12SX LFF 디스크 드로어', '디스크 인클로저', 2], ['NED24 NVMe 확장 드로어', 'NVMe 드로어', 2],
  ['확장 인클로저 2U 24 SFF', '확장 셸프', 2], ['확장 인클로저 2U 12 LFF', '확장 셸프', 2]];
function _rkExtShape(it){
  const t = `${it.label || ''} ${it.model || ''}`.toLowerCase();
  if(/i\/o|드로어 *i|emx0|pcie/.test(t) && !/nvme|ned24/.test(t)) return 'iodrawer';
  if(/lff|3\.5|exp12|12 *lff/.test(t)) return 'storlff';
  return 'stor2u';
}
const RACK_KIND_FACE = {'패치 패널': ['patch', 1], '블랭크': ['blank', 1], '선반': ['shelf', 1], 'PDU': ['pdu', 1], '기타': ['generic', 1]};
function _rkProfile(model, type){   // → [모양, 높이]
  const p = RACK_PROFILES.find(([re]) => re.test(model || ''));
  if(p) return typeof p[1] === 'function' ? p[1](model) : p[1];
  return RACK_TYPE_DEFAULT[type] || ['generic', 1];
}
function rackDefaultU(dev){ return _rkProfile(dev.model, dev.dev_type)[1]; }
function _rkFace(it){   // 랙 항목 → 앞면 SVG
  const u = it.u_size, d = it.device;
  if(d){
    const [shape] = _rkProfile(d.model, d.dev_type);
    return `<svg viewBox="0 0 ${RK_W} ${u*RK_U}" preserveAspectRatio="none">${RACK_FACES[shape](d.model || d.dev_type || '', u)}</svg>`;
  }
  if(it.kind === '확장 장치') return `<svg viewBox="0 0 ${RK_W} ${u*RK_U}" preserveAspectRatio="none">${RACK_FACES[_rkExtShape(it)]((it.model || '').split(' ')[0] || it.label || '', u)}</svg>`;
  const [shape] = RACK_KIND_FACE[it.kind] || ['generic'];
  return `<svg viewBox="0 0 ${RK_W} ${u*RK_U}" preserveAspectRatio="none">${RACK_FACES[shape](it.kind === '기타' ? (it.label || '기타') : (it.label || ''), u)}</svg>`;
}
const _rkName = it => it.device ? it.device.name
  : it.kind === '확장 장치' ? `${it.parent ? it.parent.name : '(본체 없음)'} · ${it.label || '확장 장치'}` : (it.label || it.kind);
const _rkModel = it => it.device ? (it.device.model || '') : it.kind === '확장 장치' ? (it.model || '') : '';   // 장비명 칸
const _rkMain = it => !!it.device || it.kind === '확장 장치';                                                    // 장비처럼 강조

async function loadRacks(){
  const sid = currentSiteId;
  let d;
  try {
    d = await _apiSend('GET', `/api/engineers/${ENG_ID}/sites/${sid}/racks`);
  } catch(e){ $('rk-racks').innerHTML = `<div class="empty" style="color:var(--red-600)">${esc(e.message)}</div>`; return; }
  if(sid !== currentSiteId) return;
  _rkData = d;
  _siteTabCnt('racks', d.racks.length || '');
  if(_rkRoom !== '_none' && !d.rooms.some(r => r.id === _rkRoom)) _rkRoom = d.rooms.length ? d.rooms[0].id : '';
  if(_rkSel && !d.racks.some(r => r.id === _rkSel)) _rkSel = '';
  drawRacks();
}
function rackZoom(z){ _rkZoom = z; try { localStorage.setItem('rkZoom', z); } catch(e){} drawRacks(); }
const _rkInRoom = r => _rkRoom === '_none' ? !r.room_id : r.room_id === _rkRoom;
function drawRacks(){
  const {unplaced, rooms} = _rkData, z = _rkZoom, uh = RK_U * z, w = RK_W * z;
  document.querySelectorAll('[data-rkz]').forEach(b => b.classList.toggle('active', Number(b.dataset.rkz) === z));
  drawRackFloor();
  // 아래 실장도는 랙 하나만: 배치도(또는 랙 탭)에서 고른 랙. 고른 게 없거나 이 전산실 랙이 아니면 첫 랙(배치도 위쪽·왼쪽부터)
  const all = _rkData.racks, inRoom = rooms.length ? all.filter(_rkInRoom) : all;
  if(!inRoom.some(r => r.id === _rkSel)){
    const onF = r => r.floor_x !== null && r.floor_x !== undefined;
    const first = inRoom.slice().sort((a, b) => (onF(b) - onF(a)) || ((a.floor_y ?? 0) - (b.floor_y ?? 0)) || ((a.floor_x ?? 0) - (b.floor_x ?? 0)))[0];
    _rkSel = first ? first.id : '';
    if(rooms.length && _rkRoom !== '_none') drawRackFloor();   // 배치도의 선택 표시도 맞춘다
  }
  const racks = all.filter(r => r.id === _rkSel);
  const floorShown = rooms.length && _rkRoom !== '_none';
  // 배치도가 없을 때(전산실 없음·전산실 미지정)는 랙 이름 탭으로 고른다
  $('rk-rack-tabs').style.display = !floorShown && inRoom.length > 1 ? '' : 'none';
  $('rk-rack-tabs').innerHTML = floorShown ? '' : inRoom.map(r => `<button class="svh-tab${r.id === _rkSel ? ' active' : ''}" onclick="rkSelect('${r.id}')">${esc(r.name)}</button>`).join('');
  const cur = racks[0], curUsed = cur ? cur.items.reduce((n, i) => n + i.u_size, 0) : 0;
  $('rk-print-btn').style.display = racks.length ? '' : 'none';
  $('rk-print-all').style.display = inRoom.length > 1 ? '' : 'none';
  $('rk-sum').innerHTML = !all.length ? '랙이 없습니다. <b>+ 랙 추가</b>로 시작하세요.'
    : !cur ? ''
    : `<b>${esc(cur.name)}</b> 실장도 · ${cur.size}U 중 <b>${curUsed}</b>U 사용`
      + (floorShown ? ' <span class="en-hint">배치도에서 랙을 누르면 바뀝니다</span>' : '');
  $('rk-un-cnt').textContent = unplaced.length;
  $('rk-unplaced').innerHTML = unplaced.length ? unplaced.map(d => `<div class="rk-un" draggable="true" data-dev="${d.id}" title="끌어서 랙에 놓기 · 누르면 위치를 골라 놓기" onclick="openRackItem('', '${d.id}')">
      <span class="rk-un-n">${esc(d.name)}</span><span class="rk-un-m">${esc(d.model || d.dev_type || '')} · ${rackDefaultU(d)}U</span></div>`).join('')
    : '<div class="empty" style="padding:14px 0">모든 장비가 랙에 있습니다</div>';
  $('rk-racks').innerHTML = RK_DEFS + (racks.length ? racks.map(r => {
    const used = r.items.reduce((n, i) => n + i.u_size, 0);
    let nums = '';
    for(let n = r.size; n >= 1; n--) nums += `<div style="height:${uh}px">${n}</div>`;
    let items = '', lbls = '';
    r.items.forEach(it => {
      const top = (r.size - it.u_pos - it.u_size + 1) * uh, d = it.device, pos = `top:${top}px;height:${it.u_size*uh}px`;
      const tip = esc([_rkName(it), d ? (d.model || '(모델 미입력)') : it.kind === '확장 장치' ? `확장 장치 · ${it.model || '모델 미입력'}` : it.kind, d && d.serial_no ? 'S/N ' + d.serial_no : '',
        `${it.u_pos}${it.u_size > 1 ? '~' + (it.u_pos + it.u_size - 1) : ''}U (${it.u_size}U)`, it.memo, '— 누르면 수정 · 끌어서 옮기기'].filter(Boolean).join('\n'));
      items += `<div class="rk-item${d && d.status === '철수' ? ' rk-off' : ''}" draggable="true" data-item="${it.id}" style="${pos}" title="${tip}" onclick="event.stopPropagation();openRackItem('${it.id}')">${_rkFace(it)}</div>`;
      lbls += `<div class="rk-lbl${_rkMain(it) ? (d ? '' : ' rk-lbl-ext') : ' rk-lbl-etc'}" style="${pos}" title="${tip}" onclick="openRackItem('${it.id}')"><b>${esc(_rkName(it))}</b>${_rkModel(it) && it.u_size*uh >= 26 ? `<span>${esc(_rkModel(it))}</span>` : ''}</div>`;
    });
    return `<div class="rk-rack"><div class="rk-stack">
      <div class="rk-frame" style="--uh:${uh}px">
        <div class="rk-nums">${nums}</div>
        <div class="rk-body" data-rack="${r.id}" style="width:${w}px;height:${r.size*uh}px" onclick="rackEmptyClick(event,'${r.id}')" title="빈 칸을 누르면 그 위치에 놓기">${items}<div class="rk-ghost"></div></div>
        <div class="rk-nums">${nums}</div>
      </div>
      <div class="rk-lbls" style="height:${r.size*uh}px">${lbls}</div></div></div>` + _rkInfo(r);
  }).join('') : (all.length ? '<div class="empty" style="padding:30px 0">이 전산실에 랙이 없습니다. <b>+ 랙 추가</b>로 만들거나 랙 수정 창에서 전산실을 고르세요.</div>' : ''));
  _rkBindDrag();
}

// 실장도 오른쪽 '랙 정보': 기본 정보(테두리 표 .pjo-tbl) + 실장 목록(.dev-tbl, 위 U 부터, 줄 클릭 = 수정)
function _rkInfo(r){
  const used = r.items.reduce((n, i) => n + i.u_size, 0), taken = new Set();
  r.items.forEach(i => { for(let u = i.u_pos; u < i.u_pos + i.u_size; u++) taken.add(u); });
  let run = 0, best = 0;
  for(let u = 1; u <= r.size; u++){ run = taken.has(u) ? 0 : run + 1; best = Math.max(best, run); }
  const room = _rkData.rooms.find(x => x.id === r.room_id), nDev = r.items.filter(i => i.device).length;
  const none = '<span class="dev-muted">-</span>';
  const kv = (a, b, c, d) => `<tr><th>${a}</th><td>${b}</td><th>${c}</th><td>${d}</td></tr>`;
  const hasModel = r.items.some(i => !_rkMain(i) || _rkModel(i));   // 모델이 모두 비면 모델 열을 뺀다
  const rows = r.items.slice().sort((a, b) => b.u_pos - a.u_pos).map(it => { const d = it.device;
    return `<tr class="clickable" onclick="openRackItem('${it.id}')" title="누르면 수정">
      <td class="rk-u">${it.u_size > 1 ? `${it.u_pos + it.u_size - 1}~${it.u_pos}` : it.u_pos}</td>
      <td class="dev-name" title="${esc(_rkName(it))}">${esc(_rkName(it))}${d && d.status && d.status !== '운영중' ? ` <span class="badge b-gray">${esc(d.status)}</span>` : ''}</td>
      ${hasModel ? `<td title="${esc(_rkMain(it) ? _rkModel(it) : it.kind)}">${_rkMain(it) ? (_rkModel(it) ? esc(_rkModel(it)) : none) : `<span class="dev-muted">${esc(it.kind)}</span>`}</td>` : ''}
      <td class="mono" title="${esc(d && d.serial_no || '')}">${d && d.serial_no ? esc(d.serial_no) : none}</td></tr>`; }).join('');
  return `<div class="rk-info">
    <div class="pj-tbar"><span class="pj-tbar-t"><b>${esc(r.name)}</b> 랙 정보</span>
      <button class="btn btn-sm" onclick="openRack('${r.id}')">랙 수정</button></div>
    <div class="cl-panel"><table class="pjo-tbl">
      <colgroup><col style="width:72px"><col><col style="width:72px"><col></colgroup>
      ${kv('크기', `${r.size}U`, '사용', `${used}U <span class="dev-muted">(${Math.round(used / r.size * 100)}%)</span>`)}
      <tr><th>빈 칸</th><td colspan="3">${r.size - used}U <span class="dev-muted">· 이어진 빈 칸 최대 ${best}U</span></td></tr>
      ${kv('장비', `${nDev}대`, '앞면', room && r.floor_x !== null && r.floor_x !== undefined ? esc(r.facing) : none)}
      ${kv('전산실', room ? esc(room.name) : none, '위치', r.location ? esc(r.location) : none)}
      ${r.memo ? `<tr><th>메모</th><td colspan="3" style="white-space:pre-wrap">${esc(r.memo)}</td></tr>` : ''}
    </table></div>
    <div class="cl-panel rk-info-list">${r.items.length ? `<div class="dev-wrap"><table class="dev-tbl">
      <colgroup><col style="width:62px"><col>${hasModel ? '<col style="width:24%">' : ''}<col style="width:30%"></colgroup>
      <thead><tr><th>U</th><th>장비명</th>${hasModel ? '<th>모델</th>' : ''}<th>S/N</th></tr></thead><tbody>${rows}</tbody></table></div>`
      : '<div class="empty" style="padding:18px 0">랙이 비어 있습니다. 왼쪽 장비를 끌어다 놓거나 빈 칸을 누르세요.</div>'}</div>
  </div>`;
}

// ── 전산실 배치도 (격자 1칸 = _rkC px — 보이는 폭에 맞춰 RK_CELL ~ RK_CELL_MAX) ──
const RK_CELL = 24, RK_CELL_MAX = 46, RK_FLOOR_MAXH = 520;
let _rkC = RK_CELL;
function _rkCellSize(room){
  const sc = document.querySelector('#rk-floor-panel .rk-floor-scroll'), side = document.querySelector('#rk-floor-panel .rk-floor-side');
  let wAvail = sc ? sc.clientWidth - 26 : 0;
  if(wAvail <= 0){   // 탭이 아직 안 보일 때: 창 폭으로 어림
    const m = document.querySelector('#modal-site-detail .modal');
    wAvail = (m ? m.clientWidth : 0) - 48 - (side ? 180 : 0) - 26;
  }
  if(wAvail <= 0) return RK_CELL;
  const c = Math.min(Math.floor(wAvail / room.cols), Math.floor(RK_FLOOR_MAXH / room.rows), RK_CELL_MAX);
  return Math.max(RK_CELL, c);
}
const _rkFoot = f => (f === '왼쪽' || f === '오른쪽') ? [2, 1] : [1, 2];
function rkSelect(id){ _rkSel = id; drawRacks(); }
function rkRoomTab(id){ _rkRoom = id; _rkSel = ''; drawRacks(); }
function drawRackFloor(){
  const {rooms, racks} = _rkData, panel = $('rk-floor-panel');
  const noRoom = racks.filter(r => !r.room_id);
  $('rk-room-tabs').style.display = rooms.length ? '' : 'none';
  $('rk-room-tabs').innerHTML = rooms.map(r => `<button class="svh-tab${r.id === _rkRoom ? ' active' : ''}" onclick="rkRoomTab('${r.id}')">${esc(r.name)}</button>`).join('')
    + (rooms.length && noRoom.length ? `<button class="svh-tab${_rkRoom === '_none' ? ' active' : ''}" onclick="rkRoomTab('_none')" title="전산실을 고르지 않은 랙">전산실 미지정 ${noRoom.length}</button>` : '');
  const room = rooms.find(r => r.id === _rkRoom);
  panel.style.display = room ? '' : 'none';
  if(!room) return;
  const C = _rkC = _rkCellSize(room), inRoom = racks.filter(r => r.room_id === room.id), onFloor = inRoom.filter(r => r.floor_x !== null && r.floor_x !== undefined);
  const offFloor = racks.filter(r => r.room_id === room.id && !onFloor.includes(r)).concat(noRoom);
  $('rk-floor-sum').innerHTML = `<b>${esc(room.name)}</b> · ${room.cols}×${room.rows}칸 · 랙 <b>${inRoom.length}</b>개${room.memo ? ' · ' + esc(room.memo.split('\n')[0]) : ''}`
    + ` <span class="en-hint">랙을 누르면 아래에 실장도 · 끌어서 옮기기</span>`;
  $('rk-nofloor-cnt').textContent = offFloor.length;
  $('rk-nofloor').innerHTML = offFloor.length ? offFloor.map(r => `<div class="rk-un" draggable="true" data-frack="${r.id}" title="끌어서 배치도에 놓기 · 누르면 실장도 보기" onclick="rkSelect('${r.id}')">
      <span class="rk-un-n">${esc(r.name)}</span><span class="rk-un-m">${r.size}U${r.room_id ? '' : ' · 전산실 미지정'}</span></div>`).join('')
    : '<div class="empty" style="padding:14px 0">모든 랙이 배치도에 있습니다</div>';
  const objs = room.objects.map(o => `<div class="rk-obj rk-obj-${{'기둥':'col','출입문':'door','벽':'wall'}[o.kind] || 'eq'}" draggable="true" data-fobj="${o.id}"
      style="left:${o.x*C}px;top:${o.y*C}px;width:${o.w*C}px;height:${o.h*C}px" title="${esc(o.label || o.kind)} — 누르면 수정 · 끌어서 옮기기" onclick="openRoomObj('${o.id}')"><span>${esc(o.label || (o.kind === '기둥' || o.kind === '벽' ? '' : o.kind))}</span></div>`).join('');
  const rks = onFloor.map(r => {
    const [fw, fh] = _rkFoot(r.facing), used = r.items.reduce((n, i) => n + i.u_size, 0), nd = r.items.filter(i => i.device).length;
    return `<div class="rk-fr rk-face-${{'위':'t','아래':'b','왼쪽':'l','오른쪽':'r'}[r.facing] || 'b'}${r.id === _rkSel ? ' on' : ''}" draggable="true" data-frack="${r.id}"
      style="left:${r.floor_x*C}px;top:${r.floor_y*C}px;width:${fw*C}px;height:${fh*C}px"
      title="${esc([r.name, `${r.size}U 중 ${used}U 사용 · 장비 ${nd}대`, '앞면: ' + r.facing, r.location, '— 누르면 실장도 · 끌어서 옮기기'].filter(Boolean).join('\n'))}"
      onclick="rkSelect('${r.id}')"><span>${esc(r.name)}</span></div>`;
  }).join('');
  const f = $('rk-floor');
  f.style.width = room.cols * C + 'px'; f.style.height = room.rows * C + 'px'; f.style.setProperty('--cell', C + 'px');
  f.innerHTML = (room.bg_url ? `<img class="rk-bg" src="${room.bg_url}" alt="" draggable="false">` : '') + objs + rks + '<div class="rk-fghost"></div>';
  _rkBindFloor();
}
// 배치도 겹침 검사: 랙끼리, 랙과 표시는 겹치면 안 됨 (표시끼리는 허용). skip = 지금 옮기는 랙/표시 id
function _rkFloorBusy(room, x, y, w, h, skip){
  const hit = (ax, ay, aw, ah) => x < ax + aw && ax < x + w && y < ay + ah && ay < y + h;
  const rack = _rkData.racks.find(o => o.id !== skip && o.room_id === room.id && o.floor_x !== null && o.floor_x !== undefined
    && hit(o.floor_x, o.floor_y, ..._rkFoot(o.facing)));
  if(rack) return `'${rack.name}' 랙`;
  return null;
}
function _rkObjBusy(room, x, y, w, h, skip){   // 표시를 놓을 때: 랙과만 검사
  return _rkFloorBusy(room, x, y, w, h, skip);
}
function _rkRackBusy(room, x, y, w, h, skip){   // 랙을 놓을 때: 다른 랙 + 표시
  const r = _rkFloorBusy(room, x, y, w, h, skip); if(r) return r;
  const o = room.objects.find(o => x < o.x + o.w && o.x < x + w && y < o.y + o.h && o.y < y + h);
  return o ? `'${o.label || o.kind}' 표시` : null;
}
function _rkBindFloor(){
  const f = $('rk-floor');
  const curRoom = () => _rkData.rooms.find(r => r.id === _rkRoom);
  // 끌기 시작: 다시 그릴 때마다 새로 생기는 요소들이라 매번 붙인다
  document.querySelectorAll('#rk-nofloor [draggable], #rk-floor [draggable]').forEach(el => el.addEventListener('dragstart', ev => {
    const room = curRoom(); if(!room) return;
    const r = el.getBoundingClientRect(), inFloor = f.contains(el);
    const gx = inFloor ? Math.floor((ev.clientX - r.left) / _rkC) : 0, gy = inFloor ? Math.floor((ev.clientY - r.top) / _rkC) : 0;
    if(el.dataset.frack){
      const rk = _rkData.racks.find(x => x.id === el.dataset.frack), [w, h] = _rkFoot(rk.facing);
      _rkFDrag = {rack: rk, w, h, gx: Math.max(0, Math.min(w - 1, gx || 0)), gy: Math.max(0, Math.min(h - 1, gy || 0))};
    } else {
      const o = room.objects.find(x => x.id === el.dataset.fobj); if(!o) return;
      _rkFDrag = {obj: o, w: o.w, h: o.h, gx: Math.max(0, Math.min(o.w - 1, gx || 0)), gy: Math.max(0, Math.min(o.h - 1, gy || 0))};
    }
    ev.dataTransfer.effectAllowed = 'move'; ev.dataTransfer.setData('text/plain', 'floor');
  }));
  // 배치도 바탕(#rk-floor)은 다시 그려도 같은 요소 → 놓기 처리는 한 번만 붙이고, 놓는 순간의 전산실·목록을 읽는다
  if(f._rkBound) return;
  f._rkBound = true;
  const cellAt = (ev, g) => { const r = f.getBoundingClientRect(); return [Math.floor((ev.clientX - r.left) / _rkC) - g.gx, Math.floor((ev.clientY - r.top) / _rkC) - g.gy]; };
  const why = (room, g, x, y) => {   // 놓을 수 없는 까닭 (놓을 수 있으면 '')
    if(x < 0 || y < 0 || x + g.w > room.cols || y + g.h > room.rows) return '격자 밖입니다';
    const b = g.rack ? _rkRackBusy(room, x, y, g.w, g.h, g.rack.id) : _rkObjBusy(room, x, y, g.w, g.h, '');
    return b ? `그 자리에 ${b}이 있습니다` : '';
  };
  f.addEventListener('dragover', ev => {
    const g = _rkFDrag, room = curRoom(); if(!g || !room) return;
    ev.preventDefault();
    const [x, y] = cellAt(ev, g), ghost = f.querySelector('.rk-fghost'); if(!ghost) return;
    Object.assign(ghost.style, {display: 'block', left: Math.max(0, x) * _rkC + 'px', top: Math.max(0, y) * _rkC + 'px', width: g.w * _rkC + 'px', height: g.h * _rkC + 'px'});
    ghost.classList.toggle('bad', !!why(room, g, x, y));
  });
  f.addEventListener('dragleave', ev => { const gh = f.querySelector('.rk-fghost'); if(gh && !f.contains(ev.relatedTarget)) gh.style.display = 'none'; });
  f.addEventListener('drop', async ev => {
    ev.preventDefault();
    const gh = f.querySelector('.rk-fghost'); if(gh) gh.style.display = 'none';
    const g = _rkFDrag, room = curRoom(); _rkFDrag = null; if(!g || !room) return;
    const [x, y] = cellAt(ev, g), bad = why(room, g, x, y);
    if(bad){ toast(bad); return; }
    try {
      if(g.rack) await _apiSend('PATCH', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/${g.rack.id}/floor`, {room_id: room.id, x, y});
      else await _rkSaveObjs(room, room.objects.map(o => o.id === g.obj.id ? {...o, x, y} : o));
    } catch(e){ toast(e.message); return; }
    loadRacks();
  });
}
async function _rkSaveObjs(room, objects){
  await _apiSend('PUT', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/rooms/${room.id}`, {name: room.name, cols: room.cols, rows: room.rows, memo: room.memo, objects});
}
async function rackOffFloor(){
  const r = _rkData.racks.find(x => x.id === $('rk-id').value); if(!r) return;
  try { await _apiSend('PATCH', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/${r.id}/floor`, {room_id: r.room_id, x: null, y: null}); }
  catch(e){ toast(e.message); return; }
  closeModal('modal-rack'); loadRacks();
}

// 전산실 추가·수정
function openRoom(id){
  const r = id ? _rkData.rooms.find(x => x.id === id) : null;
  $('rr-title').textContent = r ? '전산실 수정' : '전산실 추가';
  $('rr-id').value = r ? r.id : '';
  $('rr-name').value = r ? r.name : (_rkData.rooms.length ? '' : '전산실');
  $('rr-cols').value = r ? r.cols : 30; $('rr-rows').value = r ? r.rows : 16;
  $('rr-memo').value = r ? r.memo : '';
  $('rr-bg-row').style.display = r ? '' : 'none';
  $('rr-bg-now').textContent = r && r.bg_url ? '올린 그림이 있습니다' : '없음';
  $('rr-bg-del').style.display = r && r.bg_url ? '' : 'none';
  $('rr-del').style.display = r ? '' : 'none';
  openModal('modal-rack-room');
}
async function saveRoom(){
  const id = $('rr-id').value, body = {name: $('rr-name').value.trim(), cols: Number($('rr-cols').value), rows: Number($('rr-rows').value), memo: $('rr-memo').value};
  if(!body.name){ toast('전산실 이름을 입력하세요'); return; }
  let d;
  try { d = await _apiSend(id ? 'PUT' : 'POST', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/rooms${id ? '/' + id : ''}`, body); }
  catch(e){ toast(e.message); return; }
  if(!id && d && d.id){ _rkRoom = d.id; _rkSel = ''; }
  closeModal('modal-rack-room'); toast(id ? '저장했습니다' : '전산실을 만들었습니다. 왼쪽 랙을 배치도에 끌어다 놓으세요'); loadRacks();
}
async function deleteRoom(){
  const r = _rkData.rooms.find(x => x.id === $('rr-id').value); if(!r) return;
  if(!confirm(`'${r.name}' 전산실을 삭제할까요?\n안에 있던 랙과 장비는 지우지 않고 '전산실 미지정'으로 남습니다.`)) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/rooms/${r.id}`); } catch(e){ toast(e.message); return; }
  closeModal('modal-rack-room'); _rkRoom = ''; loadRacks();
}
async function uploadRoomBg(ev){
  const file = ev.target.files[0], id = $('rr-id').value; ev.target.value = '';
  if(!file || !id) return;
  const fd = new FormData(); fd.append('file', file);
  const r = await fetch(`/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/rooms/${id}/bg`, {method: 'POST', body: fd});
  let d = null; try { d = await r.json(); } catch(e){}
  if(!r.ok){ toast(d && typeof d.detail === 'string' ? d.detail : `서버 오류 (HTTP ${r.status})`); return; }
  $('rr-bg-now').textContent = '올린 그림이 있습니다'; $('rr-bg-del').style.display = '';
  toast('배경 그림을 올렸습니다. 격자 칸 수를 그림에 맞추면 랙 위치를 맞추기 쉽습니다'); loadRacks();
}
async function deleteRoomBg(){
  const id = $('rr-id').value; if(!id || !confirm('배경 그림을 뺄까요?')) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/rooms/${id}/bg`); } catch(e){ toast(e.message); return; }
  $('rr-bg-now').textContent = '없음'; $('rr-bg-del').style.display = 'none'; loadRacks();
}

// 배치도 표시 (기둥·출입문·항온항습기 등)
const RK_OBJ_SIZE = {'기둥': [1, 1], '출입문': [3, 1], '항온항습기': [3, 2], 'UPS': [2, 2], '분전반': [2, 1], '벽': [10, 1], '기타': [2, 2]};
function openRoomObj(objId){
  const room = _rkData.rooms.find(r => r.id === _rkRoom); if(!room){ toast('먼저 전산실을 고르세요'); return; }
  const o = objId ? room.objects.find(x => x.id === objId) : null;
  $('ro-title').textContent = o ? '표시 수정' : '표시 추가';
  $('ro-id').value = o ? o.id : '';
  $('ro-kind').value = o ? o.kind : '기둥'; $('ro-label').value = o ? o.label : '';
  $('ro-w').value = o ? o.w : 1; $('ro-h').value = o ? o.h : 1;
  $('ro-kind').onchange = () => { if(!$('ro-id').value){ const [w, h] = RK_OBJ_SIZE[$('ro-kind').value] || [1, 1]; $('ro-w').value = w; $('ro-h').value = h; } };
  $('ro-del').style.display = o ? '' : 'none';
  openModal('modal-rack-obj');
}
async function saveRoomObj(){
  const room = _rkData.rooms.find(r => r.id === _rkRoom); if(!room) return;
  const id = $('ro-id').value, w = Math.max(1, Number($('ro-w').value) || 1), h = Math.max(1, Number($('ro-h').value) || 1);
  const v = {kind: $('ro-kind').value, label: $('ro-label').value.trim(), w, h};
  if(w > room.cols || h > room.rows){ toast(`배치도 격자(${room.cols}×${room.rows}칸)보다 큽니다`); return; }
  let objs;
  if(id){
    const cur = room.objects.find(o => o.id === id);
    const b = _rkObjBusy(room, cur.x, cur.y, w, h, '');
    if(b){ toast(`크기를 바꾸면 ${b}과(와) 겹칩니다. 먼저 옮기세요`); return; }
    objs = room.objects.map(o => o.id === id ? {...o, ...v} : o);
  } else {   // 새 표시는 왼쪽 위에서부터 랙·다른 표시와 겹치지 않는 빈 자리 (끌어서 옮김)
    const busy = (x, y) => _rkObjBusy(room, x, y, w, h, '') || room.objects.some(o => x < o.x + o.w && o.x < x + w && y < o.y + o.h && o.y < y + h);
    let at = null;
    outer: for(let y = 0; y + h <= room.rows; y++) for(let x = 0; x + w <= room.cols; x++) if(!busy(x, y)){ at = [x, y]; break outer; }
    if(!at){ toast('배치도에 빈 자리가 없습니다'); return; }
    objs = room.objects.concat([{id: Math.random().toString(36).slice(2, 10), ...v, x: at[0], y: at[1]}]);
  }
  try { await _rkSaveObjs(room, objs); } catch(e){ toast(e.message); return; }
  closeModal('modal-rack-obj'); loadRacks();
}
async function deleteRoomObj(){
  const room = _rkData.rooms.find(r => r.id === _rkRoom), id = $('ro-id').value; if(!room) return;
  try { await _rkSaveObjs(room, room.objects.filter(o => o.id !== id)); } catch(e){ toast(e.message); return; }
  closeModal('modal-rack-obj'); loadRacks();
}

// ── 위치 찾기: 이 사이트 (탭 안) ──
function rkFind(){
  const q = $('rk-q').value.trim().toLowerCase(), pop = $('rk-find-pop');
  if(!q){ pop.style.display = 'none'; return; }
  const m = d => [d.name, d.serial_no, d.model].some(v => (v || '').toLowerCase().includes(q));
  const roomName = id => (_rkData.rooms.find(r => r.id === id) || {}).name || '';
  const hits = _rkData.racks.flatMap(r => r.items.filter(i => i.device && m(i.device)).map(i => ({d: i.device, item: i, rack: r}))
      .concat(r.items.filter(i => i.kind === '확장 장치' && [_rkName(i), i.model].some(v => (v || '').toLowerCase().includes(q)))
        .map(i => ({d: {name: _rkName(i), model: i.model}, item: i, rack: r}))))
    .concat(_rkData.unplaced.filter(m).map(d => ({d})));
  $('rk-find-list').innerHTML = hits.length ? hits.slice(0, 40).map(h => `<div class="rk-hit" onclick="${h.item ? `rkLocate('${h.item.id}')` : `rkLocateDev('${h.d.id}')`}">
      <b>${esc(h.d.name)}</b><span class="en-devmeta">${esc([h.d.serial_no && 'S/N ' + h.d.serial_no, h.d.model].filter(Boolean).join(' · '))}</span>
      <span class="rk-hit-at${h.item ? '' : ' none'}">${h.item ? esc([roomName(h.rack.room_id), h.rack.name, `${h.item.u_pos}${h.item.u_size > 1 ? '~' + (h.item.u_pos + h.item.u_size - 1) : ''}U`].filter(Boolean).join(' · ')) : '랙에 없음'}</span></div>`).join('')
    : '<div class="en-devnone" style="padding:12px">찾는 장비가 없습니다</div>';
  pop.style.display = '';
}
function rkLocate(itemId){
  const rack = _rkData.racks.find(r => r.items.some(i => i.id === itemId)); if(!rack) return;
  $('rk-find-pop').style.display = 'none';
  if(_rkData.rooms.length) _rkRoom = rack.room_id || '_none';
  _rkSel = rack.id; drawRacks();
  const el = document.querySelector(`#rk-racks .rk-item[data-item="${itemId}"]`), fl = document.querySelector(`#rk-floor .rk-fr[data-frack="${rack.id}"]`);
  [el, fl].forEach(x => { if(x){ x.classList.add('rk-flash'); setTimeout(() => x.classList.remove('rk-flash'), 4000); } });
  if(el) el.scrollIntoView({block: 'center', behavior: 'smooth'});
}
function rkLocateDev(devId){
  $('rk-find-pop').style.display = 'none';
  const el = document.querySelector(`#rk-unplaced .rk-un[data-dev="${devId}"]`);
  toast('아직 랙에 놓지 않은 장비입니다 — 왼쪽 목록에서 끌어다 놓으세요');
  if(el){ el.classList.add('rk-flash'); el.scrollIntoView({block: 'center', behavior: 'smooth'}); setTimeout(() => el.classList.remove('rk-flash'), 4000); }
}
// ── 위치 찾기: 모든 사이트 (사이트 관리 목록 위) ──
let _rkGT = null;
function rkFindAll(){
  clearTimeout(_rkGT);
  _rkGT = setTimeout(async () => {
    const q = $('rk-gq').value.trim(), pop = $('rk-gfind-pop');
    if(q.length < 2){ pop.style.display = 'none'; return; }
    let hits;
    try { hits = await _apiSend('GET', `/api/engineers/${ENG_ID}/rack-search?q=${encodeURIComponent(q)}`); } catch(e){ toast(e.message); return; }
    if($('rk-gq').value.trim() !== q) return;
    $('rk-gfind-list').innerHTML = hits.length ? hits.map(h => `<div class="rk-hit" onclick="rkGo('${h.site_id}','${h.item_id}','${h.device_id}')">
        <b>${esc(h.name)}</b><span class="en-devmeta">${esc([h.serial_no && 'S/N ' + h.serial_no, h.model].filter(Boolean).join(' · '))}</span>
        <span class="rk-hit-at${h.rack_id ? '' : ' none'}">${esc([h.site_name, h.room_name, h.rack_name, h.rack_id ? `${h.u_pos}${h.u_size > 1 ? '~' + (h.u_pos + h.u_size - 1) : ''}U` : '랙에 없음'].filter(Boolean).join(' · '))}</span></div>`).join('')
      : '<div class="en-devnone" style="padding:12px">찾는 장비가 없습니다</div>';
    pop.style.display = '';
  }, 250);
}
async function rkGo(siteId, itemId, devId){
  $('rk-gfind-pop').style.display = 'none';
  await openSiteDetail(siteId, 'racks');
  if(_rkLoading) await _rkLoading;
  itemId ? rkLocate(itemId) : rkLocateDev(devId);
}
document.addEventListener('mousedown', e => {   // 찾기 목록 밖을 누르면 접음
  document.querySelectorAll('.rk-findbox').forEach(b => { const p = b.querySelector('.en-devpop'); if(p && p.style.display !== 'none' && !b.contains(e.target)) p.style.display = 'none'; });
});
function _rkUAt(body, clientY, rack){ const r = body.getBoundingClientRect(); return rack.size - Math.floor((clientY - r.top) / (RK_U * _rkZoom)); }
function _rkFree(rack, pos, size, skip){
  if(pos < 1 || pos + size - 1 > rack.size) return false;
  return !rack.items.some(o => o.id !== skip && pos <= o.u_pos + o.u_size - 1 && o.u_pos <= pos + size - 1);
}
function rackEmptyClick(ev, rackId){
  const rack = _rkData.racks.find(r => r.id === rackId);
  openRackItem('', '', rackId, _rkUAt(ev.currentTarget, ev.clientY, rack));
}
function _rkBindDrag(){
  document.querySelectorAll('#rk-unplaced [draggable=true], #rk-racks [draggable=true]').forEach(el => el.addEventListener('dragstart', ev => {
    if(el.dataset.dev){
      const d = _rkData.unplaced.find(x => x.id === el.dataset.dev);
      _rkDrag = {dev: d, size: rackDefaultU(d), grab: 0};
    } else {
      const it = _rkData.racks.flatMap(r => r.items).find(x => x.id === el.dataset.item);
      const grab = Math.floor((ev.clientY - el.getBoundingClientRect().top) / (RK_U * _rkZoom));   // 잡은 칸 (위에서 몇 번째 U)
      _rkDrag = {item: it, size: it.u_size, grab: Math.max(0, Math.min(it.u_size - 1, grab || 0))};
    }
    ev.dataTransfer.effectAllowed = 'move'; ev.dataTransfer.setData('text/plain', 'rack');
  }));
  document.querySelectorAll('#rk-racks .rk-body').forEach(body => {
    const rack = _rkData.racks.find(r => r.id === body.dataset.rack), ghost = body.querySelector('.rk-ghost');
    const posAt = (ev, g) => _rkUAt(body, ev.clientY, rack) + g.grab - g.size + 1;   // 놓을 자리의 맨 아래 U
    body.addEventListener('dragover', ev => {
      if(!_rkDrag) return;
      ev.preventDefault();
      const pos = posAt(ev, _rkDrag), ok = _rkFree(rack, pos, _rkDrag.size, _rkDrag.item && _rkDrag.item.id);
      const uh = RK_U * _rkZoom, cl = Math.max(1, Math.min(pos, rack.size - _rkDrag.size + 1));
      Object.assign(ghost.style, {display: 'flex', top: (rack.size - cl - _rkDrag.size + 1) * uh + 'px', height: _rkDrag.size * uh + 'px'});
      ghost.classList.toggle('bad', !ok);
      ghost.textContent = ok ? `${pos}${_rkDrag.size > 1 ? '~' + (pos + _rkDrag.size - 1) : ''}U` : '놓을 수 없음';
    });
    body.addEventListener('dragleave', ev => { if(!body.contains(ev.relatedTarget)) ghost.style.display = 'none'; });
    body.addEventListener('drop', async ev => {
      ev.preventDefault(); ghost.style.display = 'none';
      const g = _rkDrag; _rkDrag = null; if(!g) return;
      const pos = posAt(ev, g);
      if(!_rkFree(rack, pos, g.size, g.item && g.item.id)){ toast(pos < 1 || pos + g.size - 1 > rack.size ? '랙 범위를 벗어납니다' : '그 자리에 다른 장비가 있습니다'); return; }
      try {
        if(g.item) await _apiSend('PATCH', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/items/${g.item.id}`, {rack_id: rack.id, u_pos: pos});
        else await _apiSend('POST', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/${rack.id}/items`, {device_id: g.dev.id, kind: '장비', u_pos: pos, u_size: g.size});
      } catch(e){ toast(e.message); return; }
      loadRacks();
    });
  });
}
document.addEventListener('dragend', () => { _rkDrag = _rkFDrag = null; document.querySelectorAll('.rk-ghost, .rk-fghost').forEach(g => g.style.display = 'none'); });

// 랙 추가·수정
function openRack(id){
  const r = id ? _rkData.racks.find(x => x.id === id) : null;
  $('rk-title').textContent = r ? '랙 수정' : '랙 추가';
  $('rk-id').value = r ? r.id : '';
  $('rk-name').value = r ? r.name : (_rkData.racks.length ? '' : 'RACK-01');
  $('rk-size').value = r ? r.size : 42;
  $('rk-loc').value = r ? r.location : '';
  $('rk-memo').value = r ? r.memo : '';
  $('rk-room').innerHTML = '<option value="">(전산실 미지정)</option>' + _rkData.rooms.map(x => `<option value="${x.id}">${esc(x.name)}</option>`).join('');
  $('rk-room').value = r ? (r.room_id || '') : (_rkData.rooms.some(x => x.id === _rkRoom) ? _rkRoom : '');
  $('rk-room').closest('.grid2').style.display = _rkData.rooms.length ? '' : 'none';
  $('rk-facing').value = r ? (r.facing || '아래') : '아래';
  $('rk-del').style.display = r ? '' : 'none';
  $('rk-unfloor').style.display = r && r.floor_x !== null && r.floor_x !== undefined ? '' : 'none';
  openModal('modal-rack');
}
async function saveRack(){
  const id = $('rk-id').value, body = {name: $('rk-name').value.trim(), size: Number($('rk-size').value), location: $('rk-loc').value.trim(), memo: $('rk-memo').value,
    room_id: $('rk-room').value, facing: $('rk-facing').value};
  if(!body.name){ toast('랙 이름을 입력하세요'); return; }
  let d;
  try { d = await _apiSend(id ? 'PUT' : 'POST', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks${id ? '/' + id : ''}`, body); }
  catch(e){ toast(e.message); return; }
  if(!id && d && d.id){ _rkSel = d.id; if(_rkData.rooms.length) _rkRoom = body.room_id || '_none'; }
  closeModal('modal-rack'); toast('저장했습니다'); loadRacks();
}
async function deleteRack(){
  const id = $('rk-id').value, r = _rkData.racks.find(x => x.id === id);
  if(!r || !confirm(`'${r.name}' 랙을 삭제할까요?${r.items.length ? `\n놓인 ${r.items.length}개는 랙에서 빠집니다 (장비 리스트의 장비는 그대로).` : ''}`)) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/${id}`); } catch(e){ toast(e.message); return; }
  closeModal('modal-rack'); loadRacks();
}

// 랙에 놓기·수정: itemId(수정) / devId(왼쪽 목록에서) / rackId+u(빈 칸 클릭)
function openRackItem(itemId, devId, rackId, u){
  const racks = _rkData.racks;
  if(!racks.length){ toast('먼저 랙을 추가하세요'); return; }
  const it = itemId ? racks.flatMap(r => r.items).find(x => x.id === itemId) : null;
  $('ri-title').textContent = it ? `${_rkName(it)} — 랙 위치` : '랙에 놓기';
  $('ri-id').value = it ? it.id : '';
  $('ri-rack').innerHTML = racks.map(r => `<option value="${r.id}">${esc(r.name)} (${r.size}U)</option>`).join('');
  $('ri-rack').value = it ? it.rack_id : (rackId || _rkSel || racks[0].id);
  $('ri-kind').value = it ? it.kind : '장비';
  $('ri-kind').disabled = !!it;
  // 확장 장치: 본체 = 이 사이트 장비(철수 제외, 지금 본체는 유지), 종류·모델
  $('ri-parent').innerHTML = '<option value="">-- 본체 장비 선택 --</option>' + _siteDevs
    .filter(d => d.status !== '철수' || (it && it.parent_device_id === d.id))
    .sort((a, b) => _devTypeIdx(a.dev_type) - _devTypeIdx(b.dev_type) || (a.name || '').localeCompare(b.name || '', 'ko', {numeric: true}))
    .map(d => `<option value="${d.id}">${esc(d.name)}${d.model ? ' · ' + esc(d.model) : ''} (${esc(d.dev_type || '기타')})</option>`).join('');
  $('ri-parent').value = it ? (it.parent_device_id || '') : '';
  $('ri-ext').value = it && it.kind === '확장 장치' ? it.label : '';
  $('ri-model').value = it ? (it.model || '') : '';
  const devs = it && it.device ? [it.device] : _rkData.unplaced;
  $('ri-dev').innerHTML = (it ? '' : '<option value="">-- 장비 선택 --</option>') + devs.map(d => `<option value="${d.id}">${esc(d.name)}${d.model ? ' · ' + esc(d.model) : ''}</option>`).join('');
  $('ri-dev').value = it && it.device ? it.device.id : (devId || '');
  $('ri-dev').disabled = !!it; $('ri-dev-hint').style.display = it ? 'none' : '';
  $('ri-label').value = it ? it.label : '';
  $('ri-memo').value = it ? it.memo : '';
  $('ri-size').value = it ? it.u_size : 1;
  $('ri-pos').value = it ? it.u_pos : (u || '');
  $('ri-del').style.display = it ? '' : 'none';
  $('ri-save').textContent = it ? '저장' : '랙에 놓기';
  rackItemKind(!!it);
  if(!it && devId) rackItemDev();
  _riWhere();
  openModal('modal-rack-item');
}
// 저장하면 어디에 놓이는지 창 아래에 한 줄로 (새로 놓을 때 시작 위치를 자동으로 채우므로 분명히 보여 준다)
function _riWhere(){
  const rack = _rkData.racks.find(r => r.id === $('ri-rack').value), p = Number($('ri-pos').value), n = Number($('ri-size').value) || 1;
  const isNew = !$('ri-id').value;
  $('ri-where').innerHTML = !rack || !p ? (isNew ? '시작 위치를 넣으면 그 자리에 놓입니다' : '')
    : `${isNew ? '<b>[랙에 놓기]</b>를 누르면' : '저장하면'} <b>${esc(rack.name)}</b> 랙 <b>${n > 1 ? `${p}~${p + n - 1}U` : `${p}U`}</b> 자리에 ${isNew ? '놓입니다' : '옮겨집니다'}`
      + (isNew ? ' · 높이는 랙에 놓인 자리의 값이라, 놓지 않고 높이만 저장할 수는 없습니다' : '');
}
function rackItemKind(keep){
  const k = $('ri-kind').value;
  $('ri-dev-row').style.display = k === '장비' ? '' : 'none';
  $('ri-label-row').style.display = k === '장비' || k === '확장 장치' ? 'none' : '';
  $('ri-ext-row').style.display = k === '확장 장치' ? '' : 'none';
  if(keep !== true && k === '확장 장치'){ if(!$('ri-ext').value) $('ri-ext').value = 'I/O 드로어'; riExtType(); }
  else if(keep !== true && k !== '장비') $('ri-size').value = (RACK_KIND_FACE[k] || [0, 1])[1];
  if(typeof _riWhere === 'function') _riWhere();
}
function riExtType(){ $('ri-size').value = $('ri-ext').value === 'I/O 드로어' ? 4 : 2; _riWhere(); }   // 종류 기본 높이
function riExtModel(){   // 목록의 모델을 고르면 종류·높이도
  const m = RK_EXT_MODELS.find(x => x[0] === $('ri-model').value.trim()); if(!m) return;
  $('ri-ext').value = m[1]; $('ri-size').value = m[2]; _riWhere();
}
function rackItemDev(){   // 장비를 고르면 높이 = 사진·모델 기본값, 위치가 비었으면 들어갈 첫 자리(위에서부터)
  const d = _rkData.unplaced.find(x => x.id === $('ri-dev').value); if(!d) return;
  const size = rackDefaultU(d); $('ri-size').value = size;
  setTimeout(_riWhere, 0);
  const rack = _rkData.racks.find(r => r.id === $('ri-rack').value);
  const want = Number($('ri-pos').value);
  if(want && rack && _rkFree(rack, want - size + 1, size) && want - size + 1 >= 1){ $('ri-pos').value = want - size + 1; return; }
  if(want && rack && _rkFree(rack, want, size)) return;
  for(let p = rack.size - size + 1; p >= 1; p--) if(_rkFree(rack, p, size)){ $('ri-pos').value = p; return; }
}
async function saveRackItem(){
  const id = $('ri-id').value, kind = $('ri-kind').value;
  const body = {rack_id: $('ri-rack').value, u_pos: Number($('ri-pos').value), u_size: Number($('ri-size').value), label: $('ri-label').value.trim(), memo: $('ri-memo').value.trim()};
  if(!body.u_pos){ toast('시작 위치(U)를 입력하세요'); return; }
  if(!id && kind === '장비' && !$('ri-dev').value){ toast('장비를 고르세요'); return; }
  if(kind === '확장 장치'){
    if(!$('ri-parent').value){ toast('확장 장치를 붙일 본체 장비를 고르세요'); return; }
    Object.assign(body, {parent_device_id: $('ri-parent').value, model: $('ri-model').value.trim(), label: $('ri-ext').value.trim() || '확장 장치'});
  }
  try {
    if(id) await _apiSend('PATCH', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/items/${id}`, body);
    else await _apiSend('POST', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/${body.rack_id}/items`, {...body, kind, device_id: kind === '장비' ? $('ri-dev').value : ''});
  } catch(e){ toast(e.message); return; }
  closeModal('modal-rack-item'); loadRacks();
}
async function deleteRackItem(){
  const id = $('ri-id').value;
  if(!confirm('랙에서 뺄까요? (장비 리스트의 장비는 그대로 남습니다)')) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/items/${id}`); } catch(e){ toast(e.message); return; }
  closeModal('modal-rack-item'); loadRacks();
}



// ── 지원 계약 (사이트 상세 '지원 계약' 탭, routers/contracts.py · support.py) ──────────────
// 종류: 워런티(신규 납품) / 백계약(파트만 벤더 계약) / 자체 유지보수(자체 부품). 계약마다 장비 여러 대.
// 장비의 '지금 지원' = 기간 안 계약 중 가장 늦게 끝나는 것 → 없으면 최근에 끝난 계약 → 계약이 없으면 워런티 만료일 칸.
const SUP_KINDS = ['워런티', '백계약', '자체 유지보수'];
const SUP_CLS = {'워런티': 'b-blue', '백계약': 'b-purple', '자체 유지보수': 'b-green'};
const _supShort = k => k === '자체 유지보수' ? '자체' : (k || '');
function _supDays(n){ return n === null || n === undefined ? '' : n < 0 ? '만료' : 'D-' + n; }
function _supBadge(sp){
  if(!sp) return '<span class="dev-muted">-</span>';
  const n = sp.days, warn = !sp.next && n !== null && n !== undefined && n <= 90;   // 다음 계약이 있으면 경고 안 함
  return `<span class="badge ${SUP_CLS[sp.kind] || 'b-gray'}">${esc(_supShort(sp.kind))}</span>`
    + (warn ? ` <span class="badge ${n <= 30 ? 'b-red' : 'b-amber'}">${_supDays(n)}</span>`
            : `<br><span class="dev-muted">~${esc(sp.next ? sp.next.end : sp.end || '')}${sp.next ? ' (' + esc(_supShort(sp.next.kind)) + ')' : ''}</span>`);
}
function _supTip(sp){
  if(!sp) return '지원 정보 없음 — 지원 계약 탭에서 연결하거나 워런티 만료일을 넣으세요';
  return [sp.kind + (sp.source === 'device' ? ' (장비의 워런티 만료일 칸)' : ''), sp.title, sp.vendor && '계약처 ' + sp.vendor,
          sp.contract_no && '계약번호 ' + sp.contract_no, sp.sla && '지원 수준 ' + sp.sla, '종료 ' + (sp.end || '-'),
          sp.next && `다음: ${sp.next.kind} ${sp.next.start || ''} ~ ${sp.next.end}`].filter(Boolean).join('\n');
}
let _ctData = {contracts: [], no_support: [], site_contract: {}}, _ctKind = '', _ctSel = new Set();
async function loadContracts(){
  const sid = currentSiteId;
  let d; try { d = await _apiSend('GET', `/api/engineers/${ENG_ID}/sites/${sid}/contracts`); } catch(e){ $('contract-table').innerHTML = `<div class="empty" style="color:var(--red-600)">${esc(e.message)}</div>`; return; }
  if(sid !== currentSiteId) return;
  _ctData = d; _siteTabCnt('contracts', d.contracts.length || '');
  drawContracts();
}
function ctSetKind(k){ _ctKind = k; drawContracts(); }
function drawContracts(){
  const el = $('contract-table'), all = _ctData.contracts, devName = id => (_siteDevs.find(d => d.id === id) || {}).name || '';
  $('ct-kind-tabs').innerHTML = [['', `전체 ${all.length}`], ...SUP_KINDS.map(k => [k, `${k} ${all.filter(c => c.kind === k).length}`])]
    .map(([k, l]) => `<button class="svh-tab ${k === _ctKind ? 'active' : ''}" onclick="ctSetKind('${k}')">${esc(l)}</button>`).join('');
  const q = ($('ct-search').value || '').trim().toLowerCase();
  const list = all.filter(c => (!_ctKind || c.kind === _ctKind)
    && (!q || [c.title, c.vendor, c.contract_no, c.sla, c.memo, ...c.device_ids.map(devName)].some(v => (v || '').toLowerCase().includes(q))));
  const none = '<span class="dev-muted">-</span>';
  const ns = _ctData.no_support;
  const foot = ns.length ? `<div class="dev-foot ct-nosup" title="${esc(ns.map(d => d.name + (d.last ? ` (${d.last.kind} ${d.last.end} 종료)` : '')).join('\n'))}">지원이 없거나 끝난 장비 <b>${ns.length}</b>대 (철수 제외): ${esc(ns.slice(0, 8).map(d => d.name).join(', '))}${ns.length > 8 ? ' 외' : ''}</div>` : '';
  if(!all.length){ el.innerHTML = '<div class="empty">지원 계약이 없습니다. <b>+ 계약 추가</b>로 워런티·백계약·자체 유지보수 계약을 등록하고 장비를 연결하세요.</div>' + foot; return; }
  if(!list.length){ el.innerHTML = '<div class="empty">조건에 맞는 계약이 없습니다</div>' + foot; return; }
  const left = c => c.days === null ? none
    : c.renewed ? `<span class="dev-muted" title="연결된 장비가 모두 더 늦게 끝나는 다른 계약으로 이어짐">이어짐</span>`
    : c.days < 0 ? '<span class="badge b-red">만료</span>'
    : c.days <= 90 ? `<span class="badge ${c.days <= 30 ? 'b-red' : 'b-amber'}">D-${c.days}</span>` : `<span class="dev-muted">D-${c.days}</span>`;
  el.innerHTML = `<div class="dev-wrap"><table class="dev-tbl">
    <colgroup><col style="width:96px"><col style="width:22%"><col style="width:20%"><col style="width:11%"><col style="width:16%"><col style="width:72px"><col><col style="width:62px"></colgroup>
    <thead><tr><th>종류</th><th>계약명</th><th>계약처 · 계약번호</th><th>지원 수준</th><th>기간</th><th>남은 기간</th><th>장비</th><th class="act-h r">관리</th></tr></thead><tbody>
    ${list.map(c => { const names = c.device_ids.map(devName).filter(Boolean);
      return `<tr class="clickable${c.renewed || (c.days !== null && c.days < 0) ? ' ct-past' : ''}" onclick="openContract('${c.id}')">
      <td><span class="badge ${SUP_CLS[c.kind] || 'b-gray'}">${esc(c.kind)}</span></td>
      <td class="dev-name" title="${esc(c.title + (c.memo ? '\n' + c.memo : ''))}">${c.title ? esc(c.title) : none}</td>
      <td title="${esc([c.vendor, c.contract_no].filter(Boolean).join(' · '))}">${esc([c.vendor, c.contract_no].filter(Boolean).join(' · ')) || none}</td>
      <td title="${esc(c.sla)}">${c.sla ? esc(c.sla) : none}</td>
      <td>${esc(c.start_date ? c.start_date.slice(2) + ' ~ ' : '~ ')}${esc(c.end_date.slice(2))}</td>
      <td>${left(c)}</td>
      <td title="${esc(names.join('\n'))}"><b>${names.length}</b>대${names.length ? ' · ' + esc(names.slice(0, 4).join(', ')) + (names.length > 4 ? ' 외' : '') : ''}</td>
      <td class="dev-act" onclick="event.stopPropagation()">
        <button class="icon-btn edit" title="수정" onclick="openContract('${c.id}')">${ICO_EDIT}</button>
        <button class="icon-btn del" title="삭제" onclick="deleteContract('${c.id}')">${ICO_DEL}</button></td></tr>`; }).join('')}
  </tbody></table></div>
  <div class="dev-foot">${list.length !== all.length ? `${list.length} / ${all.length}건 표시 · ` : `${all.length}건 · `}줄을 누르면 수정 · 장비의 지원은 기간 안 계약 중 가장 늦게 끝나는 것으로 봅니다</div>${foot}`;
}
const CT_HINT = {
  '워런티': '신규 납품 장비의 벤더 워런티. 저장하면 연결한 장비의 워런티 만료일 칸도 이 종료일로 맞춥니다.',
  '백계약': '고객 유지보수 중 파트만 벤더(총판)와 맺은 계약. 장애 때 파트 요청처·계약번호를 확인하는 데 씁니다.',
  '자체 유지보수': '자체 부품으로 하는 유지보수 계약 기간. 사이트의 유지보수 계약 기간을 기본값으로 넣습니다.'};
function contractKindChanged(){
  const k = $('ct-kind').value;
  $('ct-kind-hint').textContent = CT_HINT[k] || '';
  $('ct-vendor-l').textContent = k === '자체 유지보수' ? '계약처 (고객사)' : '계약처 (벤더·총판)';
  if(!$('ct-id').value && k === '자체 유지보수' && !$('ct-start').value && !$('ct-end').value){
    $('ct-start').value = _ctData.site_contract.start || ''; $('ct-end').value = _ctData.site_contract.end || '';
  }
}
function openContract(id){
  const c = id ? _ctData.contracts.find(x => x.id === id) : null;
  $('ct-title').textContent = c ? '지원 계약 수정' : '지원 계약 추가';
  $('ct-id').value = c ? c.id : '';
  $('ct-kind').value = c ? c.kind : '워런티';
  $('ct-name').value = c ? c.title : ''; $('ct-vendor').value = c ? c.vendor : ''; $('ct-no').value = c ? c.contract_no : '';
  $('ct-start').value = c ? c.start_date : ''; $('ct-end').value = c ? c.end_date : ''; $('ct-sla').value = c ? c.sla : '';
  $('ct-memo').value = c ? c.memo : ''; $('ct-dev-q').value = '';
  _ctSel = new Set(c ? c.device_ids : []);
  $('ct-del').style.display = c ? '' : 'none';
  contractKindChanged(); _ctDrawDevs();
  openModal('modal-contract');
}
function _ctDrawDevs(){
  const q = $('ct-dev-q').value.trim().toLowerCase(), cid = $('ct-id').value;
  const devs = _siteDevs.filter(d => (d.status !== '철수' || _ctSel.has(d.id)) && (!q || [d.name, d.model, d.serial_no].some(v => (v || '').toLowerCase().includes(q))));
  const groups = {};
  devs.forEach(d => (groups[d.dev_type || '기타'] ||= []).push(d));
  const keys = Object.keys(groups).sort((a, b) => _devTypeIdx(a) - _devTypeIdx(b));
  $('ct-dev-list').innerHTML = keys.length ? keys.map(k => `<div class="en-devgrp">${esc(k)} <span>${groups[k].length}</span></div>`
    + groups[k].map(d => { const sp = d.support, other = sp && sp.contract_id !== cid ? `${_supShort(sp.kind)} ${(sp.end || '').slice(2)}` : '';
      return `<label class="en-devitem${_ctSel.has(d.id) ? ' on' : ''}"><input type="checkbox" ${_ctSel.has(d.id) ? 'checked' : ''} onchange="ctDevToggle('${d.id}')">
        <b>${esc(d.name)}</b><span class="en-devmeta">${esc([d.model, d.serial_no].filter(Boolean).join(' · '))}</span>${other ? `<span class="en-devmeta" style="margin-left:auto;flex-shrink:0" title="지금 지원">지금: ${esc(other)}</span>` : ''}</label>`; }).join('')).join('')
    : '<div class="en-devnone" style="padding:12px">장비가 없습니다</div>';
  $('ct-dev-cnt').textContent = `${_ctSel.size}대 선택`;
}
function ctDevToggle(id){ _ctSel.has(id) ? _ctSel.delete(id) : _ctSel.add(id); _ctDrawDevs(); }
async function saveContract(){
  const id = $('ct-id').value, body = {kind: $('ct-kind').value, title: $('ct-name').value.trim(), vendor: $('ct-vendor').value.trim(),
    contract_no: $('ct-no').value.trim(), sla: $('ct-sla').value.trim(), start_date: $('ct-start').value, end_date: $('ct-end').value,
    memo: $('ct-memo').value, device_ids: [..._ctSel]};
  if(!body.end_date){ toast('종료일(만료일)을 입력하세요'); return; }
  try { await _apiSend(id ? 'PUT' : 'POST', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/contracts${id ? '/' + id : ''}`, body); }
  catch(e){ toast(e.message); return; }
  closeModal('modal-contract'); toast('저장했습니다');
  await loadDevices(); loadContracts();   // 장비의 지원 칸·워런티 만료일도 바뀜
}
async function deleteContract(id){
  id = id || $('ct-id').value;
  const c = _ctData.contracts.find(x => x.id === id);
  if(!c || !confirm(`'${c.title || c.kind}' 계약을 삭제할까요?\n장비는 그대로 남습니다.`)) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/contracts/${id}`); } catch(e){ toast(e.message); return; }
  closeModal('modal-contract'); await loadDevices(); loadContracts();
}


// ── 랙 앞문 부착용 A4 출력 (새 창 → 인쇄/PDF로 저장) ──────────────
// 랙 1개 = A4 세로 1장: 위 랙 이름·사이트·전산실·위치·사용 U / 왼쪽 랙 그림(장비 앞면) / 오른쪽 표(U · 시스템명 · 장비명)가
// U 줄에 맞춰 나란히 / 아래 출력일. S/N 은 넣지 않는다(고객사 랙에 붙임). all = 지금 전산실(탭)의 랙 모두.
function rkPrint(all){
  const rooms = _rkData.rooms, site = (_sites.find(x => x.id === currentSiteId) || {}).name || '';
  const pool = rooms.length ? _rkData.racks.filter(_rkInRoom) : _rkData.racks;
  const onF = r => r.floor_x !== null && r.floor_x !== undefined;
  const racks = all ? pool.slice().sort((a, b) => (onF(b) - onF(a)) || ((a.floor_y ?? 0) - (b.floor_y ?? 0)) || ((a.floor_x ?? 0) - (b.floor_x ?? 0)) || a.name.localeCompare(b.name, 'ko', {numeric: true}))
                    : _rkData.racks.filter(r => r.id === _rkSel);
  if(!racks.length){ toast('출력할 랙이 없습니다'); return; }
  const today = _ymd(new Date());
  const page = r => {
    const used = r.items.reduce((n, i) => n + i.u_size, 0), nDev = r.items.filter(i => i.device).length;
    const room = rooms.find(x => x.id === r.room_id);
    const pos = (topU, n) => `top:calc(var(--u) * ${r.size - topU});height:calc(var(--u) * ${n})`;   // topU = 그 칸의 맨 위 U
    let rail = '', items = '', rows = '';
    for(let n = r.size; n >= 1; n--) rail += `<div>${n}</div>`;
    for(let k = 1; k < r.size; k++) items += `<i class="ul" style="top:calc(var(--u) * ${k})"></i>`;   // U 칸 선 (배경 무늬는 소수점 px 에서 들쭉날쭉)
    // 오른쪽 표: 장비 칸 + 이어진 빈 칸은 한 칸으로 묶어 흐리게
    const at = {}; r.items.forEach(i => { for(let u = i.u_pos; u < i.u_pos + i.u_size; u++) at[u] = i; });
    for(let u = r.size; u >= 1;){
      if(at[u]){ u -= at[u].u_size; continue; }
      let lo = u; while(lo > 1 && !at[lo - 1]) lo--;
      const n = u - lo + 1;
      rows += `<div class="row free" style="${pos(u, n)}"><span class="u">${n > 1 ? `${u}<i>–</i>${lo}` : u}</span><span class="sys">${n > 1 ? `빈 칸 ${n}U` : ''}</span><span></span></div>`;
      u = lo - 1;
    }
    r.items.forEach(it => {
      const d = it.device, topU = it.u_pos + it.u_size - 1, p = pos(topU, it.u_size);
      items += `<div class="dev" style="${p}">${_rkFace(it)}</div>`;
      const sys = _rkName(it), model = _rkMain(it) ? _rkModel(it) : (it.label ? it.kind : '');
      rows += `<div class="row ${_rkMain(it) ? 'on' : 'etc'}${it.u_size > 1 ? ' multi' : ''}" style="${p}">
        <span class="u">${it.u_size > 1 ? `${topU}<i>–</i>${it.u_pos}` : it.u_pos}</span><span class="sys">${esc(sys)}</span><span class="mdl">${esc(model)}</span></div>`;
    });
    return `<section class="sheet">
      <header>
        <div class="hl"><div class="name">${esc(r.name)}</div><div class="size">${r.size}U RACK</div></div>
        <div class="hr"><div class="site">${esc(site)}</div>
          <div class="loc">${esc([room ? room.name : '', r.location].filter(Boolean).join(' · ')) || '&nbsp;'}</div>
          <div class="use"><span>사용 <b>${used}</b> / ${r.size}U</span><span>장비 <b>${nDev}</b>대</span></div></div>
      </header>
      <div class="body" style="--u:calc(var(--h) / ${r.size})">
        <div class="hd"><span class="hrack">FRONT</span><span class="u">U</span><span>시스템명</span><span>장비명</span></div>
        <div class="grid">
          <div class="rack"><div class="rail">${rail}</div><div class="slots">${items}</div><div class="rail r"></div></div>
          <div class="tbl">${rows}</div>
        </div>
      </div>
      <footer><span>${esc(site)} · ${esc(r.name)}</span><span>출력일 ${today} · 장비를 옮기거나 바꾸면 다시 출력해 주세요</span></footer>
    </section>`;
  };
  const css = `
  @page{size:A4 portrait;margin:9mm 10mm}
  *{box-sizing:border-box;-webkit-print-color-adjust:exact;print-color-adjust:exact}
  html,body{margin:0;background:#e2e8f0;font-family:'Malgun Gothic','맑은 고딕','Noto Sans KR','Noto Sans CJK KR',sans-serif;color:#0f172a}
  .bar{position:sticky;top:0;z-index:5;display:flex;gap:10px;align-items:center;padding:10px 16px;background:#fff;border-bottom:1px solid #cbd5e1;font-size:13px}
  .bar button{padding:7px 16px;border:0;border-radius:6px;background:#2563eb;color:#fff;font-weight:700;font-size:13px;cursor:pointer;font-family:inherit}
  .bar span{color:#64748b}
  .sheet{width:190mm;height:279mm;margin:12px auto;background:#fff;display:flex;flex-direction:column;page-break-after:always;break-after:page;overflow:hidden}
  .sheet:last-child{page-break-after:auto;break-after:auto}
  @media screen{.sheet{padding:0;box-shadow:0 2px 10px rgba(15,23,42,.12)}}
  header{display:flex;justify-content:space-between;align-items:flex-end;padding:0 0 3mm;border-bottom:.7mm solid #0f172a}
  .hl .name{font-size:30pt;font-weight:800;letter-spacing:-.6px;line-height:1}
  .hl .size{margin-top:1.6mm;font:700 8.5pt Arial,sans-serif;letter-spacing:1.6px;color:#64748b}
  .hr{text-align:right}
  .hr .site{font-size:12.5pt;font-weight:700}
  .hr .loc{font-size:9.5pt;color:#475569;margin-top:.6mm}
  .hr .use{display:flex;gap:4mm;justify-content:flex-end;font-size:9pt;color:#475569;margin-top:1.2mm}
  .hr .use b{color:#0f172a;font-size:10.5pt}
  .body{flex:1;display:flex;flex-direction:column;padding-top:3.5mm;--h:237mm}
  .hd{display:grid;grid-template-columns:76mm 4mm 14mm 1.55fr 1fr;height:6mm;align-items:end;padding-bottom:1.2mm;font-size:8.5pt;font-weight:700;color:#475569;border-bottom:.35mm solid #0f172a}
  .hd span{padding-left:2.5mm}.hd span:first-child{grid-column:1}.hd .u{grid-column:3;text-align:center;padding:0}
  .hd .hrack{text-align:center;padding:0;font:700 7.5pt Arial,sans-serif;letter-spacing:1.4px;color:#94a3b8}
  .grid{display:grid;grid-template-columns:76mm 4mm 1fr;height:var(--h);margin-top:1.2mm}
  .rack{display:flex;background:#334155;border-radius:.8mm;height:var(--h);grid-column:1}
  .rail{width:6mm;display:flex;flex-direction:column;color:#cbd5e1;font:600 6.3pt Arial,sans-serif}
  .rail div{height:var(--u);display:flex;align-items:center;justify-content:center}
  .rail.r{width:2.5mm}
  .slots{position:relative;flex:1;background:#f8fafc}
  .slots .ul{position:absolute;left:0;right:0;height:0;border-top:.2mm solid #e2e8f0}
  .dev{position:absolute;left:0;right:0;overflow:hidden}
  .dev svg{display:block;width:100%;height:100%}
  .tbl{position:relative;height:var(--h);grid-column:3}
  .row{position:absolute;left:0;right:0;display:grid;grid-template-columns:14mm 1.55fr 1fr;align-items:center;border-bottom:.2mm solid #e2e8f0}
  .row span{padding:0 2.5mm;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .row .u{text-align:center;padding:0;font:700 8pt Arial,sans-serif;color:#0f172a}
  .row .u i{font-style:normal;color:#94a3b8;margin:0 .4mm}
  .row.on,.row.etc{border-bottom:.25mm solid #94a3b8}
  .row.on .sys{font-weight:800;font-size:9.5pt}
  .row.on .mdl{font-size:8.5pt;color:#475569}
  .row.multi .sys{font-size:11pt;white-space:normal;line-height:1.2;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
  .row.multi .mdl{white-space:normal;line-height:1.25;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
  .row.etc .sys{font-size:8.5pt;color:#64748b;font-weight:600}
  .row.etc .mdl{font-size:8pt;color:#94a3b8}
  .row.free .u{color:#94a3b8;font-weight:600;font-size:7pt}
  .row.free .sys{font-size:8pt;color:#94a3b8;letter-spacing:.5px}
  .row.free{border-bottom-color:#94a3b8}
  footer{display:flex;justify-content:space-between;font-size:7.5pt;color:#94a3b8;padding-top:2mm;margin-top:auto}
  @media print{html,body{background:#fff}.bar{display:none}.sheet{margin:0;box-shadow:none}}`;
  const w = window.open('', '_blank');
  if(!w){ toast('팝업이 막혀 있습니다 — 이 사이트의 팝업을 허용해 주세요'); return; }
  w.document.write(`<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>${esc(site)} 랙 실장도</title><style>${css}</style></head><body>
    <div class="bar"><button onclick="window.print()">인쇄 / PDF로 저장</button>
      <span>A4 세로 · 랙 ${racks.length}개 = ${racks.length}장 · 인쇄 창에서 '머리글과 바닥글'을 끄고 배율은 100%(기본)로 두세요</span></div>
    ${RK_DEFS}${racks.map(page).join('')}</body></html>`);
  w.document.close();
}
