// SE Portal 화면 스크립트 — 팀 야간·휴일 지원 (팀장)
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── 엔지니어가 결재 문서 > 야간·휴일 지원에서 [제출]한(또는 다음 달 1일 00시에 자동 제출된) 달 보고서를 본다 (routers/team.py /api/team/nightwork) ──
let _tnwYM = '', _tnwData = null, _tnwEng = '';
function tnwMove(d){
  const [y, m] = (_tnwYM || _ymd(new Date()).slice(0, 7)).split('-').map(Number);
  _tnwYM = _ymd(new Date(y, m - 1 + d, 1)).slice(0, 7); _tnwEng = ''; renderTeamNight();
}
function tnwSetEng(id){ _tnwEng = _tnwEng === id ? '' : id; _tnwDraw(); }
async function renderTeamNight(){
  if(!_tnwYM) _tnwYM = _ymd(new Date()).slice(0, 7);
  const want = _tnwYM;        // 늦게 온 앞 달 응답은 버림
  let d;
  try { d = await _apiSend('GET', `/api/team/nightwork?month=${want}`); }
  catch(e){
    if(want !== _tnwYM) return;
    _tnwData = null;          // 앞 달 내역이 새 달 것처럼 남지 않게
    $('tnw-month').textContent = `${want.slice(0, 4)}년 ${Number(want.slice(5))}월`;
    $('tnw-summary').innerHTML = $('tnw-eng-sub').innerHTML = $('tnw-rows-sub').innerHTML = $('tnw-rows').innerHTML = '';
    $('tnw-engs').innerHTML = `<div class="empty" style="color:var(--red-600)">${esc(e.message)}</div>`;
    return;
  }
  if(want !== _tnwYM) return;
  _tnwData = d;
  _tnwDraw();
}
function _tnwBadge(e){
  if(!e.submitted) return '<span class="badge b-gray">미제출</span>';
  const t = ` <span class="wr-dates">${esc(e.submitted_at.slice(5).replace('-', '/'))}</span>`;
  const b = e.auto ? '<span class="badge b-amber" title="말일까지 제출하지 않아 다음 달 1일 00시에 그때 내용으로 자동 제출">자동 제출</span>'
    : e.late ? '<span class="badge b-amber" title="마감(말일) 뒤에 제출">마감 후 제출</span>' : '<span class="badge b-green">제출</span>';
  const ch = e.changed ? ' <span class="badge b-gray" title="제출한 뒤 엔지니어의 포털 내용이 바뀌었습니다 (이 화면은 제출한 내용)">제출 후 바뀜</span>' : '';
  return b + t + ch;
}
function _tnwDraw(){
  const d = _tnwData; if(!d) return;
  const [y, m] = d.month.split('-'), mm = Number(m), md = x => `${Number(x.slice(5, 7))}/${Number(x.slice(8, 10))}`;
  const dlw = '일월화수목금토'[new Date(d.deadline + 'T00:00').getDay()];
  $('tnw-month').textContent = `${y}년 ${mm}월`;
  const engs = d.engineers, nm = Object.fromEntries(engs.map(e => [e.id, e.name]));
  const rows = _tnwEng ? d.rows.filter(r => r.engineer_id === _tnwEng) : d.rows;
  const hrs = _tnwEng ? (engs.find(e => e.id === _tnwEng) || {}).total_hours || 0 : d.total_hours;
  $('tnw-summary').innerHTML = `<div class="wr-sum-i${d.submitted < engs.length ? ' amber' : ''}"><span>제출</span><b>${d.submitted} / ${engs.length}</b></div>`
    + `<div class="wr-sum-i sm"><span>마감</span><b>${md(d.deadline)} (${dlw})</b></div>`
    + `<div class="wr-sum-i${rows.length ? '' : ' zero'}"><span>지원</span><b>${rows.length}건</b></div>`
    + `<div class="wr-sum-i total"><span>총 지원 시간</span><b>${hrs}시간</b></div>`;
  $('tnw-eng-sub').innerHTML = `${d.submitted}명 제출 · ${engs.length - d.submitted}명 미제출`
    + (d.auto_on ? ` · 말일까지 안 하면 다음 달 1일 00시 자동 제출` : '') + ' · 줄을 누르면 그 엔지니어 내역만 봅니다'
    + (_tnwEng ? ` · <b>${esc(nm[_tnwEng])}</b>만 보는 중 <a href="#" onclick="tnwSetEng('');return false">전체 보기</a>` : '');
  $('tnw-engs').innerHTML = `<div class="svh-table-wrap"><table class="wr-tbl">
    <thead><tr><th style="width:16%">엔지니어</th><th class="tr-cc" style="width:230px">제출</th><th class="c" style="width:70px">지원</th>
      <th class="c" style="width:90px">총 시간</th><th class="c" style="width:90px">시간 미입력</th><th>비고</th><th class="c" style="width:120px">엑셀</th></tr></thead>
    <tbody>${engs.map(e => `<tr class="${e.submitted ? 'clickable' : 'tr-none'}${_tnwEng === e.id ? ' tr-on' : ''}" ${e.submitted ? `onclick="tnwSetEng('${e.id}')"` : ''}>
      <td class="wr-site">${esc(e.name)}${e.position ? ` <span class="wr-dates">${esc(e.position)}</span>` : ''}</td>
      <td class="tr-cc">${_tnwBadge(e)}</td>
      <td class="c">${e.submitted ? `<b>${e.count}</b>` : ''}</td>
      <td class="c">${e.submitted ? `${e.total_hours}시간` : ''}</td>
      <td class="c">${e.submitted && e.no_time ? `<span class="badge b-amber">${e.no_time}건</span>` : ''}</td>
      <td class="wr-pre tr-note">${e.remark ? esc(e.remark).replace(/\n/g, '<br>') : e.submitted ? '<span class="lab-none">-</span>' : ''}</td>
      <td class="c">${e.submitted ? `<button class="btn btn-sm" ${d.has_template ? '' : 'disabled title="양식 파일이 서버에 없습니다"'} onclick="event.stopPropagation(); tnwDownload('${e.id}')">내려받기</button>` : ''}</td></tr>`).join('')}</tbody></table></div>`;
  $('tnw-rows-sub').innerHTML = rows.length ? `${rows.length}건 · 엔지니어가 제출한 내용 (제출 뒤 고친 것은 다시 제출해야 반영)` : '';
  $('tnw-rows').innerHTML = !rows.length ? `<div class="empty">${d.submitted ? `${mm}월에 제출된 야간·휴일 지원 내역이 없습니다` : `${mm}월에 제출한 엔지니어가 없습니다`}</div>`
    : `<div class="svh-table-wrap"><table class="wr-tbl">
    <thead><tr><th class="tr-cc" style="width:96px">지원일시</th><th style="width:14%">고객사</th><th>지원 내용</th><th class="tr-cc" style="width:120px">지원 시간</th>
      <th class="c" style="width:76px">총 시간</th><th class="tr-cc" style="width:120px">지원 엔지니어</th><th class="tr-cc" style="width:90px">담당영업</th><th class="tr-cc" style="width:80px">제출</th></tr></thead>
    <tbody>${rows.map(r => `<tr>
      <td class="tr-cc">${md(r.day)} (${esc(r.weekday)})${r.day_kind ? `<div class="wr-dates">${esc(r.day_kind)}</div>` : ''}</td>
      <td class="wr-site">${esc(r.customer || '-')}<div class="wr-dates">${esc(r.kind)}</div></td>
      <td class="wr-pre">${esc(r.content || r.title).replace(/\n/g, '<br>')}</td>
      <td class="tr-cc">${r.from ? esc(r.from) + ' ~ ' + esc(r.to || '') : ''}</td>
      <td class="c">${r.hours_text ? esc(r.hours_text) : '<span class="badge b-amber">미입력</span>'}</td>
      <td class="tr-cc">${esc(r.workers)}</td><td class="tr-cc">${esc(r.sales || '-')}</td><td class="tr-cc">${esc(r.engineer)}</td></tr>`).join('')}</tbody></table></div>`;
}
function tnwDownload(id){ if(_tnwData) location.href = `/api/team/nightwork/xlsx?month=${_tnwData.month}&eng=${encodeURIComponent(id)}`; }
