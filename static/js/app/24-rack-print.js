// SE Portal 화면 스크립트 — 랙 A4 출력
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── 랙 앞문 부착용 A4 출력 (새 창 → 인쇄/PDF로 저장) ──────────────
// 랙 1개 = A4 세로 1장: 위 랙 이름·사이트·전산실·위치·사용 U / 왼쪽 랙 그림(장비 앞면) / 오른쪽 표(U · 시스템명 · 장비명)가
// U 줄에 맞춰 나란히 / 아래 출력일. S/N 은 넣지 않는다(고객사 랙에 붙임). all = 지금 전산실(탭)의 랙 모두.
function rkPrint(all){
  const rooms = _rkData.rooms, site = (_sites.find(x => x.id === currentSiteId) || {}).name || '';
  const pool = rooms.length ? _rkData.racks.filter(_rkInRoom) : _rkData.racks;
  const onF = r => r.floor_x !== null && r.floor_x !== undefined;
  const racks = all ? pool.slice().sort((a, b) => (onF(b) - onF(a)) || ((a.floor_y ?? 0) - (b.floor_y ?? 0)) || ((a.floor_x ?? 0) - (b.floor_x ?? 0)) || a.name.localeCompare(b.name, 'ko', {numeric: true}))
                    : _rkData.racks.filter(r => r.id === _rkSel);
  if(!racks.length){ toast('출력할 랙이 없습니다'); return; }
  const today = _ymd(new Date());
  const page = r => {
    const used = r.items.reduce((n, i) => n + i.u_size, 0), nDev = r.items.filter(i => i.device).length;
    const room = rooms.find(x => x.id === r.room_id);
    const pos = (topU, n) => `top:calc(var(--u) * ${r.size - topU});height:calc(var(--u) * ${n})`;   // topU = 그 칸의 맨 위 U
    let rail = '', items = '', rows = '';
    for(let n = r.size; n >= 1; n--) rail += `<div>${n}</div>`;
    for(let k = 1; k < r.size; k++) items += `<i class="ul" style="top:calc(var(--u) * ${k})"></i>`;   // U 칸 선 (배경 무늬는 소수점 px 에서 들쭉날쭉)
    // 오른쪽 표: 장비 칸 + 이어진 빈 칸은 한 칸으로 묶어 흐리게
    const at = {}; r.items.forEach(i => { for(let u = i.u_pos; u < i.u_pos + i.u_size; u++) at[u] = i; });
    for(let u = r.size; u >= 1;){
      if(at[u]){ u -= at[u].u_size; continue; }
      let lo = u; while(lo > 1 && !at[lo - 1]) lo--;
      const n = u - lo + 1;
      rows += `<div class="row free" style="${pos(u, n)}"><span class="u">${n > 1 ? `${u}<i>–</i>${lo}` : u}</span><span class="sys">${n > 1 ? `빈 칸 ${n}U` : ''}</span><span></span></div>`;
      u = lo - 1;
    }
    r.items.forEach(it => {
      const d = it.device, topU = it.u_pos + it.u_size - 1, p = pos(topU, it.u_size);
      items += `<div class="dev" style="${p}">${_rkFace(it)}</div>`;
      const sys = _rkName(it), model = _rkModel(it) || (_rkMain(it) || !it.label ? '' : it.kind);
      rows += `<div class="row ${_rkMain(it) ? 'on' : 'etc'}${it.u_size > 1 ? ' multi' : ''}" style="${p}">
        <span class="u">${it.u_size > 1 ? `${topU}<i>–</i>${it.u_pos}` : it.u_pos}</span><span class="sys">${esc(sys)}</span><span class="mdl">${esc(model)}</span></div>`;
    });
    return `<section class="sheet">
      <header>
        <div class="hl"><div class="name">${esc(r.name)}</div><div class="size">${r.size}U RACK</div></div>
        <div class="hr"><div class="site">${esc(site)}</div>
          <div class="loc">${esc([room ? room.name : '', r.location].filter(Boolean).join(' · ')) || '&nbsp;'}</div>
          <div class="use"><span>사용 <b>${used}</b> / ${r.size}U</span><span>장비 <b>${nDev}</b>대</span></div></div>
      </header>
      <div class="body" style="--u:calc(var(--h) / ${r.size})">
        <div class="hd"><span class="hrack">FRONT</span><span class="u">U</span><span>시스템명</span><span>장비명</span></div>
        <div class="grid">
          <div class="rack"><div class="rail">${rail}</div><div class="slots">${items}</div><div class="rail r"></div></div>
          <div class="tbl">${rows}</div>
        </div>
      </div>
      <footer><span>${esc(site)} · ${esc(r.name)}</span><span>출력일 ${today} · 장비를 옮기거나 바꾸면 다시 출력해 주세요</span></footer>
    </section>`;
  };
  const css = `
  @page{size:A4 portrait;margin:9mm 10mm}
  *{box-sizing:border-box;-webkit-print-color-adjust:exact;print-color-adjust:exact}
  html,body{margin:0;background:#e2e8f0;font-family:'Malgun Gothic','맑은 고딕','Noto Sans KR','Noto Sans CJK KR',sans-serif;color:#0f172a}
  .bar{position:sticky;top:0;z-index:5;display:flex;gap:10px;align-items:center;padding:10px 16px;background:#fff;border-bottom:1px solid #cbd5e1;font-size:13px}
  .bar button{padding:7px 16px;border:0;border-radius:6px;background:#2563eb;color:#fff;font-weight:700;font-size:13px;cursor:pointer;font-family:inherit}
  .bar span{color:#64748b}
  .sheet{width:190mm;height:279mm;margin:12px auto;background:#fff;display:flex;flex-direction:column;page-break-after:always;break-after:page;overflow:hidden}
  .sheet:last-child{page-break-after:auto;break-after:auto}
  @media screen{.sheet{padding:0;box-shadow:0 2px 10px rgba(15,23,42,.12)}}
  header{display:flex;justify-content:space-between;align-items:flex-end;padding:0 0 3mm;border-bottom:.7mm solid #0f172a}
  .hl .name{font-size:30pt;font-weight:800;letter-spacing:-.6px;line-height:1}
  .hl .size{margin-top:1.6mm;font:700 8.5pt Arial,sans-serif;letter-spacing:1.6px;color:#64748b}
  .hr{text-align:right}
  .hr .site{font-size:12.5pt;font-weight:700}
  .hr .loc{font-size:9.5pt;color:#475569;margin-top:.6mm}
  .hr .use{display:flex;gap:4mm;justify-content:flex-end;font-size:9pt;color:#475569;margin-top:1.2mm}
  .hr .use b{color:#0f172a;font-size:10.5pt}
  .body{flex:1;display:flex;flex-direction:column;padding-top:3.5mm;--h:237mm}
  .hd{display:grid;grid-template-columns:76mm 4mm 14mm 1.55fr 1fr;height:6mm;align-items:end;padding-bottom:1.2mm;font-size:8.5pt;font-weight:700;color:#475569;border-bottom:.35mm solid #0f172a}
  .hd span{padding-left:2.5mm}.hd span:first-child{grid-column:1}.hd .u{grid-column:3;text-align:center;padding:0}
  .hd .hrack{text-align:center;padding:0;font:700 7.5pt Arial,sans-serif;letter-spacing:1.4px;color:#94a3b8}
  .grid{display:grid;grid-template-columns:76mm 4mm 1fr;height:var(--h);margin-top:1.2mm}
  .rack{display:flex;background:#334155;border-radius:.8mm;height:var(--h);grid-column:1}
  .rail{width:6mm;display:flex;flex-direction:column;color:#cbd5e1;font:600 6.3pt Arial,sans-serif}
  .rail div{height:var(--u);display:flex;align-items:center;justify-content:center}
  .rail.r{width:2.5mm}
  .slots{position:relative;flex:1;background:#f8fafc}
  .slots .ul{position:absolute;left:0;right:0;height:0;border-top:.2mm solid #e2e8f0}
  .dev{position:absolute;left:0;right:0;overflow:hidden}
  .dev svg{display:block;width:100%;height:100%}
  .tbl{position:relative;height:var(--h);grid-column:3}
  .row{position:absolute;left:0;right:0;display:grid;grid-template-columns:14mm 1.55fr 1fr;align-items:center;border-bottom:.2mm solid #e2e8f0}
  .row span{padding:0 2.5mm;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .row .u{text-align:center;padding:0;font:700 8pt Arial,sans-serif;color:#0f172a}
  .row .u i{font-style:normal;color:#94a3b8;margin:0 .4mm}
  .row.on,.row.etc{border-bottom:.25mm solid #94a3b8}
  .row.on .sys{font-weight:800;font-size:9.5pt}
  .row.on .mdl{font-size:8.5pt;color:#475569}
  .row.multi .sys{font-size:11pt;white-space:normal;line-height:1.2;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
  .row.multi .mdl{white-space:normal;line-height:1.25;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
  .row.etc .sys{font-size:8.5pt;color:#64748b;font-weight:600}
  .row.etc .mdl{font-size:8pt;color:#94a3b8}
  .row.free .u{color:#94a3b8;font-weight:600;font-size:7pt}
  .row.free .sys{font-size:8pt;color:#94a3b8;letter-spacing:.5px}
  .row.free{border-bottom-color:#94a3b8}
  footer{display:flex;justify-content:space-between;font-size:7.5pt;color:#94a3b8;padding-top:2mm;margin-top:auto}
  @media print{html,body{background:#fff}.bar{display:none}.sheet{margin:0;box-shadow:none}}`;
  const w = window.open('', '_blank');
  if(!w){ toast('팝업이 막혀 있습니다 — 이 사이트의 팝업을 허용해 주세요'); return; }
  w.document.write(`<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>${esc(site)} 랙 실장도</title><style>${css}</style></head><body>
    <div class="bar"><button onclick="window.print()">인쇄 / PDF로 저장</button>
      <span>A4 세로 · 랙 ${racks.length}개 = ${racks.length}장 · 인쇄 창에서 '머리글과 바닥글'을 끄고 배율은 100%(기본)로 두세요</span></div>
    ${RK_DEFS}${racks.map(page).join('')}</body></html>`);
  w.document.close();
}

