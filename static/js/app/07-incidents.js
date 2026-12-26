// SE Portal 화면 스크립트 — 장애처리
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── 장애처리 ─────────────────────────────────
const INC_SEV_CLS = {'긴급':'b-red', '높음':'b-amber', '보통':'b-blue', '낮음':'b-gray'};
const INC_ST_CLS  = {'접수':'b-purple', '처리중':'b-amber', '완료':'b-green'};
let _allIncidents = [];

// 화면 구성은 점검 일정·기술지원과 같다: 달 이동 → 이 달 요약 → 12개월 띠 → 표(상태 탭·사이트·검색)
let _incYM = _ymd(new Date()).slice(0, 7);   // 보고 있는 달 "YYYY-MM" (발생 일시 기준)
let _incSt = '';                              // 상태 탭 ('' = 전체)
let _incOnly = '';                            // 요약 카드로 고른 조건 ('' | done | open | high)
function incMove(delta){ const [y, m] = _incYM.split('-').map(Number); incGo(_ymd(new Date(y, m - 1 + delta, 1)).slice(0, 7)); }
function incGo(ym){ _incYM = ym; _incOnly = ''; drawIncidents(); }
function incToday(){ incGo(_ymd(new Date()).slice(0, 7)); }
function incSetSt(t){ _incSt = t; drawIncidents(); }
function incSetOnly(k){ _incOnly = _incOnly === k ? '' : k; drawIncidents(); }

async function renderIncidents(){
  try {
    [_allIncidents] = await Promise.all([api.get(`/api/engineers/${ENG_ID}/incidents`), _loadReview()]);
  } catch(e) {
    console.error('장애 목록 조회 실패:', e);
    $('inc-list').innerHTML = '<div class="empty" style="color:#dc2626">장애 목록을 불러오지 못했습니다.</div>';
    return;
  }
  drawIncidents();
}

function drawIncidents(){
  const year = _incYM.slice(0, 4), mon = Number(_incYM.slice(5, 7));
  const nowYM = _ymd(new Date()).slice(0, 7);
  const all = _allIncidents;
  const today = _ymd(new Date());
  const isOpen = i => i.status !== '완료', isHigh = i => i.severity === '긴급' || i.severity === '높음';
  const isLate = i => isOpen(i) && (i.occurred_at || '').slice(0, 10) < today;     // 발생일이 지났는데 아직 처리 중
  const month = all.filter(i => (i.occurred_at || '').startsWith(_incYM));
  $('inc-label').textContent = `${year}년 ${mon}월`;
  $('inc-ym').value = _incYM;
  $('inc-today-btn').style.visibility = _incYM === nowYM ? 'hidden' : 'visible';

  // 다른 달에 남아 있는 미완료 장애 (가장 오래된 달로 이동)
  $('inc-others').innerHTML = _svcOthers(all.filter(isOpen).map(i => i.occurred_at || ''), _incYM, 'incGo', '미완료', '장애');

  // 이 달 요약 (카드를 누르면 그 조건만 표시)
  const done = month.filter(i => !isOpen(i)).length, open = month.length - done, high = month.filter(isHigh).length;
  const pct = month.length ? Math.round(done / month.length * 100) : 0;
  const downSum = month.reduce((a, i) => a + (i.downtime_min || 0), 0);
  const act = k => _incOnly === k ? ' active' : '';
  $('inc-summary').innerHTML = `
    <div class="metric m-gray${act('')}" onclick="incSetOnly('')" title="전체 보기"><div class="metric-label">${mon}월 전체</div><div class="metric-value">${month.length}<small>건</small></div></div>
    <div class="metric m-green${act('done')}" onclick="incSetOnly('done')" title="처리를 끝낸 건만 보기"><div class="metric-label">완료</div><div class="metric-value">${done}<small>건 (${pct}%)</small></div>
      <div class="prog-wrap"><div class="prog-bar" style="width:${pct}%;background:#22c55e"></div></div></div>
    <div class="metric m-blue${act('open')}" onclick="incSetOnly('open')" title="접수·처리중인 건만 보기"><div class="metric-label">미완료 (접수·처리중)</div><div class="metric-value" style="${open ? 'color:#d97706' : ''}">${open}<small>건</small></div></div>
    <div class="metric m-red${act('high')}" onclick="incSetOnly('high')" title="등급이 긴급·높음인 건만 보기"><div class="metric-label">긴급·높음</div><div class="metric-value" style="${high ? 'color:#dc2626' : ''}">${high}<small>건</small></div></div>`;

  // 12개월 띠
  $('inc-months').innerHTML = Array.from({length: 12}, (_, n) => {
    const ym = `${year}-${String(n + 1).padStart(2, '0')}`;
    const its = all.filter(i => (i.occurred_at || '').startsWith(ym)), dn = its.filter(i => !isOpen(i)).length;
    const cls = [ym === _incYM ? 'active' : '', ym === nowYM ? 'cur' : '', !its.length ? 'none' : dn === its.length ? 'full' : its.some(isLate) ? 'late' : ''].join(' ');
    return `<button class="sm-mon ${cls}" onclick="incGo('${ym}')" title="${n + 1}월${its.length ? ` · 완료 ${dn}/${its.length}` : ' · 장애 없음'}">
      <span class="sm-mon-name">${n + 1}월</span><span class="sm-mon-cnt">${its.length ? `${dn}/${its.length}` : '-'}</span></button>`;
  }).join('');

  // 상태 탭 · 사이트 선택 · 검색
  $('inc-sts').innerHTML = ['', '접수', '처리중', '완료'].map(t =>
    `<button class="svh-tab ${_incSt === t ? 'active' : ''}" onclick="incSetSt('${t}')">${t || '전체'} ${month.filter(i => !t || i.status === t).length}</button>`).join('');
  const sel = $('inc-site-filter'), prev = sel.value;
  const sites = [...new Set(month.map(i => (i.site || '').trim()).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'ko'));
  sel.innerHTML = '<option value="">전체 사이트</option>' + sites.map(n => `<option value="${esc(n)}">${esc(n)}</option>`).join('');
  if(sites.includes(prev)) sel.value = prev;
  const q = $('inc-search').value.toLowerCase().trim();

  const list = month.filter(i => (!_incSt || i.status === _incSt) && (!sel.value || (i.site || '').trim() === sel.value)
      && (!q || [i.title, i.site, i.device, i.worker, i.symptom, i.cause, i.action, i.severity, ...(i.entry_types || []),
          ...(i.parts || []).flatMap(p => [p.name, p.part_no, p.old_sn, p.new_sn])].some(v => (v || '').toLowerCase().includes(q)))
      && (!_incOnly || (_incOnly === 'done' ? !isOpen(i) : _incOnly === 'open' ? isOpen(i) : isHigh(i))))
    // 최신 장애가 맨 위 (발생 일시 내림차순 — 12-25 사용자 요청), 같은 때는 사이트 이름 순
    .sort((a, b) => (b.occurred_at || '').localeCompare(a.occurred_at || '') || (a.site || '').localeCompare(b.site || '', 'ko'));
  const late = month.filter(isLate).length;

  const row = i => {
    const day = (i.occurred_at || '').slice(0, 10), time = (i.occurred_at || '').slice(11, 16);
    const kinds = i.entry_id ? (i.entry_types && i.entry_types.length ? i.entry_types : [i.entry_id.startsWith('wp-') ? '기술지원' : '점검']) : [];
    const link = kinds.map(t => _svcKind(t, '이 일정과 함께 등록된 장애 — 누르면 그 일정이 함께 열립니다')).join('');
    const parts = i.parts || [];
    const partTxt = parts.length ? `파트: ${parts.map(p => (p.name || p.part_no) + (p.qty > 1 ? ` ×${p.qty}` : '')).join(', ')}` : '';
    const sub = [i.device ? `장비: ${i.device}` : '', partTxt, i.cause ? `원인: ${i.cause}` : ''].filter(Boolean).join(' · ');
    return `<tr class="${isOpen(i) ? '' : 'done'} ${day === today ? 'today' : ''}" onclick="openEditIncident('${i.id}')" style="cursor:pointer">
      ${_svcDate(day, time, !isOpen(i), today, '미처리')}
      <td class="sm-s" title="${esc(i.site)}">${esc(i.site || '-')}</td>
      <td class="sm-t">${esc(i.title)}${_svcReview(i.id)}${_svcDocs(i.id)}${sub ? `<div class="wp-purpose" title="${esc(sub)}">${esc(sub)}</div>` : ''}</td>
      <td class="c"><div class="svc-kind"><span class="badge ${INC_SEV_CLS[i.severity] || 'b-gray'}" title="장애 등급">${esc(i.severity)}</span>${link}${_pcBadge(i)}</div></td>
      <td class="wp-worker" title="${esc(i.worker)}">${esc(i.worker || '-')}</td>
      <td class="inc-down" title="${i.recovered_at ? `복구 ${esc(fmtDT(i.recovered_at))}` : '복구 일시가 아직 없습니다'}">${i.downtime_min !== null && i.downtime_min !== undefined ? fmtDuration(i.downtime_min) : '<span class="inc-nodown">복구 전</span>'}</td>
      <td class="c"><span class="badge ${INC_ST_CLS[i.status] || 'b-gray'}">${esc(i.status)}</span></td>
      ${_svcActs({title: '장애처리 보고서 엑셀 내려받기', fn: `downloadIncidentReport('${i.id}')`}, `openEditIncident('${i.id}')`, `deleteIncident('${i.id}')`)}
    </tr>`;
  };
  const emptyMsg = !month.length ? `${mon}월에 발생한 장애가 없습니다` : '조건에 맞는 장애가 없습니다';
  const cols = _svcCols('<col style="width:96px">');
  $('inc-panel-title').textContent = `${mon}월 장애처리`;
  $('inc-panel-info').innerHTML = (list.length !== month.length ? `<span class="sh-mon-note">${list.length}건 표시 중</span>` : '')
    + (late ? `<span class="sh-mon-cnt late">미처리 ${late}건</span>` : '')
    + (downSum ? `<span class="sh-mon-cnt late">장애 시간 ${fmtDuration(downSum)}</span>` : '')
    + (month.length ? `<span class="sh-mon-cnt">${done}/${month.length} 완료</span>` : '');
  $('inc-list').innerHTML = `<table class="cl-table sm-table sh-table sh-inhead">${cols}
    <thead><tr><th>발생일</th><th>사이트</th><th>장애명</th><th class="c">등급 · 구분</th><th>작업자</th><th>장애 시간</th><th class="c">상태</th><th class="c">관리</th></tr></thead>
    <tbody>${list.length ? list.map(row).join('') : `<tr class="cl-msg"><td colspan="8">${emptyMsg}</td></tr>`}</tbody></table>`;
}
$('inc-search').addEventListener('input', () => { clearTimeout(window._incT); window._incT = setTimeout(drawIncidents, 200); });
$('sm-search').addEventListener('input', () => { clearTimeout(window._smT); window._smT = setTimeout(drawSchedMgmt, 200); });

// 장애 등록·수정은 일정 공통 입력 창을 쓴다 (구분 '장애처리' + "장애처리 보고서" 탭).
// 점검/기술지원과 함께 등록된 장애는 그 일정을 열어 보고서 탭을 보여 준다.
function openAddIncident(){ return openEntry(null, ['장애처리']); }
function openEditIncident(id){ return openEntry(id, undefined, 'report'); }

async function deleteIncident(id){
  const i = _allIncidents.find(x => x.id === id);
  const more = i && i.entry_id ? '\n함께 등록된 점검 일정/기술지원은 그대로 남습니다.' : await idocDelWarn(id);
  if(!confirm(`${i ? `"${i.site ? i.site + ' - ' : ''}${i.title}" ` : ''}장애 기록을 삭제하시겠습니까?${more}`)) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/incidents/${id}`); }
  catch(e){ toast('삭제 실패: ' + e.message); return; }
  renderIncidents(); _refreshSvcHistory(); _refreshDash(); toast('삭제됨');
}
function downloadIncidentReport(id){ window.location.href = `/api/engineers/${ENG_ID}/incidents/${id}/report`; }

