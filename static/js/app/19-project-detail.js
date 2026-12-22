// SE Portal 화면 스크립트 — 프로젝트 장비 · 작업 기록 (상세 창 탭)
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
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
    : '미등록 장비를 사이트 장비 리스트에 넣습니다 — 같은 S/N(없으면 같은 이름) 장비는 연결하고(S/N 이 서로 다르면 이름이 같아도 다른 장비), 없으면 새로 등록. 장비 이력에 이 프로젝트가 남습니다';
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
  if(!p || !n || !confirm(`미등록 장비 ${n}대를 "${p.site_name}" 장비 리스트에 등록할까요?\n같은 S/N(S/N 이 없으면 같은 이름) 장비가 이미 있으면 새로 만들지 않고 연결합니다.\n이름이 같아도 S/N 이 서로 다르면(교체 등) 다른 장비로 보고 새로 등록합니다.`)) return;
  try {
    const r = await _apiSend('POST', `${_projBase()}/${_currentProjectId}/devices/register`);
    toast(`새로 등록 ${r.created}대 · 기존 장비와 연결 ${r.linked}대`);
  } catch(e){ toast(e.message); return; }
  await loadPjDevs(); await _reloadProj();
}

const PJ_LOG_CLS = {'이슈':'b-red', '결정':'b-green'};   // 그 밖은 무채색(b-gray)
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


