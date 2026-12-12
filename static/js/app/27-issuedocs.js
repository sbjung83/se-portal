// ── 이슈 문서 (routers/issuedocs.py) ─────────────────────────────
// 점검·기술지원·장애처리 입력 1건에 붙이는 '작업 중 이슈 정리' 파일. 정리는 포털 밖에서 하고 포털은 보관·보기·검색·후속 조치 표시만.
//  - 입력 창 '이슈 문서' 탭: entryDocsLoad / entryDocsUpload (저장한 입력에만, 올리면 바로 저장)
//  - 보기 창 modal-issue-doc: openIssueDoc (워드 → 서버가 HTML 로, PDF·그림 → inline, 텍스트 → pre)
//  - 작업 이슈 화면 page-work-issues: renderWorkIssues (전체 / 후속 조치 탭, 본문 검색)
const _idocBase = () => `/api/engineers/${ENG_ID}/issue-docs`;
const _idocSize = n => n >= 1048576 ? `${(n / 1048576).toFixed(1)}MB` : `${Math.max(1, Math.round(n / 1024))}KB`;
const _idocFollowBtn = (d, fn) => `<button type="button" class="badge ${d.follow_up ? 'b-amber' : 'b-gray'} idoc-fu" onclick="event.stopPropagation();${fn}"
  title="${d.follow_up ? '후속 조치가 남아 있습니다 — 누르면 끝난 것으로' : '누르면 후속 조치 남음으로 표시 (대시보드 확인할 것에 뜸)'}">${d.follow_up ? '후속 조치 남음' : '후속 없음'}</button>`;

// ── 입력 창 탭 ──
let _entryDocs = [];
async function entryDocsLoad(){
  const id = $('wp-id').value;
  _entryDocs = [];
  if(id){ try { _entryDocs = await _apiSend('GET', `/api/engineers/${ENG_ID}/entries/${id}/files`); } catch(e){} }
  _entryDocsDraw();
}
function _entryDocsDraw(){
  const id = $('wp-id').value, n = _entryDocs.length, fu = _entryDocs.filter(d => d.follow_up).length;
  $('wp-docs-cnt').textContent = n ? ` ${n}` : '';
  $('wp-tab-docs').classList.toggle('filled', n > 0);
  $('wp-docs-up').disabled = !id;
  $('wp-docs-info').textContent = !id ? '일정을 먼저 저장하면 이슈 문서를 올릴 수 있습니다.'
    : n ? `이슈 문서 ${n}건${fu ? ` · 후속 조치 남음 ${fu}건` : ''} — 줄을 누르면 문서를 봅니다`
    : '작업 중 생긴 이슈를 정리한 문서(워드·PDF·캡처)를 이 일정에 붙여 둡니다. 여기에 끌어다 놓아도 됩니다.';
  $('wp-docs-list').innerHTML = !n ? '' : `<div class="cl-panel pj-panel"><table class="cl-table">
    <colgroup><col><col style="width:80px"><col style="width:130px"><col style="width:120px"><col style="width:96px"></colgroup>
    <thead><tr><th>문서</th><th class="c">크기</th><th>올린 때</th><th class="c">후속 조치</th><th class="c">관리</th></tr></thead>
    <tbody>${_entryDocs.map(d => `<tr style="cursor:pointer" onclick="openIssueDoc('${d.id}')">
      <td class="idoc-name" title="${esc(d.filename)}">${esc(d.filename)}${d.follow_note ? `<div class="wp-purpose">${esc(d.follow_note)}</div>` : ''}</td>
      <td class="c">${_idocSize(d.size)}</td><td>${esc(d.uploaded_at)}</td>
      <td class="c">${_idocFollowBtn(d, `idocFollow('${d.id}')`)}</td>
      <td class="c cl-act" onclick="event.stopPropagation()"><button class="icon-btn edit" title="원본 받기" onclick="idocDownload('${d.id}')">${ICO_DOWN}</button><button class="icon-btn del" title="삭제" onclick="idocDelete('${d.id}')">${ICO_DEL}</button></td>
    </tr>`).join('')}</tbody></table></div>`;
}
const ICO_DOWN = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>`;
async function entryDocsUpload(files){
  const id = $('wp-id').value;
  files = [...(files || [])];
  $('wp-docs-file').value = '';
  if(!id || !files.length) return;
  const fails = [];
  $('wp-docs-up').disabled = true;
  for(const file of files){
    const fd = new FormData(); fd.append('file', file);
    try {
      const r = await fetch(`/api/engineers/${ENG_ID}/entries/${id}/files`, {method: 'POST', body: fd});
      if(!r.ok){ let d = null; try { d = await r.json(); } catch(e){}
        throw new Error(d && typeof d.detail === 'string' ? d.detail : r.status === 413 ? '파일이 너무 큽니다 (최대 50MB)' : `서버 오류 (HTTP ${r.status})`); }
    } catch(e){ fails.push(`${file.name}: ${e.message}`); }
  }
  if(fails.length) alert('올리지 못한 파일:\n' + fails.join('\n'));
  else toast(`이슈 문서 ${files.length}건을 올렸습니다`);
  await entryDocsLoad();
  _idocRefreshLists();
}
// 탭에 끌어다 놓기
['dragover', 'drop'].forEach(ev => $('wp-pane-docs').addEventListener(ev, e => {
  if(!$('wp-id').value || !e.dataTransfer?.types?.includes('Files')) return;
  e.preventDefault();
  if(ev === 'drop') entryDocsUpload(e.dataTransfer.files);
}));

// 목록 배지·작업 이슈 화면을 다시 읽음 (보고 있는 화면만)
async function _idocRefreshLists(){
  await _loadDocLinks();
  const pg = document.querySelector('.page.active')?.id;
  if(pg === 'page-work-plan') drawWorkPlans();
  else if(pg === 'page-schedule-mgmt') drawSchedMgmt();
  else if(pg === 'page-incidents') drawIncidents();
  else if(pg === 'page-service-history') renderServiceHistory(true);
  else if(pg === 'page-work-issues') renderWorkIssues();
}

// ── 문서 하나: 후속 조치·삭제·받기 ──
function _idocFind(id){ return _entryDocs.find(d => d.id === id) || _wiRows.find(d => d.id === id) || (_idocCur && _idocCur.id === id ? _idocCur : null); }
async function idocFollow(id, note){
  const d = _idocFind(id); if(!d) return;
  const body = note === undefined ? {follow_up: !d.follow_up} : {follow_note: note};
  try {
    const r = await _apiSend('PATCH', `${_idocBase()}/${id}`, body);
    [_entryDocs.find(x => x.id === id), _wiRows.find(x => x.id === id), _idocCur && _idocCur.id === id ? _idocCur : null]
      .forEach(x => { if(x){ x.follow_up = r.follow_up; x.follow_note = r.follow_note; } });
  } catch(e){ toast(e.message); return; }
  if($('modal-add-workplan').classList.contains('open')) _entryDocsDraw();
  if(_idocCur && _idocCur.id === id && $('modal-issue-doc').classList.contains('open')) _idocDrawFollow();
  _idocRefreshLists();
}
async function idocDelete(id){
  const d = _idocFind(id); if(!d) return;
  if(!confirm(`이슈 문서 "${d.filename}"을(를) 삭제할까요? 서버의 파일도 지워집니다.`)) return;
  try { await _apiSend('DELETE', `${_idocBase()}/${id}`); } catch(e){ toast(e.message); return; }
  _entryDocs = _entryDocs.filter(x => x.id !== id);
  if($('modal-issue-doc').classList.contains('open') && _idocCur?.id === id) closeModal('modal-issue-doc');
  if($('modal-add-workplan').classList.contains('open')) _entryDocsDraw();
  toast('삭제했습니다');
  _idocRefreshLists();
}
function idocDownload(id){
  id = id || _idocCur?.id; if(!id) return;
  const a = document.createElement('a'); a.href = `${_idocBase()}/${id}/download`; a.download = ''; document.body.appendChild(a); a.click(); a.remove();
}

// ── 보기 창 ──
let _idocCur = null;
async function openIssueDoc(id){
  let d;
  try { d = await _apiSend('GET', `${_idocBase()}/${id}/view`); } catch(e){ toast(e.message); return; }
  _idocCur = d;
  $('idoc-title').textContent = d.filename;
  const where = d.day ? `<b>${esc(_smDateLabel(d.day))}</b> · ${esc(d.site_name || '-')} · <a href="javascript:void 0" onclick="idocOpenEntry()" title="이 문서가 붙은 일정의 입력 창을 엽니다">${esc(d.title || '(제목 없음)')}</a>
    <span class="svc-kind" style="display:inline-flex">${(d.types || []).map(t => _svcKind(t)).join('')}</span>` : '';
  $('idoc-meta').innerHTML = `${where}<span class="idoc-up">올린 때 ${esc(d.uploaded_at)} · ${_idocSize(d.size)}</span>`;
  _idocDrawFollow();
  const src = `${_idocBase()}/${id}/download?inline=true`;
  const body = $('idoc-body');
  body.className = 'idoc-body idoc-' + d.kind;
  if(d.kind === 'html') body.innerHTML = d.html || '<div class="empty">문서에 내용이 없습니다</div>';
  else if(d.kind === 'text') body.innerHTML = `<pre>${esc(d.text || '')}</pre>`;
  else if(d.kind === 'pdf') body.innerHTML = `<iframe src="${src}" title="${esc(d.filename)}"></iframe>`;
  else if(d.kind === 'image') body.innerHTML = `<img src="${src}" alt="${esc(d.filename)}">`;
  else body.innerHTML = `<div class="empty">${esc(d.reason || '화면에서 볼 수 없는 형식입니다')}<div style="margin-top:10px"><button class="btn btn-primary btn-sm" onclick="idocDownload()">원본 받기</button></div></div>`;
  $('idoc-print').style.display = ['html', 'text', 'pdf', 'image'].includes(d.kind) ? '' : 'none';
  openModal('modal-issue-doc');
  body.scrollTop = 0;
}
function _idocDrawFollow(){
  const d = _idocCur;
  $('idoc-follow').innerHTML = `${_idocFollowBtn(d, `idocFollow('${d.id}')`)}
    <input type="text" class="idoc-note" id="idoc-note" value="${esc(d.follow_note)}" maxlength="200" placeholder="후속 조치 메모 (예: 벤더 케이스 TS0123 회신 대기) — Enter 로 저장"
      onkeydown="if(event.key==='Enter'){this.blur()}" onchange="idocFollow('${d.id}', this.value)">`;
}
function idocOpenEntry(){
  const d = _idocCur; if(!d) return;
  closeModal('modal-issue-doc');
  openEntry(d.entry_id, undefined, 'docs');
}
// 인쇄: 워드·텍스트는 새 창에 내용만 써서, PDF·그림은 inline 주소를 새 탭으로(브라우저가 인쇄)
function idocPrint(){
  const d = _idocCur; if(!d) return;
  if(d.kind === 'pdf' || d.kind === 'image'){ window.open(`${_idocBase()}/${d.id}/download?inline=true`, '_blank'); return; }
  const w = window.open('', '_blank'); if(!w) return toast('팝업이 막혀 있습니다');
  w.document.write(`<!doctype html><meta charset="utf-8"><title>${esc(d.filename)}</title>
    <style>body{font-family:'Malgun Gothic','Apple SD Gothic Neo',sans-serif;font-size:10.5pt;line-height:1.6;color:#000;margin:0}
    @page{size:A4;margin:15mm} h1{font-size:16pt} h2{font-size:13pt} h3{font-size:11.5pt} table{border-collapse:collapse;width:100%;margin:6px 0}
    td,th{border:1px solid #888;padding:4px 6px;vertical-align:top} img{max-width:100%} pre{white-space:pre-wrap;font-family:Consolas,monospace;font-size:9pt;background:#f3f4f6;border:1px solid #ccc;padding:6px 8px} code{font-family:Consolas,monospace;font-size:9pt}</style>
    ${d.kind === 'html' ? d.html : `<pre>${esc(d.text || '')}</pre>`}`);
  w.document.close(); w.focus(); setTimeout(() => w.print(), 300);
}

// ── 작업 이슈 화면 ──
let _wiRows = [], _wiFollow = false, _wiPage = 1, _wiCounts = {all: 0, follow: 0};
const WI_PAGE_SIZE = 15;
async function renderWorkIssues(){
  const q = $('wi-q').value.trim();
  try {
    const [rows, all] = await Promise.all([
      _apiSend('GET', `${_idocBase()}?q=${encodeURIComponent(q)}&follow=${_wiFollow}`),
      _apiSend('GET', `${_idocBase()}?q=${encodeURIComponent(q)}`)]);
    _wiRows = rows;
    _wiCounts = {all: all.length, follow: all.filter(d => d.follow_up).length};
  } catch(e){ $('wi-list').innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  $('wi-tabs').innerHTML = [['all', '전체', _wiCounts.all], ['follow', '후속 조치 남음', _wiCounts.follow]].map(([k, t, n]) =>
    `<button class="svh-tab ${(k === 'follow') === _wiFollow ? 'active' : ''}" onclick="wiTab(${k === 'follow'})">${t} ${n}</button>`).join('');
  $('wi-info').innerHTML = q ? `<span class="sh-mon-note">"${esc(q)}" 검색 ${_wiRows.length}건</span>` : '';
  wiGoPage(_wiPage);
}
function wiTab(f){ _wiFollow = f; _wiPage = 1; renderWorkIssues(); }
function wiGoPage(n){
  const pages = Math.max(1, Math.ceil(_wiRows.length / WI_PAGE_SIZE));
  _wiPage = Math.min(Math.max(1, n), pages);
  const part = _wiRows.slice((_wiPage - 1) * WI_PAGE_SIZE, _wiPage * WI_PAGE_SIZE);
  renderPagination('wi-page', _wiRows.length, _wiPage, 'wiGoPage', WI_PAGE_SIZE);
  const q = $('wi-q').value.trim();
  const empty = q ? `"${esc(q)}"(으)로 찾은 이슈 문서가 없습니다` : _wiFollow ? '후속 조치가 남은 이슈 문서가 없습니다'
    : '올린 이슈 문서가 없습니다 — 점검·기술지원·장애처리 목록에서 줄을 열고 <b>이슈 문서</b> 탭에서 올립니다';
  $('wi-list').innerHTML = `<table class="cl-table sm-table sh-table sh-inhead">
    <colgroup><col style="width:110px"><col style="width:15%"><col style="width:26%"><col><col style="width:120px"><col style="width:96px"></colgroup>
    <thead><tr><th>작업일</th><th>사이트</th><th>작업</th><th>이슈 문서</th><th class="c">후속 조치</th><th class="c">관리</th></tr></thead>
    <tbody>${part.length ? part.map(d => `<tr style="cursor:pointer" onclick="openIssueDoc('${d.id}')">
      <td class="sm-d">${d.day ? _smDateLabel(d.day) : '-'}</td>
      <td class="sm-s" title="${esc(d.site_name)}">${esc(d.site_name || '-')}</td>
      <td class="sm-t"><a href="javascript:void 0" class="wi-entry" onclick="event.stopPropagation();openEntry('${d.entry_id}', undefined, 'docs')" title="이 일정의 입력 창 열기">${esc(d.title || '(제목 없음)')}</a>
        <div class="svc-kind wi-kinds">${(d.types || []).map(t => _svcKind(t)).join('')}</div></td>
      <td class="sm-t idoc-name" title="${esc(d.filename)}">${esc(d.filename)}${d.hit ? `<div class="wp-purpose" title="${esc(d.hit)}">${esc(d.hit)}</div>` : d.follow_note ? `<div class="wp-purpose">${esc(d.follow_note)}</div>` : ''}</td>
      <td class="c">${_idocFollowBtn(d, `idocFollow('${d.id}')`)}</td>
      <td class="c cl-act" onclick="event.stopPropagation()"><button class="icon-btn edit" title="원본 받기" onclick="idocDownload('${d.id}')">${ICO_DOWN}</button><button class="icon-btn del" title="삭제" onclick="idocDelete('${d.id}')">${ICO_DEL}</button></td>
    </tr>`).join('') : `<tr class="cl-msg"><td colspan="6">${empty}</td></tr>`}</tbody></table>`;
}
$('wi-q').addEventListener('input', () => { clearTimeout(window._wiT); window._wiT = setTimeout(() => { _wiPage = 1; renderWorkIssues(); }, 250); });
