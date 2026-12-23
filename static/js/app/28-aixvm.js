// SE Portal 화면 스크립트 — 사내 테스트서버 > AIX VM 탭의 만들기 창·관리자 설정 (testvm_aix.py, 목록 표는 26-testvm.js drawTv 가 같이 그림)
// AIX VM = PowerVC 로 배포. 이미지·풀·크기·VM 수(1~5)·데이터/공유 디스크·NIM 으로 설치할 소프트웨어를 고른다.

// ── 만들기 창 ─────────────────────────────────────
function _axOpt(){ return _tvData.aix.options; }
function openAxAdd(){
  const o = _axOpt();
  if(!o.images.length){ toast('고를 수 있는 AIX 이미지가 없습니다 (관리자 설정)'); return; }
  $('ax-image').innerHTML = o.images.map(i => `<option value="${esc(i.key)}">${esc(i.name)}</option>`).join('');
  $('ax-size').innerHTML = o.sizes.map(s => `<option value="${esc(s.key)}">${esc(s.name)} · ${s.cores}코어 · ${s.mem_gb}GB</option>`).join('');
  if(o.sizes.some(s => s.key === 'small')) $('ax-size').value = 'small';
  const q = _tvData.aix.quota, left = q.per_user ? Math.max(0, q.per_user - q.mine) : Infinity;
  $('ax-count').innerHTML = Array.from({length: o.set_max}, (_, i) => i + 1).map(n =>
    `<option value="${n}" ${n > left ? 'disabled' : ''}>${n === 1 ? '1대' : `${n}대 세트 (클러스터 시험)`}${n > left ? ' — 한도 초과' : ''}</option>`).join('');
  $('ax-count-hint').textContent = `내 AIX VM ${tvLim(q.mine, q.per_user)}`;
  $('ax-sw').innerHTML = '';
  $('ax-name').value = ''; $('ax-memo').value = ''; $('ax-vip').checked = false;
  $('ax-data').innerHTML = ''; $('ax-shared').innerHTML = '';
  axImageChanged();
  openModal('modal-ax-add');
  setTimeout(() => $('ax-name').focus(), 50);
}
// 소프트웨어: 제품마다 한 줄 — 체크 + 버전 고르기. 고른 이미지의 AIX 버전에 설치되는 버전만(sw.aix 가 비면 모두),
// 매체가 준비된 것만 고를 수 있음. 이미지를 바꿔도 같은 제품의 체크·버전은 가능하면 그대로 둠.
function axSwDraw(){
  const o = _axOpt(), img = o.images.find(i => i.key === $('ax-image').value) || {}, lvl = img.aix || '';
  const was = {};
  $('ax-sw').querySelectorAll('input[type=checkbox]').forEach(c => { was[c.dataset.p] = {on: c.checked, v: $('ax-sw-v' + c.dataset.i)?.value}; });
  const prods = [];
  o.software.forEach(x => { let g = prods.find(p => p.product === x.product); if(!g) prods.push(g = {product: x.product, vers: []}); g.vers.push(x); });
  $('ax-sw').innerHTML = prods.map((g, i) => {
    const fit = g.vers.filter(v => !lvl || !(v.aix || []).length || v.aix.includes(lvl)), ok = fit.filter(v => v.ready);
    const why = !fit.length ? `AIX ${esc(lvl)} 용 버전 없음` : !ok.length ? '매체 준비 안 됨' : '';
    const w = was[g.product] || {}, pick = ok.some(v => v.key === w.v) ? w.v : ok[0]?.key;
    const ver = ok.length > 1
      ? `<select id="ax-sw-v${i}" class="ax-sw-ver" onclick="event.stopPropagation()">${ok.map(v => `<option value="${esc(v.key)}" ${v.key === pick ? 'selected' : ''}>${esc(v.version || v.name)}</option>`).join('')}</select>`
      : ok.length ? `<span class="en-hint">${esc(ok[0].version)}</span><input type="hidden" id="ax-sw-v${i}" value="${esc(ok[0].key)}">` : `<span class="en-hint">${why}</span>`;
    return `<label class="nt-chk${why ? ' ax-off' : ''}" title="${why ? (fit.length ? 'NIM 서버에 설치 매체(lpp_source)가 아직 없음 — 관리자 설정' : `이 제품은 AIX ${esc(lvl)} 에 설치되는 버전이 설정에 없음`) : 'NIM 의 설치 매체로 nim -o cust'}">
      <input type="checkbox" data-i="${i}" data-p="${esc(g.product)}" ${why ? 'disabled' : w.on ? 'checked' : ''}> ${esc(g.product)} ${ver}</label>`;
  }).join('');
  $('ax-sw-lvl').textContent = lvl ? `AIX ${lvl} 에 설치되는 버전만` : '';
}
function axImageChanged(){
  axSwDraw();
  const o = _axOpt(), img = o.images.find(i => i.key === $('ax-image').value) || {pools: []}, cur = $('ax-pool').value;
  $('ax-pool').innerHTML = o.pools.map(p => `<option value="${esc(p.key)}" ${img.pools.includes(p.key) ? '' : 'disabled'}>${esc(p.name)}${img.pools.includes(p.key) ? '' : ' — 이 이미지 없음'}</option>`).join('');
  $('ax-pool').value = img.pools.includes(cur) ? cur : (img.pools[0] || '');
  axCountChanged();
}
function axCountChanged(){
  const n = Number($('ax-count').value), set = n > 1, dk = _axOpt().disks;
  $('ax-shared-row').style.display = set ? '' : 'none';
  if(set && !$('ax-shared').children.length && dk.shared_max_count) axAddDisk('shared', 10);
  $('ax-name').maxLength = set ? 18 : 20;
  $('ax-data-hint').textContent = `VM 마다 · ${dk.data_max_count}개까지, 하나에 ${dk.data_max_gb}GB, 합계 ${dk.data_total_gb}GB`;
  $('ax-shared-hint').textContent = `${dk.shared_max_count}개까지, 하나에 ${dk.shared_max_gb}GB, 합계 ${dk.shared_total_gb}GB`;
  axNameHint();
  _axDiskDraw();
  const o = _tvData.options;
  $('ax-add-note').innerHTML = `IP·root 비밀번호는 자동으로 정해집니다(IP 는 PowerVC 네트워크가 줌). 배포·부팅에 <b>10분 안팎</b>, 소프트웨어를 고르면 NIM 설치가 끝날 때까지 더 걸립니다.
    다 되면 이 목록의 <b>SSH</b> 버튼으로 바로 접속할 수 있습니다. 기한은 오늘부터 <b>${o.days}일</b>.
    ${set ? '<br>세트는 <b>함께 연장·삭제</b>되고, VM 마다 /etc/hosts 에 세트 이름이 들어갑니다. 공유 디스크는 <b>reserve_policy=no_reserve</b> 로 바꿔 둡니다.' : ''}
    새 디스크는 비어 있습니다 — 목록의 hdisk 이름표를 보고 VG·파일시스템을 만드세요.`;
}
function axNameHint(){
  const n = Number($('ax-count').value), b = $('ax-name').value.trim().replace(/^t-/, '') || '이름';
  $('ax-name-hint').textContent = n > 1
    ? `영문 소문자·숫자·하이픈 18자 → ${Array.from({length: n}, (_, i) => `t-${b}-${i + 1}`).join(', ')}`
    : '영문 소문자·숫자·하이픈 20자, 앞에 t- 가 붙음 (= 호스트 이름)';
}
function axAddDisk(kind, gb){
  const dk = _axOpt().disks, max = dk[`${kind}_max_count`];
  if($('ax-' + kind).children.length >= max){ toast(`${kind === 'data' ? '데이터' : '공유'} 디스크는 ${max}개까지입니다`); return; }
  $('ax-' + kind).insertAdjacentHTML('beforeend', `<tr><td class="c ip-no"></td>
    <td><input type="number" class="tvd-gb" min="1" max="${dk[`${kind}_max_gb`]}" step="1" value="${gb || (kind === 'shared' ? 10 : 20)}"></td>
    <td class="tvd-dev"></td>
    <td class="c"><button type="button" class="icon-btn del" title="이 디스크 빼기" onclick="this.closest('tr').remove();_axDiskDraw()">${ICO_DEL}</button></td></tr>`);
  _axDiskDraw();
  if(!gb) $('ax-' + kind).lastElementChild.querySelector('input').select();
}
function _axDiskDraw(){
  ['shared', 'data'].forEach(k => {
    const rows = [...$('ax-' + k).children];
    $(`ax-${k}-tbl`).style.display = rows.length ? '' : 'none';
    rows.forEach((tr, i) => {
      tr.querySelector('.ip-no').textContent = i + 1;
      tr.querySelector('.tvd-dev').textContent = `${k}${i + 1} — hdisk 번호는 만든 뒤 목록에 표시`;
    });
  });
}
function _axGbs(k){ return [...$('ax-' + k).querySelectorAll('.tvd-gb')].map(i => Number(i.value)); }
async function saveAxAdd(){
  const count = Number($('ax-count').value);
  const body = {name: $('ax-name').value.trim(), image: $('ax-image').value, pool: $('ax-pool').value, size: $('ax-size').value, count,
    data_disks: _axGbs('data'), shared_disks: count > 1 ? _axGbs('shared') : [], vip: count > 1 && $('ax-vip').checked,
    software: [...$('ax-sw').querySelectorAll('input[type=checkbox]:checked')].map(i => $('ax-sw-v' + i.dataset.i).value), memo: $('ax-memo').value.trim()};
  if(!body.name){ toast('이름을 입력하세요'); return; }
  if(!body.pool){ toast('스토리지 풀을 고르세요'); return; }
  if([...body.data_disks, ...body.shared_disks].some(g => !Number.isInteger(g) || g < 1)){ toast('디스크 크기는 1 이상의 GB 숫자로 넣으세요'); return; }
  const btn = $('ax-add-save'); btn.disabled = true;
  try {
    const r = await _apiSend('POST', `/api/engineers/${ENG_ID}/testvms/aix`, body);
    toast(r.wait ? `${r.set.map(x => x.name).join(', ')} 요청 받음 — ${r.wait}` : `${r.set.map(x => x.name).join(', ')} 만들기 시작 — 10분 안팎 걸립니다`, r.wait ? 7000 : 0);
  }
  catch(e){ toast(e.message); btn.disabled = false; return; }
  btn.disabled = false;
  closeModal('modal-ax-add');
  tvLoad();
}

// ── 관리자 설정 (PowerVC·이미지·풀·크기·NIM·소프트웨어) — 저장은 테스트 VM 설정과 같은 API 의 powervc 칸 ──
let _axSet = null;
const AXS_DISK = [['axs-data-n', 'data_max_count'], ['axs-data-gb', 'data_max_gb'], ['axs-data-tot', 'data_total_gb'],
  ['axs-sh-n', 'shared_max_count'], ['axs-sh-gb', 'shared_max_gb'], ['axs-sh-tot', 'shared_total_gb']];
const AXS_NUM = [['axs-boot', 'boot_min'], ['axs-per-user', 'per_user'], ['axs-total', 'total'], ['axs-set-max', 'set_max']];
async function openAxSettings(){
  try { _axSet = await _apiSend('GET', `/api/engineers/${ENG_ID}/testvms/settings`); } catch(e){ toast(e.message); return; }
  const p = _axSet.data.powervc, accs = _axSet.aix.accounts;
  const accOpts = sel => '<option value="">-- 계정 선택 --</option>' + accs.map(a => `<option value="${esc(a.id)}" ${a.id === sel ? 'selected' : ''}>${esc(a.label)}</option>`).join('')
    + tvOtherAcc(accs, sel).replace('<option ', '<option selected ');
  $('axs-url').value = p.url; $('axs-project').value = p.project; $('axs-net').value = p.network;
  $('axs-acc').innerHTML = accOpts(p.account_id);
  $('axs-enabled').checked = !!p.enabled;
  $('axs-test-out').textContent = _axSet.aix.fingerprint ? `저장된 인증서 지문 ${_axSet.aix.fingerprint.slice(0, 23)}…` : '아직 연결 시험을 하지 않았습니다';
  AXS_NUM.forEach(([id, k]) => { $(id).value = p[k]; });
  AXS_DISK.forEach(([id, k]) => { $(id).value = p.disks[k]; });
  $('axs-pools').innerHTML = p.pools.map(x => `<tr><td><input data-k="key" value="${esc(x.key)}"></td><td><input data-k="name" value="${esc(x.name)}"></td>
    <td><input data-k="vtype" value="${esc(x.vtype)}"></td></tr>`).join('');
  _axsImages(p.images.length ? p.images : [{key: '', name: '', pools: {}, enabled: true}]);
  $('axs-sizes').innerHTML = p.sizes.map(z => `<tr><td><input data-k="key" value="${esc(z.key)}"></td><td><input data-k="flavor" value="${esc(z.flavor)}"></td>
    <td><input data-k="cores" type="number" value="${z.cores}"></td><td><input data-k="mem_gb" type="number" value="${z.mem_gb}"></td></tr>`).join('');
  const n = p.nim || {};
  $('axs-nim-acc').innerHTML = accOpts(n.account_id);
  $('axs-nim-host').value = n.host || ''; $('axs-nim-master').value = n.master || ''; $('axs-nim-mip').value = n.master_ip || '';
  _axsSw(p.software);
  openModal('modal-ax-settings');
}
// 소프트웨어 표: 줄 하나 = 제품 + 버전. 같은 제품의 다른 버전은 '+ 버전 추가'로 줄을 더 둠(키는 줄마다 다르게)
function _axsSw(rows){
  $('axs-sw').innerHTML = rows.map(s => { const pv = _axsProdVer(s); return `<tr><td class="c"><input type="checkbox" data-k="enabled" ${s.enabled ? 'checked' : ''}></td>
    <td><input data-k="key" value="${esc(s.key)}" placeholder="scale423"></td><td><input data-k="product" value="${esc(pv[0])}" placeholder="IBM Storage Scale"></td>
    <td><input data-k="version" value="${esc(pv[1])}" placeholder="4.2.3.8"></td>
    <td><input data-k="aix" value="${esc(s.aix || '')}" placeholder="모두"></td>
    <td><input data-k="lpp_source" value="${esc(s.lpp_source || '')}" list="axs-lpp-list" placeholder="기본 [패치 …]"></td>
    <td><input data-k="filesets" value="${esc(s.filesets || '')}"></td></tr>`; }).join('');
}
// 예전 설정(제품·버전 칸 없음): 이름 끝 버전 숫자를 떼어 보여 줌 (testvm_aix.sw_product 와 같은 규칙)
function _axsProdVer(s){
  if(s.product) return [s.product, s.version || ''];
  const m = (s.name || '').trim().match(/^(.*?)\s+v?(\d+(?:\.\d+)+)$/);
  return m ? [m[1], s.version || m[2]] : [s.name || s.key || '', s.version || ''];
}
function axsAddSw(){
  const rows = _axsRows('axs-sw'), last = rows[rows.length - 1] || {};
  _axsSw([...rows, {key: '', product: last.product || '', version: '', aix: last.aix || '', lpp_source: '', filesets: last.filesets || '', enabled: true}]);
}
// 이미지 표: 풀마다 이미지 id 칸 (연결 시험으로 받은 이미지 목록이 datalist 로 붙음)
function _axsImages(images){
  const pools = _axsRows('axs-pools').filter(x => x.key);
  $('axs-img-head').innerHTML = `<th class="c">사용</th><th>키</th><th>이름</th><th style="width:76px" title="소프트웨어 버전을 거르는 기준 — 비면 이름에서 어림(AIX 7.2 / 7200-05-12)">AIX 버전</th>${pools.map(x => `<th>${esc(x.name || x.key)} 이미지 id</th>`).join('')}`;
  $('axs-images').innerHTML = images.map(i => `<tr><td class="c"><input type="checkbox" data-k="enabled" ${i.enabled ? 'checked' : ''}></td>
    <td><input data-k="key" value="${esc(i.key)}" placeholder="aix72512"></td><td><input data-k="name" value="${esc(i.name)}" placeholder="AIX 7.2 TL5 SP12"></td>
    <td><input data-k="aix" value="${esc(i.aix || '')}" placeholder="${esc(_axsLvl(i.name))}"></td>
    ${pools.map(x => `<td><input data-pool="${esc(x.key)}" value="${esc((i.pools || {})[x.key] || '')}" list="axs-img-list" class="mono" style="font-size:12px"></td>`).join('')}</tr>`).join('');
}
// 이미지 이름에서 AIX 버전 어림 (testvm_aix.image_level 과 같은 규칙) — 칸이 비었을 때 흐리게 보여 줌
function _axsLvl(n){ n = n || ''; const m = n.match(/AIX\s*v?(\d)\.(\d)/i) || n.match(/\b(\d)(\d)00-\d\d/); return m ? `${m[1]}.${m[2]}` : '예 7.2'; }
function axsAddImage(){ _axsImages([..._axsImgRows(), {key: '', name: '', pools: {}, enabled: true}]); }
function _axsImgRows(){
  return [...$('axs-images').querySelectorAll('tr')].map(tr => {
    const o = {pools: {}};
    tr.querySelectorAll('[data-k]').forEach(i => { o[i.dataset.k] = i.type === 'checkbox' ? i.checked : i.value.trim(); });
    tr.querySelectorAll('[data-pool]').forEach(i => { if(i.value.trim()) o.pools[i.dataset.pool] = i.value.trim(); });
    return o;
  });
}
function _axsRows(tb){
  return [...$(tb).querySelectorAll('tr')].map(tr => {
    const o = {};
    tr.querySelectorAll('[data-k]').forEach(i => { o[i.dataset.k] = i.type === 'checkbox' ? i.checked : i.value.trim(); });
    return o;
  });
}
function _axsBody(){
  return {powervc: {enabled: $('axs-enabled').checked, url: $('axs-url').value.trim(), account_id: $('axs-acc').value,
    project: $('axs-project').value.trim(), network: $('axs-net').value.trim(),
    ...Object.fromEntries(AXS_NUM.map(([id, k]) => [k, Number($(id).value)])),
    disks: Object.fromEntries(AXS_DISK.map(([id, k]) => [k, Number($(id).value)])),
    pools: _axsRows('axs-pools').filter(x => x.key), images: _axsImgRows().filter(x => x.key),
    sizes: _axsRows('axs-sizes').filter(x => x.key).map(z => ({...z, name: z.key})),
    nim: {account_id: $('axs-nim-acc').value, host: $('axs-nim-host').value.trim(), master: $('axs-nim-master').value.trim(), master_ip: $('axs-nim-mip').value.trim()},
    software: _axsRows('axs-sw').filter(x => x.key).map(x => ({...x, name: `${x.product} ${x.version}`.trim()}))}};
}
async function axsTest(){
  const out = $('axs-test-out');
  out.textContent = '저장 후 연결 시험 중…';
  try {
    await _apiSend('PUT', `/api/engineers/${ENG_ID}/testvms/settings`, {data: _axsBody()});
    const r = await _apiSend('POST', `/api/engineers/${ENG_ID}/testvms/settings/aix-test`);
    $('axs-img-list').innerHTML = r.images.map(i => `<option value="${esc(i.id)}">${esc(i.name)}</option>`).join('');
    $('axs-lpp-list').innerHTML = r.lpp_sources.map(x => `<option value="${esc(x)}"></option>`).join('');
    out.textContent = `✅ PowerVC 연결 · 인증서 지문 ${r.fingerprint.slice(0, 23)}…
이미지 ${r.images.length}개 · 플레이버 ${r.flavors.join(', ')} · 스토리지 템플릿 ${r.vtypes.length}개`
      + (r.lpp_sources.length ? `\nNIM lpp_source: ${r.lpp_sources.join(', ')}` : r.nim_error ? `\n⚠ NIM: ${r.nim_error}` : '')
      + (r.missing.length ? `\n⚠ 찾지 못함: ${r.missing.join(', ')}` : '');
  } catch(e){ out.textContent = '❌ ' + e.message; }
}
async function saveAxSettings(){
  const keys = _axsRows('axs-sw').map(x => x.key).filter(Boolean);
  if(new Set(keys).size !== keys.length) return toast('소프트웨어 키가 겹칩니다 — 버전마다 다른 키를 쓰세요');
  try { await _apiSend('PUT', `/api/engineers/${ENG_ID}/testvms/settings`, {data: _axsBody()}); } catch(e){ toast(e.message); return; }
  closeModal('modal-ax-settings');
  toast('저장했습니다');
  tvLoad();
}
