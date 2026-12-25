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
  // 계약 안 = 점검 주기를 가진 지원 계약 기간(spans) 중 하나에 듦 (점검 주기는 사이트가 아니라 지원 계약에 있음)
  const inContract = ym => (_ckData.spans || []).some(([s, e]) => s <= ym && ym <= e);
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
  if(!_ckData.nas){ el.innerHTML = `<div class="empty">점검표는 NAS 에 저장합니다 — 사이트 화면 위 '점검표 수집'에서 NAS 를 설정하세요</div>`; return; }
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
        <button class="icon-btn del" title="NAS 에서 삭제" onclick="deleteCheck(${jsq(r.path)})">${ICO_DEL}</button>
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
  const done = [], warns = [];
  try {
    for(const f of files){
      const fd = new FormData(); fd.append('period', period); fd.append('file', f);
      const r = await fetch(`/api/engineers/${ENG_ID}/sites/${currentSiteId}/checks`, {method: 'POST', body: fd});
      let d = null; try { d = await r.json(); } catch(e){}
      if(!r.ok){
        // 앞 파일은 이미 NAS 에 있음 — 목록을 다시 읽고 올라간 파일은 고른 목록에서 뺀다(그대로 다시 올리면 같은 쪽이 두 번 들어갔음)
        const left = new DataTransfer(); files.filter(x => !done.includes(x)).forEach(x => left.items.add(x));
        $('ck-up-file').files = left.files;
        _ckYear = period.slice(0, 4); await loadChecks();
        toast(`${done.length ? `${done.length}개는 올렸고, ` : ''}${f.name}: ${(d && d.detail) || `올리지 못했습니다 (HTTP ${r.status})`} — 남은 파일만 다시 올리면 됩니다`, 6000);
        return;
      }
      done.push(f);
      if(d && d.warning) warns.push(d.warning);
    }
  } finally { btn.disabled = false; }
  closeModal('modal-ck-up');
  _ckYear = period.slice(0, 4);
  await loadChecks();
  toast(warns.length ? warns[warns.length - 1] : `점검표 ${files.length}개를 NAS 에 올렸습니다 (같은 달 파일은 하나로 합침)`, warns.length ? 6000 : 2200);
}
async function deleteCheck(path){
  const r = _ckData.items.find(x => x.path === path);
  if(!confirm(`'${r ? r.filename : path}' 을 NAS 에서 삭제할까요?\n`)) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/checks/file?path=${encodeURIComponent(path)}`); }
  catch(e){ toast(e.message); return; }
  await loadChecks(); toast('삭제됨');
}

// ── 점검표 수집 창 ────────────────────────────────────
// 사용 방법(번호 목록) · 연결 설정(표 — [미리 보기] 하면 '접속' 칸이 채워짐, [설정 바꾸기]로 입력 칸) · 가져오기 결과(표).
let _scSet = null;
const _scPwHint = (has) => has ? '저장됨 — 바꿀 때만 입력' : '';
const _scDash = '<span class="dev-muted">-</span>';
const _scBadge = (ok, txt) => `<span class="badge ${ok ? 'b-green' : 'b-red'}">${txt}</span>`;
const _scPw = (has) => has ? '<span class="badge b-gray">저장됨</span>' : '<span class="badge b-red">없음</span>';
function _scFill(d){
  _scSet = d;
  $('sc-smb').value = d.smb_path; $('sc-smb-user').value = d.smb_user; $('sc-smb-pw').value = '';
  $('sc-nas').value = d.nas_url; $('sc-nas-dir').value = d.nas_dir; $('sc-nas-user').value = d.nas_user; $('sc-nas-pw').value = '';
  $('sc-smb-pw-h').textContent = _scPwHint(d.smb_has_pw);
  $('sc-nas-pw-h').textContent = _scPwHint(d.nas_has_pw);
  const none = '<span class="dev-muted">설정 안 함</span>';
  $('sc-sum-smb').innerHTML = d.smb_path ? `<code>${esc(d.smb_path)}</code>` : none;
  $('sc-sum-nas').innerHTML = d.nas_url ? `<code>${esc(d.nas_url)}</code> <span class="sc-dim">› ${esc(d.nas_dir || '')}</span>` : none;
  $('sc-sum-smb-u').innerHTML = d.smb_user ? esc(d.smb_user) : _scDash;
  $('sc-sum-nas-u').innerHTML = d.nas_user ? esc(d.nas_user) : _scDash;
  $('sc-sum-smb-p').innerHTML = _scPw(d.smb_has_pw);
  $('sc-sum-nas-p').innerHTML = _scPw(d.nas_has_pw);
  $('sc-st-smb').innerHTML = $('sc-st-nas').innerHTML = _scDash;
}
function scanEdit(on){
  $('sc-form').style.display = on ? '' : 'none';
  $('sc-sum').style.display = on ? 'none' : '';
  $('sc-edit-btn').style.display = on ? 'none' : '';
  $('sc-save').style.display = on ? '' : 'none';
}
function _scOut(html, note){ $('sc-out').innerHTML = html; $('sc-note').innerHTML = note || ''; }
async function openScanSettings(){
  let d;
  try { d = await api.get(`/api/engineers/${ENG_ID}/checkscan/settings`); } catch(e){ toast(e.message); return; }
  _scFill(d);
  scanEdit(!(d.smb_path && d.nas_url && d.nas_has_pw));            // 처음이면 입력 칸, 설정돼 있으면 표
  if(d.last_result) _scanResult(d.last_result);
  else _scOut('<div class="empty">[미리 보기]를 누르면 복합기 폴더의 파일이 여기에 나옵니다</div>');
  openModal('modal-scan');
}
async function saveScanSettings(close){
  if($('sc-form').style.display === 'none') return true;           // 표만 보고 있으면 저장할 것 없음
  const body = {smb_path: $('sc-smb').value, smb_user: $('sc-smb-user').value,
    smb_password: $('sc-smb-pw').value || null, nas_url: $('sc-nas').value, nas_dir: $('sc-nas-dir').value,
    nas_user: $('sc-nas-user').value, nas_password: $('sc-nas-pw').value || null};
  let d;
  try { d = await _apiSend('PUT', `/api/engineers/${ENG_ID}/checkscan/settings`, body); }
  catch(e){ toast(e.message); return false; }
  _scFill(d);
  if(close){ scanEdit(false); toast('연결 설정을 저장했습니다'); }
  return true;
}
// rows = [{name, ok, label, site, period, why}]
function _scanTbl(rows){
  return `<div class="cl-panel"><table class="cl-table">
    <colgroup><col><col style="width:200px"><col style="width:90px"><col style="width:96px"></colgroup>
    <thead><tr><th>파일</th><th>사이트</th><th class="c">점검 월</th><th class="c">결과</th></tr></thead><tbody>
    ${rows.map(r => `<tr><td title="${esc(r.name)}">${esc(r.name)}</td>
      ${r.ok ? `<td title="${esc(r.site)}">${esc(r.site)}</td><td class="c">${esc(r.period)}</td>` : `<td colspan="2" class="sc-why">${esc(r.why)}</td>`}
      <td class="c">${_scBadge(r.ok, r.label)}</td></tr>`).join('')}
  </tbody></table></div>`;
}
const _scCount = (ok, bad, okWord) => `${okWord} <b>${ok}개</b>${bad ? ` · <b style="color:var(--red-600)">못 가져옴 ${bad}개</b>` : ''}`;
async function scanTest(){
  if(!await saveScanSettings(false)) return;
  _scOut('<div class="empty">복합기와 NAS 에 접속하는 중...</div>');
  let d;
  try { d = await _apiSend('POST', `/api/engineers/${ENG_ID}/checkscan/test`, {}); }
  catch(e){ _scOut(`<div class="empty" style="color:var(--red-600)">${esc(e.message)}</div>`); return; }
  scanEdit(false);
  const st = (x) => !x ? _scDash : x.ok ? _scBadge(true, '접속됨') : `<span title="${esc(x.msg || '')}">${_scBadge(false, '실패')}</span>`;
  $('sc-st-smb').innerHTML = st(d.smb); $('sc-st-nas').innerHTML = st(d.nas);
  if(d.smb && d.smb.ok) $('sc-sum-smb').innerHTML = `<code>${esc(d.smb.folder)}</code>`;
  const fails = [d.smb, d.nas].filter(x => x && !x.ok).map(x => `<div class="sc-dim" style="color:var(--red-600)">${esc(x.msg || '접속 실패')}</div>`).join('');
  if(!(d.smb && d.smb.ok)){ _scOut(fails || '<div class="empty">복합기 공유 폴더가 설정되지 않았습니다</div>'); return; }
  const fs = [...d.smb.files].sort((a, b) => !!a.site - !!b.site), ok = fs.filter(f => f.site).length;
  _scOut(fails + (fs.length ? _scanTbl(fs.map(f => ({name: f.name, ok: !!f.site, label: f.site ? '가져올 것' : '못 가져옴', site: f.site, period: f.period, why: f.reason})))
                             : '<div class="empty">복합기 폴더에 PDF 파일이 없습니다</div>'),
         fs.length ? `미리 보기 · ${_scCount(ok, fs.length - ok, '가져올 것')} (아직 옮기지 않음)` : '');
}
async function scanRun(){
  if(!await saveScanSettings(false)) return;
  if(!confirm('복합기 폴더의 점검표를 지금 가져올까요?\n이름이 맞는 파일은 NAS 의 사이트·월 폴더에 저장하고, 저장되면 복합기에서 지웁니다.')) return;
  _scOut('<div class="empty">가져오는 중...</div>');
  let d;
  try { d = await _apiSend('POST', `/api/engineers/${ENG_ID}/checkscan/run`, {}); }
  catch(e){ _scOut(`<div class="empty" style="color:var(--red-600)">${esc(e.message)}</div>`); return; }
  scanEdit(false);
  _scanResult(d);
  if($('modal-site-detail').classList.contains('open') && currentSiteId) loadChecks();
  toast(`점검표 ${d.imported.length}개를 가져왔습니다${d.skipped.length ? ` · 못 가져온 파일 ${d.skipped.length}개` : ''}`);
}
function _scanResult(r){
  const rows = [...r.skipped.map(x => ({name: x.name, ok: false, label: '못 가져옴', why: x.reason})),     // 손볼 것 먼저
                ...r.imported.map(x => ({name: x.name, ok: true, label: '가져옴', site: x.site, period: x.period}))];
  const errs = (r.errors || []).map(e => `<div class="sc-dim" style="color:var(--red-600);margin-bottom:6px">${esc(e)}</div>`).join('');
  _scOut(errs + (rows.length ? _scanTbl(rows) : '<div class="empty">가져올 파일이 없었습니다</div>'),
         `${esc(r.at)} · ${_scCount(r.imported.length, r.skipped.length, '가져옴')}`);
}
