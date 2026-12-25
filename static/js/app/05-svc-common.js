// SE Portal 화면 스크립트 — MOP 표 입력기 · 서비스 지원 목록 공통 · 기술지원 목록
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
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
// 여러 날 일정(end = 마지막 날)은 "~11/20" 을 붙이고, 마지막 날까지는 '오늘'(진행 중) — 지연은 마지막 날이 지나서부터(서버 database.past_due 와 같은 기준)
const _svcLast = (day, end) => end && end > day ? end : day;
function _svcDate(day, time, isDone, today, lateWord = '지연', end = ''){
  const last = _svcLast(day, end), multi = last !== day;
  const late = !isDone && day && last < today ? _daysBetween(last, today) : 0;
  const tip = [time && time !== '00:00' ? `${day} ${time}` : '', multi ? `${_smDateLabel(day)} ~ ${_smDateLabel(last)}` : ''].filter(Boolean).join(' · ');
  const md = v => `${Number(v.slice(5, 7))}/${Number(v.slice(8, 10))}`;      // 여러 날은 요일을 빼고 '12/19~12/21' (칸 폭 안에 지연 배지까지 들어가게, 요일은 title)
  return `<td class="sm-d"${tip ? ` title="${tip}"` : ''}>${!day ? '-' : multi ? `${md(day)}~${md(last)}` : _smDateLabel(day)}`
    + `${day && day <= today && today <= last && !isDone ? '<span class="badge b-blue">오늘</span>' : ''}${late ? `<span class="badge b-red">${lateWord} D+${late}</span>` : ''}</td>`;
}
// 구분 배지: 점검 / 기술지원·납품·유선원격·이전·기타 / 장애처리 — 세 목록에서 같은 이름·색
const SVC_KIND_CLS = {'점검': 'b-k-check', '장애처리': 'b-k-inc', '프로젝트': 'b-navy'};   // 기술지원 등 그 밖 = 파랑
const _svcKind = (t, title = '') => `<span class="badge ${SVC_KIND_CLS[t] || 'b-blue'}"${title ? ` title="${esc(title)}"` : ''}>${esc(t)}</span>`;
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
  await Promise.all([
    (async () => { try { _reviewIds = new Set((await api.get(`/api/engineers/${ENG_ID}/calendar/review`)).ids || []); } catch(e){} })(),
    _loadDocLinks()]);
}
// 이슈 문서 (routers/issuedocs.py) — 입력 id·장애 id → {n, follow}. 제목 옆 '이슈 문서 n' 배지(후속 조치가 남았으면 주황)
let _docLinks = {};
async function _loadDocLinks(){
  try { _docLinks = (await api.get(`/api/engineers/${ENG_ID}/issue-docs/links`)).ids || {}; } catch(e){}
}
const _svcDocs = id => { const d = _docLinks[id]; if(!d) return '';
  return `<span class="badge ${d.follow ? 'b-amber' : 'b-gray'} idoc-badge" onclick="event.stopPropagation();openEntry('${id}', undefined, 'docs')" title="작업 중 이슈를 정리한 문서 ${d.n}건${d.follow ? ` · 후속 조치 남음 ${d.follow}건` : ''} — 누르면 입력 창의 이슈 문서 탭">이슈 문서 ${d.n}</span>`; };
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
const _wpIsOverdue = (p, today) => p.status !== '완료' && !!_wpDay(p) && _svcLast(_wpDay(p), p.end_date) < today;   // 여러 날이면 마지막 날 기준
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
const WP_TYPES = ['기술지원', '납품', '유선원격', '이전', '실사', '기타'];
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
    // 최신 일정이 맨 위 (날짜 내림차순 — 12-25 사용자 요청), 같은 날은 사이트 이름 순
    .sort((a, b) => (b.work_date || '').localeCompare(a.work_date || '') || (a.site || '').localeCompare(b.site || '', 'ko'));

  const row = p => {
    const isDone = p.status === '완료', day = _wpDay(p), time = (p.work_date || '').slice(11, 16);
    return `<tr class="${isDone ? 'done' : ''} ${day === today ? 'today' : ''}" onclick="openEditWorkPlan('${p.id}')" style="cursor:pointer">
      ${_svcDate(day, time, isDone, today, '지연', p.end_date)}
      <td class="sm-s" title="${esc(p.site)}">${esc(p.site || '-')}</td>
      <td class="sm-t">${esc(p.title)}${_svcReview(p.id)}${_svcDocs(p.id)}${_wpImpactBadge(p.impact) ? ' ' + _wpImpactBadge(p.impact) : ''}
        ${p.purpose ? `<div class="wp-purpose" title="${esc(p.purpose)}">${esc(p.purpose)}</div>` : ''}</td>
      <td class="c"><div class="svc-kind">${p.from_schedule ? _svcKind('점검', '점검 일정에 함께 등록된 건 — 삭제는 점검 일정에서') : ''}${_wpTypes(p).map(t => _svcKind(t)).join('')}${_svcIncLink(p.id)}${_pcBadge(p)}</div></td>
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


// 퍼콜(건당 유상, 서버 Entry.percall) — 구분 칸 배지
const _pcBadge = x => (x && x.percall ? '<span class="badge b-amber" title="퍼콜 (건당 유상 지원)">퍼콜</span>' : '')
  + (x && x.night ? '<span class="badge b-gray" title="야간·휴일 지원 — 결재 문서 \'야간·휴일 지원\' 보고서에 들어감">야간·휴일</span>' : '');   // 퍼콜·야간·휴일 표시
// 동행·대신 점검(다른 엔지니어 사이트 점검, 서버 Entry.lead = 그 사이트 담당) — 구분 칸 배지
// lead_kind: 담당자가 작업자에 있으면 '동행'(함께 감), 없으면 '대신'(못 가서 대신 감 — 담당자 쪽 점검 현황에도 잡힘)
function _leadBadge(x){
  if(!x || !x.lead) return '';
  const k = x.lead_kind || '동행';
  const tip = k === '대신' ? `${x.lead} 담당 사이트를 대신 점검 (담당자 쪽 점검 현황·누락에도 점검함으로 잡힘)`
                           : `동행 점검 · 주 담당 ${x.lead} (사이트 점검 현황은 주 담당 쪽에 잡힘)`;
  return `<span class="badge b-gray" title="${esc(tip)}">${k}</span>`;
}

// 점검·지원·장애 화면 위 탭: 숨긴 메뉴를 누른 것과 같게 (주소 #화면·뒤로 가기 그대로)
function svcTab(page){
  document.querySelector(`.nav-item[data-page="${page}"]`)?.click();
}
