// SE Portal 화면 스크립트 — 서비스 지원 이력
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── 서비스 지원 이력 (점검·기술지원·장애처리를 월 단위로, 검색은 그 해 전체) ─────────────
let _svhTab = 'all';

function _ym(d){ return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}`; }

function svhMove(delta){
  if(delta === 0){ $('svh-month').value = _ym(new Date()); }
  else {
    const [y, m] = ($('svh-month').value || _ym(new Date())).split('-').map(Number);
    $('svh-month').value = _ym(new Date(y, m - 1 + delta, 1));
  }
  renderServiceHistory();
}
$('svh-month').addEventListener('change', renderServiceHistory);
// 제목 옆 "2026년 11월"을 누르면 달 고르는 창을 연다. 달 고르기를 지원하지 않는 브라우저(Firefox)에서는 ◀ ▶ 로만 이동
if($('svh-month').type !== 'month') $('svh-month').style.display = 'none';
else $('svh-month').addEventListener('click', () => { try { $('svh-month').showPicker(); } catch(e){} });
// 점검·기술지원·장애처리 제목 옆 '년도 월'도 같은 방식 (지원하지 않는 브라우저는 ◀ ▶ 로만)
['sm-ym','wp-ym','inc-ym'].forEach(id => { if($(id).type !== 'month') $(id).style.display = 'none'; });
// 월별 이력의 탭만 대상으로 한다 (.svh-tab 모양은 대시보드·체크리스트 등 다른 화면의 탭도 같이 쓴다)
document.querySelectorAll('.svh-tab[data-svh]').forEach(t => t.addEventListener('click', () => {
  document.querySelectorAll('.svh-tab[data-svh]').forEach(x => x.classList.toggle('active', x === t));
  _svhTab = t.dataset.svh;
  renderServiceHistory();
}));

let _svhCache = null;       // 마지막으로 불러온 자료 (검색어를 칠 때는 다시 불러오지 않는다)
$('svh-q').addEventListener('input', () => { clearTimeout(window._svhT); window._svhT = setTimeout(() => renderServiceHistory(true), 200); });
async function renderServiceHistory(reuse){
  if(!$('svh-month').value) $('svh-month').value = _ym(new Date());
  const ym = $('svh-month').value;
  const [ty, tm] = ym.split('-');
  const isNow = ym === _ym(new Date());
  $('svh-label').innerHTML = `${ty}년 ${Number(tm)}월${isNow ? ' <span class="wr-now">이번 달</span>' : ''}`;
  $('svh-today').disabled = isNow;
  const el = $('svh-list');
  let plans, incs, sites, scheds, schedPlans;
  if(reuse === true && _svhCache && _svhCache.year === ty && _svhCache.eng === ENG_ID) ({plans, incs, sites, scheds, schedPlans} = _svhCache);
  else {
    try {
      [plans, incs, sites, scheds, schedPlans] = await Promise.all([
        api.get(`/api/engineers/${ENG_ID}/workplans`),
        api.get(`/api/engineers/${ENG_ID}/incidents`),
        api.get(`/api/engineers/${ENG_ID}/sites`).catch(() => []),
        api.get(`/api/engineers/${ENG_ID}/schedules/all?year=${ty}`).catch(() => []),
        api.get(`/api/engineers/${ENG_ID}/workplans?scope=schedule`).catch(() => []),   // 점검 작업자(연동 레코드)
      ]);
    } catch(e) {
      console.error('서비스 지원 이력 조회 실패:', e);
      el.innerHTML = '<div class="empty" style="color:#dc2626">이력을 불러오지 못했습니다.</div>';
      return;
    }
    _svhCache = {year: ty, eng: ENG_ID, plans, incs, sites, scheds, schedPlans};
  }
  plans = plans.filter(isSupportPlan);
  scheds = Array.isArray(scheds) ? scheds : [];
  _allWorkPlans = plans;
  _allIncidents = incs;
  renderSvhSiteStats(plans, incs, scheds, ym, (sites || []).map(x => (x.name || '').trim()).filter(Boolean));
  // 검색어가 있으면 목록은 그 해 전체에서 찾는다 (요약 줄은 계속 고른 달 기준)
  const q = $('svh-q').value.trim().toLowerCase();
  const hit = txt => q.split(/\s+/).every(w => txt.includes(w));
  incs = incs.filter(i => (i.occurred_at || '').startsWith(ym));
  const sup = plans.filter(p => (p.work_date || '').startsWith(ym));
  const chk = scheds.filter(x => (x.sched_date || '').startsWith(ym));

  // 입력 1건 = 1줄: 점검 일정 / 기술지원(wp-*) / 장애처리만 한 건. 함께 등록한 장애(entry_id)와 점검에 함께 체크한 지원은 그 줄에 합친다.
  const entries = buildSvcEntries(scheds, plans.filter(p => (p.work_date || '').startsWith(ty)), (_svhCache.incs || []).filter(i => (i.occurred_at || '').startsWith(ty)), schedPlans || []);
  const monthRows = entries.filter(r => (r.date || '').startsWith(ym));

  const downMin = incs.reduce((a, i) => a + (i.downtime_min || 0), 0);
  const openInc = incs.filter(i => i.status !== '완료').length;
  const done = list => list.filter(x => x.status === '완료').length;
  const item = (name, val, sub, cls) => `<div class="wr-sum-i ${cls || ''}"><span>${name}${sub ? ` <em>${sub}</em>` : ''}</span><b>${val}</b></div>`;
  $('svh-summary').innerHTML =
      item('점검', chk.length, chk.length ? `완료 ${done(chk)}` : '', chk.length ? '' : 'zero')
    + item('기술지원', sup.length, sup.length ? `완료 ${done(sup)}` : '', sup.length ? '' : 'zero')
    + item('장애처리', incs.length, incs.length ? `긴급·높음 ${incs.filter(i => i.severity==='긴급'||i.severity==='높음').length}` : '', incs.length ? '' : 'zero')
    + item('미완료 장애', openInc, '', openInc ? 'red' : 'zero')
    + item('장애 시간 합계', downMin ? fmtDuration(downMin) : '-', '', downMin ? 'sm' : 'zero sm')
    + item('합계', `${monthRows.length}건`, '함께 한 구분은 1건', 'total');

  const tabName = {all:'전체', check:'점검', support:'기술지원', incident:'장애처리', percall:'퍼콜'}[_svhTab];
  $('svh-list-title').textContent = q ? `${ty}년 ${tabName} 검색 결과` : `${Number(tm)}월 ${tabName} 이력`;

  const inTab = r => _svhTab === 'all' || (_svhTab === 'percall' ? r.percall : _svhTab === 'check' ? r.kinds.includes('점검')
    : _svhTab === 'incident' ? r.kinds.includes('장애처리') : r.kinds.some(k => k !== '점검' && k !== '장애처리'));
  const rows = (q ? entries.filter(r => hit(r.text)) : monthRows).filter(inTab);
  $('svh-list-sub').textContent = rows.length ? `${rows.length}건${q ? ` · ${ty}년 전체에서 찾음` : ''} · 함께 등록한 구분은 한 줄 · 줄을 누르면 입력 창이 열립니다` : '';

  if(!rows.length){ el.innerHTML = `<div class="empty">${q ? `${ty}년에 "${esc($('svh-q').value.trim())}"(으)로 찾은 이력이 없습니다` : `${ty}년 ${Number(tm)}월에 등록된 ${{all:'', check:'점검 ', support:'기술지원 ', incident:'장애처리 ', percall:'퍼콜 '}[_svhTab]}이력이 없습니다`}</div>`; return; }
  const day = v => { const d = String(v || ''); if(d.length < 10) return '-';
    const w = '일월화수목금토'[new Date(Number(d.slice(0,4)), Number(d.slice(5,7)) - 1, Number(d.slice(8,10))).getDay()];
    return `${Number(d.slice(5,7))}/${Number(d.slice(8,10))} (${w})`; };   // 시간은 목록에 넣지 않음 (기술지원·장애처리 목록과 같게)
  el.innerHTML = `<div class="svh-table-wrap"><table class="wr-tbl sv-list">
    <thead><tr><th style="width:250px">구분</th><th style="width:100px">일자</th><th style="width:16%">사이트</th><th>제목</th><th style="width:100px">작업자</th><th style="width:200px">상태</th></tr></thead>
    <tbody>${rows.map(r => `<tr onclick="openEntry('${r.id}')">
      <td><div class="svc-kind">${r.kinds.map(k => _svcKind(k)).join('')}${_leadBadge(r)}${_pcBadge(r)}</div></td>
      <td class="wr-date">${day(r.date)}</td>
      <td class="wr-site">${esc(r.site || '-')}</td>
      <td>${esc(r.title)}${r.sub ? `<div class="wp-purpose" title="${esc(r.sub)}">${esc(r.sub)}</div>` : ''}</td>
      <td>${esc(r.worker || '-')}</td>
      <td><span class="badge ${r.stCls}">${esc(r.status)}</span>${r.inc ? ` <span class="badge ${INC_SEV_CLS[r.inc.severity] || 'b-gray'}">${esc(r.inc.severity)}</span>${r.inc.downtime_min !== null && r.inc.downtime_min !== undefined ? ` <span class="sv-down">장애 ${fmtDuration(r.inc.downtime_min)}</span>` : ''}` : ''}</td>
    </tr>`).join('')}</tbody></table></div>`;
}

// 서비스 지원 이력의 줄 목록 — 공통 입력 창 1건이 1줄. kinds = 함께 등록한 구분(점검·지원 구분·장애처리), 상태는 하나(장애가 있으면 장애 처리 상태).
function buildSvcEntries(scheds, plans, incs, schedPlans = []){
  const rows = [], byId = {};
  const add = r => { rows.push(r); byId[r.id] = r; };
  const planOf = {}; [...schedPlans, ...plans].forEach(p => { planOf[p.id] = p; });   // 점검 작업자 = 연동 레코드(id = 일정 id)
  scheds.forEach(c => {
    const extra = (Array.isArray(c.extra_types) ? c.extra_types : String(c.extra_types || '').split(',')).filter(Boolean);
    const lp = planOf[c.id];                          // 점검에 함께 체크한 지원(작업자·작업 내용)
    add({id: c.id, kinds: ['점검', ...extra], date: c.sched_date, site: c.site_name, lead: c.lead || '', lead_kind: c.lead_kind || '', percall: !!c.percall, title: c.title, sub: '',
         worker: lp ? lp.worker : '', status: c.status, stCls: WP_ST_CLS[c.status] || 'b-gray', inc: null,
         text: [c.site_name, c.title, c.memo, lp && lp.purpose, lp && lp.worker, c.lead ? (c.lead_kind || '동행') + ' ' + c.lead : '', c.percall ? '퍼콜' : ''].join(' ')});
  });
  plans.forEach(p => {
    if(p.from_schedule || byId[p.id]) return;          // 점검 줄에 이미 합쳐짐
    add({id: p.id, kinds: _wpTypes(p), date: p.work_date, site: p.site, title: p.title, sub: '', percall: !!p.percall,
         worker: p.worker, status: p.status, stCls: WP_ST_CLS[p.status] || 'b-gray', inc: null,
         text: [p.site, p.title, p.purpose, p.worker, p.percall ? '퍼콜' : ''].join(' ')});
  });
  incs.forEach(i => {
    const itext = [i.site, i.title, i.device, i.symptom, i.cause, i.action, i.worker, ...(i.parts || []).flatMap(x => [x.name, x.part_no, x.old_sn, x.new_sn])].join(' ');
    const r = i.entry_id && byId[i.entry_id];
    if(r){                                             // 일정과 함께 등록한 장애 → 그 줄에 합친다 (상태는 장애 처리 상태 하나)
      if(!r.kinds.includes('장애처리')) r.kinds.push('장애처리');
      r.inc = i; r.status = i.status; r.stCls = INC_ST_CLS[i.status] || 'b-gray';
      if(i.title && i.title !== r.title) r.sub = `장애: ${i.title}`;
      if(!r.worker) r.worker = i.worker;
      r.percall = r.percall || !!i.percall;
      r.text += ' ' + itext;
      return;
    }
    add({id: i.id, kinds: ['장애처리'], date: i.occurred_at, site: i.site, title: i.title, sub: i.device ? `장비: ${i.device}` : '', percall: !!i.percall,
         worker: i.worker, status: i.status, stCls: INC_ST_CLS[i.status] || 'b-gray', inc: i, text: itext});
  });
  rows.forEach(r => { r.text = r.text.toLowerCase(); });
  return rows.sort((a, b) => (a.date || '').localeCompare(b.date || ''));
}

// 사이트별 월별/연간 점검·기술지원·장애처리 투입 횟수 (선택 월의 연도 기준)
// 점검 = 완료된 점검일정(Schedule) 건수, 기술지원 = WorkPlan(wp-*)+점검과 함께 한 지원, 장애처리 = Incident
function renderSvhSiteStats(plans, incs, scheds, ym, siteNames){
  const year = ym.slice(0, 4);
  const selM = Number(ym.slice(5, 7));
  const months = Array.from({ length: 12 }, (_, i) => i + 1);
  const pc = _svhTab === 'percall', all = _svhTab === 'all' || pc;          // 퍼콜 탭 = 퍼콜 건만 구분별로
  if(pc){ plans = plans.filter(x => x.percall); incs = incs.filter(x => x.percall); scheds = scheds.filter(x => x.percall); }
  const showChk = all || _svhTab === 'check', showSup = all || _svhTab === 'support', showInc = all || _svhTab === 'incident';
  const blank = () => ({ chk: Array(13).fill(0), sup: Array(13).fill(0), inc: Array(13).fill(0) });

  // { site: { chk:[연간,1월..12월], sup:[...], inc:[...] } }
  const by = {};
  const tot = blank();
  const add = (list, dateKey, kind, siteKey = 'site') => list.forEach(x => {
    const d = x[dateKey] || '';
    if(d.slice(0, 4) !== year) return;
    const m = Number(d.slice(5, 7));
    if(!(m >= 1 && m <= 12)) return;
    const site = (x[siteKey] || '').trim() || '(미지정)';
    const r = by[site] || (by[site] = blank());
    r[kind][m]++; r[kind][0]++; tot[kind][m]++; tot[kind][0]++;
  });
  add(plans, 'work_date', 'sup');
  add(incs, 'occurred_at', 'inc');
  add(scheds.filter(x => x.status === '완료'), 'sched_date', 'chk', 'site_name');   // 점검은 완료 건만

  // 등록된 사이트 순서 + 등록되지 않은(직접 입력) 사이트
  const sites = [...siteNames];
  Object.keys(by).sort((a, b) => a.localeCompare(b, 'ko')).forEach(n => { if(!sites.includes(n)) sites.push(n); });

  // 달 칸 = 그 달 합계 숫자 하나(마우스를 올리면 구분별), 연간은 구분마다 열 하나 + 합계. 0 은 비운다.
  const kinds = [showChk && 'chk', showSup && 'sup', showInc && 'inc'].filter(Boolean);
  const TIP = {chk:'점검', sup:'기술지원', inc:'장애처리'};
  const sum = (r, i) => kinds.reduce((a, k) => a + r[k][i], 0);
  const cell = (r, i) => { const n = sum(r, i); return n ? `<span title="${kinds.filter(k => r[k][i]).map(k => `${TIP[k]} ${r[k][i]}`).join(' · ')}">${n}</span>` : ''; };
  const yearCells = r => kinds.map(k => `<td class="sv-year${k === kinds[0] ? ' sv-ystart' : ''}">${r[k][0] || ''}</td>`).join('')
    + (kinds.length > 1 ? `<td class="sv-year sv-ysum">${sum(r, 0) || ''}</td>` : '');
  const sel = m => m === selM ? ' svh-sel' : '';
  const empty = blank();
  const active = r => kinds.some(k => r[k][0]);

  $('svh-site-stats').innerHTML = `<div class="wr-box">
    <div class="wr-box-head"><span>${year}년 사이트별 투입 횟수</span>
      <span class="wr-box-sub">달 이름을 누르면 그 달 이력으로 이동 · 점검은 완료 건만 · 달 칸 숫자에 마우스를 올리면 구분별 건수</span>
    </div>
    <div class="svh-table-wrap"><table class="wr-tbl sv-stat">
      <thead><tr><th class="sv-site">사이트</th>${months.map(m =>
        `<th class="sv-m${sel(m)}" title="${m}월 이력 보기" onclick="svhGoMonth(${year},${m})">${m}월</th>`).join('')}${kinds.map(k => `<th class="sv-year${k === kinds[0] ? ' sv-ystart' : ''}">${TIP[k]}</th>`).join('')}${kinds.length > 1 ? '<th class="sv-year sv-ysum">합계</th>' : ''}</tr></thead>
      <tbody>${sites.map(site => { const r = by[site] || empty; return `<tr class="${active(r) ? '' : 'sv-idle'}">
        <td class="sv-site" title="${esc(site)}">${esc(site)}</td>
        ${months.map(m => `<td class="${sel(m)}">${cell(r, m)}</td>`).join('')}
        ${yearCells(r)}</tr>`; }).join('')}</tbody>
      <tfoot><tr><td class="sv-site">합계</td>
        ${months.map(m => `<td class="${sel(m)}">${cell(tot, m)}</td>`).join('')}
        ${yearCells(tot)}</tr></tfoot>
    </table></div></div>`;
}

function svhGoMonth(y, m){
  $('svh-month').value = `${y}-${String(m).padStart(2,'0')}`;
  renderServiceHistory();
}

