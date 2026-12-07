// SE Portal 화면 스크립트 — 사내 테스트서버 > 테스트 VM 탭 (routers/testvm.py)
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// 만들기는 요청만 남기고 서버 주기 작업이 단계별로 진행 → 진행 중인 VM 이 있으면 4초마다 다시 읽는다.
// 다 만든 VM 은 '서버 목록'의 '테스트 VM' 분류에 자동으로 생기고, 접속은 그 줄의 SSH/RDP(labConnect)를 그대로 쓴다.
let _labTab = 'servers', _tvData = null, _tvTimer = null;
const _tvPw = {};
const TV_ST = {'만드는 중': 'b-blue', '사용 중': 'b-green', '실패': 'b-red', '삭제 중': 'b-gray', '삭제됨': 'b-gray'};

function labTab(t){
  _labTab = t;
  document.querySelectorAll('#lab-tabs .svh-tab').forEach(b => b.classList.toggle('active', b.dataset.t === t));
  $('lab-pane-servers').style.display = t === 'servers' ? '' : 'none';
  $('lab-pane-vms').style.display = t === 'vms' ? '' : 'none';
  $('lab-add-btn').style.display = t === 'servers' ? '' : 'none';
  $('tv-add-btn').style.display = t === 'vms' ? '' : 'none';
  $('tv-set-btn').style.display = t === 'vms' && IS_ADMIN ? '' : 'none';
  $('tv-all-l').style.display = IS_ADMIN ? '' : 'none';
  if(t === 'vms') tvLoad(); else { clearTimeout(_tvTimer); drawLab(); }
}

async function tvLoad(){
  clearTimeout(_tvTimer);
  const el = $('tv-content');
  const q = new URLSearchParams({all: $('tv-all').checked ? 1 : 0, done: $('tv-done').checked ? 1 : 0});
  try { _tvData = await _apiSend('GET', `/api/engineers/${ENG_ID}/testvms?${q}`); }
  catch(e){ el.innerHTML = `<div class="empty" style="color:var(--red-600)">${esc(e.message)}</div>`; return; }
  // 새로 다 만든 VM 의 접속 버튼(서버 목록 줄)이 아직 없으면 서버 목록을 다시 읽는다
  if(_tvData.vms.some(v => v.lab_server_id && !_labItems.some(s => s.id === v.lab_server_id))){
    try { _labItems = await _apiSend('GET', `/api/engineers/${ENG_ID}/lab`); } catch(e){}
  }
  drawTv();
  if(_labTab === 'vms' && document.querySelector('#page-lab.active') && _tvData.vms.some(v => v.status === '만드는 중' || v.status === '삭제 중'))
    _tvTimer = setTimeout(tvLoad, 4000);
}

function _tvDday(v){
  if(v.days_left === null || v.days_left === undefined) return v.expires_at ? `<span class="tv-sub">${esc(v.expires_at)}</span>` : '';
  const d = v.days_left, cls = d < 0 ? 'over' : d <= 3 ? 'soon' : '';
  return `<span class="tv-dday ${cls}" title="${esc(v.expires_at)} 까지">${d < 0 ? `D+${-d}` : d === 0 ? 'D-day' : `D-${d}`}</span>
    <div class="tv-sub">${esc(v.expires_at.slice(5).replace('-', '/'))}${v.extend_count ? ` · 연장 ${v.extend_count}/${_tvData.options.extend_max}` : ''}</div>`;
}

function drawTv(){
  const d = _tvData, el = $('tv-content');
  const live = d.vms.filter(v => v.status !== '삭제됨');
  const n = st => live.filter(v => v.status === st).length;
  const soon = live.filter(v => v.status === '사용 중' && v.days_left !== null && v.days_left <= 3).length;
  if(_labTab === 'vms') $('lab-summary').textContent = live.length ? `사용 중 ${n('사용 중')}대${n('만드는 중') ? ` · 만드는 중 ${n('만드는 중')}` : ''}${soon ? ` · 3일 안 기한 ${soon}` : ''}${n('실패') ? ` · 실패 ${n('실패')}` : ''}` : '';
  $('tv-note').innerHTML = d.configured
    ? `내 VM <b>${d.quota.mine}/${d.quota.per_user}</b>대 · 전체 ${d.quota.used}/${d.quota.total}대 · 기본 기한 ${d.options.days}일 (연장 ${d.options.extend_days}일 × ${d.options.extend_max}번)`
    : `아직 설정되지 않았습니다${IS_ADMIN ? ' — [설정]에서 Proxmox 연결을 시험하고 저장하세요' : ' (관리자 설정 필요)'}`;
  $('tv-add-btn').disabled = !d.configured;
  if(!d.vms.length){
    el.innerHTML = `<div class="empty">${d.configured ? '만든 테스트 VM 이 없습니다. [+ VM 만들기]로 Linux·Windows 테스트 서버를 만드세요 (Linux 1분 안팎)' : '테스트 VM 기능이 아직 설정되지 않았습니다'}</div>`;
    return;
  }
  const all = $('tv-all').checked;
  const go = v => {
    const s = _labItems.find(x => x.id === v.lab_server_id), c = s && s.conns[0];
    return c && v.engineer_id === ENG_ID ? `<button class="lab-go ${c.kind === 'RDP' ? 'rdp' : 'ssh'}" title="${esc(v.ip)} ${esc(c.kind)} 접속" onclick="labConnect('${s.id}','${c.id}')">${esc(c.kind)}</button>` : '';
  };
  const acc = v => v.status !== '사용 중' ? `<span class="lab-none">${esc(v.username)}</span>` : `<div class="lab-acc">
      <span class="lab-copy mono" title="눌러서 복사" onclick="labCopy(this)">${esc(v.username)}</span>
      <span class="pw-cell" id="tvpw-${v.id}">••••••</span>
      <button class="btn btn-sm pw-btn" id="tvpwb-${v.id}" onclick="tvTogglePw('${v.id}')">보기</button>
      <button class="btn btn-sm pw-btn" onclick="tvCopyPw('${v.id}')">복사</button></div>`;
  const st = v => `<span class="badge ${TV_ST[v.status] || 'b-gray'}">${esc(v.status)}</span>
      ${v.step_name ? `<div class="tv-sub">${esc(v.step_name)}</div>` : ''}
      ${v.error ? `<div class="${v.status === '만드는 중' ? 'tv-sub' : 'tv-err'}" title="${esc(v.error)}">${esc(v.error.length > 140 ? v.error.slice(0, 140) + '…' : v.error)}</div>` : ''}`;
  const acts = v => {
    const mine = v.engineer_id === ENG_ID || IS_ADMIN;
    const canExt = v.status === '사용 중' && v.extend_count < d.options.extend_max;
    const canDel = mine && (v.status === '사용 중' || v.status === '실패');
    return `${canExt && mine ? `<button class="btn btn-sm" title="${d.options.extend_days}일 연장" onclick="tvExtend('${v.id}')">연장</button>` : ''}
      ${canDel ? `<button class="icon-btn del" title="삭제" onclick="tvDelete('${v.id}')">${ICO_DEL}</button>` : ''}`;
  };
  el.innerHTML = `<table class="lab-tbl">
    <colgroup><col style="width:15%"><col style="width:13%"><col style="width:10%"><col style="width:14%"><col><col style="width:9%">${all ? '<col style="width:8%">' : ''}<col style="width:96px"></colgroup>
    <thead><tr><th>이름</th><th>OS · 크기</th><th>IP · 접속</th><th>상태</th><th>계정 / 비밀번호</th><th>기한</th>${all ? '<th>만든 사람</th>' : ''}<th class="act-h">관리</th></tr></thead>
    <tbody>${d.vms.map(v => `<tr>
      <td class="lab-name">${esc(v.name)}${v.memo ? `<div class="tv-sub">${esc(v.memo)}</div>` : ''}<div class="tv-sub">${esc(v.created_at.slice(0, 16))} · ${esc(v.via)}</div></td>
      <td>${esc(v.os_name)}<div class="tv-sub">${esc(v.size)}</div></td>
      <td><span class="lab-copy mono" title="눌러서 복사" onclick="labCopy(this)">${esc(v.ip || '-')}</span><div class="lab-gos">${go(v)}</div></td>
      <td>${st(v)}</td>
      <td>${acc(v)}</td>
      <td>${v.status === '삭제됨' ? `<span class="tv-sub">${esc((v.deleted_at || '').slice(0, 10))} 삭제</span>` : _tvDday(v)}</td>
      ${all ? `<td>${esc(v.owner)}</td>` : ''}
      <td class="lab-act">${acts(v)}</td></tr>`).join('')}
    </tbody></table>`;
}

async function _tvFetchPw(id){
  if(_tvPw[id] === undefined) _tvPw[id] = (await _apiSend('GET', `/api/engineers/${ENG_ID}/testvms/${id}/password`)).password;
  return _tvPw[id];
}
async function tvTogglePw(id){
  const cell = $('tvpw-' + id), btn = $('tvpwb-' + id);
  if(cell.dataset.shown){ cell.textContent = '••••••'; delete cell.dataset.shown; btn.textContent = '보기'; return; }
  try { cell.textContent = await _tvFetchPw(id); } catch(e){ toast(e.message); return; }
  cell.dataset.shown = '1'; btn.textContent = '숨기기';
}
async function tvCopyPw(id){
  try { _labCopyText(await _tvFetchPw(id), '비밀번호를 복사했습니다'); } catch(e){ toast(e.message); }
}
async function tvExtend(id){
  const v = _tvData.vms.find(x => x.id === id);
  if(!confirm(`${v.name} 을(를) ${_tvData.options.extend_days}일 연장할까요?`)) return;
  try { const r = await _apiSend('POST', `/api/engineers/${ENG_ID}/testvms/${id}/extend`); toast(`${r.expires_at} 까지 연장했습니다`); }
  catch(e){ toast(e.message); return; }
  tvLoad();
}
async function tvDelete(id){
  const v = _tvData.vms.find(x => x.id === id);
  if(!confirm(`${v.name} (${v.ip}) 을(를) 지울까요?\nVM 과 디스크가 모두 삭제되고 되돌릴 수 없습니다.`)) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/testvms/${id}`); } catch(e){ toast(e.message); return; }
  tvLoad();
}

// ── 만들기 창 ─────────────────────────────────────
function openTvAdd(){
  const o = _tvData.options;
  if(!o.os.length){ toast('고를 수 있는 OS 가 없습니다 (관리자 설정)'); return; }
  $('tv-os').innerHTML = o.os.map(x => `<option value="${esc(x.key)}">${esc(x.name)} (${esc(x.conn)})</option>`).join('');
  $('tv-name').value = ''; $('tv-memo').value = '';
  tvOsChanged();
  openModal('modal-tv-add');
  setTimeout(() => $('tv-name').focus(), 50);
}
function tvOsChanged(){
  const o = _tvData.options, os = o.os.find(x => x.key === $('tv-os').value) || {};
  const keys = o.sizes.map(s => s.key), min = keys.indexOf(os.min_size);
  const sizes = o.sizes.filter((s, i) => min < 0 || i >= min);
  const cur = $('tv-size').value;
  $('tv-size').innerHTML = sizes.map(s => `<option value="${esc(s.key)}">${esc(s.name)} · ${s.cores}코어 · ${s.mem_gb}GB · ${s.disk_gb}GB</option>`).join('');
  if(sizes.some(s => s.key === cur)) $('tv-size').value = cur;
  const q = _tvData.quota;
  $('tv-add-note').innerHTML = `IP·비밀번호는 자동으로 정해집니다. ${os.conn === 'RDP' ? 'Windows 는 첫 부팅 설정 때문에 <b>10분 안팎</b>' : 'Linux 는 <b>1분 안팎</b>'}이면 사용할 수 있고,
    다 되면 '서버 목록'의 <b>테스트 VM</b> 분류에도 생겨 바로 ${esc(os.conn || 'SSH')} 접속할 수 있습니다.
    기한은 오늘부터 <b>${o.days}일</b> · 내 VM ${q.mine}/${q.per_user}대.`;
}
async function saveTvAdd(){
  const body = {name: $('tv-name').value.trim(), os_key: $('tv-os').value, size: $('tv-size').value, memo: $('tv-memo').value.trim()};
  if(!body.name){ toast('이름을 입력하세요'); return; }
  const btn = $('tv-add-save'); btn.disabled = true;
  try { const r = await _apiSend('POST', `/api/engineers/${ENG_ID}/testvms`, body); toast(`${r.name} 만들기 시작 — IP ${r.ip}`); }
  catch(e){ toast(e.message); btn.disabled = false; return; }
  btn.disabled = false;
  closeModal('modal-tv-add');
  tvLoad();
}

// ── 관리자 설정 ───────────────────────────────────
let _tvSet = null;
async function openTvSettings(){
  try { _tvSet = await _apiSend('GET', `/api/engineers/${ENG_ID}/testvms/settings`); } catch(e){ toast(e.message); return; }
  const s = _tvSet.data, p = s.proxmox, n = s.net;
  $('tvs-url').value = p.url; $('tvs-node').value = p.node; $('tvs-pool').value = p.pool;
  $('tvs-acc').innerHTML = '<option value="">-- 토큰 계정 선택 --</option>' + _tvSet.accounts.map(a => `<option value="${esc(a.id)}">${esc(a.label)}</option>`).join('');
  $('tvs-acc').value = p.account_id || '';
  $('tvs-enabled').checked = !!s.enabled;
  $('tvs-test-out').textContent = _tvSet.fingerprint ? `저장된 인증서 지문 ${_tvSet.fingerprint.slice(0, 23)}…` : '아직 연결 시험을 하지 않았습니다';
  $('tvs-ip-from').value = n.ip_from; $('tvs-ip-to').value = n.ip_to; $('tvs-prefix').value = n.prefix; $('tvs-gw').value = n.gateway; $('tvs-dns').value = n.dns;
  const keys = s.sizes.map(z => z.key);
  $('tvs-os').innerHTML = s.os.map(o => `<tr>
    <td class="c"><input type="checkbox" data-k="enabled" ${o.enabled ? 'checked' : ''}></td>
    <td><input data-k="key" value="${esc(o.key)}"></td><td><input data-k="name" value="${esc(o.name)}"></td>
    <td><input data-k="template" type="number" value="${o.template}"></td><td><input data-k="user" value="${esc(o.user)}"></td>
    <td><select data-k="conn"><option ${o.conn === 'SSH' ? 'selected' : ''}>SSH</option><option ${o.conn === 'RDP' ? 'selected' : ''}>RDP</option></select></td>
    <td><select data-k="min_size"><option value="">-</option>${keys.map(k => `<option ${o.min_size === k ? 'selected' : ''}>${esc(k)}</option>`).join('')}</select></td>
    <td><input data-k="boot_min" type="number" value="${o.boot_min}"></td></tr>`).join('');
  $('tvs-sizes').innerHTML = s.sizes.map(z => `<tr><td><input data-k="key" value="${esc(z.key)}"></td>
    <td><input data-k="cores" type="number" value="${z.cores}"></td><td><input data-k="mem_gb" type="number" value="${z.mem_gb}"></td>
    <td><input data-k="disk_gb" type="number" value="${z.disk_gb}"></td></tr>`).join('');
  [['tvs-days', 'days'], ['tvs-ext-days', 'extend_days'], ['tvs-ext-max', 'extend_max'], ['tvs-per-user', 'per_user'], ['tvs-win', 'win_per_user'], ['tvs-total', 'total']]
    .forEach(([id, k]) => { $(id).value = s[k]; });
  openModal('modal-tv-settings');
}
function _tvsRows(tb){
  return [...$(tb).querySelectorAll('tr')].map(tr => {
    const o = {};
    tr.querySelectorAll('[data-k]').forEach(i => { o[i.dataset.k] = i.type === 'checkbox' ? i.checked : i.value.trim(); });
    return o;
  });
}
function _tvsBody(){
  return {enabled: $('tvs-enabled').checked,
    proxmox: {url: $('tvs-url').value.trim(), account_id: $('tvs-acc').value, node: $('tvs-node').value.trim(), pool: $('tvs-pool').value.trim()},
    net: {ip_from: $('tvs-ip-from').value.trim(), ip_to: $('tvs-ip-to').value.trim(), prefix: Number($('tvs-prefix').value), gateway: $('tvs-gw').value.trim(), dns: $('tvs-dns').value.trim()},
    os: _tvsRows('tvs-os'), sizes: _tvsRows('tvs-sizes').map(z => ({...z, name: z.key})),
    days: Number($('tvs-days').value), extend_days: Number($('tvs-ext-days').value), extend_max: Number($('tvs-ext-max').value),
    per_user: Number($('tvs-per-user').value), win_per_user: Number($('tvs-win').value), total: Number($('tvs-total').value)};
}
async function tvsTest(){
  const out = $('tvs-test-out');
  out.textContent = '저장 후 연결 시험 중…';
  try {
    await _apiSend('PUT', `/api/engineers/${ENG_ID}/testvms/settings`, {data: _tvsBody()});
    const r = await _apiSend('POST', `/api/engineers/${ENG_ID}/testvms/settings/test`);
    out.innerHTML = `✅ Proxmox ${esc(r.version)} 연결 · 인증서 지문 ${esc(r.fingerprint.slice(0, 23))}…
템플릿 ${r.templates.map(t => `${t.vmid} ${esc(t.name)}`).join(', ') || '없음'} · 풀 안 VM ${r.pool_vms}대${r.missing.length ? `\n⚠ 템플릿이 안 보이는 OS: ${esc(r.missing.join(', '))}` : ''}`;
  } catch(e){ out.textContent = '❌ ' + e.message; }
}
async function saveTvSettings(){
  try { await _apiSend('PUT', `/api/engineers/${ENG_ID}/testvms/settings`, {data: _tvsBody()}); } catch(e){ toast(e.message); return; }
  closeModal('modal-tv-settings');
  toast('저장했습니다');
  tvLoad();
}
