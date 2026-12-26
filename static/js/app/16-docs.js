// SE Portal 화면 스크립트 — 결재 문서 (휴가원·차량 운행 일지·법인차량 점검 품의서·개인 경비) · 년월 고르기
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── 문서 양식: 휴가원 · 차량 운행 일지 · 개인 경비 (양식 파일은 서버의 data/doc_templates/ 에 둔다) ─────────────

const DOC_TABS = {leave: () => renderLeaves(), car: () => renderCarLog(), repair: () => renderCarRepairs(), expense: () => renderExpenses(), night: () => renderNightWork()};   // 문서 종류가 늘면 여기에 탭을 추가
function docTab(k){
  document.querySelectorAll('#doc-tabs .svh-tab').forEach(t => t.classList.toggle('active', t.dataset.doc === k));
  Object.keys(DOC_TABS).forEach(x => { $('doc-pane-' + x).style.display = x === k ? '' : 'none'; });
  DOC_TABS[k]();
}
function renderDocs(){ docTab((document.querySelector('#doc-tabs .svh-tab.active') || {dataset: {doc: 'leave'}}).dataset.doc); }

// ── 휴가원: 간단히 입력 → 연차 사용 내역에 기록 → 목록에서 휴가원 문서 내려받기 ─────────
let _lvYear = String(new Date().getFullYear()), _lvData = null;
const _lvBase = () => `/api/engineers/${ENG_ID}/leaves`;
const _lvNum = v => String(Math.round(Number(v || 0) * 100) / 100);
// 시작~종료 사이 휴가일·뺀 날 — 주말·공휴일(서버 holidays_kr 목록, leaves.work_days 와 같은 규칙)
function _lvSpan(a, b){
  const hol = (_lvData && _lvData.holidays) || {}, days = [], off = [];
  if(!a) return {days, off};
  const e = new Date((b || a) + 'T00:00:00');
  for(const d = new Date(a + 'T00:00:00'); d <= e && days.length + off.length < 400; d.setDate(d.getDate() + 1)){
    const k = _ymd(d), why = hol[k] || (d.getDay() === 6 ? '토' : d.getDay() === 0 ? '일' : '');
    (why ? off : days).push(why ? {d: k, why} : k);
  }
  return {days, off};
}
// 끊긴 휴가일 묶음 '12월 21~24일, 29~30일' (한 묶음이면 '') — leaves.split_text 와 같은 형식
function _lvSplit(days){
  const runs = [];
  for(const k of days){
    const d = new Date(k + 'T00:00:00'), last = runs[runs.length - 1];
    if(last && (d - last[1]) === 864e5) last[1] = d; else runs.push([d, d]);
  }
  if(runs.length < 2) return '';
  let lastM = '';
  return runs.map(([a, b]) => {
    const m = `${a.getFullYear()}-${a.getMonth()}`, head = m === lastM ? '' : `${a.getMonth() + 1}월 `;
    lastM = `${b.getFullYear()}-${b.getMonth()}`;
    if(+a === +b) return `${head}${a.getDate()}일`;
    return a.getMonth() === b.getMonth() ? `${head}${a.getDate()}~${b.getDate()}일` : `${head}${a.getDate()}일~${b.getMonth() + 1}월 ${b.getDate()}일`;
  }).join(', ');
}
// 제목의 '2026년' / '2026년 11월'을 누르면 여는 작은 고르기 창 (브라우저와 상관없이 동작)
// cur 가 'YYYY' 면 년도만, 'YYYY-MM' 이면 년도·월을 고른다. 고르면 cb(같은 형식의 값)
let _ympEl = null;
function ymPick(anchor, cur, cb){
  if(_ympEl){ const same = _ympEl._anchor === anchor; _ympClose(); if(same) return; }
  const monthMode = String(cur).length > 4, now = new Date();
  let y = Number(String(cur).slice(0, 4)), page = y - 5;     // 년도 모드: 12년씩
  const pop = document.createElement('div');
  pop.className = 'wr-pick ym-pop'; pop._anchor = anchor;
  const draw = () => {
    if(monthMode){
      const cm = Number(String(cur).slice(5, 7)), cy = Number(String(cur).slice(0, 4));
      pop.innerHTML = `<div class="wr-pick-y"><button class="btn btn-sm" data-d="-1">◀</button><b>${y}년</b><button class="btn btn-sm" data-d="1">▶</button></div>
        <div class="wr-pick-m" style="border:none;margin:0;padding:0">${Array.from({length: 12}, (_, i) => i + 1).map(m =>
          `<button data-v="${y}-${String(m).padStart(2, '0')}" class="${y === cy && m === cm ? 'on' : ''}${y === now.getFullYear() && m === now.getMonth() + 1 ? ' cur' : ''}">${m}월</button>`).join('')}</div>`;
    } else {
      pop.innerHTML = `<div class="wr-pick-y"><button class="btn btn-sm" data-d="-1">◀</button><b>${page}년 ~ ${page + 11}년</b><button class="btn btn-sm" data-d="1">▶</button></div>
        <div class="wr-pick-m" style="border:none;margin:0;padding:0;grid-template-columns:repeat(4,1fr)">${Array.from({length: 12}, (_, i) => page + i).map(v =>
          `<button data-v="${v}" class="${v === Number(cur) ? 'on' : ''}${v === now.getFullYear() ? ' cur' : ''}">${v}</button>`).join('')}</div>`;
    }
  };
  pop.addEventListener('click', e => {
    e.stopPropagation();
    const b = e.target.closest('button'); if(!b) return;
    if(b.dataset.d){ if(monthMode) y += Number(b.dataset.d); else page += 12 * Number(b.dataset.d); draw(); }
    else if(b.dataset.v){ _ympClose(); cb(b.dataset.v); }
  });
  draw();
  document.body.appendChild(pop);
  const r = anchor.getBoundingClientRect();
  pop.style.width = monthMode ? '300px' : '280px';
  pop.style.top = (r.bottom + 6) + 'px';
  pop.style.left = Math.max(8, Math.min(r.left + r.width / 2 - pop.offsetWidth / 2, innerWidth - pop.offsetWidth - 8)) + 'px';
  _ympEl = pop;
}
function _ympClose(){ if(_ympEl){ _ympEl.remove(); _ympEl = null; } }
document.addEventListener('mousedown', e => { if(_ympEl && !_ympEl.contains(e.target) && !_ympEl._anchor.contains(e.target)) _ympClose(); });
document.addEventListener('keydown', e => { if(e.key === 'Escape') _ympClose(); });
window.addEventListener('resize', _ympClose);

function lvMove(d){ _lvYear = String(Number(_lvYear) + d); renderLeaves(); }

async function renderLeaves(){
  $('lv-year').textContent = `${_lvYear}년`;
  const want = _lvYear;        // 해를 빠르게 넘기면 늦게 온 앞 해 응답이 화면을 덮었음 → 버림
  let res;
  try { res = await _apiSend('GET', `${_lvBase()}?year=${want}`); if(want !== _lvYear) return; _lvData = res; }
  catch(e) { if(want !== _lvYear) return; $('lv-summary').innerHTML = $('lv-sub').innerHTML = ''; $('lv-list').innerHTML = `<div class="empty" style="color:#dc2626">연차 사용 내역을 불러오지 못했습니다 (${esc(e.message)})</div>`; return; }
  const d = _lvData;
  const item = (label, val, sub, cls, extra = '') => `<div class="wr-sum-i ${cls}" ${extra}><span>${label}${sub ? `<em>${sub}</em>` : ''}</span><b>${val}</b></div>`;
  $('lv-summary').innerHTML =
      item('총 연차', `${_lvNum(d.total)}일`, d.total_is_default ? '기본값 · 눌러서 수정' : '눌러서 수정', 'st-f', 'onclick="lvSetQuota()" title="이 해의 총 연차 일수 바꾸기"')
    + item('사용', `${_lvNum(d.used)}일`, d.deduct_types.join(' · '), d.used ? '' : 'zero')
    + item('그 밖의 휴가', `${_lvNum(d.other)}일`, '연차에서 빼지 않음', d.other ? '' : 'zero')
    + item('남은 연차', `${_lvNum(d.remain)}일`, '', 'total');
  $('lv-sub').innerHTML = (d.records.length ? `${d.records.length}건 · 기간 시작일이 ${_lvYear}년인 휴가원` : '')
    + (d.has_template ? '' : ' <span class="doc-warn">휴가원 양식 파일이 서버에 없어 문서를 내려받을 수 없습니다</span>');
  $('lv-list').innerHTML = !d.records.length ? `<div class="empty">${_lvYear}년에 작성한 휴가원이 없습니다. <b>+ 휴가원 작성</b>을 눌러 주세요.</div>`
    : `<table class="wr-tbl doc-tbl lv-tbl"><colgroup><col style="width:120px"><col style="width:230px"><col style="width:100px"><col style="width:80px"><col><col style="width:210px"></colgroup>
      <thead><tr><th>신청일</th><th>기간</th><th>종류</th><th>일수</th><th>사유</th><th>관리</th></tr></thead><tbody>${d.records.map(r => `
      <tr onclick="openEditLeave('${r.id}')" title="눌러서 수정">
        <td class="wr-date">${esc(r.apply_date)}</td>
        <td class="wr-date">${esc(r.start_date)}${r.end_date && r.end_date !== r.start_date ? ` ~ ${esc(r.end_date)}` : ''}${r.split ? `<div class="lv-split">${esc(r.split)}</div>` : ''}</td>
        <td><span class="badge ${r.deduct ? 'b-blue' : 'b-gray'}">${esc(r.leave_type)}</span></td>
        <td><b>${_lvNum(r.days)}</b>일</td>
        <td class="lv-reason">${esc(r.reason || '-')}</td>
        <td class="doc-act" onclick="event.stopPropagation()"><button class="btn btn-sm sm-xls" title="이 내용이 채워진 휴가원 문서(워드) 내려받기" onclick="downloadLeaveDoc('${r.id}')">휴가원 받기</button><button class="icon-btn edit" title="수정" onclick="openEditLeave('${r.id}')">${ICO_EDIT}</button><button class="icon-btn del" title="삭제" onclick="deleteLeave('${r.id}')">${ICO_DEL}</button></td>
      </tr>`).join('')}</tbody></table>`;
}
function downloadLeaveDoc(id){ location.href = `${_lvBase()}/${id}/document`; }

async function lvSetQuota(){
  const v = prompt(`${_lvYear}년 총 연차 일수`, _lvData ? _lvNum(_lvData.total) : '15');
  if(v === null) return;
  const n = Number(v);
  if(!(n >= 0) || v.trim() === ''){ toast('숫자로 넣어주세요'); return; }
  try { await _apiSend('PUT', `${_lvBase()}/quota`, {year: _lvYear, total_days: n}); } catch(e) { toast('저장 실패: ' + e.message); }
  renderLeaves();
}
function lvAutoDays(){
  if($('lv-end').value && $('lv-end').value < $('lv-start').value) $('lv-end').value = $('lv-start').value;
  $('lv-days').value = _lvSpan($('lv-start').value, $('lv-end').value).days.length || '';
  lvSpanHint();
}
// 일수 칸 아래 안내: 뺀 날과 문서에 들어갈 끊긴 기간
function lvSpanHint(){
  const {days, off} = _lvSpan($('lv-start').value, $('lv-end').value), split = _lvSplit(days);
  const md = k => `${Number(k.slice(5, 7))}/${Number(k.slice(8))}`;
  $('lv-span-hint').innerHTML = !off.length ? ''
    : `주말·공휴일 ${off.length}일 제외: ${off.map(o => `${md(o.d)}(${esc(o.why)})`).join(', ')}`
      + (split ? `<br>문서에는 '( ${days.length} )일간  (${esc(split)})' 로 들어갑니다` : '')
      + (!days.length ? '<br><b>휴가일이 없습니다 — 기간을 확인하세요</b>' : '');
}
function _lvOpen(r){
  const today = _ymd(new Date());
  $('lv-modal-title').textContent = r ? '휴가원 수정' : '휴가원 작성';
  $('lv-type').innerHTML = ((_lvData && _lvData.types) || ['연차']).map(x => `<option>${esc(x)}</option>`).join('');
  $('lv-id').value = r ? r.id : '';
  $('lv-type').value = r ? r.leave_type : '연차';
  $('lv-apply').value = r ? r.apply_date : today;
  $('lv-start').value = r ? r.start_date : today;
  $('lv-end').value = r ? r.end_date : today;
  $('lv-reason').value = r ? r.reason : '';
  if(r){ $('lv-days').value = r.days; lvSpanHint(); } else lvAutoDays();
  const p = (_lvData && _lvData.profile) || {};
  $('lv-modal-hint').textContent = `저장하면 연차 사용 내역에 기록되고, 목록의 '휴가원 받기'로 문서를 내려받습니다. (신청인: ${p.name || '-'})`;
  openModal('modal-leave');
}
function openAddLeave(){ _lvOpen(null); }
function openEditLeave(id){ const r = _lvData && _lvData.records.find(x => x.id === id); if(r) _lvOpen(r); }
async function saveLeave(){
  const id = $('lv-id').value;
  const body = {leave_type: $('lv-type').value, start_date: $('lv-start').value, end_date: $('lv-end').value || $('lv-start').value,
                days: Number($('lv-days').value), reason: $('lv-reason').value.trim(), apply_date: $('lv-apply').value};
  if(!body.start_date){ toast('기간 시작일을 넣어주세요'); return; }
  if(!(body.days > 0)){ toast('일수를 넣어주세요'); return; }
  try { await _apiSend(id ? 'PATCH' : 'POST', `${_lvBase()}${id ? '/' + id : ''}`, body); }
  catch(e) { toast('저장 실패: ' + e.message); return; }
  closeModal('modal-leave');
  toast(id ? '수정했습니다' : "휴가원을 작성했습니다. 목록의 '휴가원 받기'로 내려받으세요");
  _lvYear = body.start_date.slice(0, 4);
  renderLeaves();
}
async function deleteLeave(id){
  if(!confirm('이 휴가원 기록을 삭제하시겠습니까? 사용한 연차에서도 빠집니다.')) return;
  try { await _apiSend('DELETE', `${_lvBase()}/${id}`); toast('삭제됨'); } catch(e) { toast('삭제 실패: ' + e.message); }
  renderLeaves();
}
function openLeaveProfile(){
  const p = (_lvData && _lvData.profile) || {};
  $('lp-dept').value = p.dept || ''; $('lp-position').value = p.position || ''; $('lp-name').value = p.name || '';
  openModal('modal-leave-profile');
}
async function saveLeaveProfile(){
  try { await _apiSend('PUT', `${_lvBase()}/profile`, {dept: $('lp-dept').value, position: $('lp-position').value, name: $('lp-name').value}); }
  catch(e) { toast('저장 실패: ' + e.message); return; }
  closeModal('modal-leave-profile'); toast('저장됨');
  renderLeaves();
}

// ── 차량 운행 일지: 일정에서 운행 줄을 가져오고, 첫 출발·마지막 도착 km 만 넣으면 줄마다 나눠 채운다 ─────────
let _carYM = _ymd(new Date()).slice(0, 7), _carData = null;
const _carBase = () => `/api/engineers/${ENG_ID}/carlog`;
const _carKm = v => v === null || v === undefined ? '' : Number(v).toLocaleString('ko-KR');
function carMove(d){ const [y, m] = _carYM.split('-').map(Number); _carYM = _ymd(new Date(y, m - 1 + d, 1)).slice(0, 7); renderCarLog(); }

// 달을 넘기는 중(응답 전)·조회 실패 뒤에는 화면의 달(data.month)과 고른 달이 다르다 — 추가·자동 계산·저장·내려받기는
// 화면에 그려진 달로만 한다 (앞 달 km 로 다음 달 일지를 나눠 채우는 일이 없게)
const _docYm = ym => `${ym.slice(0, 4)}년 ${Number(ym.slice(5, 7))}월`;
function _docReady(d, ym){ if(d && d.month === ym) return true; toast('이 달 내용을 아직 불러오지 못했습니다 — 잠시 뒤 다시 눌러 주세요'); return false; }
async function renderCarLog(){
  const want = _carYM;       // 달을 빠르게 넘기면 늦게 온 앞 달 응답이 화면을 덮었음 → 버림
  let d;
  try { d = await _apiSend('GET', `${_carBase()}?month=${want}`); }
  catch(e) { if(want !== _carYM) return;
    _carData = null; $('car-month').textContent = _docYm(want); $('car-summary').innerHTML = $('car-sub').innerHTML = ''; $('car-start').value = $('car-end').value = ''; $('car-list').innerHTML = `<div class="empty" style="color:#dc2626">운행 일지를 불러오지 못했습니다 (${esc(e.message)})</div>`; return; }
  if(want !== _carYM) return;
  _carData = d;
  if(_carData.imported) toast(`일정에서 운행 ${_carData.imported}건을 가져왔습니다`);
  drawCarLog();
}
function drawCarLog(){
  const d = _carData, [y, m] = d.month.split('-');
  $('car-month').textContent = `${y}년 ${Number(m)}월`;
  if(document.activeElement !== $('car-model')) $('car-model').value = d.profile.car_model;
  if(document.activeElement !== $('car-no')) $('car-no').value = d.profile.car_no;
  if(document.activeElement !== $('car-place')) $('car-place').value = d.profile.start_place;
  if(document.activeElement !== $('car-driver')) $('car-driver').value = d.profile.driver_name || d.login_name;
  if(document.activeElement !== $('car-biz')) $('car-biz').value = d.profile.biz_no;
  const item = (label, val, sub, cls) => `<div class="wr-sum-i ${cls}"><span>${label}${sub ? `<em>${sub}</em>` : ''}</span><b>${val}</b></div>`;
  $('car-summary').innerHTML =
      item('운행', `${d.trips.length}건`, d.empty_count ? `거리 미입력 ${d.empty_count}건` : '', d.trips.length ? (d.empty_count ? 'amber' : '') : 'zero')
    + item('첫 출발 때', d.start_km === null ? '-' : _carKm(d.start_km) + ' km', d.start_km_is_carried ? '지난달 마지막 값' : '', d.start_km === null ? 'zero sm' : 'sm')
    + item('마지막 도착 때', d.end_km === null ? '-' : _carKm(d.end_km) + ' km', '', d.end_km === null ? 'zero sm' : 'sm')
    + item('이 달 주행 거리', `${_carKm(d.total_km)} km`, '', 'total');
  if(document.activeElement !== $('car-start')) $('car-start').value = d.start_km === null ? '' : d.start_km;
  if(document.activeElement !== $('car-end')) $('car-end').value = d.total_km && d.end_km !== null && !d.empty_count ? d.end_km : '';
  $('car-keep').checked = d.trips.some(t => t.km) && d.empty_count > 0;
  $('car-title').textContent = `${Number(m)}월 운행 내역`;
  $('car-sub').innerHTML = (d.trips.length ? '칸을 고치면 바로 저장됩니다 · 출발·도착 km 는 거리를 이어 붙여 자동으로 계산됩니다' : '')
    + (d.has_template ? '' : ' <span class="doc-warn">양식 파일이 서버에 없어 엑셀을 내려받을 수 없습니다</span>');
  $('car-list').innerHTML = !d.trips.length ? `<div class="empty doc-empty">${Number(m)}월 운행 내역이 없습니다.<br><b>일정에서 가져오기</b> 또는 <b>+ 운행 추가</b>를 눌러 주세요.</div>`
    : `<table class="wr-tbl doc-tbl car-tbl"><colgroup><col style="width:150px"><col style="width:90px"><col style="width:12%"><col style="width:120px"><col><col style="width:100px"><col style="width:120px"><col style="width:16%"><col style="width:56px"></colgroup>
      <thead><tr><th>일자</th><th>성명</th><th>출발지명</th><th class="r">출발시 주행km</th><th>운행목적(거래처명)</th><th class="r">거리 km</th><th class="r">도착시 주행km</th><th>비고</th><th></th></tr></thead><tbody>${d.trips.map(t => `
      <tr data-id="${t.id}">
        <td><input type="date" value="${esc(t.trip_date)}" onchange="carEdit('${t.id}', 'trip_date', this.value)"></td>
        <td><input type="text" value="${esc(t.driver || d.name)}"${t.driver && t.driver !== d.name ? ' class="car-diff"' : ''} title="이 줄만 다른 사람이 운전했으면 고칩니다 (비우면 기본 성명)" onchange="carEdit('${t.id}', 'driver', this.value.trim() === _carData.name ? '' : this.value)"></td>
        <td><input type="text" value="${esc(t.start_place)}" onchange="carEdit('${t.id}', 'start_place', this.value)"></td>
        <td class="r car-ro">${_carKm(t.start_km)}</td>
        <td><input type="text" value="${esc(t.purpose)}" onchange="carEdit('${t.id}', 'purpose', this.value)"${t.from_schedule ? ' title="일정에서 가져온 운행"' : ''}></td>
        <td><input type="number" class="r${t.km ? '' : ' car-miss'}" min="0" value="${t.km || ''}" placeholder="-" onchange="carEdit('${t.id}', 'km', this.value)"></td>
        <td class="r car-ro">${_carKm(t.end_km)}</td>
        <td><input type="text" value="${esc(t.note)}" onchange="carEdit('${t.id}', 'note', this.value)"></td>
        <td class="c"><button class="icon-btn del" title="이 운행 삭제" onclick="carDelete('${t.id}')">${ICO_DEL}</button></td>
      </tr>`).join('')}</tbody></table>`;
}
async function carSaveProfile(){
  try { await _apiSend('PUT', `${_carBase()}/profile`, {car_model: $('car-model').value, car_no: $('car-no').value, start_place: $('car-place').value || '회사',
      driver_name: $('car-driver').value.trim() === (_carData && _carData.login_name) ? '' : $('car-driver').value, biz_no: $('car-biz').value}); toast('기본 정보를 저장했습니다 (다음부터 그대로 씁니다)'); }
  catch(e) { toast('저장 실패: ' + e.message); }
  renderCarLog();
}
// 칸 저장(onchange PATCH)을 모아 두고, 엑셀 받기 전에 끝날 때까지 기다린다 —
// 칸을 고치고 바로 [엑셀 내려받기]를 누르면 다운로드가 저장보다 먼저 처리돼 방금 고친 값이 빠졌음 (야간·휴일은 _nwSaving)
const _docSaving = new Set();
function _docTrack(p){ _docSaving.add(p); p.then(() => _docSaving.delete(p), () => _docSaving.delete(p)); return p; }
async function _docFlush(){
  if(document.activeElement && document.activeElement.blur) document.activeElement.blur();   // 고치던 칸의 onchange 를 먼저 일으킴
  const res = await Promise.allSettled([..._docSaving]);
  if(res.some(r => r.status === 'rejected' || r.value === false)){ toast('저장하지 못한 칸이 있어 내려받지 않았습니다 — 다시 고친 뒤 받아 주세요'); return false; }
  return res.length;      // 기다린 저장 수 (있으면 화면 값을 다시 읽음)
}
async function carEdit(id, field, value){
  const body = {[field]: field === 'km' ? (Number(value) || 0) : value};
  try { await _docTrack(_apiSend('PATCH', `${_carBase()}/trips/${id}`, body)); }
  catch(e) { toast('저장 실패: ' + e.message); }
  if(field === 'trip_date' && value) _carYM = value.slice(0, 7);
  renderCarLog();
}
// 추가·가져오기·자동 계산의 응답: 기다리는 동안 다른 달로 넘겼으면 그리지 않는다
function _carTake(d){ if(d.month !== _carYM) return; _carData = d; drawCarLog(); }
async function carAdd(){
  if(!_docReady(_carData, _carYM)) return;
  const today = _ymd(new Date());
  const last = _carData && _carData.trips.length ? _carData.trips[_carData.trips.length - 1].trip_date : '';
  const day = today.startsWith(_carYM) ? today : (last || `${_carYM}-01`);
  try { _carTake(await _apiSend('POST', `${_carBase()}/trips`, {trip_date: day})); }
  catch(e) { toast('추가 실패: ' + e.message); }
}
async function carDelete(id){
  if(!confirm('이 운행 줄을 삭제하시겠습니까?')) return;
  try { await _apiSend('DELETE', `${_carBase()}/trips/${id}`); } catch(e) { toast('삭제 실패: ' + e.message); }
  renderCarLog();
}
async function carImport(){
  if(!_docReady(_carData, _carYM)) return;
  let d;
  try { d = await _apiSend('POST', `${_carBase()}/import?month=${_carYM}`); }
  catch(e) { toast('가져오기 실패: ' + e.message); return; }
  toast(d.imported ? `일정에서 운행 ${d.imported}건을 가져왔습니다` : '새로 가져올 일정이 없습니다');
  d.imported = 0; _carTake(d);
}
async function carDistribute(){
  if(!_docReady(_carData, _carYM)) return;
  const s = $('car-start').value, e = $('car-end').value;
  if(s === '' || e === ''){ toast('첫 출발 때 km 와 마지막 도착 때 km 를 넣어주세요'); return; }
  try {
    const d = await _apiSend('POST', `${_carBase()}/distribute`, {month: _carYM, start_km: Number(s), end_km: Number(e), keep_filled: $('car-keep').checked});
    toast(`줄마다 40~120km 사이로 나눠 채웠습니다${d.far_count ? ` (춘천 ${d.far_count}줄은 250~300km)` : ''}`);
    _carTake(d);
  } catch(err) { toast('자동 계산 실패: ' + err.message); }
}
async function carDownload(){
  const n = await _docFlush();
  if(n === false) return;
  if(n) await renderCarLog();      // 거리 미입력 건수(empty_count)를 방금 저장한 값으로
  if(!_docReady(_carData, _carYM)) return;
  if(!_carData.trips.length){ toast('운행 내역이 없습니다'); return; }
  if(!_carData.profile.car_model || !_carData.profile.car_no){ toast('차종과 차량번호를 먼저 넣어주세요'); return; }
  if(_carData.empty_count && !confirm(`거리를 넣지 않은 운행이 ${_carData.empty_count}건 있습니다. 그 줄은 km 가 빈 채로 내려받습니다. 계속할까요?`)) return;
  location.href = `${_carBase()}/download?month=${_carYM}`;
}

// ── 법인차량 점검 품의서: 정비 내용 입력 → 정비 이력에 기록 → 목록에서 품의서(엑셀) 내려받기 (routers/carrepair.py) ─────────
let _crYear = String(new Date().getFullYear()), _crData = null;
const _crBase = () => `/api/engineers/${ENG_ID}/carrepairs`;
const _won = n => Number(n || 0).toLocaleString('ko-KR');
function crMove(d){ _crYear = String(Number(_crYear) + d); renderCarRepairs(); }

async function renderCarRepairs(){
  $('cr-year').textContent = `${_crYear}년`;
  const want = _crYear;
  let res;
  try { res = await _apiSend('GET', `${_crBase()}?year=${want}`); if(want !== _crYear) return; _crData = res; }
  catch(e) { if(want !== _crYear) return; $('cr-summary').innerHTML = $('cr-sub').innerHTML = ''; $('cr-list').innerHTML = `<div class="empty" style="color:#dc2626">정비 이력을 불러오지 못했습니다 (${esc(e.message)})</div>`; return; }
  const d = _crData, last = d.records[0];
  const item = (label, val, sub, cls) => `<div class="wr-sum-i ${cls}"><span>${label}${sub ? `<em>${sub}</em>` : ''}</span><b>${val}</b></div>`;
  $('cr-summary').innerHTML = item('정비', `${d.count}건`, `${_crYear}년`, d.count ? '' : 'zero')
    + item('최근 정비', last ? esc(last.doc_date) : '-', last ? esc(last.vendor) : '', last ? 'sm' : 'zero')
    + item('최근 주행거리', last && last.odometer != null ? `${_won(last.odometer)} km` : '-', '', last && last.odometer != null ? 'sm' : 'zero')
    + item('정비 금액 합계', `${_won(d.total)}원`, '부가세 포함', 'total');
  $('cr-sub').innerHTML = (d.count ? `${d.count}건 · 작성일이 ${_crYear}년인 품의서` : '')
    + (d.has_template ? '' : ' <span class="doc-warn">품의서 양식 파일이 서버에 없어 문서를 내려받을 수 없습니다</span>');
  $('cr-list').innerHTML = !d.count ? `<div class="empty">${_crYear}년 정비 이력이 없습니다. <b>+ 품의서 작성</b>을 눌러 주세요.</div>`
    : `<table class="wr-tbl doc-tbl lv-tbl"><colgroup><col style="width:112px"><col style="width:120px"><col style="width:17%"><col><col style="width:110px"><col style="width:120px"><col style="width:200px"></colgroup>
      <thead><tr><th>작성일</th><th>차량번호</th><th>정비처</th><th>정비 내용</th><th>주행거리</th><th>금액(부가세 포함)</th><th>관리</th></tr></thead><tbody>${d.records.map(r => `
      <tr onclick="openEditCarRepair('${r.id}')" title="눌러서 수정">
        <td class="wr-date">${esc(r.doc_date)}</td>
        <td>${esc(r.car_no || '-')}</td>
        <td>${esc(r.vendor)}</td>
        <td class="lv-reason">${r.items.map(i => esc(i.name) + (i.qty !== 1 ? ` ×${i.qty}` : '')).join(', ')}</td>
        <td class="cr-amt">${r.odometer != null ? _won(r.odometer) + ' km' : '-'}</td>
        <td class="cr-amt"><b>${_won(r.total)}</b>원</td>
        <td class="doc-act" onclick="event.stopPropagation()"><button class="btn btn-sm sm-xls" title="이 내용이 채워진 품의서(엑셀) 내려받기" onclick="downloadCarRepairDoc('${r.id}')">품의서 받기</button><button class="icon-btn edit" title="수정" onclick="openEditCarRepair('${r.id}')">${ICO_EDIT}</button><button class="icon-btn del" title="삭제" onclick="deleteCarRepair('${r.id}')">${ICO_DEL}</button></td>
      </tr>`).join('')}</tbody></table>`;
}
function downloadCarRepairDoc(id){ location.href = `${_crBase()}/${id}/document`; }

// 품목 줄
function _crItemRow(it = {}){
  return `<tr><td class="c cr-no"></td>
    <td><input type="text" class="cr-name" value="${esc(it.name || '')}" placeholder="예: 엔진오일 교체"></td>
    <td><input type="number" class="cr-price" min="0" step="100" value="${it.price ?? ''}" oninput="crCalc()"></td>
    <td><input type="number" class="cr-qty" min="0" step="1" value="${it.qty ?? 1}" oninput="crCalc()"></td>
    <td class="cr-amt cr-line">0</td>
    <td class="c"><button class="icon-btn del" title="이 줄 삭제" onclick="crDelItem(this)">${ICO_DEL}</button></td></tr>`;
}
function crAddItem(it){
  const max = (_crData && _crData.max_items) || 6;
  if($('cr-items').children.length >= max){ toast(`품목은 양식에 ${max}줄까지 들어갑니다`); return; }
  $('cr-items').insertAdjacentHTML('beforeend', _crItemRow(it));
  crCalc();
}
function crDelItem(btn){
  btn.closest('tr').remove();
  if(!$('cr-items').children.length) crAddItem();
  crCalc();
}
function _crItems(){
  return [...$('cr-items').children].map(tr => ({ name: tr.querySelector('.cr-name').value.trim(),
    price: Number(tr.querySelector('.cr-price').value || 0), qty: Number(tr.querySelector('.cr-qty').value || 0) }));
}
function crCalc(){
  let sub = 0;
  [...$('cr-items').children].forEach((tr, n) => {
    const p = Number(tr.querySelector('.cr-price').value || 0), q = Number(tr.querySelector('.cr-qty').value || 0);
    tr.querySelector('.cr-no').textContent = n + 1;
    tr.querySelector('.cr-line').textContent = _won(p * q);
    sub += p * q;
  });
  $('cr-subtotal').textContent = _won(sub);
  $('cr-total').textContent = _won(Math.round(sub * 1.1)) + '원';
  $('cr-add-item').style.display = $('cr-items').children.length >= ((_crData && _crData.max_items) || 6) ? 'none' : '';
}
// 거래내역·특기사항 칸에 "비우면 이렇게 들어갑니다"를 보여 준다
function crAutoText(){
  const no = $('cr-carno').value.trim();
  $('cr-title').placeholder = no ? `법인차량(${no}) 정비` : '법인차량 정비';
  $('cr-note').placeholder = no ? `법인차량(${no}) 점검.정비` : '법인차량 점검.정비';
}
function _crOpen(r){
  const df = (_crData && _crData.defaults) || {}, p = (_crData && _crData.profile) || {};
  $('cr-modal-title').textContent = r ? '법인차량 점검 품의서 수정' : '법인차량 점검 품의서 작성';
  $('cr-id').value = r ? r.id : '';
  $('cr-date').value = r ? r.doc_date : _ymd(new Date());
  $('cr-carno').value = r ? r.car_no : (df.car_no || '');
  $('cr-odo').value = r && r.odometer != null ? r.odometer : '';
  $('cr-vendor').value = r ? r.vendor : (df.vendor || '');
  $('cr-title').value = r && r.title !== `법인차량(${r.car_no}) 정비` && r.title !== '법인차량 정비' ? r.title : '';   // 자동으로 들어간 값은 비워 두어 차량번호를 따라가게
  $('cr-note').value = r ? r.note : '';
  $('cr-items').innerHTML = (r && r.items.length ? r.items : [{}]).map(_crItemRow).join('');
  $('cr-modal-hint').innerHTML = `품의서의 담당 칸에는 <b>${esc([p.dept, p.position, p.name].filter(Boolean).join(' · ') || '(내 정보 없음)')}</b> 이(가) 들어갑니다. 바꾸려면 휴가원 탭의 <b>내 정보</b>에서 고칩니다.`
    + (_crData && !_crData.has_template ? ' <span class="doc-warn">양식 파일이 서버에 없어 저장만 됩니다</span>' : '');
  $('cr-save-dl').style.display = _crData && _crData.has_template ? '' : 'none';
  crAutoText(); crCalc();
  openModal('modal-car-repair');
}
function openAddCarRepair(){ _crOpen(null); }
function openEditCarRepair(id){ const r = _crData && _crData.records.find(x => x.id === id); if(r) _crOpen(r); }

async function saveCarRepair(download){
  const no = $('cr-carno').value.trim();
  const body = { doc_date: $('cr-date').value, car_no: no, title: $('cr-title').value.trim(), vendor: $('cr-vendor').value.trim(),
    odometer: $('cr-odo').value === '' ? null : Number($('cr-odo').value),
    note: $('cr-note').value.trim() || (no ? `법인차량(${no}) 점검.정비` : '법인차량 점검.정비'),
    items: _crItems().filter(i => i.name) };
  if(!body.doc_date){ toast('작성일을 입력해주세요'); return; }
  if(!body.vendor){ toast('정비처를 입력해주세요'); return; }
  if(!body.items.length){ toast('정비 품목을 하나 이상 입력해주세요'); return; }
  if(body.items.some(i => !(i.qty > 0))){ toast('수량을 확인해주세요'); return; }
  const id = $('cr-id').value;
  let r;
  try { r = await _apiSend(id ? 'PUT' : 'POST', `${_crBase()}${id ? '/' + id : ''}`, body); }
  catch(e) { toast('저장 실패: ' + e.message); return; }
  closeModal('modal-car-repair');
  _crYear = body.doc_date.slice(0, 4);
  await renderCarRepairs();
  toast(id ? '정비 이력을 수정했습니다' : '정비 이력에 기록했습니다');
  if(download) downloadCarRepairDoc(r.id);
}
async function deleteCarRepair(id){
  if(!confirm('이 정비 이력(품의서)을 삭제할까요?')) return;
  try { await api.del(`${_crBase()}/${id}`); } catch(e) { toast('삭제 실패: ' + e.message); renderCarRepairs(); return; }
  renderCarRepairs(); toast('삭제됨');
}

// ── 개인 경비 정산 내역서 (월 단위, routers/expenses.py): 칸을 고치면 바로 저장 → 엑셀 내려받기 ─────────
let _exYM = _ymd(new Date()).slice(0, 7), _exData = null;
const _exBase = () => `/api/engineers/${ENG_ID}/expenses`;
function exMove(delta){ const [y, m] = _exYM.split('-').map(Number); _exYM = _ymd(new Date(y, m - 1 + delta, 1)).slice(0, 7); renderExpenses(); }

async function renderExpenses(){
  const want = _exYM;
  let d;
  try { d = await _apiSend('GET', `${_exBase()}?month=${want}`); }
  catch(e) { if(want !== _exYM) return;
    _exData = null; $('ex-month').textContent = _docYm(want); $('ex-summary').innerHTML = $('ex-sub').innerHTML = '';
    $('ex-list').innerHTML = `<div class="empty" style="color:var(--red-600)">개인 경비를 불러오지 못했습니다 (${esc(e.message)})</div>`; return; }
  if(want !== _exYM) return;      // 늦게 온 앞 달 응답은 버림
  _exData = d;
  drawExpenses();
}
// 칸을 고칠 때는 표를 다시 그리지 않고 합계만 바꾼다(_exTotals) — 다시 그리면 Tab 으로 옮겨 간 칸이 사라지고
// 한글 입력(조합)이 끊겨 영어로 바뀌었음. 날짜를 바꿔 순서가 바뀔 때만 다시 그리며, 그때도 입력 중인 칸·값·커서를 지킨다.
function drawExpenses(){
  const d = _exData, [, m] = d.month.split('-');
  _exTotals();
  $('ex-box-title').textContent = `${Number(m)}월 지출 내역`;
  $('ex-sub').innerHTML = (d.items.length ? '칸을 고치면 바로 저장됩니다 · 날짜순으로 정렬됩니다' : '')
    + (d.has_template ? '' : ' <span class="doc-warn">양식 파일이 서버에 없어 엑셀을 내려받을 수 없습니다</span>');
  const a = document.activeElement, keep = a && a.dataset && a.dataset.exf && $('ex-list').contains(a)
    ? {id: a.dataset.exid, f: a.dataset.exf, v: a.value, s: _exCaret(a)} : null;
  const inp = (t, f, attrs) => `<input ${attrs} data-exid="${t.id}" data-exf="${f}" onchange="exEdit('${t.id}', '${f}', this.value)">`;
  $('ex-list').innerHTML = !d.items.length ? `<div class="empty doc-empty">${Number(m)}월 지출 내역이 없습니다.<br><b>+ 지출 추가</b>를 눌러 주세요.</div>`
    : `<table class="wr-tbl doc-tbl car-tbl"><colgroup><col style="width:150px"><col style="width:22%"><col style="width:15%"><col style="width:120px"><col style="width:120px"><col><col style="width:50px"></colgroup>
      <thead><tr><th>날짜</th><th>거래처</th><th>지출내용</th><th class="r">법인카드</th><th class="r">현금(개인카드)</th><th>비고</th><th></th></tr></thead><tbody>${d.items.map(t => `
      <tr>
        <td>${inp(t, 'spend_date', `type="date" tabindex="-1" title="날짜는 눌러서 고침 (Tab 은 건너뜀)" value="${esc(t.spend_date)}" min="${d.month}-01" max="${d.month}-31"`)}</td>
        <td>${inp(t, 'vendor', `type="text" value="${esc(t.vendor)}" placeholder="가게 이름"`)}</td>
        <td>${inp(t, 'content', `type="text" value="${esc(t.content)}" list="ex-contents" placeholder="식대 외 2명"`)}</td>
        <td>${inp(t, 'card_amount', `type="text" class="r" autocomplete="off" value="${t.card_amount ? _won(t.card_amount) : ''}" oninput="_exNum(this)"`)}</td>
        <td>${inp(t, 'cash_amount', `type="text" class="r" autocomplete="off" value="${t.cash_amount ? _won(t.cash_amount) : ''}" oninput="_exNum(this)"`)}</td>
        <td>${inp(t, 'note', `type="text" value="${esc(t.note)}" placeholder="작업 사이트 · 함께한 사람 (Enter = 다음 줄 추가)" onkeydown="_exEnter(event, this)"`)}</td>
        <td class="c"><button class="icon-btn del" title="이 줄 삭제" tabindex="-1" onclick="exDel('${t.id}')">${ICO_DEL}</button></td>
      </tr>`).join('')}</tbody>
      <tfoot><tr class="ex-foot"><td colspan="3" style="text-align:right">합계</td><td class="r" id="ex-ft-card"></td><td class="r" id="ex-ft-cash"></td><td colspan="2">총계 <b id="ex-ft-total"></b>원</td></tr></tfoot></table>
      <button type="button" class="btn btn-sm" style="margin:10px 12px" onclick="exAdd()">+ 지출 추가</button>`;
  _exTotals();
  if(keep){
    const el = $('ex-list').querySelector(`[data-exid="${keep.id}"][data-exf="${keep.f}"]`);
    if(el){ el.value = keep.v; el.focus(); if(keep.s !== null) try { el.setSelectionRange(keep.s, keep.s); } catch(e){} }
  }
}
// 금액 칸은 type=number 도 inputmode=numeric 도 쓰지 않는다: Windows 크롬·엣지는 둘 다 입력기에 '숫자 칸'으로 알려
// 한국어 입력기가 영어로 바뀌고 다음 칸(비고)에서도 그대로라 비고가 영어로 시작했음 → 평범한 글자 칸, 숫자만 남기고 천 단위 쉼표.
// 같은 이유로 날짜 칸(type=date)은 Tab 순서에서 뺀다(비고 → Enter/Tab → 다음 줄 거래처)
function _exNum(el){
  const pos = el.selectionStart, before = el.value.slice(0, pos).replace(/[^\d]/g, '').length;
  const digits = el.value.replace(/[^\d]/g, '').replace(/^0+(?=\d)/, '').slice(0, 12);
  el.value = digits ? Number(digits).toLocaleString('ko-KR') : '';
  let n = 0, p = 0;                                     // 커서를 같은 숫자 뒤로
  while(p < el.value.length && n < before){ if(/\d/.test(el.value[p])) n++; p++; }
  try { el.setSelectionRange(p, p); } catch(e){}
}
// 마지막 줄 비고에서 Enter = 새 줄 추가 (버튼이 위에 있어 스크롤을 다시 올려야 했음)
function _exEnter(ev, el){
  if(ev.key !== 'Enter' || ev.isComposing) return;
  ev.preventDefault();
  const rows = $('ex-list').querySelectorAll('tbody tr');
  if(el.closest('tr') === rows[rows.length - 1]) exAdd();
  else { const nx = el.closest('tr').nextElementSibling; nx && nx.querySelector('[data-exf=vendor]').focus(); }
}
function _exCaret(el){ try { return el.selectionStart; } catch(e){ return null; } }   // number·date 칸은 커서 위치가 없음
function _exTotals(){
  const d = _exData, [y, m] = d.month.split('-');
  $('ex-month').textContent = `${y}년 ${Number(m)}월`;
  [['ex-title', d.title], ['ex-applicant', d.applicant], ['ex-card', d.card_no]].forEach(([id, v]) => { if(document.activeElement !== $(id)) $(id).value = v; });
  const item = (label, val, sub, cls) => `<div class="wr-sum-i ${cls}"><span>${label}${sub ? `<em>${sub}</em>` : ''}</span><b>${val}</b></div>`;
  $('ex-summary').innerHTML = item('지출', `${d.items.length}건`, `최대 ${d.max_rows}줄`, d.items.length ? '' : 'zero')
    + item('법인카드', `${_won(d.card_total)}원`, '', d.card_total ? 'sm' : 'zero sm')
    + item('현금(개인카드)', `${_won(d.cash_total)}원`, '', d.cash_total ? 'sm' : 'zero sm')
    + item('총계', `${_won(d.total)}원`, '', 'total');
  if($('ex-ft-card')){ $('ex-ft-card').textContent = _won(d.card_total); $('ex-ft-cash').textContent = _won(d.cash_total); $('ex-ft-total').textContent = _won(d.total); }
}
// rows = 표를 다시 그릴지 (추가·삭제·날짜 변경 = 순서가 바뀜). 아니면 합계만.
async function _exCall(method, url, body, rows = true){
  try {
    const d = await _docTrack(_apiSend(method, url, body));
    if(d.month !== _exYM) return true;      // 칸을 고치고 바로 ◀ ▶ 를 누른 경우: 늦게 온 앞 달 응답이 새 달 합계·제목을 덮었음
    _exData = d; rows ? drawExpenses() : _exTotals(); return true;
  }
  catch(e) { toast('저장 실패: ' + e.message); renderExpenses(); return false; }
}
function exSaveHeader(){
  if(!_exData) return;
  _exCall('PUT', `${_exBase()}/header`, {month: _exData.month, title: $('ex-title').value, applicant: $('ex-applicant').value, card_no: $('ex-card').value}, false)
    .then(ok => ok && toast('저장됨'));
}
async function exAdd(){
  if(!_docReady(_exData, _exYM)) return;
  const before = new Set((_exData ? _exData.items : []).map(i => i.id));
  if(document.activeElement) document.activeElement.blur();      // 고치던 칸을 먼저 저장
  if(await _exCall('POST', `${_exBase()}/items`, {month: _exYM})){
    const nu = _exData.items.find(i => !before.has(i.id));
    const el = nu && $('ex-list').querySelector(`[data-exid="${nu.id}"][data-exf="vendor"]`);
    if(el){ el.scrollIntoView({block: 'nearest'}); el.focus(); }
  }
}
function exEdit(id, field, value){
  const v = (field === 'card_amount' || field === 'cash_amount') ? Math.max(0, Math.round(Number(String(value).replace(/[^\d]/g, '')) || 0)) : value;
  _exCall('PATCH', `${_exBase()}/items/${id}`, {[field]: v}, field === 'spend_date');
}
function exDel(id){
  if(!confirm('이 지출 줄을 삭제할까요?')) return;
  _exCall('DELETE', `${_exBase()}/items/${id}`);
}
async function exDownload(){
  if(!_docReady(_exData, _exYM)) return;
  if(!_exData.has_template){ toast('양식 파일이 서버에 없습니다'); return; }
  // 고치던 칸을 저장하고 그 저장이 끝난 뒤 내려받는다 (예전 300ms 기다리기는 서버가 늦으면 빠졌음)
  if(await _docFlush() === false) return;
  location.href = `${_exBase()}/download?month=${_exYM}`;
}


// ── 야간·휴일 지원 보고서: 입력 창에서 '야간·휴일'을 체크한 점검·기술지원·장애를 달마다 모아 양식에 채운다 (routers/nightwork.py) ─────────
let _nwYM = _ymd(new Date()).slice(0, 7), _nwData = null, _nwRemarkT = null;
const _nwBase = () => `/api/engineers/${ENG_ID}/nightwork`;
function nwMove(d){ const [y, m] = _nwYM.split('-').map(Number); _nwYM = _ymd(new Date(y, m - 1 + d, 1)).slice(0, 7); renderNightWork(); }
async function renderNightWork(){
  const want = _nwYM;
  let d;
  try { d = await _apiSend('GET', `${_nwBase()}?month=${want}`); }
  catch(e) { if(want !== _nwYM) return;
    _nwData = null; $('nw-month').textContent = _docYm(want); $('nw-written').value = $('nw-remark').value = '';
    $('nw-summary').innerHTML = $('nw-suggest').innerHTML = $('nw-sub-st').innerHTML = $('nw-sub').innerHTML = '';
    $('nw-list').innerHTML = `<div class="empty" style="color:var(--red-600)">불러오지 못했습니다 (${esc(e.message)})</div>`; return; }
  if(want !== _nwYM) return;      // 늦게 온 앞 달 응답은 버림 (보이는 달과 제출되는 달이 달라졌음)
  _nwData = d;
  drawNightWork();
}
function drawNightWork(){
  const d = _nwData, [y, m] = d.month.split('-'), mm = Number(m);
  $('nw-month').textContent = `${y}년 ${mm}월`;
  if(document.activeElement !== $('nw-written')) $('nw-written').value = d.written || '';
  if(document.activeElement !== $('nw-remark')) $('nw-remark').value = d.remark || '';
  const item = (label, val, sub, cls) => `<div class="wr-sum-i ${cls}"><span>${label}${sub ? `<em>${sub}</em>` : ''}</span><b>${val}</b></div>`;
  $('nw-summary').innerHTML = item('지원', `${d.rows.length}건`, d.no_time ? `시간 미입력 ${d.no_time}건` : '', d.rows.length ? (d.no_time ? 'amber' : '') : 'zero')
    + item('이 달 공휴일', Object.keys(d.holidays).length ? Object.entries(d.holidays).map(([k, v]) => `${Number(k.slice(8))}일`).join('·') : '-', '', 'sm')
    + item('총 지원 시간', `${d.total_hours}시간`, '', 'total');
  const fmt = x => `${Number(x.slice(5, 7))}/${Number(x.slice(8, 10))}`;
  $('nw-suggest').innerHTML = !d.suggest.length ? '' : `<div class="wr-pend">
    <div class="wr-pend-head">주말·공휴일·야간 일정인데 '야간·휴일'을 체크하지 않은 ${d.suggest.length}건 — 야간·휴일 지원이면 넣으세요</div>
    <table><tbody>${d.suggest.map(x => `<tr>
      <td class="k">${esc(x.kind)}</td><td class="d">${fmt(x.day)} (${x.weekday})</td><td class="s">${esc(x.customer || '-')}</td>
      <td>${esc(x.title)} <span class="badge b-gray">${esc(x.why)}</span></td>
      <td class="b"><button class="btn btn-sm" onclick="nwMark('${x.id}', true)">넣기</button></td></tr>`).join('')}</tbody></table></div>`;
  _nwSubShow(d);
  $('nw-title').textContent = `${mm}월 지원 내역`;
  $('nw-sub').innerHTML = (d.rows.length ? '칸을 고치면 바로 저장됩니다 · 지원 내용이 비면 제목이 들어갑니다' : '')
    + (d.rows.length > d.max_rows ? ` <span class="doc-warn">양식에는 ${d.max_rows}줄까지만 들어갑니다</span>` : '')
    + (d.has_template ? '' : ' <span class="doc-warn">양식 파일이 서버에 없어 엑셀을 내려받을 수 없습니다</span>');
  $('nw-list').innerHTML = !d.rows.length ? `<div class="empty doc-empty">${mm}월에 야간·휴일 지원으로 체크한 일정이 없습니다.<br>점검·기술지원·장애 입력 창에서 <b>야간·휴일</b>을 체크하거나 위 목록에서 <b>넣기</b>를 눌러 주세요.</div>`
    : `<table class="wr-tbl doc-tbl car-tbl nw-tbl"><colgroup><col style="width:110px"><col style="width:13%"><col><col style="width:270px"><col style="width:76px"><col style="width:110px"><col style="width:110px"><col style="width:84px"></colgroup>
      <thead><tr><th>지원일시</th><th>고객사</th><th>지원 내용</th><th>지원 시간</th><th class="r">총 시간</th><th>지원 엔지니어</th><th>담당영업</th><th></th></tr></thead><tbody>${d.rows.map(r => `
      <tr data-id="${esc(r.id)}">
        <td>${fmt(r.day)} (${r.weekday})${r.day_kind ? `<div class="nw-kind">${esc(r.day_kind)}</div>` : ''}</td>
        <td>${esc(r.customer || '-')}<div class="nw-kind">${esc(r.kind)}</div></td>
        <td><textarea rows="1" class="nw-content" placeholder="${esc(r.title)}" onchange="nwEdit('${esc(r.id)}', {content: this.value})">${esc(r.content)}</textarea></td>
        <td><span class="nw-time"><input type="time" value="${esc(r.from)}" onchange="nwEdit('${esc(r.id)}', {t_from: this.value})"${r.from ? '' : ' class="car-miss"'}>
          <span>~</span><input type="time" value="${esc(r.to)}" onchange="nwEdit('${esc(r.id)}', {t_to: this.value})"${r.to ? '' : ' class="car-miss"'}></span></td>
        <td class="r car-ro">${esc(r.hours_text || '-')}</td>
        <td class="car-ro">${esc(r.workers)}</td>
        <td><input type="text" value="${esc(r.sales)}" placeholder="-" onchange="nwEdit('${esc(r.id)}', {sales: this.value})"></td>
        <td class="c"><span class="cl-act"><button class="icon-btn edit" title="입력 창 열기" onclick="openEntry('${esc(r.id)}')">${ICO_EDIT}</button><button class="icon-btn del" title="보고서에서 빼기 (일정은 그대로, '야간·휴일' 체크만 풂)" onclick="nwMark('${esc(r.id)}', false)">${ICO_DEL}</button></span></td>
      </tr>`).join('')}</tbody></table>`;
}
// 진행 중인 저장(칸·작성일·비고) — [제출]이 이것들이 끝난 뒤에 보내도록 모아 둔다
// (칸을 고치고 바로 [제출]을 누르면 칸을 벗어나며 나간 저장과 제출이 겹쳐, 제출이 먼저 처리되면 사본에서 빠졌음)
const _nwSaving = new Set();
function _nwTrack(p){ _nwSaving.add(p); p.then(() => _nwSaving.delete(p), () => _nwSaving.delete(p)); return p; }
async function nwEdit(id, body){
  try { await _nwTrack(_apiSend('PATCH', `${_nwBase()}/rows/${id}`, body)); }
  catch(e) { toast('저장 실패: ' + e.message); }
  renderNightWork();
}
async function nwMark(id, on){
  if(!on && !confirm('이 일정을 야간·휴일 지원 보고서에서 뺄까요? (일정은 그대로 두고 야간·휴일 체크만 풉니다)')) return;
  await nwEdit(id, {night: on});
  if(on) toast('보고서에 넣었습니다 — 지원 시간을 채워 주세요');
}
async function nwSaveReport(extra = {}){
  if(!_nwData) return;
  try { await _nwTrack(_apiSend('PUT', `${_nwBase()}/report`, {month: _nwData.month, written: $('nw-written').value, ...extra})); }
  catch(e) { toast('저장 실패: ' + e.message); }
}
// 비고: 입력을 멈추고 0.6초 뒤 저장. _nwRemarkFlush = 기다리는 중이면 지금 바로 저장(제출 전)
let _nwRemarkSend = null;
function nwRemarkInput(){ if(!_nwData) return; clearTimeout(_nwRemarkT); const ym = _nwData.month, v = $('nw-remark').value;
  _nwRemarkSend = () => { _nwRemarkT = _nwRemarkSend = null;
    return _nwTrack(_apiSend('PUT', `${_nwBase()}/report`, {month: ym, remark: v})).catch(e => toast('비고 저장 실패: ' + e.message)); };
  _nwRemarkT = setTimeout(_nwRemarkSend, 600); }
function _nwRemarkFlush(){ if(!_nwRemarkSend) return; clearTimeout(_nwRemarkT); _nwRemarkSend(); }
// 팀장에게 제출: 상태 배지(미제출·제출함·자동 제출·마감 후 제출·제출 후 바뀜) + 마감 안내 (routers/nightwork.py submit)
function _nwSubShow(d){
  const s = d.submission, dl = d.deadline, md = x => `${Number(x.slice(5, 7))}/${Number(x.slice(8, 10))}`;
  const wd = '일월화수목금토'[new Date(dl + 'T00:00').getDay()], next = new Date(dl + 'T00:00'); next.setDate(next.getDate() + 1);
  const until = `${md(dl)}(${wd})까지 제출` + (d.auto_on ? ` · 안 하면 ${next.getMonth() + 1}/1 00시 자동 제출` : '');
  const t = s.submitted_at ? s.submitted_at.slice(5).replace('-', '/') : '';
  $('nw-sub-st').innerHTML = !s.submitted ? `<span class="badge b-gray" title="${until}">미제출</span> <span class="wr-dates">${until}</span>`
    : (s.changed ? `<span class="badge b-amber" title="제출한 뒤 내용이 바뀌었습니다. 다시 제출하면 팀장 화면에 반영됩니다">제출 후 바뀜</span>`
       : s.auto ? '<span class="badge b-amber" title="말일까지 제출하지 않아 다음 달 1일 00시에 그때 내용으로 제출했습니다">자동 제출</span>'
       : s.late ? '<span class="badge b-amber" title="마감(말일) 뒤에 제출했습니다">마감 후 제출</span>'
       : '<span class="badge b-green">제출함</span>') + ` <span class="wr-dates">${t}</span>`;
  $('nw-submit').textContent = s.submitted ? '다시 제출' : '제출';
}
async function nwSubmit(){
  if(!_docReady(_nwData, _nwYM)) return;
  const btn = $('nw-submit'); btn.disabled = true;
  // 기다리는 저장을 먼저 끝낸다 — 저장이 하나라도 실패하면 그 내용이 빠진 채 제출되므로 멈춘다
  _nwRemarkFlush();
  const res = await Promise.allSettled([..._nwSaving]);
  btn.disabled = false;
  if(res.some(r => r.status === 'rejected')){ toast('저장하지 못한 칸이 있어 제출하지 않았습니다 — 다시 고친 뒤 제출해 주세요'); return; }
  if(res.length) await renderNightWork();     // 방금 저장한 내용으로 아래 확인(건수·시간 미입력)을 한다
  if(!_docReady(_nwData, _nwYM)) return;
  const d = _nwData, mm = Number(d.month.slice(5));
  if(!d.rows.length && !confirm(`${mm}월에 야간·휴일 지원 내역이 없습니다. '없음'으로 제출할까요?`)) return;
  if(d.no_time && !confirm(`지원 시간을 넣지 않은 줄이 ${d.no_time}건 있습니다. 그대로 제출할까요?`)) return;
  btn.disabled = true;
  try { await _apiSend('POST', `${_nwBase()}/submit`, {month: d.month}); toast(`${mm}월 야간·휴일 지원 보고서를 제출했습니다`); }
  catch(e) { toast('제출 실패: ' + e.message); }
  finally { btn.disabled = false; }
  renderNightWork();
}
async function nwDownload(){
  if(document.activeElement && document.activeElement.blur) document.activeElement.blur();
  _nwRemarkFlush();
  const res = await Promise.allSettled([..._nwSaving]);      // 칸 저장이 끝난 뒤 내려받음 (제출과 같은 규칙)
  if(res.some(r => r.status === 'rejected')){ toast('저장하지 못한 칸이 있어 내려받지 않았습니다 — 다시 고친 뒤 받아 주세요'); return; }
  if(res.length) await renderNightWork();
  if(!_docReady(_nwData, _nwYM)) return;
  if(!_nwData.rows.length){ toast('이 달 야간·휴일 지원 내역이 없습니다'); return; }
  if(_nwData.no_time && !confirm(`지원 시간을 넣지 않은 줄이 ${_nwData.no_time}건 있습니다. 그 줄은 시간이 빈 채로 내려받습니다. 계속할까요?`)) return;
  location.href = `${_nwBase()}/download?month=${_nwYM}`;
}
