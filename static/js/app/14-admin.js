// SE Portal 화면 스크립트 — 개발 체크리스트 · 포털 기획서 (관리자)
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── DEVELOPMENT CHECKLIST ─────────────────
let _currentDevTab = 'all';
let _devCat = null;          // 선택한 분야('' = 전체, null = 아직 안 고름)
let _devOpen = new Set();    // 설명을 펼친 항목 id
let _devOpenAll = false;
const _devName = c => String(c || '').replace(/^[^0-9A-Za-z가-힣]+/, '');   // 분야 이름 앞의 그림 문자 제거
function devSetCat(cat){ _devCat = cat; renderDevChecklist(); const m = document.querySelector('.main'); if(m) m.scrollTop = 0; }
function devToggle(id){ _devOpen.has(id) ? _devOpen.delete(id) : _devOpen.add(id); renderDevChecklist(); }
function devToggleAll(){ _devOpenAll = !_devOpenAll; _devOpen.clear(); renderDevChecklist(); }

// ── 포털 기획서 (관리자만, /api/dev/plan) ──
let _planText = '';
async function renderPortalPlan(){
  try {
    const d = await api.get('/api/dev/plan');
    _planText = d.text || '';
    $('plan-updated').textContent = d.updated ? `수정 ${d.updated}` : '';
    if(_planText) _tnRender($('plan-body'), _planText);
    else $('plan-body').innerHTML = '<div class="empty">작성된 기획서가 없습니다</div>';
  } catch(e) {
    $('plan-body').innerHTML = '<div class="empty">기획서를 불러오지 못했습니다</div>';
  }
}
function openPlanEdit(){
  $('plan-text').value = _planText;
  openModal('modal-portal-plan');
}
async function savePlan(){
  const r = await fetch('/api/dev/plan', {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({text: $('plan-text').value})});
  if(!r.ok){ toast((await r.json().catch(() => ({}))).detail || '저장하지 못했습니다'); return; }
  closeModal('modal-portal-plan'); toast('저장했습니다');
  renderPortalPlan();
}

async function loadDevChecklist() {
  try {
    _devChecklist = await api.get('/api/dev/checklist');
    renderDevChecklist();
  } catch (e) {
    console.error('체크리스트 로드 실패:', e);
  }
}

function switchDevTab(tab) { _currentDevTab = tab; renderDevChecklist(); }

function renderDevChecklist() {
  const sections = _devChecklist.sections || [];
  const content = $('dev-checklist-content');
  const statusMap = { completed: '완료', 'in-progress': '진행중', planned: '예정' };
  const byStatus = items => _currentDevTab === 'all' ? items : items.filter(i => i.status === statusMap[_currentDevTab]);
  const cnt = (items, st) => items.filter(i => i.status === st).length;

  if (_devCat === null || (_devCat !== '' && !sections.some(s => s.category === _devCat))) _devCat = sections.length ? sections[0].category : '';
  const allItems = sections.flatMap(s => s.items || []);
  const scope = _devCat ? ((sections.find(s => s.category === _devCat) || {}).items || []) : allItems;

  // 맨 위 한 줄 요약: 전체 진행률
  const tDone = cnt(allItems, '완료'), tPct = allItems.length ? Math.round(tDone / allItems.length * 100) : 0;
  $('dev-summary').innerHTML = `<span class="dv-sum-text">전체 <b>${allItems.length}</b>개 중 <b>${tDone}</b>개 완료</span>
    <span class="dv-sum-bar"><i style="width:${tPct}%"></i></span><span class="dv-sum-pct">${tPct}%</span>`;

  // 왼쪽 분야 목록
  const catRow = (key, label, items) => {
    const done = cnt(items, '완료'), pct = items.length ? Math.round(done / items.length * 100) : 0;
    return `<button type="button" class="dv-cat ${_devCat === key ? 'active' : ''} ${byStatus(items).length ? '' : 'none'} ${items.length && done === items.length ? 'full' : ''}" data-cat="${esc(key)}" onclick="devSetCat(this.dataset.cat)">
      <span class="dv-cat-name">${esc(label)}</span>
      <span class="dv-cat-bar"><i style="width:${pct}%"></i></span>
      <span class="dv-cat-cnt">${done}/${items.length}</span>
    </button>`;
  };
  $('dev-cats').innerHTML = `<div class="dv-cats-title">분야</div>` + catRow('', '전체', allItems) + sections.map(s => catRow(s.category, _devName(s.category), s.items || [])).join('');

  // 오른쪽 표
  const tabs = [['all', '전체', scope.length], ['completed', '완료', cnt(scope, '완료')], ['in-progress', '진행중', cnt(scope, '진행중')], ['planned', '예정', cnt(scope, '예정')]];
  const stCls = { '완료': 'done', '진행중': 'doing', '예정': 'todo' };
  const prCls = { '필수': 'must', '권장': 'rec', '선택': 'opt' };
  const rowHtml = item => {
    const open = _devOpenAll || _devOpen.has(item.id);
    return `<tr class="dv-row ${open ? 'open' : ''}" data-id="${esc(item.id)}" onclick="devToggle(this.dataset.id)">
      <td class="dv-c-st"><select class="dv-st ${stCls[item.status] || 'todo'}" data-id="${esc(item.id)}" onclick="event.stopPropagation()" onchange="changeDevItemStatus(this.dataset.id, this.value)">
        ${['완료', '진행중', '예정'].map(v => `<option ${v === item.status ? 'selected' : ''}>${v}</option>`).join('')}</select></td>
      <td class="dv-c-task"><div class="dv-task">${esc(item.task)}</div>${item.desc ? `<div class="dv-desc">${esc(item.desc)}</div>` : ''}
        ${open ? `<div class="dv-more">
          ${item.why ? `<div><span>왜 필요한가</span>${esc(item.why)}</div>` : ''}
          ${item.notes ? `<div class="memo"><span>개발 메모</span>${esc(item.notes)}</div>` : ''}
          ${!item.why && !item.notes ? '<div class="memo">추가 설명이 없습니다</div>' : ''}</div>` : ''}</td>
      <td class="dv-c-pr"><span class="dv-pr ${prCls[item.priority] || 'opt'}">${esc(item.priority || '-')}</span></td>
      <td class="dv-c-arrow">${open ? '▴' : '▾'}</td>
    </tr>`;
  };
  let body = '';
  sections.forEach(sec => {
    if (_devCat && sec.category !== _devCat) return;
    const items = byStatus(sec.items || []);
    if (!items.length) return;
    if (!_devCat) body += `<tr class="dv-group"><td colspan="4">${esc(_devName(sec.category))}<span>${cnt(sec.items || [], '완료')}/${(sec.items || []).length} 완료</span></td></tr>`;
    body += items.map(rowHtml).join('');
  });

  content.innerHTML = `<div class="dv-panel">
    <div class="dv-panel-head">
      <span class="dv-panel-title">${esc(_devCat ? _devName(_devCat) : '전체 분야')}</span>
      <span class="dv-panel-sub">${cnt(scope, '완료')}/${scope.length} 완료</span>
      <div class="svh-tabs dv-tabs">${tabs.map(([k, l, n]) => `<button class="svh-tab ${_currentDevTab === k ? 'active' : ''}" onclick="switchDevTab('${k}')">${l} ${n}</button>`).join('')}</div>
      <button class="btn btn-sm" onclick="devToggleAll()">${_devOpenAll ? '설명 접기' : '설명 모두 펼치기'}</button>
    </div>
    ${body ? `<table class="dv-tbl"><thead><tr><th class="dv-c-st">상태</th><th>항목</th><th class="dv-c-pr">중요도</th><th class="dv-c-arrow"></th></tr></thead><tbody>${body}</tbody></table>
      <div class="dv-foot">항목을 누르면 필요한 이유와 개발 메모가 펼쳐집니다 · 상태는 왼쪽 칸에서 바로 바꿀 수 있습니다</div>`
      : '<div class="dv-empty">해당 상태의 항목이 없습니다</div>'}
  </div>`;
}

async function changeDevItemStatus(itemId, newStatus) {
  try {
    await api.patch(`/api/dev/checklist/item/${itemId}`, { status: newStatus });
    await loadDevChecklist();
    toast(`상태가 변경되었습니다: ${newStatus}`);
  } catch (e) {
    toast('업데이트 실패');
    console.error(e);
  }
}


