// SE Portal 화면 스크립트 — 보안 권고 (정책 및 보안 권고)
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── 보안 권고 (routers/vulns.py) ─────────────────────────────
// 목록은 엔지니어 공용(하루 한 번 가져옴), 확인 상태(해당 없음/조치 필요/조치 완료)는 엔지니어마다. 상태가 없으면 미확인.
let _vul = null, _vulSrc = '', _vulSt = '', _vulPreset = '', _vulCur = null;
const VUL_SRC = {vmware: 'Broadcom VMware', kisa: 'KISA 보호나라', kev: 'CISA KEV'};   // 표·탭용 짧은 이름 (출처 원래 이름을 줄인 것, 번역하지 않음)
const VUL_SEV = {critical: ['긴급', 'b-red'], high: ['높음', 'b-amber'], medium: ['보통', 'b-blue'], low: ['낮음', 'b-gray']};
const VUL_ST = {'미확인': 'b-amber', '해당 없음': 'b-gray', '조치 필요': 'b-red', '조치 완료': 'b-green'};
const _vulTime = t => t ? `${+t.slice(5,7)}/${+t.slice(8,10)} ${t.slice(11,16)}` : '';
function _vulDevs(a){   // 이 권고의 관심 제품에 맞는 내 장비 (중복 제거)
  const seen = new Map();
  a.products.forEach(k => (_vul.devices[k] || []).forEach(d => seen.set(d.id, d)));
  return [...seen.values()];
}
// 회사 이름 표시(VMware·IBM 등)는 같은 회사의 제품 표시(VMware ESXi·IBM AIX)가 있으면 뺀다
const _vulTags = (a, pLabel) => a.products.filter(k => !a.products.some(o => o !== k && (pLabel[o] || '').startsWith((pLabel[k] || '') + ' ')));
const _vulStatus = a => a.check ? a.check.status : '미확인';
async function renderVulns(){
  if(_vulPreset){   // 대시보드 '확인할 것'에서 넘어옴
    const p = _vulPreset; _vulPreset = '';
    _vulSrc = ''; $('vul-q').value = '';
    if(p === 'unchecked'){ _vulSt = '미확인'; $('vul-scope').value = 'mine'; $('vul-days').value = '30'; }
    if(p === 'action'){ _vulSt = '조치 필요'; $('vul-scope').value = 'all'; $('vul-days').value = '365'; }
  }
  try { _vul = await _apiSend('GET', `/api/engineers/${ENG_ID}/vulns?days=${$('vul-days').value}`); }
  catch(e){ $('vul-list').innerHTML = `<div class="empty" style="color:var(--red-600)">${esc(e.message)}</div>`; return; }
  _vul.items.forEach(a => { a._devs = _vulDevs(a); });
  const failed = _vul.sources.filter(s => s.error);
  const last = _vul.sources.map(s => s.ok_at).filter(Boolean).sort().pop();
  $('vul-info').innerHTML = `<div class="eos-info-t">
      <b>제조사·기관의 보안 공지</b>를 하루 한 번 가져옵니다 · 마지막 가져오기 <b>${last ? esc(_vulTime(last)) : '아직 없음'}</b>
      ${failed.length ? `<span class="eos-err" title="${esc(failed.map(s => s.label + ': ' + s.error).join('\n'))}">가져오기 실패 ${failed.length}곳 — 이전 내용 표시 중</span>` : ''}
      <div class="eos-info-s">출처: ${_vul.sources.map(s => `<a href="${esc(s.link)}" target="_blank" rel="noopener noreferrer">${esc(s.label)} ↗</a>`).join(' · ')}.
        제품 이름으로 <b>내 장비</b>(OS·모델·장비명)와 맞춰 보여 주고, 확인 상태는 엔지니어마다 따로 남습니다.
        <b style="color:var(--red-600)">악용 중</b> = 실제 공격에 쓰이고 있는 취약점(CISA KEV)이 들어 있는 글.</div>
    </div>
    <button class="btn" onclick="vulRefresh(this)"${_vul.refreshing ? ' disabled' : ''}>${_vul.refreshing ? '가져오는 중…' : '지금 가져오기'}</button>`;
  drawVulns();
}
function vulSrc(k){ _vulSrc = k; drawVulns(); }
function vulSt(k){ _vulSt = _vulSt === k ? '' : k; drawVulns(); }
async function vulRefresh(btn){
  btn.disabled = true; btn.textContent = '가져오는 중…';
  try {
    const r = await _apiSend('POST', `/api/engineers/${ENG_ID}/vulns/refresh`);
    toast(`새 글 ${r.new}건${r.failed.length ? ` · 실패: ${r.failed.join(', ')}` : ''}`);
  } catch(e){ toast(e.message); }
  renderVulns();
}
function drawVulns(){
  const d = _vul; if(!d) return;
  const q = ($('vul-q').value || '').trim().toLowerCase();
  const scope = $('vul-scope').value;
  const pLabel = Object.fromEntries(d.products.map(p => [p.key, p.label]));
  // 검색 + 범위 (출처·상태 거르기 전)
  const base = d.items.filter(a => {
    if(scope === 'mine' && !a._devs.length) return false;
    if(scope === 'rel' && !a.products.length) return false;
    if(q && ![a.title, a.ext_id, a.cves.join(' '), a.products.map(k => pLabel[k]).join(' '), a.summary].some(v => (v || '').toLowerCase().includes(q))) return false;
    return true;
  });
  $('vul-tabs').innerHTML = [['', '전체'], ...Object.entries(VUL_SRC)].map(([k, l]) => {
    const n = k ? base.filter(a => a.source === k).length : base.length;
    return `<button class="svh-tab${k === _vulSrc ? ' active' : ''}" onclick="vulSrc('${k}')">${l} <span>${n || ''}</span></button>`;
  }).join('');
  const bySrc = _vulSrc ? base.filter(a => a.source === _vulSrc) : base;
  const cnt = k => bySrc.filter(a => _vulStatus(a) === k).length;
  $('vul-sum').innerHTML = Object.keys(VUL_ST).map(k => {
    const n = cnt(k);
    return `<div class="wr-sum-i st-f${n ? '' : ' zero'}${_vulSt === k ? ' on' : ''}${k === '조치 필요' ? ' red' : k === '미확인' ? ' amber' : ''}"
      title="누르면 '${k}'만 봅니다" onclick="${n || _vulSt === k ? `vulSt('${k}')` : ''}"><span>${k}</span><b>${n}</b></div>`;
  }).join('');
  const rows = _vulSt ? bySrc.filter(a => _vulStatus(a) === _vulSt) : bySrc;
  if(!d.items.length){
    $('vul-list').innerHTML = '<div class="empty doc-empty">아직 가져온 글이 없습니다.<br><b>지금 가져오기</b>를 누르면 바로 받아 옵니다.</div>';
    return;
  }
  if(!rows.length){ $('vul-list').innerHTML = '<div class="empty doc-empty">조건에 맞는 글이 없습니다</div>'; return; }
  const today = _ymd(new Date());
  const firstDay = d.items.map(a => (a.first_seen || '').slice(0, 10)).filter(Boolean).sort()[0] || '';   // 처음 가져온 날의 글은 '신규'로 안 봄
  $('vul-list').innerHTML = `<div class="cl-panel"><table class="cl-table vul-tbl">
    <thead><tr><th style="width:96px">게시일</th><th style="width:132px">출처</th><th>제목</th><th class="c" style="width:104px">심각도</th><th class="c" style="width:82px">내 장비</th><th class="c" style="width:96px">상태</th></tr></thead>
    <tbody>${rows.map(a => {
      const st = _vulStatus(a), sev = VUL_SEV[a.severity];
      const isNew = !a.check && a.first_seen && a.first_seen.slice(0, 10) > firstDay && (new Date(today) - new Date(a.first_seen.slice(0, 10))) / 86400000 <= 3;
      const revised = a.check && a.revised_at && a.revised_at > a.check.checked_at;
      const tags = _vulTags(a, pLabel).map(k => `<span class="vul-tag">${esc(pLabel[k] || k)}</span>`).join('');
      return `<tr class="clickable" onclick="openVuln('${esc(a.id)}')">
        <td class="mono">${esc(a.published)}</td>
        <td>${esc(VUL_SRC[a.source] || a.source)}</td>
        <td><div class="vul-t">${a.source === 'kev' ? `<span class="vul-id">${esc(a.ext_id)}</span>` : ''}${esc(a.title)}${isNew ? ' <span class="eos-new">신규</span>' : ''}</div>
          <div class="vul-sub">${tags}${a.cves.length ? `<span class="vul-cve">CVE ${a.cves.length}개</span>` : ''}</div></td>
        <td class="c">${sev ? `<span class="badge ${sev[1]}">${sev[0]}</span>` : a.exploited ? '' : '<span class="eos-muted">-</span>'}${a.exploited ? '<span class="badge b-red vul-kev" title="실제 공격에 쓰이고 있는 취약점 (CISA KEV)">악용 중</span>' : ''}</td>
        <td class="c">${a._devs.length ? `<b class="vul-dev" title="${esc(a._devs.slice(0, 12).map(x => x.site_name + ' · ' + x.name).join('\n'))}">${a._devs.length}대</b>` : '<span class="eos-muted">-</span>'}</td>
        <td class="c"><span class="badge ${st === '미확인' && !a._devs.length ? 'b-gray' : VUL_ST[st]}">${st}</span>${revised ? '<div class="vul-rev" title="확인한 뒤 출처에서 내용이 바뀌었습니다">내용 바뀜</div>' : ''}</td>
      </tr>`; }).join('')}</tbody></table></div>`;
}
function openVuln(id){
  const a = _vul?.items.find(x => x.id === id); if(!a) return;
  _vulCur = a;
  const pLabel = Object.fromEntries(_vul.products.map(p => [p.key, p.label]));
  const sev = VUL_SEV[a.severity];
  $('vu-title').textContent = a.source === 'kisa' ? a.title : a.ext_id;
  const bySite = new Map();
  a._devs.forEach(x => { if(!bySite.has(x.site_name)) bySite.set(x.site_name, []); bySite.get(x.site_name).push(x); });
  $('vu-body').innerHTML = `<table class="pjo-tbl vul-info-tbl"><colgroup><col style="width:92px"><col><col style="width:92px"><col></colgroup><tbody>
      <tr><th>출처</th><td>${esc(VUL_SRC[a.source] || a.source)}</td><th>게시일</th><td>${esc(a.published)}${a.updated && a.source === 'vmware' ? ` <span class="eos-muted">(수정 ${esc(a.updated.slice(0, 10))})</span>` : ''}</td></tr>
      <tr><th>심각도</th><td>${sev ? `<span class="badge ${sev[1]}">${sev[0]}</span>` : '<span class="eos-muted">표시 없음</span>'}${a.exploited ? ' <span class="badge b-red">악용 중 (CISA KEV)</span>' : ''}</td>
        <th>원문</th><td><a href="${esc(a.url)}" target="_blank" rel="noopener noreferrer">원문 열기 ↗</a></td></tr>
      <tr><th>제목</th><td colspan="3">${esc(a.title)}</td></tr>
      <tr><th>관심 제품</th><td colspan="3">${a.products.length ? _vulTags(a, pLabel).map(k => `<span class="vul-tag">${esc(pLabel[k] || k)}</span>`).join('') : '<span class="eos-muted">없음</span>'}</td></tr>
      ${a.cves.length ? `<tr><th>CVE</th><td colspan="3" class="vul-cves">${a.cves.map(c => `<a href="https://nvd.nist.gov/vuln/detail/${esc(c)}" target="_blank" rel="noopener noreferrer">${esc(c)}</a>`).join(' ')}</td></tr>` : ''}
    </tbody></table>
    ${a.summary ? `<div class="vul-h">내용</div><div class="vul-sum">${esc(a.summary)}</div>` : ''}
    <div class="vul-h">내 장비 ${a._devs.length ? a._devs.length + '대' : ''} <span class="nt-cur">· 장비의 OS·모델·이름이 관심 제품과 맞는 것 (버전은 따지지 않음 — 원문의 영향 버전과 비교하세요)</span></div>
    ${a._devs.length ? `<div class="vul-devs">${[...bySite.entries()].map(([s, list]) => `<div><b>${esc(s)}</b> ${list.map(x => `<span class="vul-devn" title="${esc([x.model, x.os].filter(Boolean).join(' · '))}">${esc(x.name)}${x.os ? ` <em>${esc(x.os)}</em>` : ''}</span>`).join('')}</div>`).join('')}</div>`
      : '<div class="vul-none">맞는 장비가 없습니다' + (a.products.some(k => _vul.products.find(p => p.key === k)?.device_rule) ? '' : ' (이 글은 회사 단위라 장비와 맞추지 않습니다)') + '</div>'}
    ${a.check ? `<div class="cp-note" style="margin:10px 0 0">${esc(a.check.checked_at.slice(0, 16))} 에 '${esc(a.check.status)}'(으)로 저장${a.revised_at && a.revised_at > a.check.checked_at ? ' — <b>그 뒤 출처에서 내용이 바뀌었습니다</b>' : ''}</div>` : ''}`;
  $('vu-status').value = a.check ? a.check.status : '';
  $('vu-memo').value = a.check ? a.check.memo : '';
  openModal('modal-vuln');
}
async function saveVuln(){
  const a = _vulCur; if(!a) return;
  // '미확인'은 확인 기록을 지우는 것이라 메모도 함께 없어진다 — 예전에는 말없이 지워짐
  if(!$('vu-status').value && $('vu-memo').value.trim()
     && !confirm('확인 상태가 \'미확인\'이면 메모는 저장되지 않고 지워집니다.\n메모를 남기려면 상태를 고른 뒤 저장하세요.\n\n메모 없이 미확인으로 저장할까요?')) return;
  try {
    await _apiSend('PUT', `/api/engineers/${ENG_ID}/vulns/${encodeURIComponent(a.id)}/check`, {status: $('vu-status').value, memo: $('vu-memo').value});
    closeModal('modal-vuln'); toast('저장했습니다'); renderVulns();
    if($('modal-vuln-pop').classList.contains('open')) vulPopLoad();
    if($('page-dashboard').classList.contains('active')) loadTodos();   // 대시보드 To Do 의 보안 줄
  } catch(e){ toast(e.message); }
}

// ── 아침 팝업: 오전 9시가 지나면 하루 한 번 '확인할 보안 권고'(최근 30일 · 내 장비 해당 · 미확인)를 띄운다 ──
// 확인 상태를 정할 때까지 매일 다시 뜬다. 띄운 날은 이 브라우저에 기록(localStorage) — 닫아도 그날은 다시 안 뜸.
const VUL_POP_HOUR = 9;
let _vulPop = null;
function _vulPopDay(v){ try { if(v === undefined) return localStorage.getItem('vulPopDay') || ''; localStorage.setItem('vulPopDay', v); } catch(e){ return ''; } }
async function vulPopCheck(){
  if(!ENG_ID) return;
  const now = new Date(), today = _ymd(now);
  if(now.getHours() < VUL_POP_HOUR || _vulPopDay() === today || $('modal-vuln-pop').classList.contains('open')) return;
  try { _vulPop = await _apiSend('GET', `/api/engineers/${ENG_ID}/vulns/pending`); } catch(e){ return; }
  _vulPopDay(today);
  if(!_vulPop.items.length) return;
  vulPopDraw();
  openModal('modal-vuln-pop');
}
async function vulPopLoad(){
  try { _vulPop = await _apiSend('GET', `/api/engineers/${ENG_ID}/vulns/pending`); } catch(e){ toast(e.message); return; }
  vulPopDraw();
}
function vulPopDraw(){
  // 조치가 필요한 권고를 체크 → [체크한 것 To Do 로] = '조치 필요'로 저장(대시보드 To Do 에 나옴). 줄을 누르면 자세히 보기·확인 상태 창.
  const items = _vulPop.items;
  $('vp-title').textContent = items.length ? `확인할 보안 권고 ${items.length}건` : '확인할 보안 권고';
  vulPopSel();
  if(!items.length){ $('vp-list').innerHTML = '<div class="empty doc-empty">모두 확인했습니다</div>'; return; }
  $('vp-list').innerHTML = `<div class="cl-panel"><table class="cl-table vul-tbl">
    <thead><tr><th class="c" style="width:80px;white-space:nowrap" title="조치가 필요한 것을 체크하면 To Do 로 넘어갑니다">조치 필요</th><th style="width:96px">게시일</th><th>제목 · 해당 사이트</th><th class="c" style="width:104px">심각도</th><th class="c" style="width:82px">내 장비</th></tr></thead>
    <tbody>${items.map(a => { const sev = VUL_SEV[a.severity], n = a.sites.reduce((t, x) => t + x.devices.length, 0);
      return `<tr class="clickable" onclick="vulPopOpen('${esc(a.id)}')">
        <td class="c" onclick="event.stopPropagation()"><input type="checkbox" class="vp-pick" data-id="${esc(a.id)}" onchange="vulPopSel()" style="width:16px;height:16px;cursor:pointer"></td>
        <td class="mono">${esc(a.published)}</td>
        <td><div class="vul-t">${a.source === 'kev' ? `<span class="vul-id">${esc(a.ext_id)}</span>` : ''}${esc(a.title)}</div>
          <div class="vul-site">${a.sites.map(x => `<b>${esc(x.name)}</b> ${esc(x.devices.slice(0, 4).join(', '))}${x.devices.length > 4 ? ` 외 ${x.devices.length - 4}대` : ''}`).join(' · ')}</div></td>
        <td class="c">${sev ? `<span class="badge ${sev[1]}">${sev[0]}</span>` : a.exploited ? '' : '<span class="eos-muted">-</span>'}${a.exploited ? '<span class="badge b-red vul-kev" title="실제 공격에 쓰이고 있는 취약점 (CISA KEV)">악용 중</span>' : ''}</td>
        <td class="c"><b class="vul-dev">${n}대</b></td></tr>`; }).join('')}</tbody></table></div>`;
}
function _vulPopPicked(){ return [...document.querySelectorAll('#vp-list .vp-pick')].filter(x => x.checked).map(x => x.dataset.id); }
function vulPopSel(){
  const n = _vulPopPicked().length, b = $('vp-todo');
  b.disabled = !n; b.textContent = n ? `체크한 ${n}건 To Do 로` : '체크한 것 To Do 로';
  $('vp-rest').style.display = (_vulPop?.items || []).length ? '' : 'none';
}
async function _vulPopSave(ids, status){
  for(const id of ids) await _apiSend('PUT', `/api/engineers/${ENG_ID}/vulns/${encodeURIComponent(id)}/check`, {status, memo: ''});
}
async function vulPopToTodo(){
  const ids = _vulPopPicked(); if(!ids.length) return;
  try { await _vulPopSave(ids, '조치 필요'); } catch(e) { toast(e.message); return; }
  toast(`${ids.length}건을 To Do 로 넘겼습니다 (조치 필요)`);
  await vulPopLoad();
  if($('page-dashboard').classList.contains('active')) loadTodos();
  if($('page-vulns').classList.contains('active')) renderVulns();
}
async function vulPopRest(){
  const picked = new Set(_vulPopPicked()), ids = (_vulPop?.items || []).map(a => a.id).filter(id => !picked.has(id));
  if(!ids.length) return;
  if(!confirm(`체크하지 않은 ${ids.length}건을 '해당 없음'으로 정할까요?\n(내일 팝업에 다시 나오지 않고, 자동 등록된 사이트 이슈도 완료로 바뀝니다)`)) return;
  try { if(picked.size) await _vulPopSave([...picked], '조치 필요'); await _vulPopSave(ids, '해당 없음'); } catch(e) { toast(e.message); return; }
  toast(picked.size ? `${picked.size}건 To Do 로, ${ids.length}건 해당 없음` : `${ids.length}건 해당 없음`);
  await vulPopLoad();
  if($('page-dashboard').classList.contains('active')) loadTodos();
}
async function vulPopOpen(id){
  // To Do 의 '조치 필요'는 기간 제한이 없어 1년 넘은 권고도 온다 — 1년 안에 없으면 최대 기간(10년)으로 한 번 더
  for(const days of [365, 3650]){
    if(_vul && _vul.items.some(a => a.id === id)) break;
    try { _vul = await _apiSend('GET', `/api/engineers/${ENG_ID}/vulns?days=${days}`); } catch(e){ toast(e.message); return; }
    _vul.items.forEach(a => { a._devs = _vulDevs(a); });
  }
  if(!_vul.items.some(a => a.id === id)){ toast('보안 권고를 찾을 수 없습니다'); return; }
  openVuln(id);                       // 확인 상태 창이 팝업 위에 열림, 저장하면 팝업 목록도 다시 읽음
}
function vulPopGo(){
  closeModal('modal-vuln-pop');
  _vulPreset = 'unchecked';
  const n = document.querySelector('.nav-item[data-page="vulns"]'); if(n) n.click();
}
setInterval(vulPopCheck, 60000);       // 포털을 9시 전에 열어 두었으면 9시에 뜬다
