// SE Portal 화면 스크립트 — 팀 주간보고서
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── 팀 주간보고서 (팀장, routers/team.py): 엔지니어가 제출한 주간보고서를 일자별로 합쳐 본다 ──
let _trStart = '', _trData = null, _trEng = '';
function trMove(delta){
  if(delta === 0 || !_trStart) _trStart = _ymd(_wrMonday(new Date()));
  else { const [y,m,d] = _trStart.split('-').map(Number); _trStart = _ymd(new Date(y, m-1, d + 7*delta)); }
  _trEng = ''; renderTeamReport();
}
function trSetEng(id){ _trEng = _trEng === id ? '' : id; _trDraw(); }
async function renderTeamReport(){
  if(!_trStart) _trStart = _ymd(_wrMonday(new Date()));
  const want = _trStart;      // 늦게 온 앞 주 응답은 버림 (보이는 주와 팀장 특이사항이 저장되는 주가 달라졌음)
  let d;
  try { d = await _apiSend('GET', `/api/team/weekly?start=${want}`); }
  catch(e){ if(want === _trStart) _trFail(want, e.message); return; }
  if(want !== _trStart) return;
  _trData = d; $('tr-notes').disabled = false; _trDraw();
}
// 조회 실패: 앞 주 내용을 남기지 않고 특이사항 저장·내려받기를 막는다
function _trFail(start, msg){
  _trData = null;
  const wk = _wrWeekNo(start);
  $('tr-range').textContent = `${wk.y}년 ${wk.m}월 ${wk.no}주차`;
  $('tr-today').disabled = start === _ymd(_wrMonday(new Date()));
  $('tr-summary').innerHTML = $('tr-eng-sub').innerHTML = $('tr-engs').innerHTML = $('tr-rows-sub').innerHTML = $('tr-confirmed').innerHTML = $('tr-notes-st').innerHTML = '';
  $('tr-notes').value = ''; $('tr-notes').disabled = $('tr-download').disabled = true;
  $('tr-rows').innerHTML = `<div class="empty" style="color:var(--red-600)">팀 주간보고서를 불러오지 못했습니다 (${esc(msg)})</div>`;
}
function _trDraw(){
  const d = _trData; if(!d) return;
  const fmt = x => `${Number(x.slice(5,7))}/${Number(x.slice(8,10))}`;
  const thisWeek = d.start === _ymd(_wrMonday(new Date())), wk = _wrWeekNo(d.start);
  $('tr-range').innerHTML = `${wk.y}년 ${wk.m}월 ${wk.no}주차 <span class="wr-dates">${fmt(d.start)} (월) ~ ${fmt(d.end)} (일)</span>${thisWeek ? ' <span class="wr-now">이번 주</span>' : ''}`;
  $('tr-today').disabled = thisWeek;
  $('tr-download').disabled = !d.submitted || !d.template_ok;
  $('tr-download').title = !d.template_ok ? '양식 파일(data/report_templates/weekly_report.xlsx)이 없습니다' : d.submitted ? '제출된 보고서를 일자별로 합쳐 양식에 채웁니다' : '이 주에 제출한 엔지니어가 없습니다';
  const COLS = [['F','정기점검'],['G','장애지원'],['H','기술지원'],['I','납품'],['J','원격'],['K','이전'],['L','기타']];
  const engs = d.engineers, nm = Object.fromEntries(engs.map(e => [e.id, e.name]));
  // 한 엔지니어만 볼 때는 합친 줄 대신 그 사람이 제출한 내용(r.by)으로 — 같은 날·사이트를 함께 간 다른 사람 내용이 섞이지 않게
  const rows = _trEng ? d.rows.filter(r => r.engineers.includes(_trEng)).map(r => ({...r, ...(r.by && r.by[_trEng] || {})})) : d.rows;
  const t = _trEng ? Object.fromEntries(COLS.map(([c]) => [c, rows.reduce((a, r) => a + r.counts[c], 0)])) : d.totals;
  const total = Object.values(t).reduce((a, b) => a + b, 0);
  $('tr-summary').innerHTML = `<div class="wr-sum-i${d.submitted < engs.length ? ' amber' : ''}"><span>제출</span><b>${d.submitted} / ${engs.length}</b></div>`
    + COLS.map(([c, name]) => `<div class="wr-sum-i${t[c] ? '' : ' zero'}${c === 'G' && t[c] ? ' red' : ''}"><span>${name}</span><b>${t[c]}</b></div>`).join('')
    + `<div class="wr-sum-i total"><span>합계</span><b>${total}건</b></div>`;
  const n = v => v ? `<b>${v}</b>` : '';
  $('tr-eng-sub').innerHTML = `${d.submitted}명 제출 · ${engs.length - d.submitted}명 미제출 · 줄을 누르면 그 엔지니어가 들어간 지원 내역만 봅니다`
    + (_trEng ? ` · <b>${esc(nm[_trEng])}</b>만 보는 중 <a href="#" onclick="trSetEng('');return false">전체 보기</a>` : '');
  $('tr-engs').innerHTML = `<div class="svh-table-wrap"><table class="wr-tbl">
    <thead><tr><th style="width:16%">엔지니어</th><th class="tr-cc" style="width:150px">제출</th>${COLS.map(([, name]) => `<th class="c">${name.length === 4 ? name.slice(0,2) + '<br>' + name.slice(2) : name}</th>`).join('')}
      <th class="c">합계</th><th style="width:40%">특이사항</th></tr></thead>
    <tbody>${engs.map(e => `<tr class="${e.submitted ? 'clickable' : 'tr-none'}${_trEng === e.id ? ' tr-on' : ''}" ${e.submitted ? `onclick="trSetEng('${e.id}')"` : ''}>
      <td class="wr-site">${esc(e.name)}${e.position ? ` <span class="wr-dates">${esc(e.position)}</span>` : ''}</td>
      <td class="tr-cc">${e.submitted ? `<span class="badge b-green">제출</span> <span class="wr-dates">${esc(e.submitted_at.slice(5).replace('-', '/'))}</span>` : '<span class="badge b-gray">미제출</span>'}</td>
      ${COLS.map(([c]) => `<td class="c${e.totals[c] ? ' on' : ''}">${e.submitted ? n(e.totals[c]) : ''}</td>`).join('')}
      <td class="c">${e.submitted ? `<b>${e.total}</b>` : ''}</td>
      <td class="wr-pre tr-note">${e.notes ? esc(e.notes).replace(/\n/g, '<br>') : e.submitted ? '<span class="lab-none">-</span>' : ''}</td></tr>`).join('')}</tbody></table></div>`;
  $('tr-rows-sub').innerHTML = (rows.length ? `${rows.length}줄${!_trEng && rows.length > 9 ? ' · 양식 9줄을 넘는 만큼 엑셀에 행이 추가됩니다' : ''}` : '')
    + (_trEng ? ` · <b>${esc(nm[_trEng])}</b>이 제출한 내용만 (엑셀은 팀 전체) <a href="#" onclick="trSetEng('');return false">전체 보기</a>` : '');
  $('tr-rows').innerHTML = !rows.length ? `<div class="empty">${d.submitted ? '제출된 지원 내역이 없습니다' : '이 주에 제출한 엔지니어가 없습니다'}</div>`
    : `<div class="svh-table-wrap"><table class="wr-tbl">
    <thead><tr><th style="width:14%">고객사</th><th class="tr-cc" style="width:92px">지원일자</th><th style="min-width:220px">지원요약</th><th style="width:150px">교체파트</th>
      ${COLS.map(([, name]) => `<th class="c">${name.length === 4 ? name.slice(0,2) + '<br>' + name.slice(2) : name}</th>`).join('')}
      <th class="tr-cc" style="width:96px">지원<br>엔지니어</th><th style="width:20%">비고</th></tr></thead>
    <tbody>${rows.map(r => `<tr>
      <td class="wr-site">${esc(r.site)}</td><td class="wr-date tr-cc">${_wrDay(r, fmt)}</td>
      <td class="wr-pre">${r.summary.map(x => '- ' + esc(x)).join('<br>')}</td>
      <td class="wr-pre wr-parts">${(r.parts || []).map(esc).join('<br>')}</td>
      ${COLS.map(([c]) => `<td class="c${r.counts[c] ? ' on' : ''}">${n(r.counts[c])}</td>`).join('')}
      <td class="tr-cc">${esc(r.workers)}</td><td class="wr-pre">${esc(r.remark).replace(/\n/g, '<br>')}</td></tr>`).join('')}</tbody>
    <tfoot><tr><td colspan="4">합계</td>${COLS.map(([c]) => `<td class="c">${t[c] || ''}</td>`).join('')}<td colspan="2">총 ${total}건</td></tr></tfoot>
  </table></div>`;
  const txt = (v, empty) => v ? esc(v).replace(/\n/g, '<br>') : `<span class="lab-none">${empty}</span>`;
  if(document.activeElement !== $('tr-notes')) $('tr-notes').value = d.notes || '';   // 팀장이 직접 쓰는 특이사항
  $('tr-notes-st').textContent = d.notes_by ? `마지막 저장: ${d.notes_by}` : '';
  // 확정사항도 고른 엔지니어 것만 (줄 끝 '— 이름, 이름')
  const conf = !_trEng ? d.confirmed : (d.confirmed || '').split('\n')
    .filter(l => (l.split(' — ').pop() || '').split(', ').includes(nm[_trEng])).join('\n');
  $('tr-confirmed').innerHTML = txt(conf, _trEng ? `${esc(nm[_trEng])}의 확정사항이 없습니다` : '제출된 확정사항이 없습니다');
}
// 팀 특이사항: 입력을 멈추면 0.6초 뒤 서버에 저장 (주마다, 비우면 지움)
let _trNotesT = 0;
function trSaveNotes(){
  if(!_trData) return;
  const start = _trData.start, text = $('tr-notes').value;      // 저장하는 주 = 화면에 그려진 주
  _trData.notes = text;
  $('tr-notes-st').textContent = '저장 중…';
  clearTimeout(_trNotesT);
  _trNotesT = setTimeout(() => _apiSend('PUT', '/api/team/weekly/notes', {start, text})
    .then(() => { $('tr-notes-st').textContent = text.trim() ? '저장됨' : ''; })
    .catch(e => { $('tr-notes-st').textContent = ''; toast('특이사항 저장 실패: ' + e.message); }), 600);
}
async function downloadTeamReport(){
  if(!_trData) return;
  const btn = $('tr-download'); btn.disabled = true;
  try {
    const r = await fetch(`/api/team/weekly/xlsx?start=${_trData.start}`);
    if(!r.ok){ let m = `HTTP ${r.status}`; try { m = (await r.json()).detail || m; } catch(e){} throw new Error(m); }
    const blob = await r.blob(), m = (r.headers.get('Content-Disposition') || '').match(/filename\*=UTF-8''([^;]+)/);
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob);
    a.download = m ? decodeURIComponent(m[1]) : '서비스지원본부_팀_주간보고.xlsx';
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    toast('팀 주간보고서를 내려받았습니다');
  } catch(e){ toast('생성 실패: ' + e.message); }
  finally { btn.disabled = !_trData || !_trData.submitted || !_trData.template_ok; }
}

