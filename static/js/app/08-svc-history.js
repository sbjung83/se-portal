// SE Portal 화면 스크립트 — 서비스 지원 이력
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── 서비스 지원 이력 (점검·기술지원·장애처리) — 기간 탭 월간 / 연간, 요약·목록·검색은 고른 기간 안 ─────────────
let _svhTab = 'all', _svhPer = 'month';      // 구분 탭 / 기간 탭 (month = 고른 달, year = 고른 달의 해 전체)

function _ym(d){ return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}`; }

function svhMove(delta){
  if(delta === 0){ $('svh-month').value = _ym(new Date()); }
  else {
    const [y, m] = ($('svh-month').value || _ym(new Date())).split('-').map(Number);
    $('svh-month').value = _ym(new Date(y, m - 1 + delta * (_svhPer === 'year' ? 12 : 1), 1));   // 연간은 한 해씩
  }
  renderServiceHistory();
}
function svhPeriod(p){
  _svhPer = p;
  document.querySelectorAll('#svh-period .svh-tab').forEach(t => t.classList.toggle('active', t.dataset.svp === p));
  const y = p === 'year';
  $('svh-prev').title = y ? '이전 해' : '이전 달'; $('svh-next').title = y ? '다음 해' : '다음 달';
  $('svh-today').textContent = y ? '올해로' : '이번 달로';
  $('svh-label-box').title = y ? '눌러서 년도 고르기' : '눌러서 달 고르기';
  $('svh-q').placeholder = `${y ? '이 해 전체' : '이 달'}에서 검색 (사이트 · 제목 · 내용 · 작업자)`;
  _svhMonthInput();
  renderServiceHistory(true);
}
// 월간: 제목 옆 "2026년 11월"을 누르면 달 고르는 창(지원하지 않는 브라우저(Firefox)는 ◀ ▶ 로만). 연간: "2026년"을 누르면 년도 고르기(ymPick)
function _svhMonthInput(){ $('svh-month').style.display = _svhPer === 'month' && $('svh-month').type === 'month' ? '' : 'none'; }
$('svh-month').addEventListener('change', renderServiceHistory);
_svhMonthInput();
if($('svh-month').type === 'month') $('svh-month').addEventListener('click', () => { try { $('svh-month').showPicker(); } catch(e){} });
$('svh-label-box').addEventListener('click', e => {
  if(_svhPer !== 'year') return;
  e.preventDefault();
  ymPick($('svh-label-box'), ($('svh-month').value || _ym(new Date())).slice(0, 4), v => {
    $('svh-month').value = `${v}-${($('svh-month').value || _ym(new Date())).slice(5, 7)}`; renderServiceHistory();
  });
});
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
  const yearMode = _svhPer === 'year';
  const per = yearMode ? ty : ym;                                  // 요약·목록·검색 기간 (앞자리 비교)
  const isNow = yearMode ? ty === String(new Date().getFullYear()) : ym === _ym(new Date());
  $('svh-label').innerHTML = `${ty}년${yearMode ? '' : ` ${Number(tm)}월`}${isNow ? ` <span class="wr-now">${yearMode ? '올해' : '이번 달'}</span>` : ''}`;
  $('svh-today').disabled = isNow;
  const el = $('svh-list');
  let plans, incs, sites, scheds, schedPlans, mates;
  if(reuse === true && _svhCache && _svhCache.year === ty && _svhCache.eng === ENG_ID) ({plans, incs, sites, scheds, schedPlans, mates} = _svhCache);
  else {
    // 기다리는 동안 달·기간을 바꿨으면 이 호출은 그리지 않는다 (앞 달 숫자가 새 달 제목 아래 나왔음)
    const moved = () => $('svh-month').value !== ym || (_svhPer === 'year') !== yearMode;
    try {
      // 점검·동행 조회 실패를 빈 목록으로 삼키면 건수가 적게 나온다 → 하나라도 실패하면 실패로 알림 (사이트 이름 목록만 예외)
      const get = p => _apiSend('GET', `/api/engineers/${ENG_ID}/${p}`);
      [plans, incs, sites, scheds, schedPlans, mates] = await Promise.all([
        get('workplans'),
        get('incidents'),
        get('sites').catch(() => []),
        get(`schedules/all?year=${ty}`),
        get('workplans?scope=schedule'),                 // 점검 작업자(연동 레코드)
        get(`entries/companions?year=${ty}`),            // 다른 엔지니어가 등록한 동행 건
        _loadDocLinks(),
      ]);
    } catch(e) {
      if(moved()) return;
      console.error('서비스 지원 이력 조회 실패:', e);
      $('svh-summary').innerHTML = $('svh-site-stats').innerHTML = $('svh-page').innerHTML = $('svh-list-sub').innerHTML = '';
      el.innerHTML = `<div class="empty" style="color:var(--red-600)">이력을 불러오지 못했습니다 (${esc(e.message)})</div>`;
      return;
    }
    const now = $('svh-month').value.slice(0, 4);
    if(now === ty) _svhCache = {year: ty, eng: ENG_ID, plans, incs, sites, scheds, schedPlans, mates};
    if(moved()) return now === ty ? renderServiceHistory(true) : undefined;      // 같은 해의 다른 달이면 받은 자료로 그 달을 그림
  }
  plans = plans.filter(isSupportPlan);
  scheds = Array.isArray(scheds) ? scheds : [];
  _allWorkPlans = plans;
  _allIncidents = incs;
  // 검색은 고른 기간(월간 = 그 달, 연간 = 그 해) 안에서
  const q = $('svh-q').value.trim().toLowerCase();
  const hit = txt => q.split(/\s+/).every(w => txt.includes(w));

  // 입력 1건 = 1줄 (함께 등록한 장애·점검에 함께 체크한 지원은 그 줄에 합침). 동행은 각자 등록했든 한 사람만 등록했든 내 이력에 1줄·1건
  const me = {id: ENG_ID, name: ENG_NAME, schedules: scheds, plans: plans.filter(p => (p.work_date || '').startsWith(ty)),
              incidents: incs.filter(i => (i.occurred_at || '').startsWith(ty)), sched_plans: schedPlans || []};
  const groups = svcGroup([me, ...(Array.isArray(mates) ? mates : [])]);
  const monthRows = svcViews(groups, [me], per), t = svcCount(monthRows);
  _svcStats(svcViews(groups, [me], ty), ym, (sites || []).map(x => (x.name || '').trim()).filter(Boolean), yearMode);

  const item = (name, val, sub, cls) => `<div class="wr-sum-i ${cls || ''}"><span>${name}${sub ? ` <em>${sub}</em>` : ''}</span><b>${val}</b></div>`;
  $('svh-summary').innerHTML =
      item('점검', t.chk, t.chk ? `완료 ${t.chkDone}` : '', t.chk ? '' : 'zero')
    + item('기술지원', t.sup, t.sup ? `완료 ${t.supDone}` : '', t.sup ? '' : 'zero')
    + item('장애처리', t.inc, t.inc ? `긴급·높음 ${t.high}` : '', t.inc ? '' : 'zero')
    + item('미완료 장애', t.open, '', t.open ? 'red' : 'zero')
    + item('장애 시간 합계', t.down ? fmtDuration(t.down) : '-', '', t.down ? 'sm' : 'zero sm')
    + item('합계', `${t.rows}건`, '함께 한 구분은 1건', 'total');

  const tabName = {all:'전체', check:'점검', support:'기술지원', incident:'장애처리', percall:'퍼콜'}[_svhTab];
  const perName = yearMode ? `${ty}년` : `${Number(tm)}월`;
  $('svh-list-title').textContent = q ? `${yearMode ? ty + '년' : `${ty}년 ${Number(tm)}월`} ${tabName} 검색 결과` : `${perName} ${tabName} 이력`;

  const inTab = r => _svhTab === 'all' || (_svhTab === 'percall' ? r.percall : _svhTab === 'check' ? r.kinds.includes('점검')
    : _svhTab === 'incident' ? r.kinds.includes('장애처리') : r.kinds.some(k => k !== '점검' && k !== '장애처리'));
  const rows = (q ? monthRows.filter(r => hit(r.text)) : monthRows).filter(inTab);
  const where = yearMode ? `${ty}년` : `${ty}년 ${Number(tm)}월`;
  $('svh-list-sub').textContent = rows.length ? `${rows.length}건${q ? ` · ${where}에서 찾음` : ''} · 함께 등록한 구분은 한 줄 · 동행 포함 · 줄을 누르면 입력 창이 열립니다` : '';
  // 같은 기간·구분·검색어면 보던 쪽 유지(입력 창 저장 뒤 다시 그릴 때), 바뀌면 1쪽부터
  const key = [per, _svhTab, q].join('|');
  if(key !== _svhKey){ _svhKey = key; _svhPage = 1; }
  _svhRows = rows;
  if(!rows.length) $('svh-page').innerHTML = '';

  if(!rows.length){ el.innerHTML = `<div class="empty">${q ? `${where}에 "${esc($('svh-q').value.trim())}"(으)로 찾은 이력이 없습니다${yearMode ? '' : ' — 해 전체에서 찾으려면 <b>연간</b> 탭'}` : `${where}에 등록된 ${{all:'', check:'점검 ', support:'기술지원 ', incident:'장애처리 ', percall:'퍼콜 '}[_svhTab]}이력이 없습니다`}</div>`; return; }
  svhGoPage(_svhPage);
}

// 이력 목록은 10건씩 (연간·검색 결과가 길어 화면이 너무 내려가던 것)
const SVH_PAGE_SIZE = 10;
let _svhPage = 1, _svhKey = '', _svhRows = [];
function svhGoPage(n){
  const rows = _svhRows, el = $('svh-list');
  const pages = Math.max(1, Math.ceil(rows.length / SVH_PAGE_SIZE));
  _svhPage = Math.min(Math.max(1, n), pages);
  const part = rows.slice((_svhPage - 1) * SVH_PAGE_SIZE, _svhPage * SVH_PAGE_SIZE);
  renderPagination('svh-page', rows.length, _svhPage, 'svhGoPage', SVH_PAGE_SIZE);
  const day = v => { const d = String(v || ''); if(d.length < 10) return '-';
    const w = '일월화수목금토'[new Date(Number(d.slice(0,4)), Number(d.slice(5,7)) - 1, Number(d.slice(8,10))).getDay()];
    return `${Number(d.slice(5,7))}/${Number(d.slice(8,10))} (${w})`; };   // 시간은 목록에 넣지 않음 (기술지원·장애처리 목록과 같게)
  el.innerHTML = `<div class="svh-table-wrap"><table class="wr-tbl sv-list">
    <thead><tr><th style="width:250px">구분</th><th style="width:100px">일자</th><th style="width:16%">사이트</th><th>제목</th><th style="width:100px">작업자</th><th style="width:200px">상태</th></tr></thead>
    <tbody>${part.map((r, i) => `<tr onclick="svhOpen(${(_svhPage - 1) * SVH_PAGE_SIZE + i})">
      <td><div class="svc-kind">${r.kinds.map(k => _svcKind(k)).join('')}${r.mine ? _leadBadge(r) : `<span class="badge b-gray" title="${esc(r.eng.name)} 엔지니어가 등록한 동행 작업 (보기만)">동행</span>`}${_pcBadge(r)}</div></td>
      <td class="wr-date">${day(r.date)}</td>
      <td class="wr-site">${esc(r.site || '-')}</td>
      <td>${esc(r.title)}${_svcDocs(r.id)}${r.sub ? `<div class="wp-purpose" title="${esc(r.sub)}">${esc(r.sub)}</div>` : ''}</td>
      <td>${esc(r.worker || '-')}</td>
      <td><span class="badge ${r.stCls}">${esc(r.status)}</span>${r.inc ? ` <span class="badge ${INC_SEV_CLS[r.inc.severity] || 'b-gray'}">${esc(r.inc.severity)}</span>${r.inc.downtime_min !== null && r.inc.downtime_min !== undefined ? ` <span class="sv-down">장애 ${fmtDuration(r.inc.downtime_min)}</span>` : ''}` : ''}</td>
    </tr>`).join('')}</tbody></table></div>`;
}

// 줄 누르기: 내가 등록한 건은 입력 창, 다른 엔지니어가 등록한 동행 건은 보기 창
function svhOpen(i){ const r = _svhRows[i]; if(r) r.mine ? openEntry(r.id) : svcShowRow(r); }

// ── 동행 묶기 (전체 이력·팀 지원이력 공용): 함께 간 작업은 한 줄, 함께 간 사람마다 1건 ──
// 묶음 = {recs: 등록한 기록들(엔지니어마다 많아야 하나), people: 함께 간 엔지니어}
//  ① 같은 날·같은 고객사에 서로 다른 엔지니어가 등록했고 제목이나 구분이 겹치거나 작업자 칸에 상대 이름이 있으면 같은 작업
//  ② 한 사람만 등록했어도 작업자 칸에 적힌 엔지니어는 함께 간 것 (서버 team.companion_records 와 같은 기준)
const _svcNames = v => String(v || '').split(/[,\/·]/).map(x => x.trim()).filter(Boolean);
const _svcEngName = e => e.name.replace(/ \(사용 중지\)$/, '').trim();
const _svcRecNames = r => [..._svcNames(r.worker), ..._svcNames(r.inc && r.inc.worker)];
function svcGroup(engs){
  const groups = [], bySite = {};
  engs.forEach(e => buildSvcEntries(e.schedules, e.plans, e.incidents, e.sched_plans).forEach(r => {
    r.eng = e;
    const site = (r.site || '').replace(/\s/g, ''), key = `${(r.date || '').slice(0, 10)}|${site}`, names = _svcRecNames(r);
    const score = g => g.recs.some(x => x.eng === e) ? 0 : Math.max(...g.recs.map(x =>
      x.title.trim() === r.title.trim() ? 3 : x.kinds.some(k => r.kinds.includes(k)) ? 2
        : names.includes(_svcEngName(x.eng)) || _svcRecNames(x).includes(_svcEngName(e)) ? 1 : 0));
    const best = site ? (bySite[key] || []).map(g => [score(g), g]).filter(x => x[0]).sort((a, b) => b[0] - a[0])[0] : null;
    if(best){ best[1].recs.push(r); return; }
    const g = {recs: [r]};
    groups.push(g); (bySite[key] = bySite[key] || []).push(g);
  }));
  groups.forEach(g => {
    const names = g.recs.flatMap(_svcRecNames);
    g.people = engs.filter(e => g.recs.some(r => r.eng === e) || names.includes(_svcEngName(e)));
  });
  return groups;
}
// engs 가 함께 간 줄 (최신이 위). 구분·작업자는 묶음 전체를 합치고(한쪽만 '기술지원'을 체크했어도 모두 1건), 제목·상태는 engs 가 등록한 기록이 먼저
function svcViews(groups, engs, per){
  const has = new Set(engs), uniq = l => [...new Set(l.filter(Boolean))];
  return groups.filter(g => (g.recs[0].date || '').startsWith(per) && g.people.some(e => has.has(e))).map(g => {
    const recs = g.recs, own = recs.filter(r => has.has(r.eng)), first = [...own, ...recs];
    const main = own.find(r => r.inc) || own.find(r => r.status === '완료') || first[0], st = first.find(r => r.inc) || main;
    const kinds = uniq([main, ...recs].flatMap(r => r.kinds));
    return {...main, recs, people: g.people, mine: own.length > 0, kinds, inc: st.inc, status: st.status, stCls: st.stCls,
            percall: recs.some(r => r.percall), night: recs.some(r => r.night),
            sub: uniq([...recs.filter(r => r.title.trim() !== main.title.trim()).map(r => r.title), ...recs.map(r => r.sub)]).join(' · '),
            worker: uniq(recs.flatMap(r => _svcNames(r.worker))).join(', '), text: recs.map(r => r.text).join(' '),
            chk: kinds.includes('점검'), sup: kinds.some(k => k !== '점검' && k !== '장애처리')};
  }).sort((a, b) => (b.date || '').localeCompare(a.date || ''));
}
// 구분별 건수 — 한 줄에 든 구분마다 1건
function svcCount(rows){
  const chk = rows.filter(r => r.chk), sup = rows.filter(r => r.sup), inc = rows.filter(r => r.inc);
  const done = l => l.filter(r => r.status === '완료').length;
  return {chk: chk.length, chkDone: done(chk), sup: sup.length, supDone: done(sup), inc: inc.length, open: inc.length - done(inc),
          high: inc.filter(r => r.inc.severity === '긴급' || r.inc.severity === '높음').length,
          down: inc.reduce((a, r) => a + (r.inc.downtime_min || 0), 0), rows: rows.length};
}
function _svcStats(rows, ym, siteNames, yearMode, o){
  renderSvhSiteStats(rows.filter(r => r.sup).map(r => ({site: r.site, work_date: r.date, percall: r.percall})),
                     rows.filter(r => r.inc).map(r => ({site: r.site, occurred_at: r.date, percall: r.percall})),
                     rows.filter(r => r.chk).map(r => ({site_name: r.site, sched_date: r.date, status: r.status, percall: r.percall})),
                     ym, siteNames, yearMode, o);
}

// 서비스 지원 이력의 줄 목록 — 공통 입력 창 1건이 1줄. kinds = 함께 등록한 구분(점검·지원 구분·장애처리), 상태는 하나(장애가 있으면 장애 처리 상태).
function buildSvcEntries(scheds, plans, incs, schedPlans = []){
  const rows = [], byId = {};
  const add = r => { rows.push(r); byId[r.id] = r; };
  const planOf = {}; [...schedPlans, ...plans].forEach(p => { planOf[p.id] = p; });   // 점검 작업자 = 연동 레코드(id = 일정 id)
  scheds.forEach(c => {
    const extra = (Array.isArray(c.extra_types) ? c.extra_types : String(c.extra_types || '').split(',')).filter(Boolean);
    const lp = planOf[c.id];                          // 점검에 함께 체크한 지원(작업자·작업 내용)
    add({id: c.id, kinds: ['점검', ...extra], date: c.sched_date, site: c.site_name, lead: c.lead || '', lead_kind: c.lead_kind || '', percall: !!c.percall, night: !!c.night, title: c.title, sub: '',
         worker: lp ? lp.worker : '', status: c.status, stCls: WP_ST_CLS[c.status] || 'b-gray', inc: null,
         text: [c.site_name, c.title, c.memo, lp && lp.purpose, lp && lp.worker, c.lead ? (c.lead_kind || '동행') + ' ' + c.lead : '', c.percall ? '퍼콜' : ''].join(' ')});
  });
  plans.forEach(p => {
    if(p.from_schedule || byId[p.id]) return;          // 점검 줄에 이미 합쳐짐
    add({id: p.id, kinds: _wpTypes(p), date: p.work_date, site: p.site, title: p.title, sub: '', percall: !!p.percall, night: !!p.night,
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
  return rows.sort((a, b) => (b.date || '').localeCompare(a.date || ''));     // 최신 일정이 맨 위 (12-25 사용자 요청)
}

// 사이트별 점검·기술지원·장애처리 투입 횟수 — 연간 탭: 사이트 × 12달 + 연간 합계 / 월간 탭: 그 달에 간 사이트만 구분별 건수
// 점검 = 완료된 점검일정(Schedule) 건수, 기술지원 = WorkPlan(wp-*)+점검과 함께 한 지원, 장애처리 = Incident
function renderSvhSiteStats(plans, incs, scheds, ym, siteNames, yearMode, o = {}){
  const tab = o.tab || _svhTab, box = $(o.el || 'svh-site-stats'), go = o.go || 'svhGoMonth';      // 팀 지원이력(33-team-history.js)도 같은 표를 씀
  const year = ym.slice(0, 4);
  const selM = yearMode ? 0 : Number(ym.slice(5, 7));               // 연간 탭은 달 강조 없음
  const months = Array.from({ length: 12 }, (_, i) => i + 1);
  const pc = tab === 'percall', all = tab === 'all' || pc;          // 퍼콜 탭 = 퍼콜 건만 구분별로
  if(pc){ plans = plans.filter(x => x.percall); incs = incs.filter(x => x.percall); scheds = scheds.filter(x => x.percall); }
  const showChk = all || tab === 'check', showSup = all || tab === 'support', showInc = all || tab === 'incident';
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

  if(!yearMode){                                   // 월간: 그 달 숫자만, 간 사이트만 많은 순
    const mrow = r => kinds.map(k => `<td class="sv-year${k === kinds[0] ? ' sv-ystart' : ''}">${r[k][selM] || ''}</td>`).join('')
      + (kinds.length > 1 ? `<td class="sv-year sv-ysum">${sum(r, selM) || ''}</td>` : '');
    const list = sites.filter(n => by[n] && sum(by[n], selM)).sort((a, b) => sum(by[b], selM) - sum(by[a], selM) || a.localeCompare(b, 'ko'));
    box.innerHTML = `<div class="wr-box">
      <div class="wr-box-head"><span>${year}년 ${selM}월 사이트별 투입 횟수</span>
        <span class="wr-box-sub">${list.length ? `${list.length}곳 · ` : ''}점검은 완료 건만 · 한 해 전체는 연간 탭</span></div>
      ${list.length ? `<div class="svh-table-wrap"><table class="wr-tbl sv-stat sv-stat-m">
        <thead><tr><th class="sv-site">사이트</th>${kinds.map(k => `<th class="sv-year${k === kinds[0] ? ' sv-ystart' : ''}">${TIP[k]}</th>`).join('')}${kinds.length > 1 ? '<th class="sv-year sv-ysum">합계</th>' : ''}</tr></thead>
        <tbody>${list.map(n => `<tr><td class="sv-site" title="${esc(n)}">${esc(n)}</td>${mrow(by[n])}</tr>`).join('')}</tbody>
        <tfoot><tr><td class="sv-site">합계</td>${mrow(tot)}</tr></tfoot>
      </table></div>` : `<div class="empty">${selM}월에 투입한 기록이 없습니다</div>`}</div>`;
    return;
  }

  box.innerHTML = `<div class="wr-box">
    <div class="wr-box-head"><span>${year}년 사이트별 투입 횟수</span>
      <span class="wr-box-sub">달 이름을 누르면 월간 탭의 그 달 이력으로 이동 · 점검은 완료 건만 · 달 칸 숫자에 마우스를 올리면 구분별 건수</span>
    </div>
    <div class="svh-table-wrap"><table class="wr-tbl sv-stat">
      <thead><tr><th class="sv-site">사이트</th>${months.map(m =>
        `<th class="sv-m${sel(m)}" title="${m}월 이력 보기" onclick="${go}(${year},${m})">${m}월</th>`).join('')}${kinds.map(k => `<th class="sv-year${k === kinds[0] ? ' sv-ystart' : ''}">${TIP[k]}</th>`).join('')}${kinds.length > 1 ? '<th class="sv-year sv-ysum">합계</th>' : ''}</tr></thead>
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
  if(_svhPer !== 'month') svhPeriod('month'); else renderServiceHistory();
}

