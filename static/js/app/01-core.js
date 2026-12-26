// SE Portal 화면 스크립트 — 공통 도우미·창 규칙·로그인·계정 관리·아침 알림·메뉴 이동
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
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

// 쓰기(post/patch/del)는 서버가 거절하면(4xx·5xx) 오류를 던진다 → 부르는 곳은 try/catch 로 e.message(서버 detail)를 보여 준다.
// get 은 예전처럼 응답 JSON 을 그대로 돌려준다(실패 응답을 받아 빈 목록으로 그리는 화면이 많음).
async function _apiWrite(url, opt){
  const r = await fetch(url, opt);
  let data = null; try { data = await r.json(); } catch(e) {}
  if(!r.ok){
    throw new Error((data && typeof data.detail === 'string') ? data.detail
      : r.status === 401 ? '로그인이 필요합니다. 다시 로그인해주세요.' : `서버 오류 (HTTP ${r.status})`);
  }
  return data;
}
const _jsonOpt = (method, d) => ({method, headers:{'Content-Type':'application/json'}, body:JSON.stringify(d)});
const api = {
  get:   url     => fetch(url).then(r=>r.json()),
  post:  (url,d) => _apiWrite(url, _jsonOpt('POST', d)),
  patch: (url,d) => _apiWrite(url, _jsonOpt('PATCH', d)),
  del:   url     => _apiWrite(url, {method:'DELETE'}),
};

// ms = 보여 줄 시간(긴 안내 글은 길게). 앞 안내가 아직 떠 있으면 그 타이머는 지워 새 글이 일찍 사라지지 않게
function toast(msg, ms){const e=$('toast');e.textContent=msg;e.classList.add('show');clearTimeout(e._t);e._t=setTimeout(()=>e.classList.remove('show'),ms||2200)}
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
  // api.post 는 서버가 거절(4xx)해도 오류를 던진다 — 비밀번호 틀림·잠김·승인 대기 이유를 그대로 보여 줌.
  // 응답 자체가 없을 때(fetch 실패 TypeError)만 연결 안내
  try { r=await api.post('/api/auth/login',{username,password}); }
  catch(e){ $('login-err').textContent=e instanceof TypeError?'서버에 연결하지 못했습니다':(e.message||'로그인 실패'); return }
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
  let r;   // 거절(이미 있는 아이디 등)도 오류로 온다 — 예전에는 잡지 않아 화면에 아무 반응이 없었음
  try { r=await api.post('/api/auth/register',{username,password,engineer_name,dept,position,email}); }
  catch(e){ $('reg-err').textContent=e instanceof TypeError?'서버에 연결하지 못했습니다':(e.message||'가입 실패'); return }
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
    <td>${esc(u.name)}${u.is_admin ? ' <span class="badge b-blue">관리자</span>' : ''}${u.is_lead ? ' <span class="badge b-purple">팀장</span>' : ''}${u.is_inv ? ' <span class="badge b-gray">재고 담당</span>' : ''}</td>
    <td>${esc(u.username)}</td><td>${esc(u.dept || '-')}</td><td>${esc(u.position || '-')}</td>
    <td title="${esc(u.email)}" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(u.email || '-')}</td>
    <td>${esc(u.created_at || '-')}</td>
    <td class="c">${u.state === '사용 중' ? `<input type="checkbox" ${u.is_lead ? 'checked' : ''} title="팀장: '팀 관리' 메뉴(팀 주간보고서·팀 야간·휴일 지원·팀 지원이력)를 봅니다" onchange="userLead('${u.id}', this.checked)">` : '-'}</td>
    <td class="c">${u.state === '사용 중' ? `<input type="checkbox" ${u.is_inv ? 'checked' : ''} title="재고 담당: 재고 관리의 품목 추가·입고·수량 조정·보관 위치를 고칩니다 (출고·반납은 누구나)" onchange="userInv('${u.id}', this.checked)">` : '-'}</td>
    <td class="c">${act(u)}</td></tr>`;
  $('users-list').innerHTML = `<table class="cl-table sm-table sh-table sh-inhead">
    <colgroup><col style="width:96px"><col style="width:15%"><col style="width:11%"><col style="width:11%"><col style="width:8%"><col><col style="width:130px"><col style="width:60px"><col style="width:76px"><col style="width:150px"></colgroup>
    <thead><tr><th class="c">상태</th><th>이름</th><th>아이디</th><th>부서</th><th>직급</th><th>이메일</th><th>가입 신청</th><th class="c">팀장</th><th class="c">재고 담당</th><th class="c">관리</th></tr></thead>
    <tbody>${list.map(row).join('')}</tbody></table>`;
}
async function userLead(id, on){
  try { await _apiSend('POST', `/api/auth/users/${id}/lead`, {on}); toast(on ? '팀장으로 지정했습니다 (그 계정은 다시 로그인하거나 새로고침하면 메뉴가 보입니다)' : '팀장 지정을 풀었습니다'); }
  catch(e){ toast('처리 실패: ' + e.message); }
  const me = await api.get('/api/auth/me').catch(() => null);
  if(me && IS_LEAD !== !!me.is_lead){ IS_LEAD = !!me.is_lead; document.querySelectorAll('.nav-item[data-lead], .nav-group[data-lead]').forEach(n => n.style.display = IS_LEAD ? '' : 'none'); }
  renderUsers();
}
async function userInv(id, on){
  try { await _apiSend('POST', `/api/auth/users/${id}/inv`, {on}); toast(on ? '재고 담당으로 지정했습니다' : '재고 담당 지정을 풀었습니다'); }
  catch(e){ toast('처리 실패: ' + e.message); }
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
  $('pf-dept').value = p.dept; $('pf-position').value = p.position; $('pf-email').value = p.email; $('pf-slack').value = p.slack_id || '';
  $('pf-err').textContent = '';
  openModal('modal-profile');
  $('pf-dept').focus();
}
async function saveProfile(){
  const dept=$('pf-dept').value.trim(), position=$('pf-position').value.trim(), email=$('pf-email').value.trim(), err=$('pf-err');
  if(!dept||!position||!email){err.textContent='부서, 직급, 이메일을 모두 입력해주세요';return}
  if(!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)){err.textContent='이메일 형식이 올바르지 않습니다';return}
  try { await _apiSend('PUT','/api/auth/profile',{dept,position,email,slack_id:$('pf-slack').value.trim()}); }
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
// 대시보드 머리말: 큰 날짜(오늘) + "이름 님 · 사이트 n곳 · 장비 n대 · 이번 주 n건 중 m건 완료"(#dash-sub 는 renderDashWeek 가 채움)
function _dashHead(d){
  const now = new Date();
  const dot = '<span class="dash-h-dot"></span>';
  $('dash-title').innerHTML = `
    <div class="dash-h-main">
      <div class="dash-h-title">${now.getMonth()+1}월 ${now.getDate()}일 ${'일월화수목금토'[now.getDay()]}요일</div>
      <div class="dash-h-sub"><b>${esc(ENG_NAME)}</b> 님${d ? `${dot}사이트 ${d.site_count}곳${dot}장비 ${d.device_count}대` : ''}<span id="dash-sub"></span></div>
    </div>`;
}
function initApp(){
  $('auth-wrap').style.display='none';$('main-app').style.display='flex';
  $('sidebar-eng-name').textContent=ENG_NAME;
  const av=$('sidebar-avatar'); if(av) av.textContent=ENG_NAME.charAt(0);
  closeUserMenu();
  // 관리자 전용 메뉴(개발 체크리스트)는 관리자에게만 보인다. 서버도 관리자가 아니면 거절한다
  document.querySelectorAll('.nav-item[data-admin], .nav-group[data-admin]').forEach(n => n.style.display = IS_ADMIN ? '' : 'none');
  if(!IS_ADMIN && document.querySelector('.page.active[data-admin]')){ const n = document.querySelector('.nav-item[data-page="dashboard"]'); if(n) n.click(); }
  // 팀장 메뉴('팀 관리' 묶음)는 팀장에게만 (계정 관리에서 관리자가 지정, 서버도 팀장이 아니면 거절)
  document.querySelectorAll('.nav-item[data-lead], .nav-group[data-lead]').forEach(n => n.style.display = IS_LEAD ? '' : 'none');
  if(!IS_LEAD && document.querySelector('.page.active[data-lead]')){ const n = document.querySelector('.nav-item[data-page="dashboard"]'); if(n) n.click(); }
  if(IS_ADMIN) _usersBadge();
  _dashHead();
  // 새로고침해도 보던 화면으로: 주소 끝 #페이지 (없거나 권한 없는 화면이면 대시보드)
  _navTo(_navFromHash() || 'dashboard', true);
  setTimeout(vulPopCheck, 1500);   // 아침 보안 권고 팝업 (25-vulns.js, 9시 이후 하루 한 번)
}
// 주소의 #페이지 → 열 수 있는 메뉴면 그 이름
function _navFromHash(){
  // 깨진 퍼센트 인코딩('#%')이면 URIError — 잡지 않으면 로그인 직후 빈 화면이었음(대시보드로)
  let page = '';
  try { page = decodeURIComponent(location.hash.slice(1)); } catch(e) { return ''; }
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
// 휴대폰 폭에서 접힌 사이드바 열기·닫기 (메뉴를 고르면 닫힘)
function toggleNav(on){ document.body.classList.toggle('nav-open', on); }
document.querySelectorAll('.nav-item').forEach(el=>{
  el.addEventListener('click',()=>{
    document.body.classList.remove('nav-open');
    document.querySelectorAll('.nav-item').forEach(n=>n.classList.remove('active'));
    document.querySelectorAll('.page').forEach(p=>p.classList.remove('active'));
    el.classList.add('active');
    // 점검·기술지원·장애처리·전체 이력은 메뉴 하나(점검·지원·장애) + 화면 위 탭 — 숨긴 메뉴로 와도 보이는 메뉴를 켠다
    if(el.dataset.svc !== undefined) document.querySelector('.nav-item[data-svc]:not([data-svc-sub])')?.classList.add('active');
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
    if(page==='work-issues') renderWorkIssues();
    if(page==='weekly-report')  renderWeeklyReport();
    if(page==='team-report')    renderTeamReport();
    if(page==='team-night')     renderTeamNight();
    if(page==='team-history')   renderTeamHistory();
    if(page==='dev-checklist')  loadDevChecklist();
    if(page==='portal-plan')    renderPortalPlan();
    if(page==='users')          renderUsers();
    if(page==='gcal')           renderGcal();
    if(page==='lab')            renderLab();
    if(page==='eos')            renderEos();
    if(page==='license')        renderLicenses();
    if(page==='inventory')      renderInventory();
    if(page==='vulns')          renderVulns();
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

