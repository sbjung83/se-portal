// SE Portal 화면 스크립트 — 주간보고서
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── 주간보고서 ─────────────────────────────
let _wrStart = '', _wrData = null;
function _wrMonday(d){ const x = new Date(d.getFullYear(), d.getMonth(), d.getDate()); x.setDate(x.getDate() - ((x.getDay() + 6) % 7)); return x; }
function wrMove(delta){
  if(delta === 0 || !_wrStart) _wrStart = _ymd(_wrMonday(new Date()));
  else { const [y,m,d] = _wrStart.split('-').map(Number); _wrStart = _ymd(new Date(y, m-1, d + 7*delta)); }
  renderWeeklyReport();
}
// 비고는 자동으로 채우지 않고 직접 입력 → 입력을 멈추면(0.6초) 서버에 저장 (weekly_remarks, 비우면 지움)
const _wrRemarkT = {};
function _wrRemark(r){ return r.remark || ''; }
function _wrRemarkPut(start, key, text){
  return _apiSend('PUT', `/api/engineers/${ENG_ID}/reports/weekly/remark`, {start, key, text})
    // 표를 그리기 전(_wrRemarkMigrate)에도 불리므로 표시 칸이 없을 수 있다 — 없을 때 null 오류로 화면이 안 그려졌음
    .then(() => { const st = $('wr-remark-st'); if(st) st.textContent = '저장됨'; })
    .catch(e => { const st = $('wr-remark-st'); if(st) st.textContent = ''; toast('비고 저장 실패: ' + e.message); });
}
function wrSaveRemark(el){
  if(!_wrData) return;
  const key = el.dataset.key, start = _wrData.start, text = el.value;      // 저장하는 주 = 화면에 그려진 주 (_wrStart 는 넘기는 중이면 이미 다음 주)
  const r = _wrData.rows.find(x => x.key === key); if(r) r.remark = text;
  $('wr-remark-st').textContent = '저장 중…';
  clearTimeout(_wrRemarkT[key]);
  _wrRemarkT[key] = setTimeout(() => _wrRemarkPut(start, key, text), 600);
}
// 지원 내역(지원요약·교체파트·지원엔지니어)도 직접 고칠 수 있다 → 0.6초 뒤 서버에 저장 (weekly_row_edits).
// 자동 내용과 같아지면(또는 ↺) 저장한 것을 지워 다시 자동 내용을 따른다.
const _wrEditT = {};
const _wrNorm = (field, text) => field === 'workers' ? String(text || '').split(/\s+/).filter(Boolean).join(' ')
  : String(text || '').split('\n').map(l => { l = l.trim(); return field === 'summary' ? l.replace(/^[-•·]+/, '').trim() : l; }).filter(Boolean).join('\n');
function _wrEditText(r, field){      // 칸에 보여 줄 글: 지원요약은 '- ' 줄, 파트는 줄, 작업자는 한 줄
  const v = r[field];
  return field === 'summary' ? (v || []).map(x => '- ' + x).join('\n') : field === 'parts' ? (v || []).join('\n') : (v || '');
}
function _wrEditVal(el){             // 저장할 값: 자동 내용과 같으면 null(= 자동 내용으로)
  const r = _wrData && _wrData.rows.find(x => x.key === el.dataset.key), f = el.dataset.field;
  if(!r) return null;
  const auto = _wrNorm(f, _wrEditText(r.auto, f)), cur = _wrNorm(f, el.value);
  return cur === auto ? null : el.value;
}
function wrSaveEdit(el){
  if(!_wrData) return;
  const key = el.dataset.key, field = el.dataset.field, start = _wrData.start, text = _wrEditVal(el);
  const r = _wrData.rows.find(x => x.key === key);
  if(r){ r.edited = (r.edited || []).filter(f => f !== field).concat(text === null ? [] : [field]); }
  el.closest('td').classList.toggle('wr-ed-on', text !== null);
  $('wr-remark-st').textContent = '저장 중…';
  clearTimeout(_wrEditT[key + field]);
  _wrEditT[key + field] = setTimeout(() => _apiSend('PUT', `/api/engineers/${ENG_ID}/reports/weekly/edit`, {start, key, field, text})
    .then(() => { $('wr-remark-st').textContent = '저장됨'; })
    .catch(e => { $('wr-remark-st').textContent = ''; toast('저장 실패: ' + e.message); }), 600);
}
function wrEditReset(btn){
  const el = btn.closest('td').querySelector('.wr-edit-in'), r = _wrData && _wrData.rows.find(x => x.key === el.dataset.key);
  if(!r) return;
  el.value = _wrEditText(r.auto, el.dataset.field); wrGrow(el); wrSaveEdit(el);
}
function _wrEditCell(r, field, ph){
  const on = (r.edited || []).includes(field);
  return `<textarea class="wr-remark-in wr-edit-in" data-key="${esc(r.key)}" data-field="${field}" rows="1" placeholder="${ph}"
      oninput="wrSaveEdit(this); wrGrow(this)">${esc(_wrEditText(r, field))}</textarea>
    <button class="wr-edit-reset" title="직접 고친 내용을 지우고 자동 내용으로 되돌립니다" onclick="wrEditReset(this)">↺ 되돌리기</button>`;
}
// 예전에 이 브라우저(localStorage)에만 저장해 둔 비고는 처음 열 때 서버로 옮긴다
async function _wrRemarkMigrate(d){
  let all; try { all = JSON.parse(localStorage.getItem('wrRemarks') || '{}'); } catch(e){ return; }
  const m = all[d.start]; if(!m) return;
  const todo = d.rows.filter(r => !r.remark && (m[r.key] || '').trim());
  for(const r of todo){ r.remark = m[r.key]; await _wrRemarkPut(d.start, r.key, m[r.key]); }
  delete all[d.start];
  try { Object.keys(all).length ? localStorage.setItem('wrRemarks', JSON.stringify(all)) : localStorage.removeItem('wrRemarks'); } catch(e){}
  return todo.length;
}
// 특이사항(직접 입력, 자동 내용 = 빈칸)·확정사항을 고쳐 쓰면 주별로 기억 (자동 내용과 같아지면 지움)
// '수정됨' 배지(wr-*-ed)는 자동 내용이 있는 확정사항에만 있다
function _wrEdMark(which, on){ const b = $(`wr-${which}-ed`); if(b) b.classList.toggle('on', on); }
// 엔지니어마다 따로('wrTexts:<엔지니어 id>') — 예전에는 하나라 같은 브라우저에서 다른 계정으로 로그인하면 앞 사람 글이 보이고 제출됐음.
// 예전 'wrTexts' 는 이 브라우저에서 처음 여는 계정의 것으로 한 번만 옮긴다
const _wrTextKey = () => `wrTexts:${ENG_ID}`;
function _wrTextStore(){
  try {
    const old = localStorage.getItem('wrTexts');
    if(old !== null){ if(localStorage.getItem(_wrTextKey()) === null) localStorage.setItem(_wrTextKey(), old); localStorage.removeItem('wrTexts'); }
    return JSON.parse(localStorage.getItem(_wrTextKey()) || '{}');
  } catch(e){ return {}; }
}
function _wrText(which, start){ const m = _wrTextStore()[start] || {}; return which in m ? m[which] : null; }
function wrSaveText(which){
  if(!_wrData) return;
  const el = $('wr-' + which), start = _wrData.start, all = _wrTextStore(), cur = all[start] = all[start] || {};
  if(el.value === _wrData[which]) delete cur[which]; else cur[which] = el.value;
  if(!Object.keys(cur).length) delete all[start];
  const out = {}; Object.keys(all).sort().slice(-12).forEach(k => out[k] = all[k]);
  try { localStorage.setItem(_wrTextKey(), JSON.stringify(out)); } catch(e){}
  _wrEdMark(which, which in cur);
}
// 주차: 월요일 기준 — 그 주 월요일이 든 달의 n번째 월요일 = n주차
function _wrWeekNo(start){ const [y, m, d] = start.split('-').map(Number); return {y, m, no: Math.ceil(d / 7)}; }
// '2026년 11월 3주차'를 누르면 여는 주차 고르기 창 (해 ◀ ▶ / 12개월 / 그 달 주차 목록 + 건수)
let _wrPickY = 0, _wrPickM = 0, _wrPickSeq = 0;
function wrPickToggle(){
  const p = $('wr-pick');
  if(!p.hidden){ p.hidden = true; return; }
  const wk = _wrWeekNo(_wrStart || _ymd(_wrMonday(new Date())));
  _wrPickY = wk.y; _wrPickM = wk.m; p.hidden = false; wrPickDraw();
}
function wrPickYear(delta){ _wrPickY += delta; wrPickDraw(); }
function wrPickMonth(m){ _wrPickM = m; wrPickDraw(); }
function wrPickGo(start){ $('wr-pick').hidden = true; _wrStart = start; renderWeeklyReport(); }
async function wrPickDraw(){
  const now = new Date(), nowY = now.getFullYear(), nowM = now.getMonth() + 1, thisMon = _ymd(_wrMonday(now));
  const cur = _wrStart ? _wrWeekNo(_wrStart) : null;
  $('wr-pick').innerHTML = `
    <div class="wr-pick-y"><button class="btn btn-sm" onclick="wrPickYear(-1)">◀</button><b>${_wrPickY}년</b><button class="btn btn-sm" onclick="wrPickYear(1)">▶</button></div>
    <div class="wr-pick-m">${Array.from({length: 12}, (_, i) => i + 1).map(m =>
      `<button class="${m === _wrPickM ? 'on' : ''}${_wrPickY === nowY && m === nowM ? ' cur' : ''}" onclick="wrPickMonth(${m})">${m}월</button>`).join('')}</div>
    <div class="wr-pick-w" id="wr-pick-w"><div class="wr-pick-load">불러오는 중…</div></div>`;
  const seq = ++_wrPickSeq, ym = `${_wrPickY}-${String(_wrPickM).padStart(2, '0')}`;
  let weeks;
  try { weeks = await _apiSend('GET', `/api/engineers/${ENG_ID}/reports/weekly/weeks?month=${ym}`); }
  catch(e){ if(seq === _wrPickSeq) $('wr-pick-w').innerHTML = `<div class="wr-pick-load" style="color:var(--red-600)">${esc(e.message)}</div>`; return; }
  if(seq !== _wrPickSeq) return;      // 그 사이 다른 달을 눌렀으면 버림
  const fmt = x => `${Number(x.slice(5,7))}/${Number(x.slice(8,10))}`, texts = _wrTextStore();
  $('wr-pick-w').innerHTML = weeks.map(w => `
    <button class="${w.start === _wrStart ? 'on' : ''}${w.total ? '' : ' zero'}" onclick="wrPickGo('${w.start}')">
      <span class="n">${_wrPickM}월 ${w.no}주차</span><span class="d">${fmt(w.start)} ~ ${fmt(w.end)}</span>
      ${w.start === thisMon ? '<span class="wr-now">이번 주</span>' : ''}${texts[w.start] ? '<span class="ed" title="특이사항을 쓰거나 확정사항을 직접 고친 주">✎</span>' : ''}
      <span class="c">${w.total ? w.total + '건' : '-'}</span></button>`).join('');
}
document.addEventListener('click', e => {
  const w = $('wr-pick-wrap'); if(w && !$('wr-pick').hidden && !w.contains(e.target)) $('wr-pick').hidden = true;
});
function wrGrow(el){ el.style.height = 'auto'; el.style.height = Math.max(34, el.scrollHeight + 2) + 'px'; }
// 조회 실패: 앞 주 내용을 남기지 않고 저장·제출·내려받기를 막는다 (남기면 앞 주 특이·확정사항이 이 주 것으로 제출됐음)
function _wrFail(start, msg){
  _wrData = null;
  const wk = _wrWeekNo(start);
  $('wr-range').innerHTML = `${wk.y}년 ${wk.m}월 ${wk.no}주차<span class="wr-caret">▾</span>`;
  $('wr-today').disabled = start === _ymd(_wrMonday(new Date()));
  $('wr-summary').innerHTML = $('wr-pending').innerHTML = $('wr-rows-sub').innerHTML = $('wr-sub-st').innerHTML = '';
  ['notes', 'confirmed'].forEach(w => { $('wr-' + w).value = ''; $('wr-' + w).disabled = true; _wrEdMark(w, false); });
  $('wr-submit').disabled = $('wr-download').disabled = true;
  $('wr-rows').innerHTML = `<div class="empty" style="color:var(--red-600)">주간보고서를 불러오지 못했습니다 (${esc(msg)})</div>`;
}
async function renderWeeklyReport(){
  if(!_wrStart) _wrStart = _ymd(_wrMonday(new Date()));
  const el = $('wr-rows');
  const want = _wrStart;      // 주를 빠르게 넘기면 늦게 온 앞 주 응답이 화면을 덮어, 보이는 주와 저장·제출되는 주(_wrStart)가 달라졌음
  let d;
  try { d = await _apiSend('GET', `/api/engineers/${ENG_ID}/reports/weekly?start=${want}`); }
  catch(e){ if(want === _wrStart) _wrFail(want, e.message); return; }
  if(want !== _wrStart) return;      // 그사이 다른 주를 골랐음 → 이 응답은 버림
  await _wrRemarkMigrate(d);
  if(want !== _wrStart) return;
  _wrData = d;
  ['wr-notes', 'wr-confirmed'].forEach(i => { $(i).disabled = false; }); $('wr-submit').disabled = false;
  const fmt = x => `${Number(x.slice(5,7))}/${Number(x.slice(8,10))}`;
  const thisWeek = d.start === _ymd(_wrMonday(new Date()));
  const wk = _wrWeekNo(d.start);
  $('wr-range').innerHTML = `${wk.y}년 ${wk.m}월 ${wk.no}주차 <span class="wr-dates">${fmt(d.start)} (월) ~ ${fmt(d.end)} (일)</span>${thisWeek ? ' <span class="wr-now">이번 주</span>' : ''}<span class="wr-caret">▾</span>`;
  $('wr-today').disabled = thisWeek;
  ['notes', 'confirmed'].forEach(w => {
    const saved = _wrText(w, d.start);
    $('wr-' + w).value = saved === null ? d[w] : saved;
    _wrEdMark(w, saved !== null);
  });
  _wrSubLoad();
  $('wr-download').disabled = !d.template_ok;
  $('wr-download').title = d.template_ok ? '' : '양식 파일(data/report_templates/weekly_report.xlsx)이 없습니다';

  const t = d.totals, COLS = [['F','정기점검'],['G','장애지원'],['H','기술지원'],['I','납품'],['J','원격'],['K','이전'],['L','기타']];
  $('wr-summary').innerHTML = COLS.map(([c, name]) =>
      `<div class="wr-sum-i${t[c] ? '' : ' zero'}${c === 'G' && t[c] ? ' red' : ''}"><span>${name}</span><b>${t[c]}</b></div>`).join('')
    + `<div class="wr-sum-i total"><span>합계</span><b>${d.total}건</b></div>`;
  $('wr-rows-sub').innerHTML = d.rows.length ? `${d.rows.length}줄${d.rows.length > 9 ? ' · 양식 9줄을 넘는 만큼 엑셀에 행이 추가됩니다' : ''} · 지원요약·교체파트·지원엔지니어·비고는 눌러서 직접 고칠 수 있습니다(자동 저장) <span id="wr-remark-st" class="wr-dates" style="margin-left:4px"></span>` : '<span id="wr-remark-st"></span>';

  const pend = d.pending || [];
  $('wr-pending').innerHTML = !pend.length ? '' : `<div class="wr-pend">
    <div class="wr-pend-head">아직 '완료'가 아니라 보고서에서 빠진 일정 ${pend.length}건</div>
    <table><tbody>${pend.map(x => `<tr>
      <td class="k">${esc(x.kind)}</td><td class="d">${fmt(x.date)} (${x.weekday})</td>
      <td class="s">${esc(x.site || '-')}</td><td>${esc(x.title)}</td>
      <td class="b"><button class="btn btn-sm" onclick="wrComplete('${x.kind}','${x.id}')">완료 처리</button></td>
    </tr>`).join('')}</tbody></table></div>`;

  const rev = d.review || [];
  if(rev.length) $('wr-pending').insertAdjacentHTML('beforeend', `<div class="wr-pend">
    <div class="wr-pend-head">구글 캘린더에서 가져와 아직 내용을 확인하지 않은 일정 ${rev.length}건 — 확인·수정해 저장하면 그 제목이 지원요약에 들어갑니다</div>
    <table><tbody>${rev.map(x => `<tr>
      <td class="k">${esc(x.kind)}</td><td class="d">${fmt(x.date)}</td>
      <td class="s">${esc(x.site || '-')}</td><td>${esc(x.title)}</td>
      <td class="b"><button class="btn btn-sm" onclick="openEntry('${x.id}')">내용 확인</button></td>
    </tr>`).join('')}</tbody></table></div>`);

  if(!d.rows.length){
    el.innerHTML = `<div class="empty">이 주에 집계된 지원 내역이 없습니다${pend.length ? ' — 위의 일정을 완료 처리하면 여기에 들어옵니다' : ''}</div>`;
    return;
  }
  const n = v => v ? `<b>${v}</b>` : '';
  el.innerHTML = `<div class="svh-table-wrap"><table class="wr-tbl">
    <thead><tr><th style="width:14%">고객사</th><th class="tr-cc" style="width:92px">지원일자</th><th style="min-width:220px">지원요약</th><th style="width:150px">교체파트</th>
      ${COLS.map(([c, name]) => `<th class="c">${name.length === 4 ? name.slice(0,2) + '<br>' + name.slice(2) : name}</th>`).join('')}
      <th class="tr-cc" style="width:76px;min-width:76px">지원<br>엔지니어</th><th style="width:22%">비고</th></tr></thead>
    <tbody>${d.rows.map(r => `<tr${r.review ? ' class="wr-review-row"' : ''}>
      <td class="wr-site">${esc(r.site)}</td>
      <td class="wr-date tr-cc">${_wrDay(r, fmt)}${r.planned ? '<br><span class="badge b-amber" title="아직 완료 처리하지 않은 주말 일정입니다. 엑셀에는 그대로 들어갑니다">완료 전</span>' : ''}</td>
      <td class="wr-ed${r.review ? ' wr-sum-cell' : ''}${(r.edited || []).includes('summary') ? ' wr-ed-on' : ''}">${_wrEditCell(r, 'summary', '지원요약')}${r.review ? '<div><span class="badge b-review" style="margin:4px 0 0" title="구글 캘린더에서 가져와 아직 확인하지 않은 일정이 들어 있습니다">내용 확인 필요</span></div>' : ''}</td>
      <td class="wr-ed wr-parts${(r.edited || []).includes('parts') ? ' wr-ed-on' : ''}">${_wrEditCell(r, 'parts', '')}</td>
      ${COLS.map(([c]) => `<td class="c${r.counts[c] ? ' on' : ''}">${n(r.counts[c])}</td>`).join('')}
      <td class="wr-ed wr-wk${(r.edited || []).includes('workers') ? ' wr-ed-on' : ''}">${_wrEditCell(r, 'workers', '작업자')}</td>
      <td class="wr-remark"><textarea class="wr-remark-in" data-key="${esc(r.key)}" rows="1" placeholder="직접 입력" oninput="wrSaveRemark(this); wrGrow(this)">${esc(_wrRemark(r))}</textarea></td>
    </tr>`).join('')}</tbody>
    <tfoot><tr><td colspan="4">합계</td>${COLS.map(([c]) => `<td class="c">${t[c] || ''}</td>`).join('')}<td colspan="2">총 ${d.total}건</td></tr></tfoot>
  </table></div>`;
  el.querySelectorAll('.wr-remark-in').forEach(wrGrow);
}
async function wrComplete(kind, id){
  try { await _apiSend('PATCH', `/api/engineers/${ENG_ID}/${kind === '점검' ? 'schedules' : 'workplans'}/${id}`, {status: '완료'}); }
  catch(e){ toast('변경 실패: ' + e.message); return; }
  toast(`${kind} 완료 처리됨 — 보고서에 반영했습니다`);
  renderWeeklyReport();
}
function wrReset(which){
  if(!_wrData) return;
  $('wr-' + which).value = _wrData[which];
  wrSaveText(which);
}
// 화면의 지금 내용 (엑셀 다운로드·제출 공통)
const _wrBody = () => {
  const edits = {};
  document.querySelectorAll('#wr-rows .wr-edit-in').forEach(t => { (edits[t.dataset.key] = edits[t.dataset.key] || {})[t.dataset.field] = _wrEditVal(t); });
  return { start: _wrData.start, notes: $('wr-notes').value, confirmed: $('wr-confirmed').value, edits,
    remarks: Object.fromEntries([...document.querySelectorAll('#wr-rows .wr-remark-in:not(.wr-edit-in)')].map(t => [t.dataset.key, t.value])) };
};
// 제출 상태: 미제출 / 제출함(시각) / 제출 뒤 포털 내용이 바뀜 → 다시 제출
function _wrSubShow(st){
  const el = $('wr-sub-st'), btn = $('wr-submit');
  if(!st || !st.submitted){ el.innerHTML = '<span class="badge b-gray" title="팀장에게 아직 제출하지 않았습니다">미제출</span>'; btn.textContent = '제출'; return; }
  const t = st.submitted_at.slice(5).replace('-', '/');
  el.innerHTML = st.changed
    ? `<span class="badge b-amber" title="제출한 뒤 일정·제목 등 포털 내용이 바뀌었습니다. 다시 제출하면 팀장 화면에 반영됩니다">제출 후 바뀜</span> <span class="wr-dates">${t} 제출</span>`
    : `<span class="badge b-green">제출함</span> <span class="wr-dates">${t}</span>`;
  btn.textContent = '다시 제출';
}
async function _wrSubLoad(){
  const start = _wrStart;
  try { const st = await _apiSend('GET', `/api/engineers/${ENG_ID}/reports/weekly/submission?start=${start}`); if(start === _wrStart) _wrSubShow(st); }
  catch(e){ $('wr-sub-st').textContent = ''; }
}
async function submitWeeklyReport(){
  if(!_wrData) return;
  if(!_wrData.rows.length && !confirm('이 주에 집계된 지원 내역이 없습니다. 그래도 제출할까요?')) return;
  const btn = $('wr-submit'), body = _wrBody(); btn.disabled = true;
  try {
    const st = await _apiSend('POST', `/api/engineers/${ENG_ID}/reports/weekly/submit`, body);
    if(_wrData && _wrData.start === body.start) _wrSubShow(st);      // 기다리는 동안 다른 주로 넘겼으면 그 주 상태를 덮지 않음
    toast('주간보고서를 제출했습니다');
  }
  catch(e){ toast('제출 실패: ' + e.message); }
  finally { btn.disabled = !_wrData; }
}
async function downloadWeeklyReport(){
  if(!_wrData) return;
  const btn = $('wr-download');
  btn.disabled = true; const label = btn.textContent; btn.textContent = '생성 중...';
  try {
    const r = await fetch(`/api/engineers/${ENG_ID}/reports/weekly/xlsx`, {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify(_wrBody()) });
    if(!r.ok){ let m = `HTTP ${r.status}`; try { m = (await r.json()).detail || m; } catch(e){} throw new Error(m); }
    const blob = await r.blob();
    const cd = r.headers.get('Content-Disposition') || '';
    const m = cd.match(/filename\*=UTF-8''([^;]+)/);
    const name = m ? decodeURIComponent(m[1]) : `서비스지원본부_${ENG_NAME}_주간보고-${_ymd(new Date()).slice(2).replace(/-/g,"")}.xlsx`;
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    toast('주간보고서를 내려받았습니다');
  } catch(e) {
    console.error('주간보고서 생성 실패:', e);
    toast('생성 실패: ' + e.message);
  } finally {
    btn.disabled = !_wrData || !_wrData.template_ok; btn.textContent = label;
  }
}

