// SE Portal 화면 스크립트 — 지원 계약
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── 지원 계약 (사이트 상세 '지원 계약' 탭, routers/contracts.py · support.py) ──────────────
// 종류: 워런티(신규 납품) / 백계약(파트만 벤더 계약) / 자체 유지보수(자체 부품). 계약마다 장비 여러 대.
// 장비의 '지금 지원' = 기간 안 계약 중 가장 늦게 끝나는 것 → 없으면 최근에 끝난 계약 → 계약이 없으면 워런티 만료일 칸.
// 점검 주기(check_cycle 월간/분기)를 고른 계약 = 점검 이행 판정 기준 (inspection.py, 30-inspection.js).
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
    <colgroup><col style="width:140px"><col style="width:20%"><col style="width:20%"><col style="width:11%"><col style="width:16%"><col style="width:72px"><col><col style="width:62px"></colgroup>
    <thead><tr><th>종류</th><th>계약명</th><th>계약처 · 계약번호</th><th>지원 수준</th><th>기간</th><th>남은 기간</th><th>장비</th><th class="act-h r">관리</th></tr></thead><tbody>
    ${list.map(c => { const names = c.device_ids.map(devName).filter(Boolean);
      return `<tr class="clickable${c.renewed || (c.days !== null && c.days < 0) ? ' ct-past' : ''}" onclick="openContract('${c.id}')">
      <td><span class="badge ${SUP_CLS[c.kind] || 'b-gray'}">${esc(c.kind)}</span>${c.check_cycle ? ` <span class="badge b-gray" title="${esc(c.check_cycle)} 점검 계약 (사이트 관리 '점검 이행')">${esc(c.check_cycle)}</span>` : ''}</td>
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
  $('ct-memo').value = c ? c.memo : ''; $('ct-dev-q').value = ''; $('ct-cycle').value = c ? c.check_cycle || '' : '';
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
    memo: $('ct-memo').value, check_cycle: $('ct-cycle').value, device_ids: [..._ctSel]};
  if(!body.end_date){ toast('종료일(만료일)을 입력하세요'); return; }
  try { await _apiSend(id ? 'PUT' : 'POST', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/contracts${id ? '/' + id : ''}`, body); }
  catch(e){ toast(e.message); return; }
  closeModal('modal-contract'); toast('저장했습니다');
  await loadDevices(); loadContracts(); _refreshDash();   // 장비의 지원 칸·워런티 만료일, 사이트 점검 주기·누락도 바뀜
}
async function deleteContract(id){
  id = id || $('ct-id').value;
  const c = _ctData.contracts.find(x => x.id === id);
  if(!c || !confirm(`'${c.title || c.kind}' 계약을 삭제할까요?\n장비는 그대로 남습니다.`)) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/contracts/${id}`); } catch(e){ toast(e.message); return; }
  closeModal('modal-contract'); await loadDevices(); loadContracts(); _refreshDash();
}


