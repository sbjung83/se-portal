// SE Portal 화면 스크립트 — 팀 투입 보고서 출력 (팀 지원이력 > 투입 그래프의 [보고서 출력])
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── A4 가로, 새 창 미리보기 → 인쇄 / PDF 로 저장 (그림은 SVG 라 확대해도 선명). 1쪽 요약 · 2쪽 언제·어디 · 부록 작업 목록 ──
// 기간·체크한 엔지니어는 화면에서 고른 그대로. 숫자는 '완료한 작업'이 기본(보고서라 아직 안 한 일정을 투입으로 세지 않음), 미완료는 따로 적고 고르면 포함
async function thPrint(){
  const data = _thData, ym = _thYM, year = _thPer === 'year';
  if(!data){ toast('자료를 아직 불러오지 못했습니다'); return; }
  const engs = data.engineers.filter(e => !_thOff.has(e.id)), all = engs.length === data.engineers.length;
  if(!engs.length){ toast('체크한 엔지니어가 없습니다'); return; }
  const w = window.open('', '_blank');               // 누른 순간에 열어야 팝업으로 막히지 않음 (아래에서 지난 기간 자료를 기다림)
  if(!w){ toast('팝업이 막혀 있습니다 — 이 사이트의 팝업을 허용해 주세요'); return; }
  w.document.write('<!doctype html><meta charset="utf-8"><title>보고서 준비 중</title><p style="font-family:sans-serif;padding:24px">보고서를 만들고 있습니다…</p>'); w.document.close();
  const [y, m] = ym.split('-').map(Number), prevYm = _ymd(new Date(year ? y - 1 : y, year ? m - 1 : m - 2, 1)).slice(0, 7), prevPer = year ? prevYm.slice(0, 4) : prevYm;
  let prev = data, prevErr = false;
  if(prevYm.slice(0, 4) !== String(y)){              // 1월의 전월·연간의 전년은 앞 해 자료가 따로 필요
    try { prev = await _apiSend('GET', `/api/team/history?year=${prevYm.slice(0, 4)}`); prev.groups = svcGroup(prev.engineers); }
    catch(e){ prev = null; prevErr = true; }
  }
  if(w.closed) return;
  const ids = new Set(engs.map(e => e.id)), prevEngs = prev ? prev.engineers.filter(e => all || ids.has(e.id)) : [];
  _tpOpen(w, {data, ym, year, y, m, engs, all, per: year ? String(y) : ym, prevErr, prevViews: prev ? svcViews(prev.groups, prevEngs, prevPer) : [],
              where: year ? `${y}년` : `${y}년 ${m}월`, noteKey: `thRepNote:${ENG_ID}:${year ? y : ym}`});
}

function _tpOpen(w, o){
  const css = getComputedStyle(document.documentElement), v = n => `${n}:${css.getPropertyValue(n).trim()};`;
  w.document.open();
  w.document.write(`<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>팀 투입 보고서_${o.per}</title>
    <style>:root{${['--slate-100', '--slate-200', '--slate-400', '--slate-500', '--slate-700', '--slate-900', '--blue-100', '--blue-200', '--blue-600', '--red-600', '--navy', '--line', '--line-strong'].map(v).join('')}--slate-400:#b5afa4;--red-600:#991b1b;}${_tpCss()}</style></head><body>
    <div class="bar"><button id="tp-print" onclick="document.fonts.ready.then(() => window.print())">인쇄 / PDF로 저장</button>
      <label><input type="checkbox" id="tp-open"> 미완료 포함</label><label><input type="checkbox" id="tp-list"> 부록(작업 목록) 넣기</label>
      <span id="tp-info"></span><b id="tp-warn"></b></div><div id="tp-body"></div></body></html>`);
  w.document.close();
  const $w = id => w.document.getElementById(id), draw = () => _tpDraw(w, o, $w('tp-open').checked, $w('tp-list').checked);
  $w('tp-open').onchange = $w('tp-list').onchange = draw;
  draw();
  w.document.fonts.ready.then(() => { if(!w.closed) draw(); });      // 글꼴이 오면 줄 높이가 달라져 부록을 다시 나눔
}

function _tpDraw(w, o, withOpen, withList){
  const doc = w.document, ok = r => withOpen || r.status === '완료', today = _ymd(new Date());
  const allViews = svcViews(o.data.groups, o.engs, o.per), views = allViews.filter(ok), c = svcCount(views), nOpen = allViews.filter(r => r.status !== '완료').length;
  const before = o.prevViews.filter(ok), p = svcCount(before), pname = o.year ? '전년' : '전월', word = withOpen ? '작업' : '완료 작업';
  const running = today.startsWith(o.per);
  const who = o.all ? `팀 전체 ${o.engs.length}명` : o.engs.length <= 4 ? o.engs.map(e => e.name).join(', ') : `${o.engs[0].name} 외 ${o.engs.length - 1}명`;
  const head = sub => `<header><div><h1>팀 투입 보고서</h1><p>${esc(o.where)} · ${sub}</p></div><div class="meta"><p>대상 <b>${esc(who)}</b></p><p>작성 <b>${esc(ENG_NAME)}</b> · ${today}</p></div></header>`;
  const foot = `<footer><span>${today} 기준 · ${withOpen ? '미완료(예정·처리 중) 포함' : '완료한 작업 기준, 미완료는 따로 표시'} · 동행은 팀 합계 1건, 엔지니어마다 각자 1건 · 함께 한 구분은 각각 셈</span><span class="pg"></span></footer>`;
  const sheet = (sub, body) => `<section class="sheet">${head(sub)}<main>${body}</main>${foot}</section>`;

  // 1쪽: 핵심 숫자 + 팀 원 + 엔지니어별 원 + 의견
  const diff = (a, b) => o.prevErr ? `${pname} 자료를 불러오지 못함` : !before.length ? `${pname} 기록 없음` : `${pname} ${b}건 · ${a === b ? '같음' : `${a > b ? '+' : '−'}${Math.abs(a - b)}건`}`;
  const kpi = (n, val, sub, cls) => `<div class="${cls || ''}"><span>${n}</span><b>${val}<i>건</i></b><em>${sub}</em></div>`;
  const kpis = `<div class="kpi">${kpi(`전체 ${word}`, c.rows, diff(c.rows, p.rows), 'main')}${kpi('점검', c.chk, diff(c.chk, p.chk))}${kpi('기술지원', c.sup, diff(c.sup, p.sup))}${kpi('장애처리', c.inc, diff(c.inc, p.inc))}
    ${kpi('미완료', nOpen, withOpen ? '왼쪽 숫자에 포함됨' : '예정·처리 중, 왼쪽 숫자와 별도')}</div>`;
  const stats = o.engs.map(e => { const l = svcViews(o.data.groups, [e], o.per); return {e, c: svcCount(l.filter(ok)), open: l.filter(r => r.status !== '완료').length}; }).sort((a, b) => b.c.rows - a.c.rows || b.open - a.open);
  const list = stats.filter(x => x.c.rows || x.open), none = stats.filter(x => !x.c.rows && !x.open), n = list.length, max = Math.max(1, ...list.map(x => x.c.rows));
  // 한 쪽에 들어가게 인원으로 열·원 크기를 정한다. 1쪽에 15명(5명 × 3줄)까지, 그 뒤는 다음 쪽에 20명씩
  const cols = n <= 3 ? Math.max(n, 1) : n <= 8 ? 4 : 5, size = n <= 2 ? 210 : n === 3 ? 130 : n <= 8 ? 100 : 64, MAX = 15, NEXT = 20;
  const card = x => `<div class="card"><h3>${esc(x.e.name)}${x.e.position ? ` <small>${esc(x.e.position)}</small>` : ''}</h3><div class="cb">${_thDonut(x.c, size)}${_thLeg(x.c, x.open)}</div><div class="len"><i style="width:${(x.c.rows / max * 100).toFixed(1)}%"></i></div></div>`;
  const cards = l => `<div class="cards n${cols}" style="grid-template-columns:repeat(${cols},1fr)">${l.map(card).join('')}</div>`;
  const pages = [sheet('요약', `${kpis}<div class="split"><div class="team"><h3>${o.engs.length === 1 ? esc(o.engs[0].name) : o.all ? '팀 전체' : '고른 엔지니어 전체'}</h3>${_thDonut(c, 180, word)}${_thLeg(c, nOpen)}</div>
      <div class="right"><h2>엔지니어별 투입 <small>많은 순 · 원 가운데 = ${word} 수</small></h2>${n ? cards(list.slice(0, MAX)) : '<p class="empty">이 기간에 등록된 작업이 없습니다</p>'}
      ${none.length ? `<p class="none">투입 없음 ${none.length}명 — ${none.map(x => esc(x.e.name)).join(', ')}</p>` : ''}</div></div>
      <div class="note" id="tp-notebox"><h2>의견</h2><div id="tp-note" contenteditable="true" spellcheck="false" data-ph="여기를 눌러 의견을 적으세요 (비워 두면 인쇄에 나오지 않습니다)"></div></div>`)];
  for(let i = MAX; i < n; i += NEXT) pages.push(sheet('엔지니어별 투입 (이어서)', cards(list.slice(i, i + NEXT))));

  // 2쪽: 언제(날짜·달 칸) + 어디(사이트 상위)
  const days = o.year ? 12 : new Date(o.y, o.m, 0).getDate(), idx = Array.from({length: days}, (_, i) => i);
  const rows = stats.map(x => ({e: x.e, cells: _thCells(o.data.groups, x.e, o.ym, o.year, ok)})).filter(x => x.cells.some(k => k.length)), hot = Math.max(1, ...rows.flatMap(x => x.cells.map(k => k.length)));
  const off = i => !o.year && [0, 6].includes(new Date(o.y, o.m - 1, i + 1).getDay()) ? 'off' : '', lv = k => o.year ? Math.ceil(k / hot * 4) : Math.min(k, 4);
  const when = l => `<h2>${o.year ? '월별' : '날짜별'} 투입 <small>숫자 = ${word} 수, 진할수록 많음${o.year ? '' : ' · 여러 날 일정은 날마다'}</small></h2><table class="when"><thead><tr><th>엔지니어</th>${idx.map(i => `<th class="${off(i)}">${i + 1}${o.year ? '월' : ''}</th>`).join('')}</tr></thead>
    <tbody>${l.map(x => `<tr><td>${esc(x.e.name)}</td>${x.cells.map((k, i) => `<td class="${k.length ? 'h' + lv(k.length) : off(i)}">${k.length || ''}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
  const by = {}; views.forEach(r => { const s = by[(r.site || '').trim() || '(미지정)'] ||= {n: 0, chk: 0, sup: 0, inc: 0}; s.n++; if(r.chk) s.chk++; if(r.sup) s.sup++; if(r.inc) s.inc++; });
  const sites = Object.entries(by).sort((a, b) => b[1].n - a[1].n || a[0].localeCompare(b[0], 'ko')), top = sites.slice(0, 10), topMax = top.length ? top[0][1].n : 1;
  const where = `<h2>투입이 많은 사이트 <small>전체 ${sites.length}곳 중 ${sites.length > 10 ? '상위 10곳' : '모두'}</small></h2><table class="list sites"><thead><tr><th>사이트</th><th class="bar-c">${word}</th><th class="r">점검</th><th class="r">기술지원</th><th class="r">장애처리</th></tr></thead>
    <tbody>${top.map(([name, s]) => `<tr><td>${esc(name)}</td><td class="bar-c"><div><i style="width:${(s.n / topMax * 85).toFixed(1)}%"></i><b>${s.n}</b></div></td><td class="r">${s.chk || ''}</td><td class="r">${s.sup || ''}</td><td class="r">${s.inc || ''}</td></tr>`).join('')}</tbody></table>`;
  if(rows.length || top.length){
    const ROWS = 24, last = rows.length % ROWS || (rows.length ? ROWS : 0), join = last <= 12;      // 12줄까지는 사이트 표와 한 쪽에
    for(let i = 0; i < rows.length; i += ROWS){ const end = i + ROWS >= rows.length; pages.push(sheet(end && join && top.length ? '언제 · 어디' : '언제', when(rows.slice(i, i + ROWS)) + (end && join && top.length ? where : ''))); }
    if(top.length && (!rows.length || !join)) pages.push(sheet('어디', where));
  }

  // 부록: 작업 목록 — 줄 높이를 실제로 재서 쪽을 나눈다 (제목이 두 줄이 되어도 잘리지 않게, 표 제목은 쪽마다)
  const lhead = '<thead><tr><th style="width:18mm">일자</th><th style="width:34mm">엔지니어</th><th style="width:36mm">구분</th><th style="width:62mm">사이트</th><th>제목</th><th style="width:16mm">상태</th></tr></thead>';
  const body = doc.getElementById('tp-body'), sorted = [...views].sort((a, b) => a.date.localeCompare(b.date));
  const tr = r => `<tr><td>${Number(r.date.slice(5, 7))}/${Number(r.date.slice(8, 10))}</td><td>${esc(r.people.filter(e => o.all || o.engs.includes(e)).map(e => e.name).join(', '))}</td><td>${esc(r.kinds.join(', '))}</td><td>${esc(r.site || '-')}</td><td>${esc(r.title)}</td><td>${esc(r.status)}</td></tr>`;
  const table = l => `<h2>작업 목록 <small>${sorted.length}건 · 날짜순</small></h2><table class="list">${lhead}<tbody>${l.join('')}</tbody></table>`;
  body.innerHTML = pages.join('');
  if(withList && sorted.length){
    const html = sorted.map(tr);
    body.insertAdjacentHTML('beforeend', sheet('부록', table(html)));
    const box = body.lastElementChild.querySelector('main'), room = box.getBoundingClientRect().bottom, tb = box.querySelector('tbody'), start = tb.getBoundingClientRect().top;
    const hs = [...tb.rows].map(x => x.getBoundingClientRect().height), parts = [[]]; let used = 0;
    hs.forEach((h, i) => { if(used + h > room - start - 2 && parts[parts.length - 1].length){ parts.push([]); used = 0; } used += h; parts[parts.length - 1].push(html[i]); });
    body.lastElementChild.remove();
    body.insertAdjacentHTML('beforeend', parts.map((l, i) => sheet(`부록${parts.length > 1 ? ` ${i + 1}/${parts.length}` : ''}`, table(l))).join(''));
  }
  const total = body.querySelectorAll('.sheet').length;
  body.querySelectorAll('.pg').forEach((x, i) => { x.textContent = `${i + 1} / ${total}`; });
  doc.getElementById('tp-info').textContent = `A4 가로 ${total}장${running ? ` · 아직 끝나지 않은 기간이라 ${pname} 대비는 참고용` : ''} · 인쇄 창에서 '머리글과 바닥글'은 끄고 배율은 기본(100%)으로 두세요`;

  // 의견: 이 브라우저에 기간마다 저장, 글자만(붙여 넣은 서식은 버림)
  const note = doc.getElementById('tp-note'), nbox = doc.getElementById('tp-notebox');
  const fit = () => { nbox.classList.toggle('blank', !note.innerText.trim());
    const s = body.querySelector('main'), sp = body.querySelector('.split'); doc.getElementById('tp-warn').textContent = s.scrollHeight > s.clientHeight + 1 || sp.scrollHeight > sp.clientHeight + 1 ? '의견이 길어 1쪽이 넘칩니다 — 아래가 잘려 인쇄되니 줄여 주세요' : ''; };
  try { note.textContent = localStorage.getItem(o.noteKey) || ''; } catch(e){}
  note.oninput = () => { const t = note.innerText.trim(); if(!t) note.textContent = ''; try { t ? localStorage.setItem(o.noteKey, t) : localStorage.removeItem(o.noteKey); } catch(e){} fit(); };
  note.onpaste = e => { e.preventDefault(); doc.execCommand('insertText', false, e.clipboardData.getData('text/plain')); };
  fit();
}

// 흰 종이용 모양 (화면 색 변수 가운데 그래프 색만 가져오고 점검은 더 밝게·장애처리는 더 진하게 해 흑백 인쇄에서도 세 구분의 밝기가 다름, 바탕은 흰색 — 인쇄용은 눈부심 줄임 색을 쓰지 않음)
const _tpCss = () => `
  @font-face{font-family:"Pretendard Variable";src:url(${location.origin}/static/vendor/pretendard/PretendardVariable.woff2) format("woff2-variations");font-weight:45 920}
  @page{size:A4 landscape;margin:0}
  *{box-sizing:border-box;margin:0;padding:0;-webkit-print-color-adjust:exact;print-color-adjust:exact}
  html,body{background:#d9dce1;font-family:"Pretendard Variable",'Malgun Gothic',sans-serif;color:#1f2430;font-size:9.5pt;letter-spacing:-.01em}
  .bar{position:sticky;top:0;z-index:5;display:flex;gap:16px;align-items:center;padding:10px 16px;background:#fff;border-bottom:1px solid #cbd0d8;font-size:13px}
  .bar button{padding:7px 16px;border:0;border-radius:6px;background:var(--blue-600);color:#fff;font-weight:700;font-size:13px;font-family:inherit;cursor:pointer}
  .bar label{display:flex;gap:5px;align-items:center;cursor:pointer;white-space:nowrap}.bar span{color:#5b6270}.bar b{color:var(--red-600)}
  .sheet{width:297mm;height:209.5mm;margin:12px auto;padding:11mm 12mm 7mm;background:#fff;display:flex;flex-direction:column;overflow:hidden;break-after:page;box-shadow:0 2px 10px rgba(15,23,42,.15)}
  .sheet:last-child{break-after:auto}
  main{flex:1;min-height:0;overflow:hidden;display:flex;flex-direction:column}
  header{display:flex;justify-content:space-between;align-items:flex-end;padding-bottom:3mm;margin-bottom:4mm;border-bottom:.6mm solid var(--navy)}
  h1{font-size:19pt;font-weight:800;letter-spacing:-.03em;color:#111623;line-height:1.1}
  header p{font-size:10pt;color:#4a5160;margin-top:1.2mm}.meta{text-align:right}.meta p{font-size:9pt}.meta b{color:#111623}
  h2{font-size:11.5pt;font-weight:800;color:#111623;margin-bottom:2mm}h2 small,h3 small{font-size:8.5pt;font-weight:500;color:#5b6270;margin-left:1mm}
  h3{font-size:9.5pt;font-weight:700;color:#111623;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  footer{display:flex;justify-content:space-between;gap:8mm;padding-top:2.5mm;font-size:7.5pt;color:#5b6270}
  .kpi{display:grid;grid-template-columns:1.25fr 1fr 1fr 1fr 1fr;border:.3mm solid #c3c8d0;margin-bottom:4mm}
  .kpi div{padding:2.6mm 4mm;border-left:.2mm solid #d9dde3}.kpi div:first-child{border-left:0}
  .kpi span{display:block;font-size:9pt;font-weight:600;color:#4a5160}.kpi b{font-size:20pt;font-weight:800;color:#111623;line-height:1.2}.kpi i{font-style:normal;font-size:10pt;font-weight:600;margin-left:.6mm}
  .kpi em{display:block;font-style:normal;font-size:8pt;color:#5b6270}
  .kpi .main{background:var(--navy)}.kpi .main *{color:#fff}
  .split{flex:1;min-height:0;display:flex;gap:5mm;overflow:hidden}
  .team{width:54mm;flex:none;border-right:.2mm solid #d9dde3;padding-right:5mm;display:flex;flex-direction:column;align-items:center;gap:4mm}.team h3{align-self:flex-start;font-size:11.5pt}
  .team .th-leg{width:40mm;font-size:9.5pt}.team .th-leg td{padding:.8mm 0}
  .right{flex:1;min-width:0;display:flex;flex-direction:column}
  .cards{display:grid;gap:0;align-content:start;border-top:.2mm solid #d9dde3;border-left:.2mm solid #d9dde3}
  .card{border-right:.2mm solid #d9dde3;border-bottom:.2mm solid #d9dde3;padding:2mm 2.4mm 2.4mm;min-width:0;break-inside:avoid}
  .cb{display:flex;align-items:center;justify-content:space-between;gap:2mm;margin-top:1.2mm}
  .n1 .cb,.n2 .cb,.n3 .cb{justify-content:center;gap:6mm;padding:9mm 0}
  .n1 .th-leg,.n2 .th-leg,.n3 .th-leg{font-size:9.5pt}
  .len{height:.9mm;margin-top:1.8mm;background:#eceef1}.len i{display:block;height:100%;background:var(--navy)}
  .none,.empty{font-size:8.5pt;color:#5b6270;margin-top:2mm}
  .note{margin-top:3mm;border:.3mm solid #c3c8d0;padding:2.4mm 4mm;min-height:19mm}.note h2{font-size:10pt;margin-bottom:.8mm}
  #tp-note{outline:none;white-space:pre-wrap;font-size:10pt;line-height:1.5;min-height:9mm}#tp-note:empty::before{content:attr(data-ph);color:#8a90a0}
  .th-donut{position:relative;flex:none}.th-donut svg{display:block}.th-donut-c{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center}
  .th-donut-c b{font-weight:800;color:#111623;line-height:1.15}.th-donut-c span{font-size:8.5pt;color:#5b6270}
  .th-leg{border-collapse:collapse;font-size:7.8pt}.th-leg td{padding:.25mm 0;white-space:nowrap}.th-leg i{display:inline-block;width:2mm;height:2mm;border-radius:50%;margin-right:1.1mm}
  .th-leg .n{text-align:right;padding-left:2mm;font-weight:700}.th-leg .zero td{color:#8a90a0;font-weight:500}.th-leg .sep td{border-top:.2mm solid #d9dde3}
  table.when,table.list{width:100%;border-collapse:collapse;table-layout:fixed}
  .when th,.when td{border:.2mm solid #d9dde3;height:5.9mm;text-align:center;font-size:8pt}.when th{background:#f1f3f5;color:#4a5160}.when th.off{color:var(--red-600)}
  .when th:first-child,.when td:first-child{width:28mm;text-align:left;padding:0 2mm;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:600}
  .when td:not(:first-child){font-weight:700}.when td.off{background:#f1f3f5}.when .h1{background:var(--blue-100)}.when .h2{background:var(--blue-200)}.when .h3{background:var(--blue-600);color:#fff}.when .h4{background:var(--navy);color:#fff}
  .when + h2{margin-top:5mm}
  .list th,.list td{border-bottom:.2mm solid #d9dde3;padding:1.1mm 2mm;text-align:left;font-size:8.5pt;overflow-wrap:anywhere}.list th{background:#f1f3f5;color:#4a5160;border-top:.3mm solid #9aa1ad}
  .list .r{width:24mm;text-align:right}.sites .bar-c{width:86mm}.bar-c div{display:flex;align-items:center;gap:1.5mm}.bar-c i{height:2.8mm;background:var(--navy)}
  @media print{html,body{background:#fff}.bar{display:none}.sheet{margin:0;box-shadow:none}.note.blank{display:none}}`;
