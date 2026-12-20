// SE Portal 화면 스크립트 — 사이트 관리 '점검 이행' 보기
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── 점검 이행 (GET /sites/inspection, 판정은 inspection.py) ─────────
// 점검 주기(월간/분기)를 정한 지원 계약이 있는 사이트 × 주기 한 줄. 칸 = 달(월간) · 분기(분기, 3칸 합침).
// 같은 유형의 점검이 '완료'면 했음 — 월간과 분기는 서로 대신하지 않는다. 다른 엔지니어가 대신 간 점검도 했음.
let _siteView = 'list';          // 'list' 사이트 목록 | 'insp' 점검 이행
let _insYear = String(new Date().getFullYear()), _insData = null;
const INS_STATE = {done: '완료', plan: '예정', miss: '누락', none: '일정 없음', future: '', out: '계약 밖'};

function siteView(v){
  _siteView = v;
  document.querySelectorAll('#site-view-tabs .svh-tab').forEach(b => b.classList.toggle('active', b.dataset.v === v));
  $('site-pane-list').style.display = v === 'list' ? '' : 'none';
  $('site-pane-insp').style.display = v === 'insp' ? '' : 'none';
  if(v === 'insp') renderInspection();
}
function insMove(n){ _insYear = String(+_insYear + n); renderInspection(); }
async function renderInspection(){
  const y = _insYear;
  $('ins-year').textContent = `${y}년`;
  try { _insData = await api.get(`/api/engineers/${ENG_ID}/sites/inspection?year=${y}`); }
  catch(e){ $('ins-table').innerHTML = '<div class="empty" style="color:var(--red-600)">점검 이행을 불러오지 못했습니다</div>'; return; }
  if(y !== _insYear) return;
  drawInspection();
}
const _insMD = d => d ? `${+d.slice(5, 7)}/${+d.slice(8, 10)}` : '';
function _insCell(r, c, i){
  const first = (c.done[0] || c.plan[0]);
  const txt = c.state === 'done' ? `✓ ${_insMD(c.done[0].day)}` : c.state === 'plan' ? `예정 ${_insMD(c.plan[0].day)}`
            : c.state === 'out' ? '-' : INS_STATE[c.state];
  const by = [...c.done, ...c.plan].filter(x => x.by).map(x => `${x.by} 대신 ${_insMD(x.day)}`);
  const tip = [`${r.site} · ${c.label} ${r.cycle} 점검: ${INS_STATE[c.state] || '앞으로'}`,
               ...c.done.map(x => `완료 ${x.day}`), ...c.plan.map(x => `예정 ${x.day}`), ...by,
               c.state === 'out' ? '' : first ? '눌러서 점검 일정 열기' : '눌러서 점검 등록'].filter(Boolean).join('\n');
  const span = r.cycle === '분기' ? ' colspan="3"' : '';
  return `<td class="c ins-c ins-${c.state}${c.key === _insCur(r.cycle) ? ' ins-cur' : ''}"${span} title="${esc(tip)}"
    ${c.state === 'out' ? '' : `onclick="insOpen(${i}, '${c.key}')"`}>${esc(txt)}</td>`;
}
const _insCur = cy => { const t = (_insData || {}).today || _ymd(new Date()), m = +t.slice(5, 7);
  return cy === '분기' ? `${t.slice(0, 4)}-Q${Math.floor((m - 1) / 3) + 1}` : t.slice(0, 7); };
function drawInspection(){
  const d = _insData; if(!d) return;
  const q = ($('site-search').value || '').trim().toLowerCase();
  const rows = d.rows.map((r, i) => ({...r, i})).filter(r => !q || r.site.toLowerCase().includes(q));
  const cnt = st => d.rows.reduce((a, r) => a + r.cells.filter(c => c.state === st).length, 0);
  const cur = d.rows.map(r => r.cells.find(c => c.key === _insCur(r.cycle))).filter(c => c && c.state !== 'out');
  const sites = new Set(d.rows.map(r => r.site_id)).size;
  $('ins-summary').innerHTML =
      `<div class="wr-sum-i"><span>점검 계약 사이트</span><b>${sites}</b></div>`
    + `<div class="wr-sum-i"><span>이번 기간 완료</span><b>${cur.filter(c => c.state === 'done').length} / ${cur.length}</b></div>`
    + `<div class="wr-sum-i ${cnt('miss') ? 'red' : 'zero'}"><span>${d.year}년 누락</span><b>${cnt('miss')}</b></div>`
    + `<div class="wr-sum-i ${d.no_cycle.length ? 'gray' : 'zero'}" title="${esc(d.no_cycle.map(s => s.name).join('\n'))}"><span>점검 주기 없는 사이트</span><b>${d.no_cycle.length}</b></div>`;
  $('ins-sub').textContent = `${rows.length}줄 · 칸을 누르면 그 점검을 열거나 새로 등록 · 월간과 분기는 따로 셉니다 (같은 유형의 점검이 '완료'일 때만 했음)`;
  const el = $('ins-table');
  if(!d.rows.length){
    el.innerHTML = `<div class="empty">점검 주기를 정한 계약이 없습니다. 사이트 상세 → <b>지원 계약</b> 탭에서 계약의 <b>점검 주기</b>(월간·분기)를 고르세요.</div>`; return;
  }
  if(!rows.length){ el.innerHTML = '<div class="empty">조건에 맞는 사이트가 없습니다</div>'; return; }
  const months = Array.from({length: 12}, (_, i) => i + 1), curM = d.today.slice(0, 4) === d.year ? +d.today.slice(5, 7) : 0;
  el.innerHTML = `<div class="svh-table-wrap"><table class="wr-tbl ins-tbl">
    <colgroup><col style="width:16%"><col style="width:15%">${months.map(() => '<col>').join('')}</colgroup>
    <thead><tr><th>사이트</th><th>점검 계약</th>${months.map(m => `<th class="c${m === curM ? ' ins-cur' : ''}">${m}월</th>`).join('')}</tr></thead>
    <tbody>${rows.map((r, k) => {
      const cons = r.contracts.map(c => `${c.title || c.kind} (${c.start ? c.start.slice(2) : ''}~${c.end ? c.end.slice(2) : ''}, 장비 ${c.devices}대)`);
      // 같은 사이트의 월간·분기 줄은 사이트 칸 하나로 (rows 는 서버가 사이트 순으로 줌)
      const first = !k || rows[k - 1].site_id !== r.site_id, span = rows.filter(x => x.site_id === r.site_id).length;
      return `<tr>${first ? `<td${span > 1 ? ` rowspan="${span}"` : ''}><a href="#" class="wr-site" title="지원 계약 탭 열기" onclick="openSiteDetail('${r.site_id}', 'contracts');return false">${esc(r.site)}</a></td>` : ''}
        <td title="${esc(cons.join('\n'))}"><span class="badge b-gray">${esc(r.cycle)}</span> <span class="dev-muted">${esc(r.contracts.length > 1 ? `계약 ${r.contracts.length}건` : (r.contracts[0].title || r.contracts[0].kind))}</span></td>
        ${r.cells.map(c => _insCell(r, c, r.i)).join('')}</tr>`; }).join('')}</tbody></table></div>`;
}
function insOpen(i, key){
  const r = _insData.rows[i], c = r.cells.find(x => x.key === key); if(!c) return;
  const mine = [...c.done, ...c.plan].find(x => !x.by), other = [...c.done, ...c.plan].find(x => x.by);
  if(mine) return openEntry(mine.id);
  if(other){ toast(`${other.by} 님이 대신 간 점검입니다 (그 사람의 일정)`); return; }
  const today = _insData.today, first = key.includes('-Q') ? `${key.slice(0, 4)}-${String((+key.slice(-1) - 1) * 3 + 1).padStart(2, '0')}` : key;
  const inPeriod = key === _insCur(r.cycle);
  openEntry(null, ['점검'], '', {site_id: r.site_id, sched_type: r.cycle, day: inPeriod ? today : `${first}-01`,
                                 title: `${r.cycle} 점검`});
}
