// SE Portal 화면 스크립트 — 사내 테스트서버
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── 사내 테스트서버 (routers/lab.py) ─────────────────────────
let _labItems = [];
const _labPw = {};
async function renderLab(){
  const el = $('lab-content');
  try { _labItems = await _apiSend('GET', `/api/engineers/${ENG_ID}/lab`); }
  catch(e){ el.innerHTML = `<div class="empty" style="color:#dc2626">${esc(e.message)}</div>`; return; }
  drawLab();
  if(typeof _labTab !== 'undefined' && (_labTab === 'vms' || _labTab === 'aix')) tvLoad();   // 테스트 VM 탭을 보고 있었으면 (26-testvm.js)
  labLoadStatus();
}
// 접속 가능 표시: SSH·RDP 버튼 앞 점 — 초록 = 포트 열림, 빨강 = 응답 없음(꺼져 있거나 막힘). 서버가 1분 동안 결과를 재사용
let _labStat = {}, _labStatAt = '';
async function labLoadStatus(fresh){
  try {
    const r = await _apiSend('GET', `/api/engineers/${ENG_ID}/lab/status${fresh ? '?fresh=1' : ''}`);
    _labStat = r.conns || {}; _labStatAt = r.checked_at || '';
  } catch(e){ return; }
  labApplyStatus();
}
function labApplyStatus(){
  document.querySelectorAll('#page-lab .lab-go[data-conn]').forEach(b => {
    const st = _labStat[b.dataset.conn];
    b.classList.toggle('st-on', st === true);
    b.classList.toggle('st-off', st === false);
    if(!b.dataset.tip) b.dataset.tip = b.title;
    b.title = b.dataset.tip + (st === true ? ` — 포트 열림 (${_labStatAt} 확인)` : st === false ? ` — 응답 없음: 꺼져 있거나 포트가 막혀 있습니다 (${_labStatAt} 확인)` : '');
  });
}
function _labHit(s, q){
  if(!q) return true;
  const hay = [s.group_name, s.name, s.os, s.address, s.memo, ...s.accounts.map(a => a.label + ' ' + a.username),
               ...s.conns.map(c => c.kind + ' ' + c.label + ' ' + c.host)].join(' ').toLowerCase();
  return q.split(/\s+/).every(w => hay.includes(w));
}
// 테스트 VM 이 만든 줄(s.testvm)은 접속용으로만 받아 두고 서버 목록에는 그리지 않는다 — 테스트 VM 탭에서 접속·관리
function _labOwn(){ return _labItems.filter(s => !s.testvm); }
function drawLab(){
  const el = $('lab-content');
  const q = $('lab-q').value.trim().toLowerCase();
  const own = _labOwn();
  const items = own.filter(s => _labHit(s, q));
  const groups = [];
  items.forEach(s => {
    const g = s.group_name || '미분류';
    let grp = groups.find(x => x.name === g);
    if(!grp){ grp = {name: g, rows: []}; groups.push(grp); }
    grp.rows.push(s);
  });
  if(typeof _labTab === 'undefined' || _labTab === 'servers') $('lab-summary').textContent = own.length ? `서버 ${own.length}대 · 계정 ${own.reduce((n, s) => n + s.accounts.length, 0)}개` : '';
  $('lab-groups').innerHTML = [...new Set(own.map(s => s.group_name).filter(Boolean))].map(g => `<option value="${esc(g)}">`).join('');
  // 접속 기록은 서버가 0대여도 보임 — 테스트 VM 만 쓰는 사람도 접속·작업 기록을 봐야 함(테스트 VM 줄은 _labOwn 에서 빠짐)
  const logs = `<details class="lab-logs" id="lab-logs" ontoggle="if(this.open) labLoadLogs()">
      <summary>접속·비밀번호 보기 기록 <span id="lab-logs-span">최근 100건</span></summary><div id="lab-logs-body"></div>
    </details>`;
  if(!items.length){
    el.innerHTML = `<div class="empty">${own.length ? '검색 결과가 없습니다' : '등록된 서버가 없습니다. [+ 서버 추가]로 내 테스트 서버를 등록해주세요 (여기 등록한 정보는 본인에게만 보입니다)'}</div>` + logs;
    return;
  }
  const acc = a => `<div class="lab-acc">
      ${a.label ? `<span class="lab-acc-label">${esc(a.label)}</span>` : ''}
      <span class="lab-copy mono" title="눌러서 복사" onclick="labCopy(this)">${esc(a.username || '-')}</span>
      ${a.has_password ? `<span class="pw-cell" id="lpw-${a.id}">••••••</span>
        <button class="btn btn-sm pw-btn" onclick="labTogglePw('${a.id}')" id="lpwb-${a.id}">보기</button>
        <button class="btn btn-sm pw-btn" onclick="labCopyPw('${a.id}')">복사</button>` : ''}
    </div>`;
  const addr = t => t.split('\n').filter(x => x.trim()).map(l => {
    const m = l.match(/^(.*?[:：]\s+)(\S.*)$/);          // "설명 : 값" 형태면 값만 복사 대상
    return `<div>${m ? `<span class="lab-addr-k">${esc(m[1])}</span>` : ''}<span class="lab-copy mono" title="눌러서 복사" onclick="labCopy(this)">${esc(m ? m[2] : l.trim())}</span></div>`;
  }).join('') || '<span class="lab-none">-</span>';
  const go = (s, c) => {
    const tip = esc(c.kind === '웹' ? c.host : `${c.host}:${c.port || (c.kind === 'RDP' ? 3389 : 22)}`);
    const text = esc(c.kind) + (c.label ? ` <span>${esc(c.label)}</span>` : '');
    if(c.kind === '웹') return `<a class="lab-go web" href="${esc(c.host)}" target="_blank" rel="noopener noreferrer" title="${tip} 새 탭으로 열기">${text}</a>`;
    return `<button class="lab-go ${c.kind === 'RDP' ? 'rdp' : 'ssh'}" data-conn="${c.id}" title="${tip} 접속" onclick="labConnect('${s.id}','${c.id}')"><i class="lab-dot"></i>${text}</button>`;
  };
  el.innerHTML = `<table class="lab-tbl">
    <colgroup><col style="width:12%"><col style="width:11%"><col style="width:14%"><col style="width:15%"><col><col style="width:13%"><col style="width:84px"></colgroup>
    <thead><tr><th>이름</th><th>OS / 버전</th><th>주소</th><th>접속</th><th>계정 / 비밀번호</th><th>메모</th><th class="act-h">관리</th></tr></thead>
    <tbody>${groups.map(g => `
      <tr class="lab-grp"><td colspan="7">${esc(g.name)} <span>${g.rows.length}</span></td></tr>
      ${g.rows.map(s => `<tr>
        <td class="lab-name">${esc(s.name)}</td>
        <td class="lab-os">${esc(s.os) || '<span class="lab-none">-</span>'}</td>
        <td>${addr(s.address)}</td>
        <td class="lab-gos">${s.conns.map(c => go(s, c)).join('') || '<span class="lab-none">-</span>'}</td>
        <td>${s.accounts.map(acc).join('') || '<span class="lab-none">-</span>'}</td>
        <td class="lab-memo">${esc(s.memo) || '<span class="lab-none">-</span>'}</td>
        <td class="lab-act">
          <button class="icon-btn edit" title="수정" onclick="openEditLab('${s.id}')">${ICO_EDIT}</button>
          <button class="icon-btn del" title="삭제" onclick="deleteLab('${s.id}')">${ICO_DEL}</button>
        </td>
      </tr>`).join('')}`).join('')}
    </tbody></table>${logs}`;
  labApplyStatus();
}
// 원격 접속: SSH·RDP 는 새 탭의 접속 화면(/remote)에서 포털이 대신 접속한다
function labConnect(srvId, connId){
  const s = _labItems.find(x => x.id === srvId), c = s && s.conns.find(x => x.id === connId);
  if(!c) return;
  if(!c.account_id){ toast('접속에 쓸 계정이 지정되지 않았습니다. 수정 창에서 계정을 골라주세요'); return; }
  const q = new URLSearchParams({c: c.id, k: c.kind.toLowerCase(), n: s.name + (c.label ? ` (${c.label})` : ''),
                                 t: `${c.host}:${c.port || (c.kind === 'RDP' ? 3389 : 22)}`});
  window.open('/remote?' + q.toString(), '_blank');
}
let _labLogAll = false;     // 관리자: 모든 엔지니어 기록 보기
function labLogAll(on){ _labLogAll = on; labLoadLogs(); }
async function labLoadLogs(){
  const el = $('lab-logs-body');
  let rows;
  try { rows = await _apiSend('GET', `/api/engineers/${ENG_ID}/lab/logs${IS_ADMIN && _labLogAll ? '/all' : ''}`); }
  catch(e){ el.innerHTML = `<div class="empty" style="color:#dc2626">${esc(e.message)}</div>`; return; }
  const all = IS_ADMIN && _labLogAll;
  $('lab-logs-span').textContent = all ? '모든 엔지니어 · 최근 300건' : '최근 100건';
  const bar = IS_ADMIN ? `<label class="lab-log-all"><input type="checkbox" ${all ? 'checked' : ''} onchange="labLogAll(this.checked)"> 모든 엔지니어의 기록 보기 (관리자)</label>` : '';
  if(!rows.length){ el.innerHTML = bar + '<div class="empty">기록이 없습니다</div>'; return; }
  el.innerHTML = bar + `<table class="lab-tbl lab-log-tbl">
    <thead><tr><th>시작</th><th>종료</th>${all ? '<th>엔지니어</th>' : ''}<th>서버</th><th>방식</th><th>대상</th><th>계정</th><th>접속한 PC</th><th>결과</th></tr></thead>
    <tbody>${rows.map(r => `<tr>
      <td class="mono">${esc(r.started_at)}</td><td class="mono">${esc(r.ended_at ? r.ended_at.slice(11) : '-')}</td>${all ? `<td>${esc(r.engineer)}</td>` : ''}
      <td class="lab-name">${esc(r.server_name)}</td><td>${r.kind === '비밀번호 보기' ? '<span class="badge b-amber">비밀번호 보기</span>' : esc(r.kind)}</td><td class="mono">${esc(r.target)}</td>
      <td class="mono">${esc(r.username)}</td><td class="mono">${esc(r.client_ip || '-')}</td>
      <td class="${r.result.startsWith('실패') ? 'lab-log-bad' : r.result === '접속 중' ? 'lab-log-on' : ''}">${esc(r.result)}${r.rec
        ? ` <button class="btn btn-sm lab-rec-btn" onclick="openSshRecord('${esc(r.id)}')" title="이 접속에서 한 작업(명령·결과) 보기">작업 기록</button>${(r.rec.prog || {}).text ? `<span class="badge ${r.rec.prog.cls} lab-rec-prog" title="작업 분석 진행 — [작업 기록]에서 자세히">${esc(r.rec.prog.text)}</span>` : ''}` : ''}</td>
    </tr>`).join('')}</tbody></table>`;
  // 작업 분석이 도는 줄이 있으면 20초마다 다시 읽어 배지를 바꿈(접속 기록을 펼쳐 둔 동안만)
  clearTimeout(_labLogPoll);
  if(rows.some(r => r.rec && (r.rec.prog || {}).busy)) _labLogPoll = setTimeout(() => {
    if($('lab-logs') && $('lab-logs').open && $('page-lab').classList.contains('active')) labLoadLogs();
  }, 20000);
}
let _labLogPoll = 0;
// ── 테스트 VM SSH 작업 기록 (sshrec — 명령 타임라인, 본인 것만) ──────────────
let _recId = '', _recPoll = 0;
const _REC_ANA_CLS = {'대기': 'b-gray', '분석 중': 'b-blue', '완료': 'b-green', '실패': 'b-red'};
const _REC_RES_CLS = {'성공': 'b-green', '일부 성공': 'b-amber', '실패': 'b-red', '판단 어려움': 'b-gray'};
const _recSize = n => n < 1024 ? n + 'B' : n < 1048576 ? (n / 1024).toFixed(1) + 'KB' : (n / 1048576).toFixed(1) + 'MB';
const _recDur = s => s < 60 ? `${Math.round(s)}초` : s < 3600 ? `${Math.floor(s / 60)}분 ${Math.round(s % 60)}초` : `${Math.floor(s / 3600)}시간 ${Math.floor(s % 3600 / 60)}분`;
async function openSshRecord(logId){
  _recId = logId;
  $('rec-title').textContent = '작업 기록';
  $('rec-info').innerHTML = ''; $('rec-ana').innerHTML = ''; $('rec-list').innerHTML = '<div class="empty">불러오는 중…</div>';
  clearTimeout(_recPoll);
  const base = `/api/engineers/${ENG_ID}/lab/logs/${encodeURIComponent(logId)}/record`;
  $('rec-dl-text').href = `${base}/file?fmt=text`; $('rec-dl-cast').href = `${base}/file?fmt=cast`;
  openModal('modal-ssh-rec');
  let d;
  try { d = await _apiSend('GET', base); }
  catch(e){ $('rec-list').innerHTML = `<div class="empty" style="color:var(--red-600)">${esc(e.message)}</div>`; return; }
  if(_recId !== logId) return;
  const l = d.log || {}, cmds = d.items.filter(x => x.kind === 'cmd').length;
  $('rec-title').textContent = `작업 기록 - ${l.server_name || ''}`;
  $('rec-info').innerHTML = [['접속', `${l.username || ''}@${l.target || ''}`], ['시간', `${l.started_at || ''} ~ ${(l.ended_at || '').slice(11) || '접속 중'}`],
    ['명령', `${cmds}개`], ['길이', _recDur(d.end || 0)], ['크기', _recSize((l.rec || {}).size || 0)]]
    .map(([k, v]) => `<span><em>${k}</em>${esc(v)}</span>`).join('')
    + (d.truncated ? '<span><span class="badge b-amber" title="세션 하나에 30MB 까지만 기록합니다">한도를 넘어 뒤는 기록 안 됨</span></span>' : '');
  _recAnaDraw(logId, d.ana, d.live);
  if(!d.items.length){ $('rec-list').innerHTML = '<div class="empty">기록된 명령이 없습니다</div>'; return; }
  const when = t => d.start ? new Date((d.start + t) * 1000).toTimeString().slice(0, 8) : `+${Math.round(t)}초`;
  const out = x => {
    if(!x.out.length) return x.full ? '<span class="dev-muted">전체 화면 프로그램 (vi·top 등) — 화면은 [원본 받기]로</span>' : '<span class="dev-muted">-</span>';
    const pre = `<pre class="rec-out">${esc(x.out.join('\n'))}</pre>`;
    return x.out.length <= 4 ? pre : `<details class="rec-more"><summary>${esc(x.out[0].slice(0, 120))} <span class="dev-muted">… ${x.lines}줄</span></summary>${pre}</details>`;
  };
  $('rec-list').innerHTML = `<table class="dev-tbl rec-tbl"><colgroup><col style="width:40px"><col style="width:76px"><col style="width:34%"><col><col style="width:70px"></colgroup>
    <thead><tr><th>#</th><th>시각</th><th>명령</th><th>결과</th><th>걸린 시간</th></tr></thead><tbody>
    ${d.items.map((x, i) => `<tr class="rec-${x.kind}" id="rec-row-${i + 1}">
      <td class="mono rec-no">${i + 1}</td><td class="mono">${when(x.t)}</td>
      <td>${x.kind === 'cmd' ? `<code class="rec-cmd">${esc(x.cmd)}</code>` : `<span class="rec-q" title="${esc(x.prompt)}">${esc(x.prompt || '입력')}</span> <code class="rec-cmd">${esc(x.cmd || '(Enter)')}</code>`}
        ${x.full ? '<span class="badge b-gray">전체 화면</span>' : ''}${x.intr ? '<span class="badge b-amber">Ctrl+C</span>' : ''}</td>
      <td>${out(x)}</td>
      <td class="mono">${x.dur >= 1 ? _recDur(x.dur) : '-'}</td>
    </tr>`).join('')}</tbody></table>`;
}
// 작업 분석 (2단계 분석 → 3단계 더 나은 방법 — root 서비스 se-portal-sshana 가 Claude 로, 결과는 sshrec.ana_state).
// '대기·분석 중'이면 10초마다 다시 읽음. 개선안만 다시 만드는 동안에도 분석 결과는 그대로 보임(a.result).
const _REC_CONF_CLS = {'높음': 'b-green', '보통': 'b-gray', '낮음': 'b-amber'};
function _recAnaDraw(logId, a, live){
  clearTimeout(_recPoll);
  const el = $('rec-ana');
  const st = a.state, r = a.result || {}, x = r.data || {};
  const ref = ns => (ns || []).map(n => `<a class="rec-ref" onclick="_recGo(${+n})">#${+n}</a>`).join(' ');
  const btn = st === '' || st === '완료' || st === '실패'          // 접속 중에도 — 누른 순간까지의 기록으로 분석
    ? `<button class="btn btn-sm" onclick="labRecAnalyze('${esc(logId)}')">${st ? '다시 분석' : '분석 요청'}</button>` : '';
  const stTxt = st === '대기' ? (a.limited_until ? `Claude 사용 한도로 잠시 멈춤 — ${esc(a.limited_until.slice(11, 16))} 이후 이어서 분석합니다`
                                : r.ok ? '다음 단계를 기다리는 중 (1분 안에 시작)' : '분석을 기다리는 중 (1분 안에 시작)')
    : st === '분석 중' ? _recSince(a) + ({'개선안': '더 나은 방법을 찾는 중…', '확인 계획': '테스트 VM 확인 계획을 만드는 중…', '확인 판정': '테스트 VM 확인 결과를 판정하는 중…', '매뉴얼': '매뉴얼을 쓰는 중…'}[a.step] || '무엇을 했는지 분석 중…') + ' (보통 1~3분, 창을 닫아도 계속됩니다)'
    : st === '실패' ? `분석하지 못했습니다: ${esc(r.error || '')}`
    : st === '' ? (live ? '접속 중 — [분석 요청]을 누르면 지금까지 한 작업을 바로 분석합니다(창을 닫지 않아도 됨)' : '이 작업이 무엇이었는지 Claude 가 정리합니다(명령·결과만 보냄, 비밀번호는 가려져 있음)') : '';
  let body = '';
  if(r.ok && r.data){
    // cols = [[제목, 폭('' = 나머지)], …]
    const tbl = (cols, rows) => rows.length ? `<table class="dev-tbl rec-ana-tbl"><colgroup>${cols.map(c => `<col${c[1] ? ` style="width:${c[1]}"` : ''}>`).join('')}</colgroup>
      <thead><tr>${cols.map(c => `<th>${c[0]}</th>`).join('')}</tr></thead><tbody>${rows.join('')}</tbody></table>` : '';
    body = `<div class="rec-ana-title">${esc(x.title || '')} <span class="badge ${_REC_RES_CLS[x.result] || 'b-gray'}">${esc(x.result || '')}</span></div>
      <p class="rec-ana-sum">${esc(x.summary || '')}</p>
      ${x.result_reason ? `<p class="rec-ana-why"><em>판단 근거</em> ${esc(x.result_reason)}</p>` : ''}
      ${tbl([['단계', '24%'], ['한 일', ''], ['명령', '96px'], ['상태', '90px']], (x.steps || []).map((s, i) => `<tr><td><b>${i + 1}. ${esc(s.title)}</b></td><td>${esc(s.detail)}</td><td class="rec-refs">${ref(s.cmds)}</td><td><span class="badge ${_REC_RES_CLS[s.status] || 'b-gray'}">${esc(s.status)}</span></td></tr>`))}
      ${(x.changes || []).length ? '<div class="rec-ana-h">바뀐 것</div>' : ''}
      ${tbl([['구분', '110px'], ['대상', '26%'], ['내용', ''], ['명령', '96px']], (x.changes || []).map(c => `<tr><td><span class="badge b-gray">${esc(c.kind)}</span></td><td class="mono">${esc(c.target)}</td><td>${esc(c.detail)}</td><td class="rec-refs">${ref(c.cmds)}</td></tr>`))}
      ${(x.problems || []).length ? '<div class="rec-ana-h">문제·재시도</div>' : ''}
      ${tbl([['문제', '30%'], ['원인', ''], ['처리', '26%'], ['명령', '96px']], (x.problems || []).map(p => `<tr><td>${esc(p.what)}</td><td>${esc(p.cause)}</td><td>${esc(p.handled)}</td><td class="rec-refs">${ref(p.cmds)}</td></tr>`))}
      ${(x.unclear || []).length ? `<div class="rec-ana-h">기록만으로는 알 수 없는 것</div><ul class="rec-ana-ul">${x.unclear.map(u => `<li>${esc(u)}</li>`).join('')}</ul>` : ''}
      <div class="rec-ana-foot dev-muted">${esc(r.at || '')} 분석 · ${r.secs ? _recDur(r.secs) : ''} 걸림 · Claude 가 기록만 보고 판단한 것이라 틀릴 수 있습니다</div>`
      + _recImproveHtml(logId, r, st, live, ref, tbl)
      + _recVerifyHtml(logId, r, a, st, live, tbl)
      + _recManualHtml(logId, r, a, st, live);
  }
  el.innerHTML = _recStepsHtml(a, live) + `<div class="rec-ana-head"><b>작업 분석</b>${st ? `<span class="badge ${_REC_ANA_CLS[st]}">${esc(st)}</span>` : ''}
      <span class="rec-ana-st">${stTxt}</span><span class="sp"></span>${btn}</div>${body}`;
  const mb = el.querySelector('.rec-man-body');
  if(mb) _tnRender(mb, (r.manual || {}).body || '');               // 기술 노트와 같은 그리기(허용 목록으로 거름)
  const vst = (a.verify || {}).state;
  // 접속 중이면 창을 닫는 것을 알아채도록 같이 다시 읽음
  if(live || st === '대기' || st === '분석 중' || _REC_V_BUSY.includes(vst)) _recPoll = setTimeout(async () => {
    if(_recId !== logId || !$('modal-ssh-rec').classList.contains('open')) return;
    try { const n = await _apiSend('GET', `/api/engineers/${ENG_ID}/lab/logs/${encodeURIComponent(logId)}/record/analysis`); _recAnaDraw(logId, n, !!n.live); } catch(e){}
  }, 10000);
}
// 진행 단계 줄: 기록 → 무엇을 했는지 → 더 나은 방법 → 확인 계획 → 테스트 VM 확인 → 매뉴얼 (끝남 ✓ · 지금 ● · 실패 ✕)
const _recSince = a => { if(!a.since) return ''; const m = Math.floor((Date.now() - new Date(a.since.replace(' ', 'T'))) / 60000); return m >= 1 ? `${m}분째 · ` : ''; };
function _recStepsHtml(a, live){
  const r = a.result || {}, v = a.verify || {}, st = a.state, vst = v.state || '';
  if(!live && !st && !vst) return '';
  const now = st === '분석 중' ? a.step : st === '대기' && !r.ok ? '분석' : '';
  const items = [['기록', '기록', live ? 'on' : 'done'],
    ['분석', '무엇을 했는지', r.ok ? 'done' : r.error ? 'fail' : ''],
    ['개선안', '더 나은 방법', r.improve ? 'done' : r.improve_error ? 'fail' : ''],
    ['확인 계획', '확인 계획', r.plan ? 'done' : r.plan_error ? 'fail' : ''],
    ['확인 판정', '테스트 VM 확인', vst === '완료' ? 'done' : vst === '실패' ? 'fail' : _REC_V_BUSY.includes(vst) || vst === '판정 중' ? 'on' : ''],
    ['매뉴얼', '매뉴얼', r.manual ? 'done' : r.manual_error ? 'fail' : '']];
  for(const it of items) if(it[0] === now) it[2] = 'on';
  const mark = {done: '✓', on: '●', fail: '✕', '': '○'};
  return `<div class="rec-steps">${items.map(([, name, s]) => `<span class="rec-step rec-step-${s || 'todo'}">${mark[s]} ${name}</span>`).join('<span class="rec-step-arrow">›</span>')}</div>`;
}
// 3단계: 더 나은 방법 (제안 — 4단계에서 테스트 VM 으로 확인하기 전)
function _recImproveHtml(logId, r, st, live, ref, tbl){
  const busy = st === '대기' || st === '분석 중';
  const again = !busy ? `<button class="btn btn-sm" onclick="labRecAnalyze('${esc(logId)}', 'improve')">개선안 다시 만들기</button>` : '';
  const head = (badge, txt) => `<div class="rec-ana-head rec-imp-head"><b>더 나은 방법</b>${badge}<span class="rec-ana-st">${txt}</span><span class="sp"></span>${again}</div>`;
  if(!r.improve){
    if(busy) return head('', '');
    return head('<span class="badge b-red">못 만듦</span>', esc(r.improve_error || '아직 개선안이 없습니다 (예전 분석)'));
  }
  const m = r.improve, pre = t => t ? `<pre class="rec-imp-cmd">${esc(t)}</pre>` : '';
  const nn = t => String(t || '').replace(/^\s*\d+\s*[.)]\s*/, '');      // Claude 가 제목에 붙인 번호는 떼고 화면 번호만
  const items = (m.items || []).map((it, i) => `<tr>
      <td><b>${i + 1}. ${esc(nn(it.title))}</b><div class="rec-imp-tags"><span class="badge b-gray">${esc(it.category)}</span><span class="badge ${_REC_CONF_CLS[it.confidence] || 'b-gray'}" title="Claude 가 스스로 매긴 확신 정도">확신 ${esc(it.confidence)}</span></div></td>
      <td><div class="rec-imp-now"><em>지금</em> ${esc(it.now)} <span class="rec-refs">${ref(it.cmds)}</span></div>
        <div><em class="rec-imp-k">바꾸면</em> ${esc(it.better)}</div>${pre(it.commands)}
        <div class="rec-imp-why"><em class="rec-imp-k">좋은 점</em> ${esc(it.why)}</div>
        ${it.risk ? `<div class="rec-imp-risk"><em class="rec-imp-k">주의</em> ${esc(it.risk)}</div>` : ''}</td>
      <td class="rec-imp-verify">${esc(it.verify)}</td></tr>`);
  const flow = (m.flow || []).map((f, i) => `<tr><td><b>${i + 1}. ${esc(nn(f.title))}</b></td><td>${pre(f.commands)}</td><td>${esc(f.check)}</td></tr>`);
  return head(`<span class="badge ${m.verdict === '개선할 점 있음' ? 'b-blue' : 'b-green'}">${esc(m.verdict)}</span>${r.judge ? '<span class="badge b-green" title="아래 \'테스트 VM 확인\'에서 항목마다 결과를 보세요">테스트 VM 에서 확인함</span>' : '<span class="badge b-amber" title="아래 \'테스트 VM 확인\'에서 실제로 돌려 확인하기 전입니다">제안 · 테스트 VM 확인 전</span>'}`, '')
    + `<p class="rec-ana-sum">${esc(m.overview || '')}</p>`
    + tbl([['개선', '24%'], ['지금 → 더 나은 방법', ''], ['테스트 VM 에서 확인하는 법', '24%']], items)
    + (flow.length ? `<details class="rec-imp-flow"><summary>개선을 반영한 전체 작업 순서 (${flow.length}단계) — 작업계획서의 바탕</summary>
        ${tbl([['순서', '22%'], ['명령', ''], ['확인', '26%']], flow)}</details>` : '')
    + `<div class="rec-ana-foot dev-muted">${esc(r.improve_at || '')} · ${r.improve_secs ? _recDur(r.improve_secs) : ''} 걸림 · 실제로 돌려 보기 전 제안이라 OS·버전에 따라 다를 수 있습니다</div>`;
}
// 4단계: 테스트 VM 으로 확인 — 계획(Claude) → 사람이 [테스트 VM 으로 확인] → 포털이 새 VM 에서 실행(sshverify.py) → 판정(Claude)
const _REC_V_BUSY = ['VM 만드는 중', '실행 중', '판정 대기', '판정 중'];
const _REC_V_CLS = {'VM 만드는 중': 'b-blue', '실행 중': 'b-blue', '판정 대기': 'b-blue', '판정 중': 'b-blue', '완료': 'b-green', '실패': 'b-red'};
const _REC_STEP_CLS = {'성공': 'b-green', '실패': 'b-red', '시간 초과': 'b-red', '실행 중': 'b-blue', '건너뜀': 'b-gray', '대기': 'b-gray'};
const _REC_J_CLS = {'확인됨': 'b-green', '일부 확인': 'b-amber', '확인 실패': 'b-red', '확인 못 함': 'b-gray'};
function _recVerifyHtml(logId, r, a, st, live, tbl){
  if(!r.improve) return '';
  const busy = st === '대기' || st === '분석 중', v = a.verify || {}, vst = v.state || '', vbusy = _REC_V_BUSY.includes(vst);
  const pre = t => t ? `<pre class="rec-imp-cmd">${esc(t)}</pre>` : '';
  const nn = t => String(t || '').replace(/^\s*\d+\s*[.)]\s*/, '');
  const p = r.plan, steps = v.steps || (p && p.steps) || [];
  const acts = busy || vbusy ? '' : (p ? `<button class="btn btn-sm" onclick="labRecAnalyze('${esc(logId)}', 'plan')">확인 계획 다시 만들기</button>` : '')
    + (v.can_rejudge ? `<button class="btn btn-sm btn-primary" onclick="labRecRejudge('${esc(logId)}')" title="지난 실행 결과로 판정만 다시 합니다 (VM 을 새로 만들지 않음)">판정 다시</button>` : '')
    + (p && steps.length ? `<button class="btn btn-sm${v.can_rejudge ? '' : ' btn-primary'}" onclick="labRecVerify('${esc(logId)}')">${vst ? '다시 확인' : '테스트 VM 으로 확인'}</button>` : '');
  const txt = !p ? (busy ? '' : esc(r.plan_error || (r.improve.verdict === '지금 방법이 적절함' && !(r.improve.items || []).length ? '바꿀 것이 없어 확인하지 않습니다' : '아직 확인 계획이 없습니다')))
    : vst === 'VM 만드는 중' ? `확인용 VM ${esc(v.vm_name || '')} 을(를) 만드는 중 (${v.platform === 'powervc' ? 'AIX 는 10분 안팎, 소프트웨어 설치가 있으면 더 걸림' : '보통 5~10분'})`
    : vst === '실행 중' ? `${esc(v.vm_name || '')} 에서 명령을 차례로 실행하는 중`
    : vst === '판정 대기' || vst === '판정 중' ? '실행 결과를 Claude 가 판정하는 중'
    : vst === '실패' ? esc(v.error || '')
    : vst === '완료' ? `${esc(v.vm_name || '')} 에서 확인함 · VM 은 내일 9시에 꺼지고 모레 9시에 지워집니다(테스트 VM 탭에서 연장·삭제)`
    : '아래 명령을 새 테스트 VM(같은 OS·크기, 내 대수 한도에 포함)에서 root 로 실행합니다 — 명령을 먼저 확인하세요';
  let h = `<div class="rec-ana-head rec-imp-head"><b>테스트 VM 확인</b>${vst ? `<span class="badge ${_REC_V_CLS[vst] || 'b-gray'}">${esc(vst)}</span>` : ''}<span class="rec-ana-st">${txt}</span><span class="sp"></span>${acts}</div>`;
  if(!p) return h;
  const j = vst === '완료' ? r.judge : null;
  if(j){
    const items = r.improve.items || [];
    h += `<p class="rec-ana-sum">${esc(j.summary || '')}</p>`
      + tbl([['개선', '24%'], ['결과', '100px'], ['근거', ''], ['고친 방법', '30%']], (j.items || []).map(x => `<tr><td><b>${+x.item}. ${esc(nn((items[x.item - 1] || {}).title || ''))}</b></td>
          <td><span class="badge ${_REC_J_CLS[x.status] || 'b-gray'}">${esc(x.status)}</span></td><td>${esc(x.evidence)}</td><td>${esc(x.fix || '')}</td></tr>`))
      + ((j.notes || []).length ? `<div class="rec-ana-h">확인하며 알게 된 것</div><ul class="rec-ana-ul">${j.notes.map(n => `<li>${esc(n)}</li>`).join('')}</ul>` : '')
      + ((j.flow || []).length ? `<details class="rec-imp-flow"><summary>확인을 반영한 전체 작업 순서 (${j.flow.length}단계) — 작업계획서·매뉴얼의 바탕</summary>
          ${tbl([['순서', '22%'], ['명령', ''], ['확인', '26%']], j.flow.map((f, i) => `<tr><td><b>${i + 1}. ${esc(nn(f.title))}</b></td><td>${pre(f.commands)}</td><td>${esc(f.check)}</td></tr>`))}</details>` : '');
  } else if(p.note) h += `<p class="rec-ana-sum">${esc(p.note)}</p>`;
  const rows = steps.map((s, i) => `<tr><td><b>S${i + 1}. ${esc(nn(s.title))}</b>${s.item ? `<div class="rec-imp-tags"><span class="badge b-gray">개선 ${+s.item}</span></div>` : ''}</td>
      <td>${pre(s.cmd)}${s.out ? `<pre class="rec-imp-cmd rec-v-out">${esc(s.out)}</pre>` : ''}</td><td>${esc(s.expect)}</td>
      <td>${s.status ? `<span class="badge ${_REC_STEP_CLS[s.status] || 'b-gray'}">${esc(s.status)}</span>${s.exit != null ? `<div class="dev-muted">종료 ${+s.exit}</div>` : ''}${s.secs ? `<div class="dev-muted">${_recDur(Math.round(s.secs))}</div>` : ''}` : `<span class="dev-muted">${+s.timeout}초까지</span>`}</td></tr>`);
  const tblH = tbl([['단계', '22%'], ['명령' + (vst ? ' · 출력' : ''), ''], ['기대 결과', '22%'], ['결과', '90px']], rows);
  h += j || vst === '' ? `<details class="rec-imp-flow"${vst === '' ? ' open' : ''}><summary>${vst ? '실행한 명령과 출력' : '확인 계획'} (${steps.length}단계)</summary>${tblH}</details>` : tblH;
  return h + `<div class="rec-ana-foot dev-muted">${esc(r.plan_at || '')} 계획${v.run_at ? ` · ${esc(v.run_at)} 실행` : ''}${r.judge_at && j ? ` · ${esc(r.judge_at)} 판정` : ''} · 명령은 Claude 가 아니라 포털이 확인용 VM 에서만 실행합니다</div>`;
}
// 5단계: 매뉴얼 — 테스트 VM 확인 판정이 있으면 Claude 가 매뉴얼(마크다운)을 쓰고, [기술 노트로 남기기]로 노트 작성 창에 초안
function _recManualHtml(logId, r, a, st, live){
  if(!r.judge || (a.verify || {}).state !== '완료') return '';
  const busy = st === '대기' || st === '분석 중', m = r.manual;
  const bad = (r.judge.items || []).filter(x => x.status !== '확인됨').length;
  const acts = busy ? '' : `<button class="btn btn-sm${m ? '' : ' btn-primary'}" onclick="labRecManual('${esc(logId)}', ${bad})">${m ? '매뉴얼 다시 만들기' : '매뉴얼 만들기'}</button>`
    + (m ? `<button class="btn btn-sm btn-primary" onclick="labRecToNote()">기술 노트로 남기기</button>` : '');
  const txt = m ? '' : busy ? '' : r.manual_error ? `<span class="badge b-red">못 만듦</span> ${esc(r.manual_error)}`
    : '분석·개선안·테스트 VM 확인 결과로 다른 사람이 따라 할 수 있는 매뉴얼을 씁니다' + (bad ? ` (확인 안 된 항목 ${bad}개는 문서에 표시)` : '');
  let h = `<div class="rec-ana-head rec-imp-head"><b>매뉴얼</b>${m && (m.unverified || []).length ? `<span class="badge b-amber">확인 안 된 것 ${m.unverified.length}개</span>` : m ? '<span class="badge b-green">모두 확인됨</span>' : ''}<span class="rec-ana-st">${txt}</span><span class="sp"></span>${acts}</div>`;
  if(!m) return h;
  _recManual = m;
  return h + `<div class="rec-ana-title">${esc(m.title || '')} <span class="badge b-gray">${esc(m.category || '')}</span></div>`
    + ((m.unverified || []).length ? `<div class="rec-ana-h">테스트 VM 에서 확인 안 된 것</div><ul class="rec-ana-ul">${m.unverified.map(u => `<li>${esc(u)}</li>`).join('')}</ul>` : '')
    + `<details class="rec-imp-flow" open><summary>본문 미리 보기</summary><div class="tn-body rec-man-body"></div></details>`
    + `<div class="rec-ana-foot dev-muted">${esc(r.manual_at || '')} · ${r.manual_secs ? _recDur(r.manual_secs) : ''} 걸림 · 저장하기 전에 노트 작성 창에서 고칠 수 있습니다</div>`;
}
let _recManual = null;
async function labRecManual(logId, bad){
  if(bad && !confirm(`테스트 VM 에서 확인되지 않은 항목이 ${bad}개 있습니다. 그 단계는 매뉴얼에 '확인 안 됨'으로 표시합니다. 만들까요?`)) return;
  await labRecAnalyze(logId, 'manual');
}
function labRecToNote(){
  const m = _recManual;
  if(!m) return;
  const tags = [...(m.tags || []), '작업 분석'].join(', ');
  _tnFill('기술 노트로 남기기', {title: m.title, category: m.category, tags, body: m.body});
  $('tn-from').style.display = '';
  $('tn-from').textContent = '테스트 VM 작업 분석으로 만든 매뉴얼 초안입니다. 고쳐서 저장하면 기술 노트에 남습니다.';
}
async function labRecVerify(logId){
  if(!confirm('새 테스트 VM 을 하나 만들고(내 대수 한도에 포함, 내일까지), 확인 계획의 명령을 root 로 실행합니다. 진행할까요?')) return;
  try { await _apiSend('POST', `/api/engineers/${ENG_ID}/lab/logs/${encodeURIComponent(logId)}/record/verify`); }
  catch(e){ toast(e.message, 5000); return; }
  toast('확인용 테스트 VM 을 만드는 중입니다 — 다 되면 자동으로 실행합니다', 4000);
  _recAnaDraw(logId, await _apiSend('GET', `/api/engineers/${ENG_ID}/lab/logs/${encodeURIComponent(logId)}/record/analysis`), false);
}
async function labRecRejudge(logId){
  try { await _apiSend('POST', `/api/engineers/${ENG_ID}/lab/logs/${encodeURIComponent(logId)}/record/verify/judge`); }
  catch(e){ toast(e.message, 5000); return; }
  toast('지난 실행 결과로 판정을 다시 요청했습니다');
  _recAnaDraw(logId, await _apiSend('GET', `/api/engineers/${ENG_ID}/lab/logs/${encodeURIComponent(logId)}/record/analysis`), false);
}
async function labRecAnalyze(logId, part){
  let r;
  try { r = await _apiSend('POST', `/api/engineers/${ENG_ID}/lab/logs/${encodeURIComponent(logId)}/record/analyze${part ? '?part=' + part : ''}`); }
  catch(e){ toast(e.message); return; }
  if(r.msg) toast(r.msg);
  const n = await _apiSend('GET', `/api/engineers/${ENG_ID}/lab/logs/${encodeURIComponent(logId)}/record/analysis`);
  _recAnaDraw(logId, n, !!n.live);
  if($('lab-logs') && $('lab-logs').open) labLoadLogs();
}
function _recGo(n){
  const row = $('rec-row-' + n);
  if(!row) return;
  row.scrollIntoView({block: 'center', behavior: 'smooth'});
  row.classList.remove('rec-hit'); void row.offsetWidth; row.classList.add('rec-hit');
}
function labAddConnRow(c){
  c = c || {kind: 'SSH'};
  const row = document.createElement('div');
  row.className = 'lab-conn-row';
  row.dataset.id = c.id || '';
  row.dataset.acc = c.account_id || '';
  row.innerHTML = `<select class="lc-kind" onchange="labConnKind(this.parentNode)">${['웹', 'SSH', 'RDP'].map(k => `<option${k === c.kind ? ' selected' : ''}>${k}</option>`).join('')}</select>
    <input type="text" class="lc-label" placeholder="구분 (선택)" value="${esc(c.label || '')}">
    <input type="text" class="lc-host" value="${esc(c.host || '')}">
    <input type="number" class="lc-port" min="1" max="65535" value="${c.port || ''}">
    <select class="lc-acc" onfocus="labFillConnAcc(this.parentNode)"></select>
    <button class="icon-btn del" title="접속 대상 삭제" onclick="this.parentNode.remove()">${ICO_DEL}</button>`;
  $('lab-conns').appendChild(row);
  labConnKind(row);
  labFillConnAcc(row);
}
function labConnKind(row){
  const k = row.querySelector('.lc-kind').value, web = k === '웹';
  row.querySelector('.lc-host').placeholder = web ? 'https://10.10.10.10' : 'IP 또는 호스트 이름';
  row.querySelector('.lc-port').placeholder = web ? '-' : (k === 'RDP' ? '3389' : '22');
  row.querySelector('.lc-port').disabled = web;
  row.querySelector('.lc-acc').disabled = web;
}
// 계정 고르는 칸: 지금 창에 적힌 계정 줄을 그대로 보여 준다 (값 = 계정 줄의 표시 data-key — 기존 계정은 id, 새 줄은 임시 값).
// 줄 번호로 기억하면 위 줄을 지웠을 때 번호가 밀려 다른 계정(예: root)으로 저장됐다 → 저장할 때만 순번으로 바꾼다(saveLab)
function labFillConnAcc(row){
  const sel = row.querySelector('.lc-acc');
  const accs = [...$('lab-accs').querySelectorAll('.lab-acc-row')];
  const cur = sel.options.length === 0 ? row.dataset.acc : sel.value;
  sel.innerHTML = '<option value="">계정 선택</option>' + accs.map(r => {
    const u = r.querySelector('.la-user').value.trim(), l = r.querySelector('.la-label').value.trim();
    return u ? `<option value="${esc(r.dataset.key)}">${esc((l ? l + ' · ' : '') + u)}</option>` : '';
  }).join('');
  if(cur && [...sel.options].some(o => o.value === cur)) sel.value = cur;
  else if(sel.options.length === 2 && sel.options.length - 1 === accs.length && !row.dataset.id) sel.selectedIndex = 1;   // 계정이 하나뿐이면 새 줄은 그 계정으로
}
async function _labCopyText(text, msg){
  try {
    if(navigator.clipboard && window.isSecureContext) await navigator.clipboard.writeText(text);
    else {
      const ta = document.createElement('textarea');
      ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove();
    }
    toast(msg);
  } catch(e){ toast('복사 실패: 브라우저에서 클립보드 사용이 막혀 있습니다'); }
}
function labCopy(el){ const t = el.textContent.trim(); if(t && t !== '-') _labCopyText(t, `복사했습니다: ${t}`); }
async function _labFetchPw(id){
  if(_labPw[id] === undefined) _labPw[id] = (await _apiSend('GET', `/api/engineers/${ENG_ID}/lab/accounts/${id}/password`)).password;
  return _labPw[id];
}
async function labTogglePw(id){
  const cell = $('lpw-'+id), btn = $('lpwb-'+id);
  if(!cell) return;
  if(cell.dataset.shown){ cell.textContent = '••••••'; delete cell.dataset.shown; btn.textContent = '보기'; return; }
  let pw;
  try { pw = await _labFetchPw(id); } catch(e){ toast(e.message); return; }
  cell.textContent = pw; cell.dataset.shown = '1'; btn.textContent = '숨기기';
  clearTimeout(cell._t); cell._t = setTimeout(() => { if(cell.dataset.shown) labTogglePw(id); }, 30000);   // 30초 후 자동 숨김
}
async function labCopyPw(id){
  let pw;
  try { pw = await _labFetchPw(id); } catch(e){ toast(e.message); return; }
  _labCopyText(pw, '비밀번호를 복사했습니다');
}
let _labAccSeq = 0;
function labAddAccRow(a){
  a = a || {};
  const row = document.createElement('div');
  row.className = 'lab-acc-row';
  row.dataset.id = a.id || '';
  row.dataset.key = a.id || 'new-' + (++_labAccSeq);   // 접속 대상의 계정 고르는 칸이 가리키는 값
  row.innerHTML = `<input type="text" class="la-label" placeholder="용도 (OS, 웹 콘솔 ...)" value="${esc(a.label || '')}">
    <input type="text" class="la-user" placeholder="계정" value="${esc(a.username || '')}">
    <input type="password" class="la-pass" autocomplete="new-password" placeholder="${a.has_password ? '변경 시에만 입력' : '비밀번호'}">
    <button class="icon-btn del" title="계정 삭제" onclick="this.parentNode.remove()">${ICO_DEL}</button>`;
  $('lab-accs').appendChild(row);
}
function _labOpen(s){
  $('lab-modal-title').textContent = s ? '서버 수정' : '서버 추가';
  $('lab-id').value = s ? s.id : '';
  $('lab-group').value = s ? s.group_name : '';
  $('lab-name').value = s ? s.name : '';
  $('lab-os').value = s ? s.os : '';
  $('lab-addr').value = s ? s.address : '';
  $('lab-addr').style.height = Math.max(34, 20 * ((s ? s.address : '').split('\n').length) + 14) + 'px';
  $('lab-memo').value = s ? s.memo : '';
  $('lab-accs').innerHTML = '';
  (s && s.accounts.length ? s.accounts : [{}]).forEach(labAddAccRow);
  $('lab-conns').innerHTML = '';
  (s ? s.conns : []).forEach(labAddConnRow);
  openModal('modal-lab');
}
function openAddLab(){ _labOpen(null); }
function openEditLab(id){ const s = _labItems.find(x => x.id === id); if(s) _labOpen(s); }
async function saveLab(){
  const name = $('lab-name').value.trim();
  if(!name){ toast('이름을 입력해주세요'); return; }
  const id = $('lab-id').value;
  const accounts = [...$('lab-accs').querySelectorAll('.lab-acc-row')].map(r => {
    const a = {label: r.querySelector('.la-label').value, username: r.querySelector('.la-user').value};
    const pw = r.querySelector('.la-pass').value;
    if(r.dataset.id) a.id = r.dataset.id;
    if(pw || !r.dataset.id) a.password = pw;      // 기존 계정은 비워 두면 그대로 유지
    return a;
  });
  const accKeys = [...$('lab-accs').querySelectorAll('.lab-acc-row')].map(r => r.dataset.key);
  const conns = [];
  for(const r of $('lab-conns').querySelectorAll('.lab-conn-row')){
    labFillConnAcc(r);
    const kind = r.querySelector('.lc-kind').value, host = r.querySelector('.lc-host').value.trim();
    if(!host) continue;
    const port = r.querySelector('.lc-port').value, acc = r.querySelector('.lc-acc').value;
    if(kind !== '웹' && acc === ''){ toast(`${kind} 접속(${host})에 쓸 계정을 골라주세요`); return; }
    conns.push({id: r.dataset.id || null, kind, label: r.querySelector('.lc-label').value, host,
                port: kind === '웹' || !port ? null : parseInt(port), account_idx: kind === '웹' ? null : accKeys.indexOf(acc)});
  }
  const body = {group_name: $('lab-group').value, name, os: $('lab-os').value, address: $('lab-addr').value, memo: $('lab-memo').value, accounts, conns};
  try {
    if(id) await _apiSend('PUT', `/api/engineers/${ENG_ID}/lab/${id}`, body);
    else   await _apiSend('POST', `/api/engineers/${ENG_ID}/lab`, body);
  } catch(e){ toast(e.message); return; }
  accounts.forEach(a => { if(a.id) delete _labPw[a.id]; });
  closeModal('modal-lab');
  $('lab-accs').innerHTML = '';
  toast(id ? '서버 정보 수정됨' : '서버 추가됨');
  await renderLab();
  labLoadStatus(true);        // 주소·포트가 바뀌었을 수 있음 → 지난 결과 말고 다시 확인
}
async function deleteLab(id){
  const s = _labItems.find(x => x.id === id);
  if(!s || !confirm(`'${s.name}' 접속 정보를 삭제하시겠습니까?`)) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/lab/${id}`); }
  catch(e){ toast(e.message); return; }
  toast('삭제됨'); renderLab();
}

