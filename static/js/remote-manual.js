// SSH 터미널 창(templates/remote.html) 오른쪽 '작업 매뉴얼' — 내 기술 노트를 소제목(절차) 단위로 찾아 보고 명령을 복사한다.
// 터미널에 자동으로 넣지 않는다(사용자 결정: 복사하거나 보고 직접 입력). 그리기는 기술 노트와 같은 _tnRender(00-markdown.js, 허용 목록).
let mnNotes = null, mnSecs = [], mnOs = '', mnHits = [], mnCur = null;      // mnCur = {id, sec, whole}
const MN_CMD = /^(sh|bash|shell|ksh|zsh|console|powershell|ps1|cmd|bat)$/i;   // 명령 상자. text·표시 없음은 출력 예시로 본다
// 데이터가 지워지거나 서버가 멈출 수 있는 명령 (표시만 — 막지 않음)
const MN_RISK = /(^|[\s;|&(\/])(mkfs(\.\w+)?|wipefs|fdisk|gdisk|sgdisk|parted|pvcreate|pvremove|vgremove|lvremove|lvreduce|rmvg|reducevg|exportvg|rmlv|rmfs|rmlvcopy|mkvg|shutdown|reboot|poweroff|halt)(\s|$)|(^|[\s;|&])(dd\s.*\bof=|rm\s+(-\S*\s+)*-\S*[rR]|rmdev\s.*-\S*d|chpv\s+-C|init\s+[06]\b|mkswap\s|nim\s.*-o\s*remove|Format-Volume|Clear-Disk|Remove-\w+|Restart-Computer|Stop-Computer)/;

const mnOsOf = n => { const t = `${n.title} ${n.tags || ''}`.toLowerCase(); return (/aix|powerha|\bnim\b/.test(t) ? 'A' : '') + (/linux|rocky|ubuntu|rhel|centos|pacemaker|proxmox/.test(t) ? 'L' : ''); };
// 노트 → 소제목마다 한 절차. 코드 상자 안의 '# 주석'은 제목이 아니다. own = 다음 제목 앞까지(찾기), to = 하위 제목까지(보기)
function mnSplit(note){
  const lines = (note.body || '').split(/\r?\n/), secs = [];
  let fence = '';
  lines.forEach((l, i) => {
    const f = l.match(/^\s*(`{3,}|~{3,})/);
    if(f){ if(!fence) fence = f[1]; else if(f[1][0] === fence[0] && f[1].length >= fence.length && !l.trim().slice(f[1].length).trim()) fence = ''; return; }
    const h = !fence && l.match(/^(#{1,6})\s+(.+?)\s*#*\s*$/);
    if(h) secs.push({note, level: h[1].length, title: h[2].replace(/\\([^\w\s])/g, '$1').replace(/[`*]/g, ''), from: i});
  });
  if(!secs.length || lines.slice(0, secs[0].from).join('').trim()) secs.unshift({note, level: 1, title: note.title, from: 0});
  const up = [];
  secs.forEach((s, k) => {
    s.no = k;
    const next = secs[k + 1], after = secs.slice(k + 1).find(x => x.level <= s.level);
    s.own = lines.slice(s.from, next ? next.from : lines.length).join('\n');
    s.text = s.level === 1 ? s.own : lines.slice(s.from, after ? after.from : lines.length).join('\n');     // 맨 위 제목은 문서 전체라 첫머리만
    while(up.length && up[up.length - 1].level >= s.level) up.pop();
    s.path = up.filter(x => x.level > 1).map(x => x.title);
    up.push(s);
  });
  return secs;
}
async function mnLoad(){
  $('mn-body').innerHTML = '<div class="empty">읽는 중…</div>';
  try {
    const get = async u => { const r = await fetch(u, {credentials: 'same-origin'}), d = await r.json().catch(() => ({})); if(!r.ok) throw new Error(r.status === 401 ? '포털 로그인이 만료되었습니다 — 포털에 다시 로그인해 주세요' : d.detail || `오류 ${r.status}`); return d; };
    const me = await get('/api/auth/me');
    mnNotes = await get(`/api/engineers/${me.engineer_id}/technotes`);
  } catch(e){ mnNotes = null; $('mn-body').innerHTML = `<div class="err">기술 노트를 읽지 못했습니다: ${esc(e.message)}</div>`; return; }
  mnSecs = mnNotes.flatMap(mnSplit);
  if(mnCur && mnNotes.some(n => n.id === mnCur.id)) mnShow(); else mnSearch();
}
// 접속한 서버의 OS 를 알게 되면 그 OS 문서를 앞에 둔다
function mnSetOs(os){ mnOs = os === 'AIX' ? 'A' : os === 'Linux' ? 'L' : ''; if(mnNotes && !mnCur) mnSearch(); }

function mnSearch(){
  mnCur = null; mnSave();
  if(!mnNotes) return;
  const q = $('mn-q').value.trim(), words = q.toLowerCase().split(/\s+/).filter(Boolean), pick = $('mn-os').value;
  const okOs = n => !pick || mnOsOf(n).includes(pick), near = n => mnOs && mnOsOf(n).includes(mnOs) ? 1.4 : 1;
  const notes = mnNotes.filter(okOs), el = $('mn-body');
  if(!mnNotes.length){ el.innerHTML = '<div class="empty">내 기술 노트가 없습니다<br>포털 › 기술 노트에 절차를 적어 두면 여기서 찾을 수 있습니다</div>'; return; }
  const row = (h, i) => `<div class="mn-hit" tabindex="0" role="button" onclick="mnOpen(${i})" onkeydown="if(event.key==='Enter') mnOpen(${i})"><div class="t">${h.whole ? '<em>문서</em>' : ''}${mnMark(h.sec.title, words, h.whole ? h.note.title : '')}</div>
    <div class="p">${h.whole ? esc(h.note.tags || h.note.category || '') : esc([h.note.title, ...h.sec.path].join(' › '))}</div>${h.whole ? '' : `<div class="s">${mnSnip(h.sec, words)}</div>`}</div>`;
  if(!words.length){
    mnHits = [...notes].sort((a, b) => near(b) - near(a)).map(n => ({note: n, sec: mnSecs.find(s => s.note === n), whole: true}));
    el.innerHTML = `<div class="mn-info">내 기술 노트 ${notes.length}건${mnOs && !pick ? ` · 접속한 서버(${mnOs === 'A' ? 'AIX' : 'Linux'}) 문서 먼저` : ''}</div>` + mnHits.map(row).join('');
    return;
  }
  const scored = mnSecs.filter(s => okOs(s.note)).map(s => {
    const T = s.title.toLowerCase(), P = s.path.join(' ').toLowerCase(), N = `${s.note.title} ${s.note.tags || ''}`.toLowerCase(), O = s.own.toLowerCase();
    let sc = 0, n = 0, here = 0;
    words.forEach(w => { const inT = T.includes(w), c = O.split(w).length - 1, v = (inT ? 10 : 0) + (P.includes(w) ? 5 : 0) + (N.includes(w) ? 4 : 0) + Math.min(c, 4); if(v) n++; if(inT || c) here++; sc += v; });
    if(/목차|개요|참고/.test(T) || s.level === 1) sc *= .3;                  // 문서 머리말·목차보다 실제 절차 먼저
    return {note: s.note, sec: s, n, here, sc: sc * near(s.note)};
  }).filter(x => x.here);                                            // 노트 제목에만 있는 낱말로 모든 절차가 나오지 않게
  const best = Math.max(0, ...scored.map(x => x.n)), part = best < words.length;
  const docs = part ? [] : notes.filter(n => words.every(w => `${n.title} ${n.tags || ''}`.toLowerCase().includes(w))).sort((a, b) => near(b) - near(a)).map(n => ({note: n, sec: mnSecs.find(s => s.note === n), whole: true}));
  const secs = scored.filter(x => x.n === best).sort((a, b) => b.sc - a.sc);
  mnHits = [...docs.slice(0, 5), ...secs.slice(0, 40)];
  el.innerHTML = !mnHits.length ? `<div class="empty">"${esc(q)}"(으)로 찾은 내용이 없습니다<br>낱말을 줄이거나 명령 이름(예: lvextend)으로 찾아보세요</div>`
    : `<div class="mn-info">${part ? '낱말이 모두 든 곳은 없어 일부만 맞는 결과입니다 · ' : ''}절차 ${secs.length}곳${secs.length > 40 ? ' 중 40곳' : ''}</div>` + mnHits.map(row).join('');
  el.scrollTop = 0;
}
// 찾은 낱말 굵게 (먼저 나누고 조각마다 esc)
function mnMark(text, words, alt){
  const s = alt || text; if(!words.length) return esc(s);
  const re = new RegExp('(' + words.map(w => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|') + ')', 'ig');
  return s.split(re).map((x, i) => i % 2 ? `<b>${esc(x)}</b>` : esc(x)).join('');
}
function mnSnip(s, words){
  const lines = s.own.split('\n').slice(1).map(x => x.trim()).filter(x => x && !/^(```|~~~|\|?\s*[-:| ]+$)/.test(x))
    .map(x => x.replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/^[>|\s]+|[|\s]+$|[`*]/g, '').replace(/\s*\|\s*/g, ' · '));
  const l = lines.find(x => words.some(w => x.toLowerCase().includes(w))) || lines[0] || '';
  const at = Math.max(0, Math.min(...words.map(w => l.toLowerCase().indexOf(w)).filter(x => x >= 0), l.length) - 40);
  return mnMark((at && at < l.length ? '…' : '') + l.slice(at < l.length ? at : 0).slice(0, 110), words);
}
function mnOpen(i){ const h = mnHits[i]; if(!h) return; mnCur = {id: h.note.id, sec: h.sec.no, whole: !!h.whole}; mnShow(); }
function mnWhole(on){ mnCur.whole = on; mnShow(); }
function mnShow(){
  const note = mnNotes.find(n => n.id === mnCur.id), mine = mnSecs.filter(s => s.note === note), sec = mine[mnCur.sec] || mine[0], el = $('mn-body');
  mnSave();
  el.innerHTML = `<div class="mn-top"><button onclick="mnSearch()">← 목록</button><span class="sp"></span>${mnCur.whole
      ? `<select id="mn-toc" aria-label="소제목으로 가기" onchange="mnGo(+this.value)">${mine.map(s => `<option value="${s.no}">${'\u00a0'.repeat(Math.max(0, s.level - 1) * 2)}${esc(s.title)}</option>`).join('')}</select>`
      : `<button onclick="mnWhole(true)">전체 문서</button>`}</div>
    <div class="mn-path">${esc([note.title, ...(mnCur.whole ? [] : sec.path)].join(' › '))}</div><div class="mn-md" id="mn-md"></div>`;
  const md = $('mn-md');
  _tnRender(md, mnCur.whole ? note.body : sec.text);
  mnDress(md);
  el.scrollTop = 0;
  if(mnCur.whole && sec.no) mnGo(sec.no);
}
// 전체 문서에서 그 절차로. 같은 제목이 여럿이면 몇 번째인지로 고른다
function mnGo(no){
  const note = mnNotes.find(n => n.id === mnCur.id), mine = mnSecs.filter(s => s.note === note), s = mine[no]; if(!s) return;
  const flat = x => x.replace(/[`*\s]/g, ''), hs = [...$('mn-md').querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(h => flat(h.textContent) === flat(s.title));
  const h = hs[mine.slice(0, no).filter(x => x.own.startsWith('#') && flat(x.title) === flat(s.title)).length];
  mnCur.sec = no; mnSave(); $('mn-toc').value = no;
  if(h) h.scrollIntoView({block: 'start'}); else $('mn-body').scrollTop = 0;
}
// 명령 상자를 '한 번에 칠 단위'로 나눈다: 줄 끝 \ 이어짐과 heredoc 은 한 묶음, # 주석은 설명
function mnUnits(text){
  const out = []; let cur = null, end = '';
  text.replace(/\n+$/, '').split('\n').forEach(l => {
    if(cur){ cur.push(l); if(end ? l.trim() === end : !/\\\s*$/.test(l)){ cur = null; end = ''; } return; }
    const h = l.match(/<<-?\s*(['"]?)(\w+)\1/), a = [l]; out.push(a);
    if(h && !/^\s*#/.test(l)){ cur = a; end = h[2]; } else if(/\\\s*$/.test(l)) cur = a;
  });
  return out.map(a => a.join('\n'));
}
function mnDress(root){
  root.querySelectorAll('pre').forEach(pre => {
    const code = pre.querySelector('code') || pre, lang = ((code.className || '').match(/language-(\S+)/) || [])[1] || '', text = code.textContent.replace(/\n+$/, '');
    const box = document.createElement('div'), isCmd = MN_CMD.test(lang), units = isCmd ? mnUnits(text) : [], cmds = units.filter(u => u.trim() && !/^\s*#/.test(u));
    box.className = isCmd ? 'mn-cmd' : 'mn-out';
    if(!isCmd) box.appendChild(Object.assign(document.createElement('pre'), {textContent: text}));
    units.forEach(u => {
      const d = document.createElement('div');
      d.textContent = u || ' ';
      if(!u.trim() || /^\s*#/.test(u)) d.className = 'c';
      else {
        const bare = u.replace(/^\$ /, ''), risk = MN_RISK.test(bare.replace(/\s#.*$/gm, ''));                             // 앞의 '$ ' 는 프롬프트 표시
        d.className = 'u' + (risk ? ' risk' : ''); d.tabIndex = 0; d.setAttribute('role', 'button');
        d.title = (risk ? '주의: 데이터가 지워지거나 서버가 멈출 수 있는 명령입니다 — 대상을 꼭 확인하세요\n' : '') + '눌러서 이 명령 복사';
        d.onclick = () => { if(!String(getSelection())) mnCopy(bare, d); };     // 일부만 끌어 고르는 중이면 그대로 둠
        d.onkeydown = e => { if(e.key === 'Enter') mnCopy(bare, d); };
      }
      box.appendChild(d);
    });
    if(!isCmd || cmds.length > 1){
      const b = Object.assign(document.createElement('button'), {className: 'all', textContent: isCmd ? '모두 복사' : '복사'});
      b.onclick = () => mnCopy(text, box, isCmd ? cmds.length : 1);
      box.prepend(b);
    }
    pre.replaceWith(box);
  });
  root.querySelectorAll('code').forEach(c => { c.classList.add('i'); c.title = '눌러서 복사'; c.onclick = () => { if(!String(getSelection())) mnCopy(c.textContent, c); }; });
}
async function mnCopy(text, el, n){
  text = text.replace(/\s+$/, '');                                      // 끝 줄바꿈이 있으면 붙여넣는 순간 실행된다
  let ok = true;
  try { await navigator.clipboard.writeText(text); }
  catch(e){ const t = Object.assign(document.createElement('textarea'), {value: text}); document.body.appendChild(t); t.select(); ok = document.execCommand('copy'); t.remove(); }
  const m = $('mn-msg');
  m.textContent = !ok ? '복사하지 못했습니다 — 끌어서 고른 뒤 Ctrl+C 로 복사하세요'
    : n > 1 || text.includes('\n') ? '복사했습니다 — 여러 줄이라 붙여넣으면 앞줄부터 바로 실행됩니다' : '복사했습니다 — 터미널에서 마우스 오른쪽 버튼으로 붙여넣고 값을 확인한 뒤 Enter';
  m.className = !ok || n > 1 || text.includes('\n') ? 'warn' : 'on';
  el.classList.add('done'); setTimeout(() => el.classList.remove('done'), 900);
  clearTimeout(mnCopy.t); mnCopy.t = setTimeout(() => { m.className = ''; }, 5000);
  if(ok && term) term.focus();
}
// 보던 곳은 이 탭에만 기억 ([다시 접속]은 새로고침이라 없으면 처음으로 돌아감)
function mnSave(){ try { sessionStorage.setItem('termManual', JSON.stringify({q: $('mn-q').value, os: $('mn-os').value, cur: mnCur})); } catch(e){} }
function mnStart(){
  try { const s = JSON.parse(sessionStorage.getItem('termManual') || '{}'); $('mn-q').value = s.q || ''; $('mn-os').value = s.os || ''; mnCur = s.cur || null; } catch(e){}
  let t; $('mn-q').addEventListener('input', () => { clearTimeout(t); t = setTimeout(mnSearch, 150); });
  $('mn-q').addEventListener('keydown', e => { if(e.key === 'Escape' && term) term.focus(); if(e.key === 'Enter' && !e.isComposing){ clearTimeout(t); mnSearch(); } });
  mnLoad();
}

// ── 오른쪽 칸(매뉴얼 / 파일) 열고 닫기 · 폭 ──
let sideMan = false, sideTab = 'mn';
const SIDE_MIN = 300, TERM_MIN = 480;                                    // 터미널은 80칸 가까이 남긴다
function sideWidth(){ const f = Number(localStorage.getItem('termSideW')) || 1 / 3; return Math.round(Math.max(SIDE_MIN, Math.min(innerWidth * f, innerWidth - TERM_MIN))); }
function sideDraw(){
  const ft = $('ft').classList.contains('on'), on = sideMan || ft;
  if(sideTab === 'ft' && !ft) sideTab = 'mn'; else if(sideTab === 'mn' && !sideMan) sideTab = 'ft';
  $('side').style.display = on ? '' : 'none';
  document.documentElement.style.setProperty('--side', on ? sideWidth() + 'px' : '0px');
  $('mn').style.display = sideTab === 'mn' ? '' : 'none'; $('ft').style.display = ft && sideTab === 'ft' ? 'flex' : 'none';
  $('side-t').textContent = sideTab === 'mn' ? '작업 매뉴얼' : '파일 주고받기';
  $('b-mn').classList.toggle('on', on && sideTab === 'mn'); $('b-ft').classList.toggle('on', on && sideTab === 'ft');
  if(fit) setTimeout(() => fit.fit(), 30);
}
// 막대의 [매뉴얼] (칸 안에는 탭을 두지 않음 — 여는 곳은 막대 버튼 하나, 사용자 결정). 열림·접힘은 이 브라우저에 기억
function manToggle(on){
  on = on === undefined ? !(sideMan && sideTab === 'mn') : on;
  sideMan = on; if(on) sideTab = 'mn';
  localStorage.setItem('termSide', on ? '1' : '0');
  if(on && !mnNotes) mnStartOnce();
  sideDraw();
  if(on) $('mn-q').focus(); else if(term) term.focus();
}
function sideClose(){ sideMan = false; localStorage.setItem('termSide', '0'); $('ft').classList.remove('on'); sideDraw(); if(term) term.focus(); }
let mnBegan = false;
function mnStartOnce(){ if(mnBegan) mnLoad(); else { mnBegan = true; mnStart(); } }
function sideStart(){                                                    // startSSH 가 터미널 크기를 재기 전에 부름
  $('b-mn').style.display = '';
  sideMan = localStorage.getItem('termSide') !== '0';                    // 처음에는 열린 상태 (사용자 결정)
  sideDraw(); if(sideMan) mnStartOnce();
  const g = $('side-grip'); let raf = 0;
  g.onpointerdown = e => { e.preventDefault(); g.setPointerCapture(e.pointerId); g.classList.add('on'); };
  g.onpointermove = e => { if(!g.classList.contains('on')) return; localStorage.setItem('termSideW', ((innerWidth - e.clientX) / innerWidth).toFixed(4));
    cancelAnimationFrame(raf); raf = requestAnimationFrame(() => document.documentElement.style.setProperty('--side', sideWidth() + 'px')); };
  g.onpointerup = g.onpointercancel = () => { if(!g.classList.contains('on')) return; g.classList.remove('on'); sideDraw(); if(term) term.focus(); };   // 터미널 크기는 놓을 때 한 번만 맞춤
  g.ondblclick = () => { localStorage.removeItem('termSideW'); sideDraw(); };
  addEventListener('resize', sideDraw);
}
