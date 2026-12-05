// SE Portal 화면 스크립트 — SAN Switch 설정
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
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


