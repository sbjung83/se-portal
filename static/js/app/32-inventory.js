// ── 재고 관리 (팀 공용 — routers/inventory.py) ─────────────────────────────
// 탭: 재고 현황(품목 표) / 입출고 이력 / 보관 위치. 보기·출고·반납은 누구나(출고는 내 사이트·장비·작업에 연결),
// 품목·입고·수량 조정·시리얼 상태·위치는 재고 담당(계정 관리에서 지정)·관리자만 — 버튼도 그때만 보임(서버도 거절).
let _inv = null, _invTab = 'items', _invPreset = '', _invLow = false, _invKind = '', _invLoc = '', _invPage = 1, _invArch = false;
let _invMoves = [], _invView = null, _invSites = null;
const INV_PAGE = 20;
const INV_MOVE_CLS = {'입고': 'b-blue', '출고': 'b-amber', '반납': 'b-green', '조정': 'b-gray', '상태 변경': 'b-gray'};
const INV_UNIT_CLS = {'재고': 'b-green', '출고': 'b-amber', '불량': 'b-red', '폐기': 'b-gray'};
const _invName = it => [it.vendor, it.model].filter(Boolean).join(' ');

async function renderInventory(){
  if(_invPreset === 'low'){ _invTab = 'items'; _invLow = true; _invPage = 1; }
  _invPreset = '';
  try { _inv = await _apiSend('GET', '/api/inventory'); }
  catch(e){ $('inv-list').innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  // 보관(숨김)한 품목 = 이력이 있어 지우지 않고 숨긴 것 — 목록·요약에서 빼고, '보관한 품목 n'을 누르면 그것만 봄
  _inv.archived = _inv.items.filter(x => x.archived);
  _inv.live = _inv.items.filter(x => !x.archived);
  if(!_inv.archived.length) _invArch = false;
  _inv.items = _invArch ? _inv.archived : _inv.live;
  const items = _inv.live, low = items.filter(x => x.low).length;
  $('inv-tabs').innerHTML = [['items', '재고 현황'], ['moves', '입출고 이력'], ['locs', '보관 위치']]
    .map(([k, t]) => `<button class="svh-tab ${_invTab === k ? 'active' : ''}" onclick="invTab('${k}')">${t}</button>`).join('');
  const sum = (t, n, cls, on, click) => `<div class="wr-sum-i${n ? '' : ' zero'}${cls ? ' ' + cls : ''}${on ? ' on st-f' : click ? ' st-f' : ''}"${click ? ` onclick="${click}"` : ''}><span>${t}</span><b>${n}</b></div>`;
  $('inv-sum').innerHTML = sum('품목', items.length) + sum('장비 재고', items.filter(x => x.kind === '장비').reduce((a, x) => a + x.stock, 0))
    + sum('부품 재고', items.filter(x => x.kind === '부품').reduce((a, x) => a + x.stock, 0))
    + sum('최소 수량 부족', low, low ? 'red' : '', _invLow, low || _invLow ? 'invLowToggle()' : '')
    + sum('이번 달 출고', _inv.out_month) + sum('보관 위치', _inv.locations.length);
  $('inv-note').innerHTML = (_inv.managers.length ? `재고 담당: <b>${_inv.managers.map(esc).join(', ')}</b>. ` : '재고 담당이 아직 정해지지 않았습니다(관리자가 계정 관리에서 지정 — 그전에는 관리자만 품목·입고를 고칩니다). ')
    + '품목 추가·입고·수량 조정·보관 위치는 재고 담당·관리자가, <b>출고·반납은 누구나</b> 합니다 — 부품을 쓴 사람이 내 사이트·장비·작업에 연결해 남기면 그 장비의 이력에도 보입니다.';
  if(_invTab === 'moves') return invLoadMoves();
  if(_invTab === 'locs') return drawInvLocs();
  drawInvItems();
}
function invTab(k){ _invTab = k; _invPage = 1; renderInventory(); }
function invLowToggle(){ _invLow = !_invLow; _invTab = 'items'; _invPage = 1; renderInventory(); }
function invOpenFrom(id){ document.querySelector('.nav-item[data-page="inventory"]')?.click(); openInvItem(id); }

// 재고 현황
function drawInvItems(){
  const m = _inv.can_manage;
  const prevQ = $('inv-q') ? $('inv-q').value : '';
  $('inv-head').innerHTML = `<span class="sm-panel-title">${_invArch ? '보관한 품목' : '재고 현황'}</span>
    <input type="text" id="inv-q" class="pj-search" placeholder="모델 · 파트 번호 · 사양 · 시리얼 검색" value="${esc(prevQ)}" oninput="_invPage=1;drawInvRows()">
    <select id="inv-kind" class="filter-select" onchange="_invKind=this.value;_invPage=1;drawInvRows()"><option value="">구분 전체</option>${_inv.kinds.map(k => `<option ${_invKind === k ? 'selected' : ''}>${k}</option>`).join('')}</select>
    <select id="inv-loc" class="filter-select" onchange="_invLoc=this.value;_invPage=1;drawInvRows()"><option value="">위치 전체</option>${_inv.locations.map(l => `<option value="${l.id}" ${_invLoc === l.id ? 'selected' : ''}>${esc(l.name)}</option>`).join('')}</select>
    <label class="en-hint" style="display:flex;align-items:center;gap:4px;margin:0"><input type="checkbox" ${_invLow ? 'checked' : ''} onchange="invLowToggle()" style="width:auto">부족만</label>
    <span style="flex:1"></span><span id="inv-info" class="sm-panel-info"></span>
    ${_inv.archived.length ? `<button class="btn btn-sm${_invArch ? ' btn-primary' : ''}" onclick="_invArch=!_invArch;_invPage=1;renderInventory()" title="이력이 있어 지우지 않고 숨긴 품목">${_invArch ? '재고 현황으로' : '보관한 품목 ' + _inv.archived.length}</button>` : ''}
    <button class="btn btn-sm" onclick="location.href='/api/inventory/export'">엑셀 받기</button>
    ${m ? '<button class="btn btn-sm btn-primary" onclick="openInvItemEdit()">+ 품목 추가</button>' : ''}`;
  drawInvRows();
}
function _invRows(){
  const words = ($('inv-q')?.value || '').toLowerCase().split(/\s+/).filter(Boolean);
  return _inv.items.filter(it => (!_invKind || it.kind === _invKind) && (!_invLow || it.low)
    && (!_invLoc || it.location_id === _invLoc || (it.unit_locations || []).includes((_inv.locations.find(l => l.id === _invLoc) || {}).name))
    && words.every(w => [it.vendor, it.model, it.part_no, it.spec, it.category, it.memo, it.location].join(' ').toLowerCase().includes(w)));
}
function drawInvRows(){
  const rows = _invRows();
  const pages = Math.max(1, Math.ceil(rows.length / INV_PAGE));
  _invPage = Math.min(Math.max(1, _invPage), pages);
  renderPagination('inv-page', rows.length, _invPage, 'invGoPage', INV_PAGE);
  $('inv-info').innerHTML = rows.length !== _inv.items.length ? `<span class="sh-mon-cnt">${rows.length} / ${_inv.items.length}품목</span>` : '';
  const part = rows.slice((_invPage - 1) * INV_PAGE, _invPage * INV_PAGE);
  const loc = it => it.track === '수량' ? esc(it.location || '-') : esc((it.unit_locations || []).join(', ') || '-');
  const stock = it => `<b class="${it.low ? 'inv-low' : ''}">${it.stock}</b>${it.min_qty ? `<span class="dev-muted"> / 최소 ${it.min_qty}</span>` : ''}`
    + (it.archived ? '' : !it.stock ? ` <span class="badge ${it.low ? 'b-red' : 'b-gray'}" title="재고가 없습니다 — [입고]로 수량을 넣어야 출고할 수 있습니다">재고 없음</span>`
       : it.low ? ' <span class="badge b-red">부족</span>' : '')
    + (it.track === '시리얼' && (it.units_count['출고'] || it.units_count['불량']) ? `<div class="dev-muted">${[['출고', it.units_count['출고']], ['불량', it.units_count['불량']]].filter(x => x[1]).map(x => `${x[0]} ${x[1]}`).join(' · ')}</div>` : '');
  const empty = _invArch ? '보관한 품목이 없습니다' : _inv.items.length ? '조건에 맞는 품목이 없습니다' : (_inv.can_manage ? '등록한 품목이 없습니다 — [+ 품목 추가]로 시작하세요' : '등록한 품목이 없습니다 — 재고 담당이 품목을 등록합니다');
  $('inv-list').innerHTML = `<table class="cl-table sm-table sh-table sh-inhead">
    <colgroup><col style="width:160px"><col><col style="width:14%"><col style="width:17%"><col style="width:14%"><col style="width:120px"><col style="width:${_inv.can_manage ? 150 : 90}px"></colgroup>
    <thead><tr><th>구분</th><th>모델 · 품명</th><th>파트 번호</th><th>사양</th><th>보관 위치</th><th>재고</th><th class="c">관리</th></tr></thead>
    <tbody>${part.length ? part.map(it => `<tr style="cursor:pointer" onclick="openInvItem('${it.id}')">
      <td style="white-space:nowrap"><span class="badge b-gray">${esc(it.kind)}</span> <span class="dev-muted">${esc(it.category || '')}</span></td>
      <td class="sm-t"><b>${esc(_invName(it))}</b>${it.archived ? ' <span class="badge b-gray" title="이력이 있어 지우지 않고 숨긴 품목 — 눌러서 [되살리기]">보관</span>' : ''}${it.track === '시리얼' ? ' <span class="badge b-gray" title="시리얼로 한 대씩 관리">S/N</span>' : ''}${it.memo ? `<div class="wp-purpose">${esc(it.memo)}</div>` : ''}</td>
      <td class="mono">${esc(it.part_no || '-')}</td><td>${esc(it.spec || '-')}</td><td>${loc(it)}</td><td>${stock(it)}</td>
      <td class="c" onclick="event.stopPropagation()">${it.archived ? '' : _inv.can_manage ? `<button class="btn btn-sm" onclick="openInvMove('in','${it.id}')">입고</button> ` : ''}${it.archived ? '' : `<button class="btn btn-sm" onclick="openInvMove('out','${it.id}')">출고</button>`}</td>
    </tr>`).join('') : `<tr class="cl-msg"><td colspan="7">${empty}</td></tr>`}</tbody></table>`;
}
function invGoPage(n){ _invPage = n; drawInvRows(); }

// 입출고 이력
async function invLoadMoves(){
  const prevQ = $('inv-mq') ? $('inv-mq').value : '', prevK = $('inv-mk') ? $('inv-mk').value : '', prevM = $('inv-mm') ? $('inv-mm').value : '';
  $('inv-head').innerHTML = `<span class="sm-panel-title">입출고 이력</span>
    <input type="text" id="inv-mq" class="pj-search" placeholder="품목 · 시리얼 · 사이트 · 장비 · 작업 · 담당 검색" value="${esc(prevQ)}">
    <select id="inv-mk" class="filter-select" onchange="invLoadMoves()"><option value="">구분 전체</option>${Object.keys(INV_MOVE_CLS).map(k => `<option ${prevK === k ? 'selected' : ''}>${k}</option>`).join('')}</select>
    <input type="month" id="inv-mm" class="filter-select" value="${esc(prevM)}" onchange="invLoadMoves()" title="이 달만 (비우면 전체)">
    <span style="flex:1"></span><span id="inv-info" class="sm-panel-info"></span>
    <button class="btn btn-sm" onclick="location.href='/api/inventory/export'">엑셀 받기</button>`;
  $('inv-mq').addEventListener('input', () => { clearTimeout(window._invMT); window._invMT = setTimeout(invLoadMoves, 300); });
  if(prevQ){ $('inv-mq').focus(); $('inv-mq').setSelectionRange(prevQ.length, prevQ.length); }
  try { _invMoves = await _apiSend('GET', `/api/inventory/moves?q=${encodeURIComponent(prevQ)}&kind=${encodeURIComponent(prevK)}&month=${encodeURIComponent(prevM)}`); }
  catch(e){ $('inv-list').innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  _invPage = 1; drawInvMoves();
}
function _invWhere(m){
  const a = [m.site_name, m.device_name].filter(Boolean).map(esc).join(' · ') || esc(m.to_text || '');
  return (a || (m.kind === '입고' || m.kind === '조정' || m.kind === '상태 변경' ? esc(m.location_name || '-') : '-'))
    + (m.entry_label ? `<div class="wp-purpose">${esc(m.entry_label)}</div>` : '') + (m.to_text && m.site_name ? `<div class="wp-purpose">${esc(m.to_text)}</div>` : '');
}
const _invQty = m => `<b>${m.qty > 0 ? '+' : ''}${m.qty}</b> <span class="dev-muted">→ ${m.stock_after}</span>`;
function drawInvMoves(){
  const rows = _invMoves;
  const pages = Math.max(1, Math.ceil(rows.length / INV_PAGE));
  _invPage = Math.min(Math.max(1, _invPage), pages);
  renderPagination('inv-page', rows.length, _invPage, 'invGoMovePage', INV_PAGE);
  $('inv-info').innerHTML = `<span class="sh-mon-cnt">${rows.length >= 500 ? '최근 500' : rows.length}건</span>`;
  const part = rows.slice((_invPage - 1) * INV_PAGE, _invPage * INV_PAGE);
  $('inv-list').innerHTML = `<table class="cl-table sm-table sh-table sh-inhead">
    <colgroup><col style="width:150px"><col style="width:84px"><col style="width:24%"><col style="width:110px"><col><col style="width:90px"><col style="width:16%"></colgroup>
    <thead><tr><th>일시</th><th>구분</th><th>품목 · 시리얼</th><th>수량 → 재고</th><th>사이트 · 장비 · 작업 / 위치</th><th>담당</th><th>메모</th></tr></thead>
    <tbody>${part.length ? part.map(m => `<tr style="cursor:pointer" onclick="openInvItem('${m.item_id}')">
      <td class="mono" style="white-space:nowrap">${esc((m.at || "").slice(0, 16))}</td><td><span class="badge ${INV_MOVE_CLS[m.kind] || 'b-gray'}">${esc(m.kind)}</span></td>
      <td class="sm-t"><b>${esc(m.item || '')}</b>${m.serial_no ? `<div class="mono dev-muted">${esc(m.serial_no)}</div>` : ''}</td>
      <td>${_invQty(m)}</td><td class="sm-t">${_invWhere(m)}</td><td>${esc(m.engineer_name)}</td><td class="sm-t">${esc(m.memo || '')}</td>
    </tr>`).join('') : '<tr class="cl-msg"><td colspan="7">입출고 기록이 없습니다</td></tr>'}</tbody></table>`;
}
function invGoMovePage(n){ _invPage = n; drawInvMoves(); }

// 보관 위치
function drawInvLocs(){
  const m = _inv.can_manage;
  $('inv-head').innerHTML = `<span class="sm-panel-title">보관 위치</span><span style="flex:1"></span>
    ${m ? '<button class="btn btn-sm btn-primary" onclick="openInvLoc()">+ 위치 추가</button>' : ''}`;
  $('inv-page').innerHTML = '';
  const L = _inv.locations;
  $('inv-list').innerHTML = `<table class="cl-table sm-table sh-table sh-inhead">
    <colgroup><col style="width:30%"><col><col style="width:140px"><col style="width:${m ? 90 : 1}px"></colgroup>
    <thead><tr><th>위치</th><th>메모</th><th>둔 것</th><th class="c">${m ? '관리' : ''}</th></tr></thead>
    <tbody>${L.length ? L.map(l => `<tr${m ? ` style="cursor:pointer" onclick="openInvLoc('${l.id}')"` : ''}>
      <td><b>${esc(l.name)}</b></td><td>${esc(l.memo || '-')}</td>
      <td><a href="javascript:void 0" onclick="event.stopPropagation();_invLoc='${l.id}';invTab('items')">${l.count}건</a></td>
      <td class="c cl-act" onclick="event.stopPropagation()">${m ? `<button class="icon-btn edit" title="수정" onclick="openInvLoc('${l.id}')">${ICO_EDIT}</button>` : ''}</td>
    </tr>`).join('') : `<tr class="cl-msg"><td colspan="4">등록한 보관 위치가 없습니다${m ? ' — [+ 위치 추가]' : ''}</td></tr>`}</tbody></table>`;
}
function openInvLoc(id){
  const l = (_inv.locations || []).find(x => x.id === id) || {};
  $('ivl-title').textContent = id ? '보관 위치 수정' : '보관 위치 추가';
  $('ivl-id').value = id || ''; $('ivl-name').value = l.name || ''; $('ivl-memo').value = l.memo || '';
  $('ivl-del').style.display = id ? '' : 'none';
  openModal('modal-inv-loc'); $('ivl-name').focus();
}
async function saveInvLoc(){
  const id = $('ivl-id').value, body = {name: $('ivl-name').value, memo: $('ivl-memo').value};
  try { id ? await _apiSend('PUT', `/api/inventory/locations/${id}`, body) : await api.post('/api/inventory/locations', body); }
  catch(e){ toast(e.message); return; }
  closeModal('modal-inv-loc'); toast('저장했습니다'); renderInventory();
}
async function deleteInvLoc(){
  if(!confirm('이 보관 위치를 지울까요?')) return;
  try { await api.del(`/api/inventory/locations/${$('ivl-id').value}`); } catch(e){ toast(e.message); return; }
  closeModal('modal-inv-loc'); toast('지웠습니다'); renderInventory();
}

// 품목 추가·수정
const _invLocOpts = (sel, none = '위치 없음') => `<option value="">${none}</option>` + (_inv.locations || []).map(l => `<option value="${l.id}" ${sel === l.id ? 'selected' : ''}>${esc(l.name)}</option>`).join('');
function _invCatOpts(sel){
  const k = $('ivi-kind').value;
  $('ivi-cat').innerHTML = '<option value="">-</option>' + (_inv.categories[k] || []).map(c => `<option ${sel === c ? 'selected' : ''}>${c}</option>`).join('');
  if(!$('ivi-id').value) $('ivi-track').value = k === '장비' ? '시리얼' : '수량';    // 새 품목: 장비는 시리얼이 보통
  _invTrackRow();
}
function _invTrackRow(){ $('ivi-loc-row').style.visibility = $('ivi-track').value === '수량' ? '' : 'hidden'; }
function openInvItemEdit(id){
  const it = id ? (_invView && _invView.item.id === id ? _invView.item : _inv.items.find(x => x.id === id)) : {kind: '부품', track: '수량', min_qty: 0};
  $('ivi-title').textContent = id ? '품목 수정' : '품목 추가';
  $('ivi-id').value = id || '';
  $('ivi-kind').innerHTML = _inv.kinds.map(k => `<option ${it.kind === k ? 'selected' : ''}>${k}</option>`).join('');
  _invCatOpts(it.category);
  $('ivi-track').value = it.track || '수량'; _invTrackRow();
  $('ivi-vendor').value = it.vendor || ''; $('ivi-model').value = it.model || ''; $('ivi-pn').value = it.part_no || '';
  $('ivi-spec').value = it.spec || ''; $('ivi-min').value = it.min_qty || 0; $('ivi-memo').value = it.memo || '';
  $('ivi-loc').innerHTML = _invLocOpts(it.location_id);
  $('ivi-vendor-list').innerHTML = [...new Set(_inv.items.map(x => x.vendor).filter(Boolean))].map(v => `<option value="${esc(v)}">`).join('');
  $('ivi-del').style.display = id ? '' : 'none';
  openModal('modal-inv-item'); $('ivi-model').focus();
}
async function saveInvItem(){
  const id = $('ivi-id').value;
  const body = {kind: $('ivi-kind').value, category: $('ivi-cat').value, track: $('ivi-track').value, vendor: $('ivi-vendor').value,
                model: $('ivi-model').value, part_no: $('ivi-pn').value, spec: $('ivi-spec').value,
                min_qty: +$('ivi-min').value || 0, location_id: $('ivi-loc').value, memo: $('ivi-memo').value};
  let r;
  try { r = id ? await _apiSend('PUT', `/api/inventory/items/${id}`, body) : await api.post('/api/inventory/items', body); }
  catch(e){ toast(e.message); return; }
  closeModal('modal-inv-item'); toast(id ? '저장했습니다' : '품목을 추가했습니다 — [입고]로 재고를 넣으세요');
  await renderInventory();
  if(id && $('modal-inv-view').classList.contains('open')) openInvItem(id);
  else if(!id) openInvItem(r.id);
}
async function deleteInvItem(){
  if(!confirm('이 품목을 지울까요?\n입출고 이력이 있으면 지우지 않고 보관(숨김)합니다 — 장비 이력의 출고 기록은 그대로 남고, 보관한 품목에서 되살릴 수 있습니다.')) return;
  let r;
  try { r = await _apiSend('DELETE', `/api/inventory/items/${$('ivi-id').value}`); } catch(e){ toast(e.message); return; }
  closeModal('modal-inv-item'); closeModal('modal-inv-view');
  toast(r && r.archived ? '이력이 있어 보관(숨김)했습니다 — 목록 위 [보관한 품목]에서 볼 수 있습니다' : '지웠습니다', r && r.archived ? 4000 : 2200);
  renderInventory();
}
async function restoreInvItem(id){
  try { await api.post(`/api/inventory/items/${id}/restore`, {}); } catch(e){ toast(e.message); return; }
  toast('되살렸습니다'); await renderInventory(); openInvItem(id);
}

// 품목 보기 (시리얼 · 이력)
async function openInvItem(id){
  try { _invView = await _apiSend('GET', `/api/inventory/items/${id}`); } catch(e){ toast(e.message); return; }
  if(!_inv) { try { _inv = await _apiSend('GET', '/api/inventory'); } catch(e){ return; } }
  const it = _invView.item, m = _inv.can_manage;
  $('ivv-title').textContent = _invName(it) + (it.archived ? ' (보관)' : '');
  $('ivv-info').innerHTML = [['구분', `${it.kind}${it.category ? ' · ' + it.category : ''}`], ['파트 번호', it.part_no], ['사양', it.spec],
    ['관리', it.track === '시리얼' ? '시리얼(한 대씩)' : '수량'], ['보관 위치', it.track === '수량' ? it.location : (it.unit_locations || []).join(', ')],
    ['재고', `${it.stock}${it.min_qty ? ` / 최소 ${it.min_qty}` : ''}`], ['메모', it.memo]]
    .filter(x => x[1] !== '' && x[1] != null).map(([k, v]) => `<span><em>${k}</em>${esc(String(v))}${k === '재고' && it.low ? ' <span class="badge b-red">부족</span>' : ''}</span>`).join('');
  let h = '';
  if(it.track === '시리얼'){
    const U = _invView.units;
    h += `<div class="rec-ana-h">시리얼 ${U.length}개</div><table class="dev-tbl"><colgroup><col style="width:22%"><col style="width:80px"><col><col style="width:130px"><col style="width:${m ? 60 : 1}px"></colgroup>
      <thead><tr><th>시리얼</th><th>상태</th><th>위치 · 출고처</th><th>날짜</th><th>${m ? '관리' : ''}</th></tr></thead><tbody>
      ${U.length ? U.map(u => `<tr><td class="mono">${esc(u.serial_no)}</td><td><span class="badge ${INV_UNIT_CLS[u.status] || 'b-gray'}">${esc(u.status)}</span></td>
        <td>${u.status === '출고' ? esc([u.site_name, u.device_name].filter(Boolean).join(' · ') || '-') : esc(u.location || '-')}${u.memo ? `<div class="wp-purpose">${esc(u.memo)}</div>` : ''}</td>
        <td class="mono">${esc((u.status === "출고" ? u.out_at : u.in_at).slice(0, 16))}</td>
        <td class="dev-act">${m && u.status !== '출고' ? `<button class="icon-btn edit" title="시리얼·상태 고치기" onclick="openInvUnit('${u.id}')">${ICO_EDIT}</button>` : ''}</td></tr>`).join('')
        : '<tr><td colspan="5" class="dev-muted" style="text-align:center">아직 입고한 시리얼이 없습니다</td></tr>'}</tbody></table>`;
  }
  const M = _invView.moves;
  h += `<div class="rec-ana-h">입출고 이력 ${M.length >= 200 ? '최근 200' : M.length}건</div><table class="dev-tbl"><colgroup><col style="width:140px"><col style="width:80px"><col style="width:${it.track === '시리얼' ? 140 : 1}px"><col style="width:100px"><col><col style="width:80px"><col style="width:18%"></colgroup>
    <thead><tr><th>일시</th><th>구분</th><th>${it.track === '시리얼' ? '시리얼' : ''}</th><th>수량 → 재고</th><th>사이트 · 장비 · 작업 / 위치</th><th>담당</th><th>메모</th></tr></thead><tbody>
    ${M.length ? M.map(x => `<tr><td class="mono" style="white-space:nowrap">${esc((x.at || "").slice(0, 16))}</td><td><span class="badge ${INV_MOVE_CLS[x.kind] || 'b-gray'}">${esc(x.kind)}</span></td><td class="mono">${esc(x.serial_no || '')}</td>
      <td>${_invQty(x)}</td><td>${_invWhere(x)}</td><td>${esc(x.engineer_name)}</td><td>${esc(x.memo || '')}</td></tr>`).join('')
      : '<tr><td colspan="7" class="dev-muted" style="text-align:center">기록이 없습니다</td></tr>'}</tbody></table>`;
  $('ivv-body').innerHTML = h;
  const out = it.track === '시리얼' ? (it.units_count || {})['출고'] : 1;
  if(it.archived){      // 보관한 품목: 되살리기만 (반납은 되살린 뒤)
    $('ivv-acts').innerHTML = '<span style="margin-right:auto" class="en-hint">보관(숨김)한 품목입니다 — 이력만 봅니다</span>'
      + (m ? `<button class="btn btn-primary" onclick="restoreInvItem('${it.id}')">되살리기</button>` : '');
    openModal('modal-inv-view'); return;
  }
  $('ivv-acts').innerHTML = (m ? `<button class="btn" style="margin-right:auto" onclick="openInvItemEdit('${it.id}')">품목 수정</button>` : '<span style="margin-right:auto"></span>')
    + (m && it.track === '수량' ? `<button class="btn" onclick="openInvMove('adjust','${it.id}')" title="실제로 센 수량으로 맞춤">수량 조정</button>` : '')
    + (out ? `<button class="btn" onclick="openInvMove('return','${it.id}')">반납</button>` : '')
    // 재고가 없으면 먼저 할 일은 입고 → 입고를 기본(파랑) 버튼으로. 출고는 늘 눌리고 재고가 없으면 openInvMove 가 안내
    + (m ? `<button class="btn${it.stock ? '' : ' btn-primary'}" onclick="openInvMove('in','${it.id}')">입고</button>` : '')
    + `<button class="btn${it.stock || !m ? ' btn-primary' : ''}" onclick="openInvMove('out','${it.id}')">출고</button>`;
  openModal('modal-inv-view');
}

// 시리얼 고치기 (재고 담당)
function openInvUnit(id){
  const u = _invView.units.find(x => x.id === id); if(!u) return;
  $('ivu-id').value = id; $('ivu-sn').value = u.serial_no; $('ivu-memo').value = u.memo || '';
  $('ivu-st').innerHTML = ['재고', '불량', '폐기'].map(s => `<option ${u.status === s ? 'selected' : ''}>${s}</option>`).join('');
  $('ivu-loc').innerHTML = _invLocOpts(u.location_id);
  openModal('modal-inv-unit');
}
async function saveInvUnit(){
  try { await _apiSend('PUT', `/api/inventory/units/${$('ivu-id').value}`, {serial_no: $('ivu-sn').value, status: $('ivu-st').value, location_id: $('ivu-loc').value, memo: $('ivu-memo').value}); }
  catch(e){ toast(e.message); return; }
  closeModal('modal-inv-unit'); toast('저장했습니다'); const id = _invView.item.id; await renderInventory(); openInvItem(id);
}

// 입고·출고·반납·조정
async function openInvMove(mode, id){
  let it = (_invView && _invView.item.id === id) ? _invView.item : _inv.items.find(x => x.id === id);
  if(!it) return;
  if(mode === 'out' && !it.stock){                     // 버튼은 늘 눌리게 두고 이유를 알려 줌 (회색 버튼만으로는 고장처럼 보였음)
    // 화면을 연 뒤 다른 사람이 입고했을 수 있으니 안내 전에 지금 재고를 다시 읽음
    try { it = (await _apiSend('GET', `/api/inventory/items/${id}`)).item; } catch(e){ toast(e.message); return; }
  }
  if(mode === 'out' && !it.stock){
    toast(_inv.can_manage ? '재고가 없습니다 — 먼저 [입고]로 수량을 넣으세요' : '재고가 없습니다 — 재고 담당에게 입고를 요청하세요', 4000);
    return;
  }
  let units = [];
  if(it.track === '시리얼' && (mode === 'out' || mode === 'return')){
    try { units = (await _apiSend('GET', `/api/inventory/items/${id}`)).units.filter(u => u.status === (mode === 'out' ? '재고' : '출고')); }
    catch(e){ toast(e.message); return; }
  }
  const ser = it.track === '시리얼';
  $('ivm-mode').value = mode; $('ivm-id').value = id;
  $('ivm-title').textContent = {in: '입고', out: '출고', return: '반납', adjust: '수량 조정'}[mode];
  $('ivm-item').innerHTML = `<b>${esc(_invName(it))}</b>${it.part_no ? ` · <span class="mono">${esc(it.part_no)}</span>` : ''} · 지금 재고 <b>${it.stock}</b>`;
  $('ivm-qty-row').style.display = !ser ? '' : 'none';
  $('ivm-qty-l').textContent = {in: '입고 수량 *', out: '출고 수량 *', return: '반납 수량 *', adjust: '실제 수량 * (센 수량으로 맞춤)'}[mode];
  $('ivm-qty').value = mode === 'adjust' ? it.stock : ''; $('ivm-qty').max = mode === 'out' ? it.stock : '';
  $('ivm-sn-row').style.display = ser && mode === 'in' ? '' : 'none'; $('ivm-sn').value = '';
  $('ivm-units-row').style.display = ser && (mode === 'out' || mode === 'return') ? '' : 'none';
  $('ivm-units-l').textContent = mode === 'out' ? '출고할 시리얼 *' : '돌아온 시리얼 *';
  $('ivm-units').innerHTML = units.length ? units.map(u => `<label class="en-devitem"><input type="checkbox" value="${u.id}" onchange="this.parentNode.classList.toggle('on', this.checked)">
      <b class="mono">${esc(u.serial_no)}</b><span class="en-devmeta">${esc(mode === 'out' ? (u.location || '') : [u.site_name, u.device_name, u.out_at].filter(Boolean).join(' · '))}</span></label>`).join('')
    : `<div class="en-devnone" style="padding:12px">${mode === 'out' ? '재고인 시리얼이 없습니다' : '출고된 시리얼이 없습니다'}</div>`;
  if(units.length === 1) { $('ivm-units').querySelector('input').checked = true; $('ivm-units').querySelector('label').classList.add('on'); }
  $('ivm-st-row').style.display = ser && mode === 'return' ? '' : 'none'; $('ivm-st').value = '재고';
  // 반납 때 보관 위치는 담당·관리자만 고름 (서버도 그 밖의 사람이 보낸 위치는 버림 — 칸이 보이면 고른 줄 알고 착각)
  $('ivm-loc-row').style.display = mode === 'in' || (mode === 'return' && _inv.can_manage) ? '' : 'none';
  $('ivm-loc').innerHTML = _invLocOpts(it.track === '수량' ? it.location_id : '', it.track === '수량' ? '지금 위치 그대로' : '위치 없음');
  $('ivm-target').style.display = mode === 'out' || mode === 'return' ? '' : 'none';
  $('ivm-to-l').firstChild.textContent = mode === 'out' ? '출고처 · 사유 ' : '돌아온 곳 · 사유 ';
  $('ivm-to').value = ''; $('ivm-memo').value = '';
  $('ivm-dev').innerHTML = '<option value="">-</option>'; $('ivm-entry').innerHTML = '<option value="">-</option>';
  if(mode === 'out' || mode === 'return'){
    if(!_invSites){ try { _invSites = (await _apiSend('GET', '/api/inventory/targets')).sites; } catch(e){ _invSites = []; } }
    $('ivm-site').innerHTML = '<option value="">사이트 없음 (아래 출고처에 적기)</option>' + _invSites.map(s => `<option value="${s.id}">${esc(s.name)}</option>`).join('');
  }
  openModal('modal-inv-move');
  (ser && mode === 'in' ? $('ivm-sn') : !ser ? $('ivm-qty') : $('ivm-site')).focus();
}
async function invSitePicked(){
  const sid = $('ivm-site').value;
  $('ivm-dev').innerHTML = '<option value="">-</option>'; $('ivm-entry').innerHTML = '<option value="">-</option>';
  if(!sid) return;
  let r; try { r = await _apiSend('GET', `/api/inventory/targets?site_id=${encodeURIComponent(sid)}`); } catch(e){ toast(e.message); return; }
  if($('ivm-site').value !== sid) return;
  $('ivm-dev').innerHTML = '<option value="">장비 고르지 않음</option>' + r.devices.map(d => `<option value="${d.id}">${esc(d.name)}${d.model ? ' · ' + esc(d.model) : ''}${d.serial_no ? ' · ' + esc(d.serial_no) : ''}${d.status && d.status !== '운영중' ? ` (${esc(d.status)})` : ''}</option>`).join('');
  $('ivm-entry').innerHTML = '<option value="">작업 고르지 않음</option>' + r.entries.map(e => `<option value="${e.id}">${esc(e.label)}</option>`).join('');
}
async function saveInvMove(){
  const mode = $('ivm-mode').value, id = $('ivm-id').value;
  const units = [...$('ivm-units').querySelectorAll('input:checked')].map(x => x.value);
  const body = mode === 'in' ? {qty: +$('ivm-qty').value || 0, serials: $('ivm-sn').value.split('\n'), location_id: $('ivm-loc').value, memo: $('ivm-memo').value}
    : mode === 'adjust' ? {qty: $('ivm-qty').value === '' ? -1 : +$('ivm-qty').value, memo: $('ivm-memo').value}
    : {qty: +$('ivm-qty').value || 0, unit_ids: units, site_id: $('ivm-site').value, device_id: $('ivm-dev').value, entry_id: $('ivm-entry').value,
       to_text: $('ivm-to').value, memo: $('ivm-memo').value, status: $('ivm-st').value, location_id: $('ivm-loc').value};
  const btn = $('ivm-save'); btn.disabled = true;
  try { await api.post(`/api/inventory/items/${id}/${mode}`, body); }
  catch(e){ toast(e.message); return; }
  finally { btn.disabled = false; }
  closeModal('modal-inv-move');
  toast({in: '입고했습니다', out: '출고했습니다', return: '반납했습니다', adjust: '수량을 맞췄습니다'}[mode]);
  const reopen = $('modal-inv-view').classList.contains('open');
  await renderInventory();
  if(reopen) openInvItem(id);
}
