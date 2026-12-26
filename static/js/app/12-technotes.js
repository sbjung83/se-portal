// SE Portal 화면 스크립트 — 기술 노트
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── TECH NOTES ──────────────────────────────
const TN_CATS = ['OS/서버구축', 'HW장애/교체', '펌웨어/패치', 'Storage/SAN', '네트워크/케이블', '기타'];
const TN_CAT_CLS = {};   // 분류 배지는 모두 무채색(b-gray) — 색은 상태에만 씀
const TN_PAGE_SIZE = 20;
const ICO_PIN = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 17v5"/><path d="M9 10.76V6h6v4.76l2.5 3.24H6.5z"/><path d="M8 3h8"/></svg>`;
// 본문 양식 (작성 창 '양식 넣기') — 빈 본문이면 그대로, 아니면 커서 자리에 넣는다
const TN_TEMPLATES = {
  trouble: '## 증상\n- \n\n## 환경\n- 장비 / OS / 버전: \n\n## 원인\n- \n\n## 조치\n1. \n\n```\n# 명령어\n```\n\n## 확인\n- \n\n## 참고\n- ',
  procedure: '## 목적\n- \n\n## 사전 준비\n- [ ] 백업 확인\n- [ ] 작업 공지\n\n## 절차\n### 1. \n```\n\n```\n\n### 2. \n```\n\n```\n\n## 확인\n- \n\n## 원복 방법\n- ',
  commands: '## 명령어 모음\n\n| 목적 | 명령 |\n|---|---|\n|  | `` |\n\n### 상세\n```\n\n```',
};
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
// 만든 작업 한 줄: '12/01 사이트 - 제목'
function _tnEntryLabel(en){
  if(!en) return '';
  const d = (en.day || '').slice(5).replace('-', '/');
  return [d, [en.site, en.title].filter(Boolean).join(' - ')].filter(Boolean).join(' ');
}
// 마크다운 → HTML. **남길 것 목록**으로 거른다(지울 것 목록은 svg 링크·<base>·'java<탭>script:' 등이 빠져나갔음).
// 기술 노트·프로젝트 설명·라이선스 설명(관리자가 쓰고 모두가 봄)·포털 기획서가 같이 쓰고, 노트 초안에는 구글 캘린더 일정 설명도 들어온다.
const _TN_TAGS = new Set(('p br hr h1 h2 h3 h4 h5 h6 ul ol li blockquote pre code em strong b i u s del ins sup sub kbd mark '
  + 'a img table thead tbody tfoot tr th td input details summary span div').split(' '));
const _TN_DROP = 'script,style,iframe,frame,frameset,object,embed,applet,base,meta,link,form,button,select,textarea,'
  + 'svg,math,template,noscript,noembed,xmp,title,head,audio,video,source,track,canvas,dialog,portal';   // 안의 내용째 지움
const _TN_ATTRS = new Set(['href', 'src', 'alt', 'title', 'class', 'colspan', 'rowspan', 'align', 'start', 'type', 'checked', 'disabled', 'open']);
// 주소는 http·https·mailto 또는 스킴 없는 상대 주소만 (브라우저처럼 제어 문자·공백을 먼저 뺀 뒤 판단)
function _tnSafeUrl(v){
  const u = String(v).replace(/[\u0000- \u007f-\u009f]/g, '');
  return /^(https?:|mailto:)/i.test(u) || /^[^:/?#]*(?:[/?#]|$)/.test(u);
}
function _tnClean(root){
  root.querySelectorAll(_TN_DROP).forEach(x => x.remove());
  [...root.querySelectorAll('*')].reverse().forEach(x => {          // 안쪽부터 — 껍데기를 벗겨도 순회가 꼬이지 않게
    const tag = x.localName;
    if(!_TN_TAGS.has(tag) || x.namespaceURI !== 'http://www.w3.org/1999/xhtml'
       || (tag === 'input' && (x.getAttribute('type') || '').toLowerCase() !== 'checkbox')){
      x.replaceWith(...x.childNodes);                                // 모르는 태그(<vmid> 같은 글)는 글자만 남김
      return;
    }
    [...x.attributes].forEach(at => {
      const n = at.name.toLowerCase();
      if(!_TN_ATTRS.has(n) || ((n === 'href' || n === 'src') && !_tnSafeUrl(at.value))) x.removeAttribute(at.name);
    });
    if(tag === 'input') x.disabled = true;                           // 할 일 목록 체크칸은 보기만
  });
}
function _tnRender(el, body){
  if(!window.marked){ el.textContent = body || ''; return; }
  const tpl = document.createElement('template');
  tpl.innerHTML = marked.parse(body || '', {breaks: true, gfm: true});   // 줄바꿈은 쓴 그대로 유지
  _tnClean(tpl.content);
  tpl.content.querySelectorAll('a').forEach(x => { x.target = '_blank'; x.rel = 'noopener noreferrer'; });
  el.innerHTML = ''; el.appendChild(tpl.content);
  if(window.hljs) el.querySelectorAll('pre code').forEach(c => hljs.highlightElement(c));
}

// ── 첨부 파일 (서버는 이슈 문서와 같은 entry_files, kind=note) ──
// 저장한 노트는 고르는 즉시 올리고, 새 노트는 _tnPending 에 두었다가 저장 뒤 올린다. 보기·받기·바꾸기·삭제는 27-issuedocs.js.
let _tnPending = [];
const _tnFilesUrl = id => `/api/engineers/${ENG_ID}/technotes/${id}/files`;
function _tnFindFile(id){ return _allTechNotes.flatMap(n => n.files || []).find(f => f.id === id); }
function _tnFilesDraw(box, id){
  const files = (_allTechNotes.find(x => x.id === id) || {}).files || [], pend = id ? [] : _tnPending;
  const n = files.length + pend.length;
  $(box + '-cnt').textContent = n ? ` ${n}` : '';
  const rows = files.map(d => `<tr style="cursor:pointer" onclick="openIssueDoc('${d.id}')">
      <td class="idoc-name" title="${esc(d.filename)}">${esc(d.filename)}</td><td class="c">${_idocSize(d.size)}</td><td>${esc(d.uploaded_at)}</td>
      <td class="c cl-act" onclick="event.stopPropagation()"><button type="button" class="icon-btn edit" title="원본 받기" onclick="idocDownload('${d.id}')">${ICO_DOWN}</button><button type="button" class="icon-btn edit" title="파일 바꾸기 — 고친 파일로 바꿉니다" onclick="idocSwap('${d.id}')">${ICO_SWAP}</button><button type="button" class="icon-btn del" title="삭제" onclick="idocDelete('${d.id}')">${ICO_DEL}</button></td></tr>`)
    .concat(pend.map((f, i) => `<tr><td class="idoc-name" title="${esc(f.name)}">${esc(f.name)}</td><td class="c">${_idocSize(f.size)}</td>
      <td><span class="badge b-gray">저장하면 올림</span></td>
      <td class="c cl-act"><button type="button" class="icon-btn del" title="빼기" onclick="tnFileDrop(${i})">${ICO_DEL}</button></td></tr>`));
  $(box + '-list').innerHTML = !n ? '' : `<div class="cl-panel pj-panel"><table class="cl-table">
    <colgroup><col><col style="width:80px"><col style="width:160px"><col style="width:120px"></colgroup>
    <thead><tr><th>파일</th><th class="c">크기</th><th>올린 때</th><th class="c">관리</th></tr></thead>
    <tbody>${rows.join('')}</tbody></table></div>`;
}
function _tnFilesDrawOpen(){
  if($('modal-view-technote').classList.contains('open')) _tnFilesDraw('view-tn-files', _tnViewId);
  if($('modal-add-technote').classList.contains('open')) _tnFilesDraw('tn-files', $('tn-id').value);
}
// 첨부가 바뀐 뒤: 노트 목록을 다시 읽고(보던 쪽 그대로) 열린 창의 첨부만 다시 그림 — 쓰던 본문은 건드리지 않음
async function tnFilesReload(){
  try { _allTechNotes = await _apiSend('GET', `/api/engineers/${ENG_ID}/technotes`); } catch(e){ toast(e.message); return; }
  drawTechNotes();
  _tnFilesDrawOpen();
}
function tnFileDrop(i){ _tnPending.splice(i, 1); _tnFilesDraw('tn-files', ''); }
// 올리는 중에는 첨부 단추를 막는다. 올린 개수를 돌려줌
async function _tnFilesSend(id, files){
  const btns = [$('tn-files-up'), $('view-tn-files-up')];
  btns.forEach(b => b.disabled = true);
  try { return await _idocSend(_tnFilesUrl(id), files, '첨부 파일'); }
  finally { btns.forEach(b => b.disabled = false); }
}
async function tnFilesAdd(files, id){
  files = [...(files || [])];                       // 입력 칸을 비우면 원래 목록도 비므로 먼저 복사
  $('tn-files-file').value = ''; $('view-tn-files-file').value = '';
  if(!files.length) return;
  if(!id){ _tnPending.push(...files); _tnFilesDraw('tn-files', ''); return; }
  const ok = await _tnFilesSend(id, files);
  if(ok) toast(`파일 ${ok}개를 첨부했습니다`);
  await tnFilesReload();
}
// 창에 끌어다 놓기
[['modal-add-technote', () => $('tn-id').value], ['modal-view-technote', () => _tnViewId]].forEach(([m, id]) =>
  ['dragover', 'drop'].forEach(ev => $(m).addEventListener(ev, e => {
    if(!e.dataTransfer?.types?.includes('Files')) return;
    e.preventDefault();
    if(ev === 'drop' && !_tnSaving) tnFilesAdd(e.dataTransfer.files, id());
  })));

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

// 목록의 태그 칸: 앞 4개만(고른 태그는 맨 앞), 나머지는 '+N'(마우스를 올리면 전부) — 태그가 많아도 줄 높이가 늘지 않게
const TN_TAG_MAX = 4;
function _tnTagCell(n){
  const want = $('tn-tag').value, all = _tnTags(n);
  const tags = want && all.includes(want) ? [want, ...all.filter(g => g !== want)] : all;
  if(!tags.length) return '<span class="tn-none">-</span>';
  const chip = g => `<span class="tn-tag" title="이 태그만 보기" onclick="event.stopPropagation();tnSetTag(this.dataset.t)" data-t="${esc(g)}">#${esc(g)}</span>`;
  const rest = tags.slice(TN_TAG_MAX);
  return tags.slice(0, TN_TAG_MAX).map(chip).join('')
    + (rest.length ? `<span class="tn-tag more" title="${esc(rest.map(g => '#' + g).join(' '))}">+${rest.length}</span>` : '');
}
function tnSetTag(tag){ $('tn-tag').dataset.want = tag; drawTechNotes(1); }

// 정렬: 고정한 노트는 늘 맨 위
function _tnSorted(list){
  const how = $('tn-sort').value;
  const key = how === 'created' ? (n => n.created_at || '') : (n => n.updated_at || n.created_at || '');
  return [...list].sort((a, b) => (b.pinned - a.pinned)
    || (how === 'title' ? (a.title || '').localeCompare(b.title || '', 'ko', {numeric: true}) : key(b).localeCompare(key(a))));
}

function drawTechNotes(page){
  if(page) _tnPage = page;
  // 검색: 띄어쓴 낱말이 모두 들어간 노트 (제목·본문·태그·분류·첨부 파일 이름)
  const words = $('tn-search').value.toLowerCase().split(/\s+/).filter(Boolean);
  const base = _allTechNotes.filter(n => {
    const hay = [n.title, n.body, n.tags, n.category, ...(n.files || []).map(f => f.filename)].join('\n').toLowerCase();
    return words.every(w => hay.includes(w));
  });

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

  const list = _tnSorted(inCat.filter(n => !tag || _tnTags(n).includes(tag)));
  const pinned = list.filter(n => n.pinned).length;
  $('tn-count').textContent = `노트 ${list.length}건${pinned ? ` · 고정 ${pinned}` : ''}`;

  const pages = Math.max(1, Math.ceil(list.length / TN_PAGE_SIZE));
  if(_tnPage > pages) _tnPage = pages;
  const rows = list.slice((_tnPage - 1) * TN_PAGE_SIZE, _tnPage * TN_PAGE_SIZE);
  const dateKey = $('tn-sort').value === 'created' ? 'created_at' : 'updated_at';

  const cols = '<colgroup><col style="width:136px"><col><col style="width:22%"><col style="width:112px"><col style="width:120px"></colgroup>';
  const body = rows.map(n => {
    const c = n.category || '기타', pv = _tnPreview(n.body);
    const src = n.entry ? `<span class="tn-src">작업 ${esc(_tnEntryLabel(n.entry))}</span>` : '';
    const att = (n.files || []).length ? `<span class="tn-src" title="${esc(n.files.map(f => f.filename).join('\n'))}">첨부 ${n.files.length}</span>` : '';
    return `<tr onclick="openViewTechNote('${n.id}')">
      <td class="c"><span class="badge ${TN_CAT_CLS[c] || 'b-gray'}">${esc(c)}</span></td>
      <td class="tn-t"><div class="tn-title">${n.pinned ? '<span class="badge b-amber tn-pin-b">고정</span>' : ''}${esc(n.title)}</div>${pv || src || att ? `<div class="tn-pv">${att}${src}${esc(pv)}</div>` : ''}</td>
      <td class="tn-tags">${_tnTagCell(n)}</td>
      <td class="sm-d" title="작성 ${_tnDate(n.created_at)} · 수정 ${_tnDate(n.updated_at)}">${_tnDate(n[dateKey])}</td>
      <td class="c cl-act"><button class="icon-btn pin${n.pinned ? ' on' : ''}" title="${n.pinned ? '고정 해제' : '맨 위에 고정'}" onclick="event.stopPropagation();toggleTechNotePin('${n.id}')">${ICO_PIN}</button><button class="icon-btn edit" title="수정" onclick="event.stopPropagation();openEditTechNote('${n.id}')">${ICO_EDIT}</button><button class="icon-btn del" title="삭제" onclick="event.stopPropagation();deleteTechNote('${n.id}')">${ICO_DEL}</button></td>
    </tr>`;
  }).join('');
  $('technote-list').innerHTML = `<table class="cl-table sm-table sh-table sh-inhead tn-table">${cols}
    <thead><tr><th class="c">분류</th><th>제목 / 내용</th><th>태그</th><th>${dateKey === 'created_at' ? '작성일' : '수정일'}</th><th class="c">관리</th></tr></thead>
    <tbody>${body || `<tr class="cl-msg"><td colspan="5">${_allTechNotes.length ? '조건에 맞는 기술 노트가 없습니다' : '등록된 기술 노트가 없습니다. 오른쪽 위 "+ 노트 추가"로 첫 노트를 남기거나, 점검·기술지원·장애 입력 창의 "기술 노트로 남기기"를 눌러보세요'}</td></tr>`}</tbody></table>`;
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

// 작성 창 채우기 (n = {title, category, tags, body, entry_id}, id 가 있으면 수정)
function _tnFill(head, n = {}, id = ''){
  $('tn-modal-title').textContent = head;
  $('tn-id').value = id;
  $('tn-entry-id').value = id ? '' : (n.entry_id || '');
  $('tn-title').value = n.title || '';
  $('tn-category').value = TN_CATS.includes(n.category) ? n.category : '기타';
  $('tn-tags').value = n.tags || '';
  $('tn-body').value = n.body || '';
  $('tn-tpl').value = '';
  const en = $('tn-entry-id').value;
  $('tn-from').style.display = en ? '' : 'none';
  $('tn-from').textContent = en ? '작업 기록의 메모·장애 보고서·작업 절차를 옮긴 초안입니다. 고쳐서 저장하면 노트에 그 작업이 연결됩니다.' : '';
  _tnPending = [];
  _tnFilesDraw('tn-files', id);
  tnEditTab('edit');
  openModal('modal-add-technote');
}

function openAddTechNote() {
  _tnFill('기술 노트 작성', {category: TN_CATS.includes($('tn-cat').value) ? $('tn-cat').value : 'OS/서버구축'});
}

function openEditTechNote(id) {
  const n = _allTechNotes.find(x => x.id === id);
  if(n) _tnFill('기술 노트 수정', n, n.id);
}

// 양식 넣기: 빈 본문이면 그대로, 아니면 커서 자리에
function tnInsertTemplate(){
  const key = $('tn-tpl').value, t = TN_TEMPLATES[key];
  $('tn-tpl').value = '';
  if(!t) return;
  const ta = $('tn-body');
  tnEditTab('edit');
  if(!ta.value.trim()) ta.value = t;
  else {
    const s = ta.selectionStart, e = ta.selectionEnd;
    ta.setRangeText((s && ta.value[s - 1] !== '\n' ? '\n\n' : '') + t, s, e, 'end');
  }
  ta.dispatchEvent(new Event('input', {bubbles: true}));
  ta.focus();
}

// 작성 칸: Tab = 들여쓰기(빈칸 2개, 여러 줄이면 줄마다 · Shift+Tab 은 내어쓰기), Ctrl+S = 저장
function tnEditorKey(ev){
  const ta = ev.target;
  if((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 's'){ ev.preventDefault(); saveTechNote(); return; }
  if(ev.key !== 'Tab' || ev.ctrlKey || ev.altKey || ev.metaKey) return;
  ev.preventDefault();
  const v = ta.value, s = ta.selectionStart, e = ta.selectionEnd;
  if(s === e && !ev.shiftKey){ ta.setRangeText('  ', s, e, 'end'); return; }
  const ls = v.lastIndexOf('\n', s - 1) + 1;
  // 줄 끝 줄바꿈까지 고른 경우(Shift+↓·세 번 클릭) 그 뒤 줄은 고른 것이 아님 — 빼지 않으면 /^/gm 이 다음 줄도 들여썼음
  const end = e > s && v[e - 1] === '\n' ? e - 1 : e;
  const block = v.slice(ls, end);
  const done = ev.shiftKey ? block.replace(/^ {1,2}/gm, '') : block.replace(/^/gm, '  ');
  ta.setRangeText(done, ls, end, 'select');
}

function openViewTechNote(id) {
  const n = _allTechNotes.find(x => x.id === id);
  if(!n) return;
  _tnViewId = id;
  _tnViewFill(n);
  openModal('modal-view-technote');
}

function _tnViewFill(n){
  const c = n.category || '기타';
  $('view-tn-title').textContent = n.title;
  $('view-tn-category').textContent = c;
  $('view-tn-category').className = 'badge ' + (TN_CAT_CLS[c] || 'b-gray');
  const ed = n.updated_at && _tnDate(n.updated_at) !== _tnDate(n.created_at) ? ` · 수정 ${_tnDate(n.updated_at)}` : '';
  $('view-tn-date').textContent = `작성 ${_tnDate(n.created_at)}${ed}`;
  $('view-tn-tags').innerHTML = (n.pinned ? '<span class="badge b-amber tn-pin-b">고정</span>' : '') + _tnTags(n).map(g => `<span class="tn-tag static">#${esc(g)}</span>`).join('');
  $('view-tn-src').style.display = n.entry ? '' : 'none';
  $('view-tn-src').innerHTML = n.entry ? `만든 작업: <b>${esc(_tnEntryLabel(n.entry))}</b>` : '';
  $('view-tn-src-btn').style.display = n.entry ? '' : 'none';
  $('view-tn-pin').textContent = n.pinned ? '고정 해제' : '맨 위에 고정';
  _tnRender($('view-tn-body'), n.body);
  _tnFilesDraw('view-tn-files', n.id);
}

function editViewedTechNote(){
  closeModal('modal-view-technote');
  openEditTechNote(_tnViewId);
}

// 보고 있는 노트를 사본으로 새로 쓰기 (비슷한 절차를 다른 장비에 쓸 때)
function duplicateTechNote(){
  const n = _allTechNotes.find(x => x.id === _tnViewId);
  if(!n) return;
  closeModal('modal-view-technote');
  _tnFill('기술 노트 작성 (사본)', {title: n.title + ' (사본)', category: n.category, tags: n.tags, body: n.body});
}

// 만든 작업(점검·기술지원·장애) 입력 창 열기
function openTechNoteEntry(){
  const n = _allTechNotes.find(x => x.id === _tnViewId);
  if(n && n.entry) openEntry(n.entry.id);
}

// 마크다운 파일(.md)로 내려받기
function downloadTechNote(){
  const n = _allTechNotes.find(x => x.id === _tnViewId);
  if(!n) return;
  const meta = [`분류: ${n.category || '기타'}`, _tnTags(n).length ? `태그: ${_tnTags(n).map(g => '#' + g).join(' ')}` : '',
                `작성: ${_tnDate(n.created_at)}`, n.updated_at ? `수정: ${_tnDate(n.updated_at)}` : ''].filter(Boolean).join(' · ');
  const text = `# ${n.title}\n\n> ${meta}\n\n${n.body || ''}\n`;
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([text], {type: 'text/markdown;charset=utf-8'}));
  a.download = `${(n.title || '기술노트').replace(/[\\/*?:"<>|]/g, '_').slice(0, 80)}.md`;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

async function toggleTechNotePin(id){
  const n = _allTechNotes.find(x => x.id === (id || _tnViewId));
  if(!n) return;
  let r;
  try { r = await _apiSend('PATCH', `/api/engineers/${ENG_ID}/technotes/${n.id}`, {pinned: !n.pinned}); }
  catch(e) { toast('바꾸지 못했습니다: ' + e.message); return; }
  Object.assign(n, r);
  toast(n.pinned ? '맨 위에 고정했습니다' : '고정을 풀었습니다');
  if(!id) _tnViewFill(n);
  drawTechNotes();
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

// 저장 중에는 다시 저장하지 않음 (응답 전에 Ctrl+S·저장 버튼을 또 누르면 같은 노트가 두 건 생겼음)
let _tnSaving = false;
async function saveTechNote() {
  if(_tnSaving) return;
  _tnSaving = true;
  try { await _tnSave(); } finally { _tnSaving = false; }
}
async function _tnSave() {
  const title = $('tn-title').value.trim();
  if(!title) { toast('제목을 입력해주세요'); return; }
  if(!$('tn-body').value.trim()) { toast('내용을 입력해주세요'); return; }
  const tags = [...new Set($('tn-tags').value.split(',').map(x => x.trim().replace(/^#/, '')).filter(Boolean))].join(', ');
  const payload = { title, category: $('tn-category').value, tags, body: $('tn-body').value };
  const id = $('tn-id').value;
  if(!id && $('tn-entry-id').value) payload.entry_id = $('tn-entry-id').value;
  try {
    if(id) await _apiSend('PATCH', `/api/engineers/${ENG_ID}/technotes/${id}`, payload);
    else {
      const r = await _apiSend('POST', `/api/engineers/${ENG_ID}/technotes`, payload);
      const files = _tnPending; _tnPending = [];
      if(files.length) await _tnFilesSend(r.id, files);      // 실패한 파일은 안에서 알림 — 노트는 이미 저장됨
    }
  } catch (e) { toast('저장 실패: ' + e.message); return; }
  closeModal('modal-add-technote');
  toast(id ? '수정되었습니다' : '기술 노트에 저장되었습니다');
  await renderTechNotes();
}

async function deleteTechNote(id) {
  const n = _allTechNotes.find(x => x.id === id);
  if(!confirm(`"${n ? n.title : '이 노트'}"\n노트를 삭제하시겠습니까?${n && (n.files || []).length ? ` 첨부 파일 ${n.files.length}개도 함께 지워집니다.` : ''} 되돌릴 수 없습니다.`)) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/technotes/${id}`); }
  catch (e) { toast('삭제 실패: ' + e.message); return; }
  toast('삭제되었습니다');
  await renderTechNotes();
}

// 공통 입력 창(점검·기술지원·장애) '기술 노트로 남기기': 창 내용을 먼저 저장하고, 메모·장애 보고서·작업 절차로 노트 초안을 만든다
async function noteFromEntry(){
  const r = await _entrySave();
  if(!r) return;
  $('wp-id').value = r.id; _entryIncId = r.inc_id || '';
  entryTypesChanged(); _entryRefresh();
  let d;
  // api.get 은 4xx·5xx 에도 {detail} 을 돌려줘 catch 로 안 옴 — 실패하면 작업과 이어지지 않은 빈 창이 열렸음
  try { d = await _apiSend('GET', `/api/engineers/${ENG_ID}/entries/${r.id}/technote-draft`); }
  catch(e) { toast('노트 초안을 만들지 못했습니다: ' + e.message); return; }
  if(d.existing && d.existing.length
     && !confirm(`이 작업으로 만든 기술 노트가 이미 있습니다.\n- ${d.existing.map(x => x.title).join('\n- ')}\n\n새 노트를 하나 더 만들까요?`)) return;
  _tnFill('기술 노트로 남기기', d);
}
