// SE Portal 화면 스크립트 — 사내 테스트서버 > 테스트 VM 탭 (routers/testvm.py)
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// 만들기는 요청만 남기고 서버 주기 작업이 단계별로 진행 → 진행 중인 VM 이 있으면 4초마다 다시 읽는다.
// 다 만든 VM 은 사내 테스트서버 줄로 자동 등록되고(서버 목록 화면에는 안 보임 — lab 응답 testvm), 이 표의 SSH/RDP 버튼이 그 줄로 접속(labConnect)한다.
let _labTab = 'servers', _tvData = null, _tvTimer = null;
const _tvPw = {};
const TV_ST = {'만드는 중': 'b-blue', '사용 중': 'b-green', '실패': 'b-red', '삭제 중': 'b-gray', '삭제됨': 'b-gray'};

function labTab(t){
  _labTab = t;
  document.querySelectorAll('#lab-tabs .svh-tab').forEach(b => b.classList.toggle('active', b.dataset.t === t));
  $('lab-pane-servers').style.display = t === 'servers' ? '' : 'none';
  $('lab-pane-vms').style.display = t === 'vms' ? '' : 'none';
  $('lab-pane-aix').style.display = t === 'aix' ? '' : 'none';
  $('lab-pane-help').style.display = t === 'help' ? '' : 'none';
  if(t === 'help') $('lab-summary').textContent = '';
  $('lab-add-btn').style.display = t === 'servers' ? '' : 'none';
  $('tv-add-btn').style.display = t === 'vms' ? '' : 'none';
  $('tv-set-btn').style.display = t === 'vms' && IS_ADMIN ? '' : 'none';
  $('ax-add-btn').style.display = t === 'aix' ? '' : 'none';
  $('ax-set-btn').style.display = t === 'aix' && IS_ADMIN ? '' : 'none';
  $('tv-all-l').style.display = IS_ADMIN ? '' : 'none';
  $('ax-all-l').style.display = IS_ADMIN ? '' : 'none';
  if(t === 'vms' || t === 'aix') tvLoad(); else if(t === 'help') { clearTimeout(_tvTimer); tvHelpFill(); } else { clearTimeout(_tvTimer); drawLab(); }
}

async function tvLoad(){
  clearTimeout(_tvTimer);
  const P = _labTab === 'aix' ? 'ax' : 'tv', el = $(P + '-content');
  const q = new URLSearchParams({all: $(P + '-all').checked ? 1 : 0, done: $(P + '-done').checked ? 1 : 0});
  // 진행 중인 VM 을 4초마다 다시 읽는 중 한 번 실패하면(서버 재시작 직후 502 등) 표는 그대로 두고 10초 뒤 다시 —
  // 전에는 오류 글로 바꾸고 멈춰서 탭을 다시 눌러야 진행이 보였음
  const polling = _tvData && _tvData.vms.some(v => v.status === '만드는 중' || v.status === '삭제 중');
  try { _tvData = await _apiSend('GET', `/api/engineers/${ENG_ID}/testvms?${q}`); }
  catch(e){
    if(polling && (_labTab === 'vms' || _labTab === 'aix') && document.querySelector('#page-lab.active')){
      toast(`목록을 다시 읽지 못했습니다 — 10초 뒤 다시 (${e.message})`);
      _tvTimer = setTimeout(tvLoad, 10000);
      return;
    }
    el.innerHTML = `<div class="empty" style="color:var(--red-600)">${esc(e.message)}</div>`; return;
  }
  // 새로 다 만든 VM 의 접속 버튼(서버 목록 줄)이 아직 없으면 서버 목록을 다시 읽는다
  if(_tvData.vms.some(v => v.lab_server_id && !_labItems.some(s => s.id === v.lab_server_id))){
    try { _labItems = await _apiSend('GET', `/api/engineers/${ENG_ID}/lab`); } catch(e){}
  }
  drawTv();
  if((_labTab === 'vms' || _labTab === 'aix') && document.querySelector('#page-lab.active') && _tvData.vms.some(v => v.status === '만드는 중' || v.status === '삭제 중'))
    _tvTimer = setTimeout(tvLoad, 4000);
}

// 기한: 기한 날까지 사용 → 다음 날 9시 꺼짐(stopped_at) → 그다음 날 9시 삭제 (routers/testvm.py expire_check)
function _tvDday(v){
  if(v.days_left === null || v.days_left === undefined) return v.expires_at ? `<span class="tv-sub">${esc(v.expires_at)}</span>` : '';
  const md = s => s.slice(5).replace('-', '/');
  if(v.stopped_at) return `<span class="tv-dday over" title="기한 ${esc(v.expires_at)} 이 지나 ${esc(v.stopped_at.slice(0, 16))} 에 꺼 두었습니다 — 연장하면 다시 켜집니다">꺼 둠</span>
    <div class="tv-sub">${esc(md(v.delete_on))} ${v.expire_hour}시 삭제</div>`;
  const d = v.days_left, cls = d < 0 ? 'over' : d <= 3 ? 'soon' : '';
  const plan = d < 0 ? '<div class="tv-sub">곧 꺼짐</div>' : d === 0 ? `<div class="tv-sub">내일 ${v.expire_hour}시 꺼짐</div>` : '';
  return `<span class="tv-dday ${cls}" title="${esc(v.expires_at)} 까지">${d < 0 ? `D+${-d}` : d === 0 ? 'D-day' : `D-${d}`}</span>
    <div class="tv-sub">${esc(md(v.expires_at))}${v.extend_count ? ` · 연장 ${v.extend_count}/${_tvData.options.extend_max}` : ''}</div>${plan}`;
}

// 테스트 VM 탭(Proxmox)과 AIX VM 탭(PowerVC)이 같은 표를 쓴다 — 목록 응답 하나를 platform 으로 나눔
// '2/4대', 한도 0(무제한)이면 '2대'
function tvLim(n, lim){ return lim ? `${n}/${lim}대` : `${n}대`; }
function drawTv(){
  const ax = _labTab === 'aix', P = ax ? 'ax' : 'tv', el = $(P + '-content');
  const d = {..._tvData, vms: _tvData.vms.filter(v => (v.platform === 'powervc') === ax)};
  const cfgd = ax ? d.aix.configured : d.configured, quota = ax ? d.aix.quota : d.quota;
  const live = d.vms.filter(v => v.status !== '삭제됨');
  const n = st => live.filter(v => v.status === st).length;
  const soon = live.filter(v => v.status === '사용 중' && v.days_left !== null && v.days_left <= 3).length;
  if(_labTab === 'vms' || ax) $('lab-summary').textContent = live.length ? `사용 중 ${n('사용 중')}대${n('만드는 중') ? ` · 만드는 중 ${n('만드는 중')}` : ''}${soon ? ` · 3일 안 기한 ${soon}` : ''}${n('실패') ? ` · 실패 ${n('실패')}` : ''}` : '';
  $(P + '-note').innerHTML = cfgd
    ? `내 ${ax ? 'AIX ' : ''}VM <b>${tvLim(quota.mine, quota.per_user)}</b> · 전체 ${tvLim(quota.used, quota.total)} · 기본 기한 ${d.options.days}일 (연장 ${d.options.extend_days}일 × ${d.options.extend_max}번)`
    : `아직 설정되지 않았습니다${IS_ADMIN ? ` — [설정]에서 ${ax ? 'PowerVC' : 'Proxmox'} 연결을 시험하고 저장하세요` : ' (관리자 설정 필요)'}`;
  $(P + '-add-btn').disabled = !cfgd;
  if(!d.vms.length){
    el.innerHTML = `<div class="empty">${!cfgd ? `${ax ? 'AIX ' : ''}테스트 VM 기능이 아직 설정되지 않았습니다`
      : ax ? '만든 AIX VM 이 없습니다. [+ AIX VM 만들기]로 PowerVC 에 AIX 테스트 서버를 만드세요 (10분 안팎, 소프트웨어 설치는 더 걸림)'
      : '만든 테스트 VM 이 없습니다. [+ VM 만들기]로 Linux·Windows 테스트 서버를 만드세요 (Linux 1분 안팎)'}</div>`;
    return;
  }
  const all = $(P + '-all').checked;
  const swName = k => ((d.aix.options.software || []).find(x => x.key === k) || {name: k}).name;
  const go = v => {
    const s = _labItems.find(x => x.id === v.lab_server_id), c = s && s.conns[0];
    return c && v.engineer_id === ENG_ID ? `<button class="lab-go ${c.kind === 'RDP' ? 'rdp' : 'ssh'}" data-conn="${c.id}" title="${esc(v.ip)} ${esc(c.kind)} 접속" onclick="labConnect('${s.id}','${c.id}')"><i class="lab-dot"></i>${esc(c.kind)}</button>` : '';
  };
  const acc = v => v.status !== '사용 중' ? `<span class="lab-none">${esc(v.username)}</span>` : `<div class="lab-acc">
      <span class="lab-copy mono" title="눌러서 복사" onclick="labCopy(this)">${esc(v.login)}</span>
      <span class="pw-cell" id="tvpw-${v.id}">••••••</span>
      <button class="btn btn-sm pw-btn" id="tvpwb-${v.id}" onclick="tvTogglePw('${v.id}')">보기</button>
      <button class="btn btn-sm pw-btn" onclick="tvCopyPw('${v.id}')">복사</button>
      ${v.engineer_id === ENG_ID ? `<button class="btn btn-sm pw-btn" title="${esc(v.conn)} 버튼으로 접속할 계정 바꾸기 (도메인 계정 등)" onclick="openTvLogin('${v.id}')">변경</button>` : ''}</div>
      ${v.login_changed ? `<div class="tv-sub">접속 계정 바꿈 · 처음 계정 ${esc(v.username)}</div>` : ''}`;
  const st = v => `<span class="badge ${v.stopped_at ? 'b-amber' : TV_ST[v.status] || 'b-gray'}">${v.stopped_at ? '꺼 둠 (기한 지남)' : esc(v.status)}</span>
      ${v.step_name ? `<div class="tv-sub">${esc(v.step_name)}</div>` : ''}
      ${v.error ? `<div class="${v.status === '만드는 중' ? 'tv-sub' : 'tv-err'}" title="${esc(v.error)}">${esc(v.error.length > 140 ? v.error.slice(0, 140) + '…' : v.error)}</div>` : ''}`;
  const acts = v => {
    const mine = v.engineer_id === ENG_ID || IS_ADMIN;
    const canExt = v.status === '사용 중' && v.extend_count < d.options.extend_max;
    // 세트는 삭제 버튼 하나 — 남아 있는 VM 중 번호가 가장 앞인 줄에만 '세트 삭제' (서버도 세트 전체를 지움)
    const set = v.group_id ? d.vms.filter(x => x.group_id === v.group_id && x.status !== '삭제됨') : null;
    const canDel = mine && (set
      ? v.group_idx === Math.min(...set.map(x => x.group_idx)) && !set.some(x => x.status === '만드는 중')
        && set.some(x => x.status === '사용 중' || x.status === '실패')
      : (v.status === '사용 중' || v.status === '실패'));
    const del = !canDel ? '' : set
      ? `<button class="btn btn-sm btn-danger" title="${esc(set.map(x => x.name).join(', '))} 와 공유 디스크를 함께 삭제" onclick="tvDelete('${v.id}')">세트 삭제</button>`
      : `<button class="icon-btn del" title="삭제" onclick="tvDelete('${v.id}')">${ICO_DEL}</button>`;
    // 쓰던 세트에 VM 한 대 더 (1번 줄, 모두 사용 중이고 세트 최대 수 전)
    // 기한이 지나 꺼 둔 세트(stopped_at)는 추가하지 않음 — 서버도 거절(먼저 연장)
  const canAdd = !ax && mine && set && canDel && set.every(x => x.status === '사용 중' && !x.stopped_at) && set.length < d.options.disks.set_max;
    return `${canExt && mine ? `<button class="btn btn-sm" title="${d.options.extend_days}일 연장" onclick="tvExtend('${v.id}')">연장</button>` : ''}
      ${canAdd ? `<button class="btn btn-sm" title="세트에 VM 한 대 추가 — 공유 디스크(지금 데이터 그대로)를 붙임" onclick="tvAddToSet('${v.id}')">VM 추가</button>` : ''}
      ${del}`;
  };
  el.innerHTML = `<table class="lab-tbl">
    <colgroup><col style="width:15%"><col style="width:17%"><col style="width:10%"><col style="width:13%"><col><col style="width:8%">${all ? '<col style="width:8%">' : ''}<col style="width:220px"></colgroup>
    <thead><tr><th>이름</th><th>OS · 크기</th><th>IP · 접속</th><th>상태</th><th>계정 / 비밀번호</th><th>기한</th>${all ? '<th>만든 사람</th>' : ''}<th class="act-h">관리</th></tr></thead>
    <tbody>${d.vms.map(v => `<tr>
      <td class="lab-name">${esc(v.name)}${v.group_id ? ` <span class="badge b-purple" title="클러스터 세트 — 연장·삭제는 세트 전체 (세트 삭제 버튼은 맨 앞 VM 줄에)">세트 ${esc(v.group_name)} · ${v.group_idx}번</span>` : ''}${v.memo ? `<div class="tv-sub">${esc(v.memo)}</div>` : ''}<div class="tv-sub">${esc(v.created_at.slice(0, 16))} · ${esc(v.via)}</div></td>
      <td>${esc(v.os_name)}<div class="tv-sub">${esc([v.size, ax ? `풀 ${v.pool}` : '', _tvDisks(v)].filter(x => x).join(' · '))}</div>${ax && v.software.length ? `<div class="tv-sub">설치 ${esc(v.software.map(swName).join(', '))}</div>` : ''}${v.disk_map ? `<div class="tv-sub mono" title="VM 안 디스크 이름 (공유 디스크는 reserve_policy=no_reserve)">${esc(v.disk_map)}</div>` : ''}${v.node && v.status !== '삭제됨' ? `<div class="tv-sub" title="${ax ? '이 VM 이 있는 Power 서버(PowerVC 호스트)' : '이 VM 이 있는 Proxmox 노드 — 세트는 VM 마다 다른 노드'}">${ax ? '호스트' : '노드'} ${esc(v.node)}</div>` : ''}${!ax && _tvCanDisk(v) ? `<button class="btn btn-sm" style="margin-top:4px" title="세트의 공유 디스크 추가·삭제 (켜진 채로)" onclick="openTvDisk('${v.id}')">공유 디스크</button>` : ''}</td>
      <td><span class="lab-copy mono" title="눌러서 복사" onclick="labCopy(this)">${esc(v.ip || '-')}</span>${v.vip ? `<div class="tv-sub" title="클러스터 가상(서비스) IP 로 잡아 둔 IP (VM 에는 설정하지 않음)">클러스터 IP <span class="lab-copy mono" onclick="labCopy(this)">${esc(v.vip)}</span></div>` : ''}<div class="lab-gos">${go(v)}</div></td>
      <td>${st(v)}</td>
      <td>${acc(v)}</td>
      <td>${v.status === '삭제됨' ? `<span class="tv-sub">${esc((v.deleted_at || '').slice(0, 10))} 삭제</span>` : _tvDday(v)}</td>
      ${all ? `<td>${esc(v.owner)}</td>` : ''}
      <td class="lab-act">${acts(v)}</td></tr>`).join('')}
    </tbody></table>`;
  if(typeof labApplyStatus === 'function') labApplyStatus();   // 접속 버튼 점 (15-lab.js)
}

function _tvDisks(v){
  const sz = v.platform === 'powervc' ? 0 : (_tvData.options.sizes.find(z => z.key === v.size) || {}).disk_gb;
  const out = v.platform === 'powervc' && !v.os_disk_gb ? [] : [`OS ${v.os_disk_gb || sz || '?'}G`];
  if(v.data_disks.length) out.push(`데이터 ${v.data_disks.join('+')}G`);
  const sh = v.shared_disks.filter(g => g);
  if(sh.length) out.push(`공유 ${sh.join('+')}G`);
  return out.join(' · ');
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
// 접속 계정 바꾸기 — SSH/RDP 버튼이 쓰는 계정만 바뀜. 만들 때 정한 계정은 서버에 남아 있어 되돌릴 수 있다
let _tvLoginId = null;
function openTvLogin(id){
  const v = _tvData.vms.find(x => x.id === id);
  _tvLoginId = id;
  $('tvl-title').textContent = `접속 계정 — ${v.name}`;
  $('tvl-user').value = v.login; $('tvl-pw').value = '';
  $('tvl-first').style.display = v.login_changed ? '' : 'none';
  $('tvl-first-user').textContent = v.username;
  openModal('modal-tv-login');
}
async function _tvLoginPut(body, msg){
  try { await _apiSend('PUT', `/api/engineers/${ENG_ID}/testvms/${_tvLoginId}/login`, body); } catch(e){ toast(e.message); return; }
  delete _tvPw[_tvLoginId];          // 전에 본 비밀번호를 다시 보여 주지 않게
  closeModal('modal-tv-login');
  toast(msg);
  tvLoad();
}
function saveTvLogin(){
  const username = $('tvl-user').value.trim();
  if(!username){ toast('계정을 입력하세요'); return; }
  return _tvLoginPut({username, password: $('tvl-pw').value || null}, `접속 계정을 ${username} (으)로 바꿨습니다`);
}
function resetTvLogin(){
  if(!confirm('만들 때 정한 계정으로 되돌릴까요?\n지금 저장된 접속 계정과 비밀번호는 지워집니다.')) return;
  return _tvLoginPut({reset: true}, '처음 계정으로 되돌렸습니다');
}
async function copyTvFirstPw(){
  try { _labCopyText((await _apiSend('GET', `/api/engineers/${ENG_ID}/testvms/${_tvLoginId}/password?first=1`)).password, '처음 계정의 비밀번호를 복사했습니다'); }
  catch(e){ toast(e.message); }
}
async function tvExtend(id){
  const v = _tvData.vms.find(x => x.id === id);
  if(!confirm(`${v.group_id ? `세트 ${v.group_name} 의 VM 모두를` : `${v.name} 을(를)`} ${_tvData.options.extend_days}일 연장할까요?${v.stopped_at ? '\n기한이 지나 꺼 둔 VM 은 다시 켭니다.' : ''}`)) return;
  try { const r = await _apiSend('POST', `/api/engineers/${ENG_ID}/testvms/${id}/extend`); toast(`${r.expires_at} 까지 연장했습니다${v.stopped_at ? ' — 다시 켜는 중 (1~2분 뒤 접속)' : ''}`); }
  catch(e){ toast(e.message); return; }
  tvLoad();
}
// 쓰던 세트에 공유 디스크 추가 — 1번 줄, 세트가 모두 사용 중일 때
function _tvSetOf(v){ return _tvData.vms.filter(x => x.group_id === v.group_id && x.status !== '삭제됨'); }
// 공유 디스크 목록의 0 = 지운 디스크(번호만 남김 — 남은 디스크의 VM 안 이름이 안 바뀌게)
function _tvCanDisk(v){
  if(!v.group_id || v.group_idx !== 1 || !(v.engineer_id === ENG_ID || IS_ADMIN)) return false;
  return _tvSetOf(v).every(x => x.status === '사용 중' && !x.stopped_at);
}
let _tvDiskId = null;
function openTvDisk(id){
  _tvDiskId = id;
  _tvShDraw();
  $('tvd-gb').value = '';
  openModal('modal-tv-disk');
}
function _tvShDraw(){
  const v = _tvData.vms.find(x => x.id === _tvDiskId), dk = _tvData.options.disks;
  if(!v) return;
  const live = v.shared_disks.map((g, i) => [i + 1, g]).filter(x => x[1]);
  const used = live.reduce((a, x) => a + x[1], 0), top = Math.min(dk.shared_max_gb, dk.shared_total_gb - used);
  $('tvd-title').textContent = `공유 디스크 — 세트 ${v.group_name}`;
  $('tvd-vms').textContent = `${_tvSetOf(v).map(x => x.name).join(', ')} 에 붙어 있음`;
  $('tvd-list').innerHTML = live.map(([n, g]) => `<tr><td class="mono">shared${n}</td><td>${g}GB</td>
      <td class="mono" style="font-size:12px">…_HARDDISK_shared${n}</td>
      <td class="c">${live.length > 1 ? `<button class="icon-btn del" title="shared${n} 삭제" onclick="tvDiskRemove(${n}, ${g})">${ICO_DEL}</button>` : ''}</td></tr>`).join('');
  const full = live.length >= dk.shared_max_count ? `공유 디스크는 ${dk.shared_max_count}개까지라 더 추가할 수 없습니다`
    : top < 1 ? `공유 디스크 합계 ${dk.shared_total_gb}GB 를 다 써서 더 추가할 수 없습니다` : '';
  $('tvd-full').style.display = full ? '' : 'none';
  $('tvd-full').textContent = full;
  $('tvd-add-row').style.display = full ? 'none' : '';
  $('tvd-save').style.display = full ? 'none' : '';
  $('tvd-hint').textContent = `1~${top}GB`;
  $('tvd-gb').max = top;
  $('tvd-name').textContent = `/dev/disk/by-id/scsi-SQEMU_QEMU_HARDDISK_shared${v.shared_disks.length + 1}`;
}
async function tvDiskRemove(n, gb){
  const v = _tvData.vms.find(x => x.id === _tvDiskId);
  if(!confirm(`⚠ 공유 디스크 shared${n} (${gb}GB) 를 지울까요?\n\n`
    + `· 세트 ${v.group_name} 의 모든 VM (${_tvSetOf(v).map(x => x.name).join(', ')}) 에서 떼고 디스크를 지웁니다.\n`
    + `· 디스크에 들어 있는 데이터는 영구 삭제되며 되돌릴 수 없습니다.\n`
    + `· VM 안에서 아직 쓰고 있으면(마운트, 클러스터 자원, LVM VG, SBD 장치 등) 서비스·클러스터가 깨질 수 있습니다 — 먼저 풀어 두세요.\n`
    + `· 남은 공유 디스크의 이름은 바뀌지 않습니다.`)) return;
  try {
    const r = await _apiSend('DELETE', `/api/engineers/${ENG_ID}/testvms/${_tvDiskId}/shared-disk/${n}`);
    toast(`${r.serial} (${r.gb}GB) 를 지웠습니다`);
  } catch(e){ toast(e.message); }
  await tvLoad();
  _tvShDraw();
}
async function saveTvDisk(){
  const gb = parseInt($('tvd-gb').value, 10);
  if(!gb){ toast('크기(GB)를 넣으세요'); return; }
  const b = $('tvd-save'); b.disabled = true; b.textContent = '붙이는 중…';
  try {
    const r = await _apiSend('POST', `/api/engineers/${ENG_ID}/testvms/${_tvDiskId}/shared-disk`, {gb});
    closeModal('modal-tv-disk');
    toast(`${r.serial} (${r.gb}GB) 를 ${r.vms.join(', ')} 에 붙였습니다`);
  } catch(e){ toast(e.message); }
  finally { b.disabled = false; b.textContent = '추가'; tvLoad(); }
}

async function tvAddToSet(id){
  const v = _tvData.vms.find(x => x.id === id);
  const set = _tvData.vms.filter(x => x.group_id === v.group_id && x.status !== '삭제됨');
  const next = `${v.group_name}-${Math.max(...set.map(x => x.group_idx)) + 1}`;
  if(!confirm(`세트 ${v.group_name} 에 ${next} 를 추가할까요?\n\n`
    + `· OS·크기·데이터 디스크·기한은 세트와 같게 만듭니다.\n`
    + `· 공유 디스크는 지금 쓰는 것을 그대로 붙입니다 — 들어 있는 데이터는 그대로 보입니다.\n`
    + `· 새 VM 에서 공유 디스크에 mkfs·pvcreate 를 하지 말고, 클러스터에 넣은 뒤 마운트하세요 (GFS2 는 기존 노드에서 gfs2_jadd 로 저널 추가).\n`
    + `· 새 VM 만들기가 실패하면 그 VM 만 정리하고, 쓰던 세트는 그대로 둡니다.`)) return;
  let r;
  try { r = await _apiSend('POST', `/api/engineers/${ENG_ID}/testvms/${id}/add`); } catch(e){ toast(e.message); return; }
  toast(r.wait ? `${next} 요청 받음 — ${r.wait}` : `${next} 를 만드는 중입니다`, r.wait ? 7000 : 0);
  tvLoad();
}

async function tvDelete(id){
  const v = _tvData.vms.find(x => x.id === id);
  const set = v.group_id ? _tvData.vms.filter(x => x.group_id === v.group_id && x.status !== '삭제됨') : [];
  if(!confirm(v.group_id
    ? `세트 ${v.group_name} 를 지울까요?\n${set.map(x => `${x.name} (${x.ip})`).join(', ')} 와 공유 디스크가 모두 삭제되고 되돌릴 수 없습니다.`
    : `${v.name} (${v.ip}) 을(를) 지울까요?\nVM 과 디스크가 모두 삭제되고 되돌릴 수 없습니다.`)) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/testvms/${id}`); } catch(e){ toast(e.message); return; }
  tvLoad();
}

// ── 만들기 창 ─────────────────────────────────────
// VM 수 1 = 단독 VM, 2~3 = 클러스터 세트(t-이름-1 …, 공유 디스크는 1번이 만들어 모두에 같은 serial 로 붙음).
// 디스크 순서 = 서버 _disk_params: scsi1~ 공유, 그 뒤 데이터 → VM 안 이름은 /dev/disk/by-id/scsi-SQEMU_QEMU_HARDDISK_<serial>
function openTvAdd(){
  const o = _tvData.options;
  if(!o.os.length){ toast('고를 수 있는 OS 가 없습니다 (관리자 설정)'); return; }
  $('tv-os').innerHTML = o.os.map(x => `<option value="${esc(x.key)}">${esc(x.name)} (${esc(x.conn)})</option>`).join('');
  $('tv-name').value = ''; $('tv-memo').value = ''; $('tv-vip').checked = false;
  $('tv-data').innerHTML = ''; $('tv-shared').innerHTML = '';
  tvOsChanged();
  openModal('modal-tv-add');
  setTimeout(() => $('tv-name').focus(), 50);
}
function _tvOs(){ return _tvData.options.os.find(x => x.key === $('tv-os').value) || {}; }
function tvOsChanged(){
  const o = _tvData.options, os = _tvOs(), dk = o.disks;
  const keys = o.sizes.map(s => s.key), min = keys.indexOf(os.min_size);
  const sizes = o.sizes.filter((s, i) => min < 0 || i >= min);
  const cur = $('tv-size').value;
  $('tv-size').innerHTML = sizes.map(s => `<option value="${esc(s.key)}">${esc(s.name)} · ${s.cores}코어 · ${s.mem_gb}GB</option>`).join('');
  if(sizes.some(s => s.key === cur)) $('tv-size').value = cur;
  const q = _tvData.quota, left = q.per_user ? Math.max(0, q.per_user - q.mine) : Infinity, cnt = $('tv-count').value;
  const sets = os.conn === 'RDP' ? [] : Array.from({length: dk.set_max - dk.set_min + 1}, (_, i) => dk.set_min + i);
  $('tv-count').innerHTML = `<option value="1">1대</option>` + sets.map(n =>
    `<option value="${n}" ${n > left ? 'disabled' : ''}>${n}대 클러스터 세트 (공유 디스크)${n > left ? ' — 한도 초과' : ''}</option>`).join('');
  if([...$('tv-count').options].some(x => x.value === cnt && !x.disabled)) $('tv-count').value = cnt;
  $('tv-count-hint').textContent = os.conn === 'RDP' ? 'Windows 는 1대만' : `내 VM ${tvLim(q.mine, q.per_user)}`;
  $('tv-osdisk').min = os.min_disk_gb; $('tv-osdisk').max = dk.os_max_gb;
  $('tv-osdisk-hint').textContent = `${os.min_disk_gb}~${dk.os_max_gb}`;
  tvOsDiskDefault();
  tvCountChanged();
}
function tvOsDiskDefault(){
  const os = _tvOs(), sz = _tvData.options.sizes.find(z => z.key === $('tv-size').value) || {};
  $('tv-osdisk').value = Math.max(os.min_disk_gb || 20, sz.disk_gb || 0);
}
function tvCountChanged(){
  const n = Number($('tv-count').value), set = n > 1, dk = _tvData.options.disks, os = _tvOs();
  $('tv-shared-row').style.display = set ? '' : 'none';
  if(set && !$('tv-shared').children.length) tvAddDisk('shared', 1);
  $('tv-name').maxLength = set ? 18 : 20;
  $('tv-data-hint').textContent = `VM 마다 · ${dk.data_max_count}개까지, 하나에 ${dk.data_max_gb}GB, 합계 ${dk.data_total_gb}GB`;
  $('tv-shared-hint').textContent = `${dk.shared_max_count}개까지, 하나에 ${dk.shared_max_gb}GB, 합계 ${dk.shared_total_gb}GB`;
  tvNameHint();
  _tvDiskDraw();
  const o = _tvData.options;
  $('tv-add-note').innerHTML = `IP·비밀번호는 자동으로 정해집니다. ${os.conn === 'RDP' ? 'Windows 는 첫 부팅 설정 때문에 <b>10분 안팎</b>' : `Linux 는 <b>${set ? '2~3분' : '1분 안팎'}</b>`}이면 사용할 수 있고,
    다 되면 이 목록의 <b>${esc(os.conn || 'SSH')}</b> 버튼으로 바로 접속할 수 있습니다. 기한은 오늘부터 <b>${o.days}일</b>.
    ${set ? '<br>세트는 <b>함께 연장·삭제</b>됩니다 (공유 디스크는 1번 VM 이 갖고 있어 지울 때 1번이 마지막).' : ''}
    새 디스크는 비어 있습니다 — VM 안에서 파티션·포맷하세요.`;
}
function tvNameHint(){
  const n = Number($('tv-count').value), b = $('tv-name').value.trim().replace(/^t-/, '') || '이름';
  $('tv-name-hint').textContent = n > 1
    ? `영문 소문자·숫자·하이픈 18자 → ${Array.from({length: n}, (_, i) => `t-${b}-${i + 1}`).join(', ')}`
    : '영문 소문자·숫자·하이픈 20자, 앞에 t- 가 붙음 (= 호스트 이름)';
}
function tvAddDisk(kind, gb){
  const dk = _tvData.options.disks, max = dk[`${kind}_max_count`];
  if($('tv-' + kind).children.length >= max){ toast(`${kind === 'data' ? '데이터' : '공유'} 디스크는 ${max}개까지입니다`); return; }
  $('tv-' + kind).insertAdjacentHTML('beforeend', `<tr><td class="c ip-no"></td>
    <td><input type="number" class="tvd-gb" min="1" max="${dk[`${kind}_max_gb`]}" step="1" value="${gb || (kind === 'shared' ? 10 : 50)}"></td>
    <td class="tvd-dev"></td>
    <td class="c"><button type="button" class="icon-btn del" title="이 디스크 빼기" onclick="this.closest('tr').remove();_tvDiskDraw()">${ICO_DEL}</button></td></tr>`);
  _tvDiskDraw();
  if(!gb) $('tv-' + kind).lastElementChild.querySelector('input').select();
}
function _tvDiskDraw(){
  const set = Number($('tv-count').value) > 1;
  const nShared = set ? $('tv-shared').children.length : 0;
  [['shared', 'shared'], ['data', 'data']].forEach(([k, ser]) => {
    const rows = [...$('tv-' + k).children];
    $(`tv-${k}-tbl`).style.display = rows.length ? '' : 'none';
    rows.forEach((tr, i) => {
      tr.querySelector('.ip-no').textContent = i + 1;
      const id = `scsi-SQEMU_QEMU_HARDDISK_${ser}${i + 1}`;
      tr.querySelector('.tvd-dev').textContent = _tvOs().conn === 'RDP' ? `디스크 ${(k === 'data' ? nShared : 0) + i + 1} (디스크 관리에서 초기화)` : `/dev/disk/by-id/${id}`;
      tr.querySelector('.tvd-dev').title = 'Linux: /dev/sdb 부터 차례로 생기며, 이 이름은 VM 이 바뀌어도 같음';
    });
  });
}
function _tvGbs(k){ return [...$('tv-' + k).querySelectorAll('.tvd-gb')].map(i => Number(i.value)); }
// 만들기 요청 중 표시 — 서버가 빈 IP(ping)·남은 자원을 확인하느라 1~몇 초 걸려, 버튼만 흐려지면 멈춘 것처럼 보였음.
// 버튼 글자를 바꾸고 같은 창의 취소도 잠시 막는다 (AIX 만들기 창 28-aixvm.js 도 씀)
function _tvBusy(btnId, on){
  const btn = $(btnId);
  btn.disabled = on;
  btn.textContent = on ? '요청 중…' : '만들기';
  btn.closest('.form-actions').querySelectorAll('.btn:not(.btn-primary)').forEach(b => { b.disabled = on; });
}
async function saveTvAdd(){
  const count = Number($('tv-count').value);
  const body = {name: $('tv-name').value.trim(), os_key: $('tv-os').value, size: $('tv-size').value, memo: $('tv-memo').value.trim(),
    count, os_disk_gb: Number($('tv-osdisk').value) || 0, data_disks: _tvGbs('data'),
    shared_disks: count > 1 ? _tvGbs('shared') : [], vip: count > 1 && $('tv-vip').checked};
  if(!body.name){ toast('이름을 입력하세요'); return; }
  if([...body.data_disks, ...body.shared_disks].some(g => !Number.isInteger(g) || g < 1)){ toast('디스크 크기는 1 이상의 GB 숫자로 넣으세요'); return; }
  _tvBusy('tv-add-save', true);
  try {
    const r = await _apiSend('POST', `/api/engineers/${ENG_ID}/testvms`, body);
    const what = r.set ? `세트 ${r.set.map(x => `${x.name} ${x.ip}`).join(', ')}` : `${r.name} (IP ${r.ip})`;
    toast(r.wait ? `${what} 요청 받음 — ${r.wait}` : `${what} 만들기 시작`, r.wait ? 7000 : 0);
  }
  catch(e){ toast(e.message); return; }
  finally { _tvBusy('tv-add-save', false); }
  closeModal('modal-tv-add');
  tvLoad();
}

// ── 관리자 설정 ───────────────────────────────────
let _tvSet = null;
const TVS_DISK = [['tvs-os-max', 'os_max_gb'], ['tvs-data-n', 'data_max_count'], ['tvs-data-gb', 'data_max_gb'], ['tvs-data-tot', 'data_total_gb'],
  ['tvs-set-min', 'set_min'], ['tvs-set-max', 'set_max'], ['tvs-sh-n', 'shared_max_count'], ['tvs-sh-gb', 'shared_max_gb'], ['tvs-sh-tot', 'shared_total_gb']];
// 설정의 계정 칸: 목록에는 내 계정만 나오므로, 다른 관리자가 골라 둔 계정은 따로 한 줄로 보여 그대로 저장되게 한다
// (없으면 빈 값으로 저장돼 VM 만들기·기한 처리가 멈췄음 — AIX 설정 창 28-aixvm.js 도 씀)
function tvOtherAcc(accs, id){
  return id && !accs.some(a => a.id === id) ? `<option value="${esc(id)}">다른 관리자가 고른 계정 (그대로 둠)</option>` : '';
}
async function openTvSettings(){
  try { _tvSet = await _apiSend('GET', `/api/engineers/${ENG_ID}/testvms/settings`); } catch(e){ toast(e.message); return; }
  const s = _tvSet.data, p = s.proxmox, n = s.net;
  $('tvs-url').value = p.url; $('tvs-node').value = p.node; $('tvs-pool').value = p.pool;
  $('tvs-acc').innerHTML = '<option value="">-- 토큰 계정 선택 --</option>' + _tvSet.accounts.map(a => `<option value="${esc(a.id)}">${esc(a.label)}</option>`).join('')
    + tvOtherAcc(_tvSet.accounts, p.account_id);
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
    <td><input data-k="min_disk_gb" type="number" value="${o.min_disk_gb || 20}"></td>
    <td><input data-k="boot_min" type="number" value="${o.boot_min}"></td></tr>`).join('');
  $('tvs-sizes').innerHTML = s.sizes.map(z => `<tr><td><input data-k="key" value="${esc(z.key)}"></td>
    <td><input data-k="cores" type="number" value="${z.cores}"></td><td><input data-k="mem_gb" type="number" value="${z.mem_gb}"></td>
    <td><input data-k="disk_gb" type="number" value="${z.disk_gb}"></td></tr>`).join('');
  [['tvs-days', 'days'], ['tvs-ext-days', 'extend_days'], ['tvs-ext-max', 'extend_max'], ['tvs-per-user', 'per_user'], ['tvs-win', 'win_per_user'], ['tvs-total', 'total']]
    .forEach(([id, k]) => { $(id).value = s[k]; });
  $('tvs-mem-free').value = s.capacity.mem_free_gb; $('tvs-disk-free').value = s.capacity.disk_free_pct;
  $('tvs-storage').value = p.storage || ''; $('tvs-nodes').value = p.nodes || '';
  TVS_DISK.forEach(([id, k]) => { $(id).value = s.disks[k]; });
  const sl = s.slack || {};
  $('tvs-bot').value = ''; $('tvs-app').value = '';
  $('tvs-bot-set').textContent = sl.bot_set ? '· 저장됨' : '· 없음';
  $('tvs-app-set').textContent = sl.app_set ? '· 저장됨' : '· 없음';
  $('tvs-portal').value = sl.portal_url || (location.protocol === 'https:' ? location.origin : '');
  $('tvs-slack-on').checked = !!sl.enabled;
  _tvsSlackShow(_tvSet.slack_status);
  openModal('modal-tv-settings');
}
function _tvsSlackShow(st){
  if(!st) return;
  $('tvs-slack-out').textContent = `지금: ${st.state}${st.error ? ' — ' + st.error : ''}${st.since ? ` (${st.since.slice(5, 16)})` : ''}`;
}
async function tvsSlackTest(){
  const out = $('tvs-slack-out');
  out.textContent = '저장 후 슬랙 연결 시험 중…';
  try {
    await _apiSend('PUT', `/api/engineers/${ENG_ID}/testvms/settings`, {data: _tvsBody()});
    $('tvs-bot').value = ''; $('tvs-app').value = '';
    const r = await _apiSend('POST', `/api/engineers/${ENG_ID}/testvms/settings/slack-test`);
    out.textContent = `✅ ${r.who} — 몇 초 뒤 봇이 연결됩니다`;
    setTimeout(async () => { try { _tvsSlackShow((await _apiSend('GET', `/api/engineers/${ENG_ID}/testvms/settings`)).slack_status); } catch(e){} }, 5000);
  } catch(e){ out.textContent = '❌ ' + e.message; }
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
    proxmox: {url: $('tvs-url').value.trim(), account_id: $('tvs-acc').value, node: $('tvs-node').value.trim(), pool: $('tvs-pool').value.trim(), storage: $('tvs-storage').value.trim(), nodes: $('tvs-nodes').value.trim()},
    disks: Object.fromEntries(TVS_DISK.map(([id, k]) => [k, Number($(id).value)])),
    net: {ip_from: $('tvs-ip-from').value.trim(), ip_to: $('tvs-ip-to').value.trim(), prefix: Number($('tvs-prefix').value), gateway: $('tvs-gw').value.trim(), dns: $('tvs-dns').value.trim()},
    os: _tvsRows('tvs-os'), sizes: _tvsRows('tvs-sizes').map(z => ({...z, name: z.key})),
    days: Number($('tvs-days').value), extend_days: Number($('tvs-ext-days').value), extend_max: Number($('tvs-ext-max').value),
    per_user: Number($('tvs-per-user').value), win_per_user: Number($('tvs-win').value), total: Number($('tvs-total').value),
    capacity: {mem_free_gb: Number($('tvs-mem-free').value), disk_free_pct: Number($('tvs-disk-free').value)},
    slack: {enabled: $('tvs-slack-on').checked, portal_url: $('tvs-portal').value.trim(), bot_token: $('tvs-bot').value.trim(), app_token: $('tvs-app').value.trim()}};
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

// ── 사용법 탭: 포털 주소·슬랙 워크스페이스·OS·크기·규칙 숫자를 지금 설정으로 채움 (본문은 index.html #lab-pane-help) ──
async function tvHelpFill(){
  document.querySelectorAll('.tvh-origin').forEach(e => { e.textContent = location.origin; });
  try { if(!_tvData) _tvData = await _apiSend('GET', `/api/engineers/${ENG_ID}/testvms`); } catch(e){ return; }
  const d = _tvData, o = d.options, q = d.quota;
  if(d.slack && d.slack.team){ $('tvh-team').textContent = d.slack.team; document.querySelectorAll('.tvh-team2').forEach(e => { e.textContent = d.slack.team; }); }
  if(o.os.length) $('tvh-os').textContent = o.os.map(x => x.name).join(' / ');
  $('tvh-sizes').textContent = o.sizes.map(z => `${z.name}(${z.cores}코어·${z.mem_gb}GB·디스크 ${z.disk_gb}GB)`).join(', ');
  const dk = o.disks;
  if($('tvh-disk')) $('tvh-disk').textContent = `OS 디스크 최대 ${dk.os_max_gb}GB · 데이터 디스크 ${dk.data_max_count}개(하나에 ${dk.data_max_gb}GB, 합계 ${dk.data_total_gb}GB)`;
  if($('tvh-set')) $('tvh-set').textContent = `VM ${dk.set_min}~${dk.set_max}대 · 공유 디스크 ${dk.shared_max_count}개까지(하나에 ${dk.shared_max_gb}GB, 합계 ${dk.shared_total_gb}GB)`;
  $('tvh-rules').innerHTML = [[q.per_user ? `${q.per_user}대` : '제한 없음', '한 사람이 동시에 쓸 수 있는 VM'], [q.win_per_user ? `${q.win_per_user}대` : '제한 없음', '그중 Windows'],
    [`${o.days}일`, '처음 기한'], [`${o.extend_days}일 × ${o.extend_max}번`, '연장할 수 있는 만큼'], ['다음 날 9시', '기한이 지나면 꺼짐 (그다음 날 삭제)']]
    .map(([a, b]) => `<div><b>${esc(a)}</b><span>${esc(b)}</span></div>`).join('');
}
