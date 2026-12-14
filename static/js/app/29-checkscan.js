// ── 점검표 보관 (routers/checkscan.py) ─────────────────────
// 점검표는 NAS 에만 있다 — 사이트 상세 '점검표' 탭은 NAS 의 <사이트>/<연도>/<MM>월/ 을 그때그때 읽어 보여 준다.
// 연도 탭 + 12개월(분기 사이트는 4분기) 띠 + 파일 표(한 달 = 파일 하나 — 가져올 때 _1·_2·_3 을 번호 순으로 합침).
// 사이트 관리 위 '점검표 수집': 복합기 공유 폴더·NAS 설정, 접속 시험(미리 보기), 지금 가져오기.
let _ckData = {cycle: '', nas: true, items: [], error: ''}, _ckYear = '', _ckMon = '';

async function loadChecks(){
  const sid = currentSiteId;
  let d;
  try { d = await api.get(`/api/engineers/${ENG_ID}/sites/${sid}/checks`); } catch(e){ return; }
  if(sid !== currentSiteId) return;
  _ckData = d;
  const years = _ckYears();
  if(!years.includes(_ckYear)) _ckYear = years[0];
  _siteTabCnt('checks', new Set(d.items.map(r => r.period)).size || '');
  drawChecks();
}
function _ckYears(){
  const now = String(new Date().getFullYear());
  return [...new Set([now, ..._ckData.items.map(r => r.period.slice(0, 4))])].sort().reverse();
}
function ckSetYear(y){ _ckYear = y; _ckMon = ''; drawChecks(); }
function ckSetMon(m){ _ckMon = _ckMon === m ? '' : m; drawChecks(); }
const _ckUrl = (r, inline) => `/api/engineers/${ENG_ID}/sites/${currentSiteId}/checks/file?path=${encodeURIComponent(r.path)}${inline ? '&inline=true' : ''}`;
const _ckSize = n => n < 1024 ? `${n}B` : n < 1048576 ? `${Math.floor(n / 1024)}KB` : `${(n / 1048576).toFixed(1)}MB`;

function drawChecks(){
  const items = _ckData.items, y = _ckYear, quarter = _ckData.cycle === '분기';
  const site = _sites.find(s => s.id === currentSiteId) || {};
  $('ck-years').innerHTML = _ckYears().map(v => `<button class="svh-tab ${v === y ? 'active' : ''}" onclick="ckSetYear('${v}')">${v}년</button>`).join('');
  const nowYM = _ymd(new Date()).slice(0, 7);
  const files = p => items.filter(r => r.period === p);
  // 칸: 월간 사이트·주기 없음 = 12개월, 분기 사이트 = 4분기(그 분기 안 어느 달이든 있으면 채움)
  const cells = quarter
    ? [1, 2, 3, 4].map(q => ({key: `${y}-Q${q}`, name: `${q}분기`, months: [0, 1, 2].map(i => `${y}-${String((q - 1) * 3 + i + 1).padStart(2, '0')}`)}))
    : Array.from({length: 12}, (_, i) => { const p = `${y}-${String(i + 1).padStart(2, '0')}`; return {key: p, name: `${i + 1}월`, months: [p]}; });
  const inContract = ym => (!site.contract_start || site.contract_start.slice(0, 7) <= ym) && (!site.contract_end || site.contract_end.slice(0, 7) >= ym);
  let have = 0, miss = 0;
  $('ck-months').style.gridTemplateColumns = `repeat(${cells.length},1fr)`;
  $('ck-months').innerHTML = cells.map(c => {
    const n = c.months.reduce((a, p) => a + files(p).length, 0);
    const past = c.months[c.months.length - 1] < nowYM, cur = c.months.includes(nowYM);
    const due = _ckData.cycle && (past || cur) && c.months.some(inContract);
    if(n) have++; else if(due && past) miss++;
    const cls = [_ckMon === c.key ? 'active' : '', cur ? 'cur' : '', n ? 'full' : due && past ? 'late' : 'none'].join(' ');
    return `<button class="sm-mon ${cls}" onclick="ckSetMon('${c.key}')" title="${c.name}${n ? ` · 점검표 ${n}개 — 눌러서 이 ${quarter ? '분기' : '달'}만 보기` : due && past ? ' · 점검표 없음' : ''}">
      <span class="sm-mon-name">${c.name}</span><span class="sm-mon-cnt">${n ? `${n}개` : due && past ? '없음' : '-'}</span></button>`;
  }).join('');
  const unit = quarter ? '분기' : '개월';
  $('ck-sum').innerHTML = `${y}년 ${have}${unit} 보관${miss ? ` · <span style="color:var(--red-600)">없음 ${miss}${unit}</span>` : ''}${_ckData.cycle ? '' : ' · 점검 주기 없는 사이트'}`;

  const el = $('ck-table');
  if(!_ckData.nas){ el.innerHTML = `<div class="empty">점검표는 NAS 에 저장합니다 — 사이트 관리 위 '점검표 수집'에서 NAS 를 설정하세요</div>`; return; }
  if(_ckData.error){ el.innerHTML = `<div class="empty" style="color:var(--red-600)">NAS 목록을 읽지 못했습니다: ${esc(_ckData.error)}</div>`; return; }
  const sel = cells.find(c => c.key === _ckMon);
  const list = items.filter(r => r.period.startsWith(y) && (!sel || sel.months.includes(r.period)))
    .sort((a, b) => b.period.localeCompare(a.period) || a.filename.localeCompare(b.filename, 'ko', {numeric: true}));
  if(!list.length){
    el.innerHTML = `<div class="empty">${sel ? `${sel.name} 점검표가 없습니다` : `${y}년 점검표가 없습니다`} — 복합기 스캔본은 '점검표 수집'으로 가져오거나 직접 올리세요</div>`; return;
  }
  el.innerHTML = `<div class="dev-wrap"><table class="dev-tbl">
    <colgroup><col style="width:80px"><col><col style="width:140px"><col style="width:76px"><col style="width:110px"></colgroup>
    <thead><tr><th>점검 월</th><th>파일명</th><th>저장한 때</th><th>크기</th><th class="act-h r">관리</th></tr></thead><tbody>
    ${list.map(r => `<tr>
      <td class="sm-d">${+r.period.slice(5)}월</td>
      <td class="dev-name" title="${esc(r.filename)} — 눌러서 새 탭으로 보기"><a href="${_ckUrl(r, true)}" target="_blank" rel="noopener">${esc(r.filename)}</a></td>
      <td>${esc(r.modified)}</td>
      <td>${_ckSize(r.size)}</td>
      <td class="dev-act">
        <a href="${_ckUrl(r)}" class="btn btn-sm">↓ 받기</a>
        <button class="icon-btn del" title="NAS 에서 삭제" onclick="deleteCheck('${esc(r.path)}')">${ICO_DEL}</button>
      </td></tr>`).join('')}
  </tbody></table></div>
  <div class="dev-foot">${list.length}개 · NAS 저장 폴더/${esc(site.name || '')}/연도/월 · 같은 달 _1·_2·_3 은 가져올 때 번호 순으로 합쳐 하나로</div>`;
}

function openCheckUpload(){
  const sel = /^\d{4}-\d{2}$/.test(_ckMon) ? _ckMon : _ymd(new Date()).slice(0, 7);
  $('ck-up-month').value = sel; $('ck-up-file').value = '';
  openModal('modal-ck-up');
}
async function saveCheckUpload(){
  const period = $('ck-up-month').value, files = [...$('ck-up-file').files];
  if(!period){ toast('점검 월을 골라 주세요'); return; }
  if(!files.length){ toast('PDF 파일을 골라 주세요'); return; }
  const btn = $('ck-up-btn'); btn.disabled = true;
  try {
    for(const f of files){
      const fd = new FormData(); fd.append('period', period); fd.append('file', f);
      const r = await fetch(`/api/engineers/${ENG_ID}/sites/${currentSiteId}/checks`, {method: 'POST', body: fd});
      let d = null; try { d = await r.json(); } catch(e){}
      if(!r.ok){ toast(`${f.name}: ${(d && d.detail) || `올리지 못했습니다 (HTTP ${r.status})`}`); return; }
    }
  } finally { btn.disabled = false; }
  closeModal('modal-ck-up');
  _ckYear = period.slice(0, 4);
  await loadChecks();
  toast(`점검표 ${files.length}개를 NAS 에 올렸습니다 (같은 달 파일은 하나로 합침)`);
}
async function deleteCheck(path){
  const r = _ckData.items.find(x => x.path === path);
  if(!confirm(`'${r ? r.filename : path}' 을 NAS 에서 삭제할까요?\n`)) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/checks/file?path=${encodeURIComponent(path)}`); }
  catch(e){ toast(e.message); return; }
  await loadChecks(); toast('삭제됨');
}

// ── 점검표 수집 설정 ───────────────────────────────────
async function openScanSettings(){
  let d;
  try { d = await api.get(`/api/engineers/${ENG_ID}/checkscan/settings`); } catch(e){ toast(e.message); return; }
  $('sc-smb').value = d.smb_path; $('sc-smb-user').value = d.smb_user; $('sc-smb-pw').value = '';
  $('sc-nas').value = d.nas_url; $('sc-nas-dir').value = d.nas_dir; $('sc-nas-user').value = d.nas_user; $('sc-nas-pw').value = '';
  $('sc-smb-pw-h').textContent = d.smb_has_pw ? '저장됨 — 바꿀 때만 입력' : '';
  $('sc-nas-pw-h').textContent = d.nas_has_pw ? '저장됨 — 바꿀 때만 입력' : 'Nextcloud 개인 설정 › 보안에서 만듦';
  $('sc-out').innerHTML = d.last_result ? _scanResult(d.last_result, '마지막 수집') : '';
  openModal('modal-scan');
}
async function saveScanSettings(close){
  const body = {smb_path: $('sc-smb').value, smb_user: $('sc-smb-user').value,
    smb_password: $('sc-smb-pw').value || null, nas_url: $('sc-nas').value, nas_dir: $('sc-nas-dir').value,
    nas_user: $('sc-nas-user').value, nas_password: $('sc-nas-pw').value || null};
  let d;
  try { d = await _apiSend('PUT', `/api/engineers/${ENG_ID}/checkscan/settings`, body); }
  catch(e){ toast(e.message); return false; }
  $('sc-smb-pw').value = ''; $('sc-nas-pw').value = '';
  $('sc-smb-pw-h').textContent = d.smb_has_pw ? '저장됨 — 바꿀 때만 입력' : '';
  $('sc-nas-pw-h').textContent = d.nas_has_pw ? '저장됨 — 바꿀 때만 입력' : 'Nextcloud 개인 설정 › 보안에서 만듦';
  if(close){ closeModal('modal-scan'); toast('점검표 수집 설정을 저장했습니다'); }
  return true;
}
async function scanTest(){
  if(!await saveScanSettings(false)) return;
  $('sc-out').innerHTML = '<div class="empty">접속하는 중...</div>';
  let d;
  try { d = await _apiSend('POST', `/api/engineers/${ENG_ID}/checkscan/test`, {}); }
  catch(e){ $('sc-out').innerHTML = `<div class="empty" style="color:var(--red-600)">${esc(e.message)}</div>`; return; }
  const line = (name, x) => !x ? `<div class="tv-note">${name}: 설정 안 함</div>`
    : `<div class="tv-note">${name}: ${x.ok ? '<b style="color:var(--green-600)">접속됨</b>' : `<b style="color:var(--red-600)">실패</b> — ${esc(x.msg || '')}`}</div>`;
  let html = line('복합기 공유 폴더', d.smb) + (d.smb && d.smb.ok ? `<div class="tv-note">찾는 폴더: <code>${esc(d.smb.folder)}</code></div>` : '') + line('NAS', d.nas);
  if(d.smb && d.smb.ok){
    const fs = d.smb.files, ok = fs.filter(f => f.site);
    html += `<div class="tvs-h">미리 보기 <span class="en-hint">파일 ${d.smb.total}개 중 PDF ${fs.length}개 · 가져올 것 ${ok.length}개 (아직 옮기지 않음)</span></div>`
      + (fs.length ? _scanTbl([...fs].sort((a, b) => !!a.site - !!b.site).map(f => [f.name, f.site ? `${esc(f.site)} · ${esc(f.period)}` : '', f.reason])) : '<div class="empty">PDF 파일이 없습니다</div>');
  }
  $('sc-out').innerHTML = html;
}
async function scanRun(){
  if(!await saveScanSettings(false)) return;
  if(!confirm('지금 공유 폴더의 점검표를 가져올까요?\n이름이 맞는 파일은 NAS 의 사이트·월 폴더에 저장하고, 저장되면 복합기 공유 폴더에서 지웁니다.')) return;
  $('sc-out').innerHTML = '<div class="empty">가져오는 중...</div>';
  let d;
  try { d = await _apiSend('POST', `/api/engineers/${ENG_ID}/checkscan/run`, {}); }
  catch(e){ $('sc-out').innerHTML = `<div class="empty" style="color:var(--red-600)">${esc(e.message)}</div>`; return; }
  $('sc-out').innerHTML = _scanResult(d, '방금 수집');
  if($('modal-site-detail').classList.contains('open') && currentSiteId) loadChecks();
  toast(`점검표 ${d.imported.length}개를 가져왔습니다${d.skipped.length ? ` · 분류 못 한 파일 ${d.skipped.length}개` : ''}`);
}
function _scanTbl(rows){
  return `<div class="dev-wrap"><table class="dev-tbl"><colgroup><col><col style="width:190px"><col style="width:36%"></colgroup>
    <thead><tr><th>파일</th><th>사이트 · 점검 월</th><th>안 가져오는 이유</th></tr></thead><tbody>
    ${rows.map(([n, s, why]) => `<tr><td class="dev-name">${esc(n)}</td><td>${s || '<span class="dev-muted">-</span>'}</td>
      <td>${why ? `<span style="color:var(--red-600)">${esc(why)}</span>` : '<span class="dev-muted">-</span>'}</td></tr>`).join('')}
  </tbody></table></div>`;
}
function _scanResult(r, label){
  const rows = [...r.skipped.map(x => [x.name, '', x.reason]), ...r.imported.map(x => [x.name, `${esc(x.site)} · ${esc(x.period)}`, ''])];   // 손볼 것(분류 못 함) 먼저
  return `<div class="tvs-h">${label} <span class="en-hint">${esc(r.at)} · 가져옴 ${r.imported.length} · 분류 못 함 ${r.skipped.length} · 복합기에서 지움 ${r.deleted || 0}</span></div>`
    + (r.errors && r.errors.length ? r.errors.map(e => `<div class="tv-note" style="color:var(--red-600)">${esc(e)}</div>`).join('') : '')
    + (rows.length ? _scanTbl(rows) : '<div class="empty">가져올 파일이 없었습니다</div>');
}
