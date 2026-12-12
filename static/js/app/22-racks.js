// SE Portal 화면 스크립트 — 랙 실장도 · 전산실 배치도 · 위치 찾기
// static/js/app/ 의 파일들은 index.html 이 번호 순서대로 일반 <script> 로 불러온다(전역 함수·변수 공유, onclick 에서 바로 부름).
// ── 랙 실장도 (사이트 상세 '랙 실장도' 탭, routers/racks.py) ──────────────
// 장비 앞면은 모델명으로 그린다(RACK_PROFILES → RACK_FACES, 19인치 폭 480 × 1U 44 기준 SVG).
// 왼쪽 '랙에 없는 장비'를 끌어다 놓고, 놓인 장비도 끌어서 옮긴다.
const RK_W = 480, RK_U = 44, RK_EAR = 16;
let _rkData = {racks: [], rooms: [], unplaced: []}, _rkDrag = null, _rkFDrag = null, _rkLoading = null;
let _rkRoom = '', _rkSel = '';   // 보고 있는 전산실 ('_none' = 전산실 미지정 랙), 배치도에서 누른 랙
let _rkZoom = (() => { try { return Number(localStorage.getItem('rkZoom')) || 0.5; } catch(e){ return 0.5; } })();
const _rkS = (tag, a, inner='') => `<${tag} ${Object.entries(a).map(([k, v]) => `${k}="${v}"`).join(' ')}>${inner}</${tag}>`;
const RK_DEFS = `<svg width="0" height="0" style="position:absolute"><defs>
  <linearGradient id="rk-metal" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#d7dce2"/><stop offset=".5" stop-color="#aeb6bf"/><stop offset="1" stop-color="#8a939c"/></linearGradient>
  <linearGradient id="rk-black" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3a3f45"/><stop offset=".55" stop-color="#23272b"/><stop offset="1" stop-color="#16191c"/></linearGradient>
  <linearGradient id="rk-carrier" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#2c3137"/><stop offset="1" stop-color="#1b1f23"/></linearGradient>
  <linearGradient id="rk-grey" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#5b636c"/><stop offset="1" stop-color="#3b4249"/></linearGradient>
  <pattern id="rk-hex" width="7" height="12" patternUnits="userSpaceOnUse"><path d="M3.5 0 L7 2 L7 6 L3.5 8 L0 6 L0 2Z" fill="#0d0f11" stroke="#3a4047" stroke-width=".8"/></pattern>
  <pattern id="rk-holes" width="6" height="6" patternUnits="userSpaceOnUse"><rect width="6" height="6" fill="#1d2125"/><circle cx="3" cy="3" r="1.7" fill="#07080a"/></pattern>
  <pattern id="rk-slots" width="5" height="10" patternUnits="userSpaceOnUse"><rect width="5" height="10" fill="#262a2f"/><rect x="1.5" y="1" width="2" height="8" rx="1" fill="#0a0b0d"/></pattern>
</defs></svg>`;
const RK = {
  led: (x, y, c='#22c55e', r=1.8) => _rkS('circle', {cx:x, cy:y, r, fill:c}) + _rkS('circle', {cx:x, cy:y, r:r+1.6, fill:c, opacity:.18}),
  ears(h, col='url(#rk-metal)'){
    const e = x => _rkS('rect', {x, y:1, width:RK_EAR, height:h-2, rx:2, fill:col, stroke:'#5b636c', 'stroke-width':.6})
      + [h/2 - (h > RK_U ? RK_U/2 : 0), h/2 + (h > RK_U ? RK_U/2 : 0)].map(y => _rkS('circle', {cx:x+RK_EAR/2, cy:y, r:3, fill:'#4b535b', stroke:'#c5ccd3', 'stroke-width':.8})).join('');
    return e(0) + e(RK_W-RK_EAR);
  },
  body: (h, fill='url(#rk-black)') => _rkS('rect', {x:RK_EAR, y:1, width:RK_W-2*RK_EAR, height:h-2, fill, stroke:'#0b0c0e', 'stroke-width':1}),
  label: (x, y, t, c='#cbd5e1', sz=8.5) => _rkS('text', {x, y, 'font-size':sz, fill:c, 'font-family':'Arial,sans-serif', 'font-weight':700}, esc(t)),
  sff(x, y, w, h, n, latch='#9aa4ae'){   // 2.5인치 세로 디스크 칸
    const dw = w / n; let s = '';
    for(let i = 0; i < n; i++){
      const dx = x + i*dw;
      s += _rkS('rect', {x:dx+.6, y, width:dw-1.2, height:h, rx:1.2, fill:'url(#rk-carrier)', stroke:'#0b0c0e', 'stroke-width':.6})
        + _rkS('rect', {x:dx+dw*.22, y:y+h*.12, width:dw*.56, height:h*.5, fill:'url(#rk-slots)', opacity:.9})
        + _rkS('rect', {x:dx+dw*.2, y:y+h*.7, width:dw*.6, height:h*.22, rx:1, fill:latch})
        + RK.led(dx+dw*.35, y+h*.06+1, '#22c55e', 1.1) + RK.led(dx+dw*.65, y+h*.06+1, '#38bdf8', 1.1);
    }
    return s;
  },
  lff(x, y, w, h, cols, rows, latch='#9aa4ae'){   // 3.5인치 가로 디스크 칸
    const cw = w/cols, rh = h/rows; let s = '';
    for(let r = 0; r < rows; r++) for(let c = 0; c < cols; c++){
      const dx = x + c*cw, dy = y + r*rh;
      s += _rkS('rect', {x:dx+.8, y:dy+.8, width:cw-1.6, height:rh-1.6, rx:1.5, fill:'url(#rk-carrier)', stroke:'#0b0c0e', 'stroke-width':.6})
        + _rkS('rect', {x:dx+cw*.08, y:dy+rh*.22, width:cw*.62, height:rh*.56, fill:'url(#rk-slots)'})
        + _rkS('rect', {x:dx+cw*.74, y:dy+rh*.2, width:cw*.18, height:rh*.6, rx:1.5, fill:latch})
        + RK.led(dx+cw*.82, dy+rh*.12+1, '#22c55e', 1.1);
    }
    return s;
  },
  sfp(x, y, n, rows, group, pw=13, ph=9){   // SFP 포트
    let s = ''; const per = n/rows;
    for(let r = 0; r < rows; r++) for(let i = 0; i < per; i++){
      const gx = x + i*(pw+2) + Math.floor(i/group)*7, gy = y + r*(ph+5);
      s += _rkS('rect', {x:gx, y:gy, width:pw, height:ph, rx:.8, fill:'#0a0b0d', stroke:'#9aa4ae', 'stroke-width':.8})
        + _rkS('rect', {x:gx+2, y:gy+2, width:pw-4, height:ph-4, fill:'#1d2228'})
        + RK.led(gx+pw/2, r ? gy+ph+2.3 : gy-2.3, (i*7+r*3) % 5 ? '#22c55e' : '#334155', .9);
    }
    return s;
  },
  rj45(x, y, n, rows, group, pw=13){
    let s = ''; const per = n/rows;
    for(let r = 0; r < rows; r++) for(let i = 0; i < per; i++){
      const gx = x + i*(pw+2) + Math.floor(i/group)*6, gy = y + r*13;
      s += _rkS('rect', {x:gx, y:gy, width:pw, height:11, rx:1, fill:'#0a0b0d', stroke:'#7c858f', 'stroke-width':.7})
        + _rkS('rect', {x:gx+3, y:gy+7, width:pw-6, height:3, fill:'#7c858f'});
    }
    return s;
  },
  ctrl(x, y, h, accent){   // 전원 버튼·상태 LED·USB
    return _rkS('rect', {x, y, width:22, height:h, rx:2, fill:'#15181b', stroke:'#3a4047', 'stroke-width':.6})
      + _rkS('circle', {cx:x+11, cy:y+9, r:4.2, fill:'#0b0c0e', stroke:accent, 'stroke-width':1.4})
      + RK.led(x+6, y+20, '#22c55e', 1.3) + RK.led(x+16, y+20, '#38bdf8', 1.3)
      + (h > 34 ? _rkS('rect', {x:x+5, y:y+h-12, width:12, height:5, rx:1, fill:'#0b0c0e', stroke:'#6b7480', 'stroke-width':.6}) : '');
  },
};
// 모양별 앞면 (m = 모델명, u = 높이). 모양을 늘리면 RACK_PROFILES 에 모델 규칙도 넣는다.
const RACK_FACES = {
  dell2u: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-black)') + RK.body(h) + RK.ctrl(RK_EAR+4, 6, h-12, '#4ba3e3')
    + RK.sff(RK_EAR+30, 6, RK_W-2*RK_EAR-66, h-12, 24, '#8d99a6') + _rkS('rect', {x:RK_W-RK_EAR-32, y:6, width:28, height:h-12, rx:2, fill:'url(#rk-hex)'})
    + RK.label(RK_EAR+3, h-3, m, '#9fb3c8', 7); },
  dell1u: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-black)') + RK.body(h) + RK.ctrl(RK_EAR+4, 4, h-8, '#4ba3e3')
    + RK.sff(RK_EAR+30, 4, 260, h-8, 10, '#8d99a6') + _rkS('rect', {x:RK_EAR+296, y:4, width:RK_W-2*RK_EAR-300, height:h-8, rx:2, fill:'url(#rk-hex)'})
    + RK.label(RK_W-RK_EAR-70, h-5, m, '#9fb3c8', 7); },
  dell4u: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-black)') + RK.body(h) + RK.ctrl(RK_EAR+4, 6, 60, '#4ba3e3')
    + RK.sff(RK_EAR+30, 6, RK_W-2*RK_EAR-36, 80, 24, '#8d99a6') + _rkS('rect', {x:RK_EAR+4, y:94, width:RK_W-2*RK_EAR-8, height:h-100, rx:2, fill:'url(#rk-hex)'})
    + RK.label(RK_EAR+8, h-8, m, '#9fb3c8', 9); },
  lenovo2u: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-black)') + RK.body(h) + RK.sff(RK_EAR+6, 6, 190, h-12, 8, '#e0823a')
    + _rkS('rect', {x:RK_EAR+202, y:6, width:170, height:h-12, fill:'url(#rk-holes)'}) + RK.ctrl(RK_W-RK_EAR-28, 6, h-12, '#4ba3e3')
    + _rkS('rect', {x:RK_EAR+202, y:h-16, width:170, height:10, fill:'#111'}) + RK.label(RK_EAR+206, h-8, m, '#e5e7eb', 7.5); },
  lenovo1u: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-black)') + RK.body(h) + RK.sff(RK_EAR+6, 4, 240, h-8, 10, '#e0823a')
    + _rkS('rect', {x:RK_EAR+252, y:4, width:RK_W-2*RK_EAR-286, height:h-8, fill:'url(#rk-holes)'}) + RK.ctrl(RK_W-RK_EAR-28, 4, h-8, '#4ba3e3')
    + RK.label(RK_EAR+256, h-6, m, '#e5e7eb', 7); },
  hpe2u: (m, u) => { const h = u*RK_U; return RK.ears(h) + RK.body(h, 'url(#rk-metal)')
    + _rkS('rect', {x:RK_EAR+4, y:6, width:RK_W-2*RK_EAR-8, height:h-12, rx:2, fill:'url(#rk-holes)', opacity:.45})
    + RK.sff(RK_EAR+120, 8, 210, h-16, 8, '#7b2445') + RK.ctrl(RK_EAR+8, 8, h-16, '#22c55e')
    + _rkS('rect', {x:RK_W-RK_EAR-120, y:h/2-7, width:96, height:14, rx:2, fill:'#d9dee4', stroke:'#7c858f', 'stroke-width':.6})
    + RK.label(RK_W-RK_EAR-114, h/2+3, m, '#334155', 7.5); },
  hpe1u: (m, u) => { const h = u*RK_U; return RK.ears(h) + RK.body(h, 'url(#rk-metal)') + RK.ctrl(RK_EAR+6, 4, h-8, '#22c55e')
    + RK.sff(RK_EAR+34, 4, 250, h-8, 10, '#7b2445') + _rkS('rect', {x:RK_EAR+290, y:4, width:RK_W-2*RK_EAR-294, height:h-8, rx:2, fill:'url(#rk-holes)', opacity:.45})
    + RK.label(RK_EAR+296, h-6, m, '#1e293b', 7); },
  power2u: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-black)') + RK.body(h)
    + _rkS('rect', {x:RK_EAR+4, y:6, width:RK_W-2*RK_EAR-120, height:h-12, fill:'url(#rk-holes)'})
    + RK.sff(RK_W-RK_EAR-112, 8, 82, h-16, 4, '#3b82f6') + RK.ctrl(RK_W-RK_EAR-28, 8, h-16, '#3b82f6')
    + _rkS('rect', {x:RK_EAR+4, y:h-14, width:130, height:8, fill:'#0b0c0e'}) + RK.label(RK_EAR+8, h-7.5, 'Power ' + m, '#93c5fd', 7); },
  power4u: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-black)') + RK.body(h)
    + _rkS('rect', {x:RK_EAR+4, y:6, width:RK_W-2*RK_EAR-8, height:h-56, fill:'url(#rk-holes)'})
    + RK.sff(RK_EAR+8, h-46, 160, 38, 8, '#3b82f6') + RK.ctrl(RK_W-RK_EAR-28, h-46, 38, '#3b82f6')
    + _rkS('rect', {x:RK_EAR+180, y:h-40, width:220, height:26, fill:'#0b0c0e'}) + RK.label(RK_EAR+188, h-23, 'Power ' + m, '#93c5fd', 10); },
  stor2u: (m, u) => { const h = u*RK_U;   // 24×2.5" 디스크 앞면 (V7000·FlashSystem 등), 양쪽 귀 상태 LED
    const el = x => RK.led(x, 16, '#22c55e', 1.6) + RK.led(x, 28, '#38bdf8', 1.6) + RK.led(x, 40, '#f59e0b', 1.6);
    return RK.ears(h, 'url(#rk-black)') + RK.body(h) + el(RK_EAR/2) + el(RK_W-RK_EAR/2)
      + RK.sff(RK_EAR+4, 5, RK_W-2*RK_EAR-8, h-10, 24, '#6b7480') + RK.label(RK_EAR+6, h-2.5, m, '#9fb3c8', 6.5); },
  storlff: (m, u) => { const h = u*RK_U;   // 3.5" 디스크 선반 (12칸/2U)
    return RK.ears(h, 'url(#rk-black)') + RK.body(h) + RK.lff(RK_EAR+4, 4, RK_W-2*RK_EAR-8, h-8, 4, Math.max(1, Math.round(u*1.5)), '#6b7480')
      + RK.label(RK_EAR+6, h-2, m, '#9fb3c8', 6.5); },
  san24: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-grey)') + RK.body(h, 'url(#rk-grey)')
    + _rkS('rect', {x:RK_EAR+6, y:8, width:44, height:h-16, rx:2, fill:'#2a2f35'})
    + RK.rj45(RK_EAR+10, 11, 1, 1, 1) + _rkS('rect', {x:RK_EAR+28, y:12, width:16, height:9, rx:1, fill:'#0a0b0d', stroke:'#7c858f', 'stroke-width':.6})
    + RK.label(RK_EAR+9, h-9, 'MGMT', '#9aa4ae', 6) + RK.sfp(RK_EAR+70, 9, 24, 2, 4) + RK.label(RK_W-RK_EAR-96, h-6, m, '#e5e7eb', 7)
    + RK.led(RK_W-RK_EAR-14, 12, '#22c55e', 1.6) + RK.led(RK_W-RK_EAR-14, 22, '#22c55e', 1.6); },
  san48: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-metal)') + RK.body(h, 'url(#rk-metal)')
    + _rkS('rect', {x:RK_EAR+4, y:5, width:RK_W-2*RK_EAR-8, height:h-10, rx:2, fill:'#3b4249'})
    + RK.sfp(RK_EAR+10, 8, 48, 2, 8, 11, 8.5) + RK.label(RK_W-RK_EAR-82, h-7.5, m, '#e5e7eb', 7); },
  net48: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-black)') + RK.body(h)
    + RK.rj45(RK_EAR+8, 8, 48, 2, 8, 11.5) + RK.sfp(RK_W-RK_EAR-62, 8, 4, 2, 2, 12, 9)
    + RK.label(RK_W-RK_EAR-62, h-3, m, '#cbd5e1', 6.5); },
  tape3u: (m, u) => { const h = u*RK_U;
    const mag = x => _rkS('rect', {x, y:6, width:170, height:h-12, rx:3, fill:'url(#rk-black)', stroke:'#0b0c0e'})
      + _rkS('rect', {x:x+10, y:16, width:150, height:h-50, fill:'url(#rk-slots)', opacity:.7}) + _rkS('rect', {x:x+60, y:h-30, width:50, height:12, rx:5, fill:'#4b535b'});
    return RK.ears(h, 'url(#rk-black)') + RK.body(h) + mag(RK_EAR+4) + mag(RK_W-RK_EAR-174)
      + _rkS('rect', {x:RK_EAR+180, y:16, width:72, height:50, rx:3, fill:'#0b1220', stroke:'#3b82f6', 'stroke-width':1})
      + _rkS('rect', {x:RK_EAR+186, y:22, width:60, height:30, fill:'#1e3a5f'}) + RK.label(RK_EAR+190, 40, m.split(/[\s(]/)[0], '#93c5fd', 8)
      + RK.led(RK_EAR+200, 60, '#22c55e', 2) + RK.led(RK_EAR+216, 60, '#f59e0b', 2) + _rkS('rect', {x:RK_EAR+186, y:84, width:60, height:8, rx:2, fill:'#0a0b0d'}); },
  tape2u: (m, u) => { const h = u*RK_U;
    const mag = x => _rkS('rect', {x, y:5, width:150, height:h-10, rx:2, fill:'url(#rk-grey)', stroke:'#22262a'}) + _rkS('rect', {x:x+55, y:h-20, width:40, height:9, rx:4, fill:'#2a2f35'});
    return RK.ears(h) + RK.body(h, 'url(#rk-metal)') + mag(RK_EAR+4) + mag(RK_W-RK_EAR-154)
      + _rkS('rect', {x:RK_EAR+160, y:10, width:116, height:26, rx:2, fill:'#0b1220'}) + RK.label(RK_EAR+166, 27, m.split(/[\s(]/).slice(0, 2).join(' '), '#86efac', 8)
      + _rkS('rect', {x:RK_EAR+170, y:50, width:96, height:10, rx:2, fill:'#0a0b0d'}) + RK.led(RK_EAR+176, 72, '#22c55e', 1.6); },
  server: (m, u) => { const h = u*RK_U;   // 모르는 서버
    return RK.ears(h, 'url(#rk-black)') + RK.body(h) + RK.ctrl(RK_EAR+4, 4, Math.min(h-8, 76), '#94a3b8')
      + RK.sff(RK_EAR+30, 4, 200, Math.min(h-8, 80), 8, '#7c858f') + _rkS('rect', {x:RK_EAR+236, y:4, width:RK_W-2*RK_EAR-240, height:h-8, fill:'url(#rk-holes)', opacity:.8})
      + _rkS('rect', {x:RK_EAR+246, y:h/2-8, width:190, height:16, rx:2, fill:'#0b0c0e', stroke:'#475569'}) + RK.label(RK_EAR+252, h/2+3.5, m || '서버', '#e2e8f0', 8.5); },
  iodrawer: (m, u) => { const h = u*RK_U;   // PCIe I/O 드로어 (IBM Power EMX0 등): 좌우 팬·전원 모듈 두 묶음 + 가운데 상태 패널
    const fan = (x, w) => { let f = _rkS('rect', {x, y:6, width:w, height:h-12, rx:2, fill:'#1b1f23', stroke:'#0b0c0e', 'stroke-width':.6});
      const n = 3, cw = w / n, r = Math.min(cw, h-16) * .38;
      for(let i = 0; i < n; i++){ const cx = x + cw*(i+.5), cy = h/2;
        f += _rkS('circle', {cx, cy, r, fill:'url(#rk-slots)', stroke:'#4b535b', 'stroke-width':1}) + _rkS('circle', {cx, cy, r:r*.25, fill:'#3a3f45'}); }
      return f; };
    const mid = RK_W/2, pw = 54;
    return RK.ears(h, 'url(#rk-black)') + RK.body(h) + fan(RK_EAR+6, mid-RK_EAR-pw/2-10) + fan(mid+pw/2+4, mid-RK_EAR-pw/2-10)
      + _rkS('rect', {x:mid-pw/2, y:6, width:pw, height:h-12, rx:2, fill:'#2c3137'})
      + RK.led(mid-12, 16, '#22c55e', 1.8) + RK.led(mid, 16, '#38bdf8', 1.8) + RK.led(mid+12, 16, '#f59e0b', 1.8)
      + RK.label(mid-pw/2+5, h-10, (m || 'I/O').slice(0, 9), '#9fb3c8', 7); },
  generic: (m, u) => { const h = u*RK_U;
    return RK.ears(h, 'url(#rk-black)') + RK.body(h) + _rkS('rect', {x:RK_EAR+4, y:5, width:RK_W-2*RK_EAR-8, height:h-10, fill:'url(#rk-holes)', opacity:.6})
      + _rkS('rect', {x:RK_W/2-100, y:h/2-9, width:200, height:18, rx:3, fill:'#0b0c0e', stroke:'#475569'}) + RK.label(RK_W/2-94, h/2+4, m, '#e2e8f0', 9); },
  console: (m, u) => { const h = u*RK_U, W = RK_W - 2*RK_EAR;   // 랙 TFT 콘솔(접힌 LCD 서랍), m 에 KVM 이 있으면 일체형 표시
    const kvm = /kvm|일체/i.test(m || ''), ports = ((m || '').match(/\b(\d{1,2})\s*[xX×]\s*(\d{1,2})\b/) || [])[0] || '';
    const grip = x => _rkS('rect', {x, y:h/2-7, width:30, height:14, rx:7, fill:'#0b0c0e', stroke:'#6b7480', 'stroke-width':1})
      + _rkS('rect', {x:x+6, y:h/2-2, width:18, height:4, rx:2, fill:'#4b535b'});
    let s = RK.ears(h, 'url(#rk-black)') + RK.body(h)
      + _rkS('rect', {x:RK_EAR+44, y:5, width:W-88, height:h-10, rx:2, fill:'url(#rk-grey)', stroke:'#16191c', 'stroke-width':.8})   // 접힌 LCD 덮개
      + _rkS('rect', {x:RK_EAR+44, y:h/2-.5, width:W-88, height:1, fill:'#16191c', opacity:.7})
      + grip(RK_EAR+7) + grip(RK_W-RK_EAR-37)
      + RK.label(RK_EAR+54, h/2-5, kvm ? 'KVM CONSOLE' : 'LCD CONSOLE', '#e2e8f0', 8)
      + RK.led(RK_W-RK_EAR-56, h/2-6, '#22c55e', 1.8) + _rkS('circle', {cx:RK_W-RK_EAR-56, cy:h/2+7, r:3.2, fill:'#0b0c0e', stroke:'#9aa4ae', 'stroke-width':.8});
    if(kvm) s += _rkS('rect', {x:RK_W-RK_EAR-128, y:h/2-9, width:56, height:18, rx:3, fill:'#0b1220', stroke:'#3b82f6', 'stroke-width':.8})
      + RK.label(RK_W-RK_EAR-122, h/2+3.5, ports ? 'KVM ' + ports.replace(/\s|×/g, '').toLowerCase() : 'KVM', '#93c5fd', 8);
    return s; },
  // 장비가 아닌 것
  patch: (m, u) => { const h = u*RK_U; return RK.ears(h, 'url(#rk-black)') + RK.body(h) + RK.rj45(RK_EAR+40, 10, 24, 1, 6) + RK.label(RK_EAR+6, h/2+3, 'PATCH', '#9aa4ae', 7); },
  blank: (m, u) => { const h = u*RK_U; let s = RK.ears(h, 'url(#rk-black)') + RK.body(h, '#1b1e22');
    for(let i = 0; i < u; i++) s += _rkS('rect', {x:RK_EAR+4, y:i*RK_U + RK_U/2 - 1, width:RK_W-2*RK_EAR-8, height:2, fill:'#2c3137'});
    return s; },
  shelf: (m, u) => { const h = u*RK_U; return _rkS('rect', {x:RK_EAR, y:h-8, width:RK_W-2*RK_EAR, height:7, fill:'url(#rk-metal)', stroke:'#5b636c'})
    + RK.ears(h, 'url(#rk-metal)') + (m ? RK.label(RK_EAR+10, h-14, m, '#cbd5e1', 9) : ''); },
  pdu: (m, u) => { const h = u*RK_U; let s = RK.ears(h, 'url(#rk-black)') + RK.body(h);
    for(let i = 0; i < 8; i++) s += _rkS('rect', {x:RK_EAR+90 + i*40, y:h/2-9, width:26, height:18, rx:3, fill:'#0a0b0d', stroke:'#7c858f', 'stroke-width':.8})
      + _rkS('rect', {x:RK_EAR+98 + i*40, y:h/2-3, width:3, height:7, fill:'#7c858f'}) + _rkS('rect', {x:RK_EAR+105 + i*40, y:h/2-3, width:3, height:7, fill:'#7c858f'});
    return s + RK.label(RK_EAR+8, h/2+3, 'PDU', '#fca5a5', 9) + RK.led(RK_EAR+50, h/2, '#22c55e', 2); },
};
// 모델명 → [모양, 높이U]. 위에서부터 먼저 맞는 것 (Lenovo SR650 안에 R650 이 들어 있으므로 Lenovo 를 먼저)
const RACK_PROFILES = [
  [/SR6[0-9]{2}|SR[78][0-9]{2}|x3650|x3550/i, m => /SR63|SR25|x3550/i.test(m) ? ['lenovo1u', 1] : /SR8[0-9]{2}/i.test(m) ? ['lenovo2u', 4] : ['lenovo2u', 2]],
  [/SR63[0-9]|SR25[0-9]|x3250/i, ['lenovo1u', 1]],
  [/\bR[4-9][0-9]0(xs|xd)?\b/i, m => /\bR[46][0-9]0/i.test(m) ? ['dell1u', 1] : /\bR9[0-9]0/i.test(m) ? ['dell4u', 4] : ['dell2u', 2]],
  [/\bT[3-6][0-9]0\b/i, ['server', 5]],   // Dell 타워 (랙 변환 5U)
  [/DL3[68]0|DL38[05]|StoreEasy/i, m => /DL36/i.test(m) ? ['hpe1u', 1] : ['hpe2u', 2]],
  [/S10[0-9]{2}|S9[0-9]{2}|S8[0-9]{2}|9105-|9009-|8286-|8284-|9223-/i, m => /S8[0-9]4\b|S9[0-9]4\b|S1024|8286-42A|9009-42A|9105-42A/i.test(m) ? ['power4u', 4] : ['power2u', 2]],
  [/E9[0-9]0|E10[0-9]{2}|9040-|9080-|9117-|9119-|9179-/i, ['power4u', 4]],
  [/V[357]000|V5[01]00|FlashSystem|FS[579][0-9]{2,3}|2076-|4664-|DS[3-9][0-9]{3}|Unity|PowerStore|MSA\s?[12][0-9]{3}/i, ['stor2u', 2]],
  [/MDS-?9148|MDS-?9396|2498-F48|G620|SAN48B|DS-6620|6510|2498-F96/i, ['san48', 1]],
  [/G6[01]0|G7[0-9]0|SAN24B|2498-F24|2498-B24|BR-?300|DS-?300B|2005-B16|2496-|AM869A|AM868A|B16|6505/i, ['san24', 1]],
  [/TS4300|TS3100|3555-|3573-/i, ['tape3u', 3]],
  [/MSL20|MSL3040|MSL40|LTO/i, ['tape2u', 2]],
  [/Catalyst|Nexus|C9[23]00|N[3579]K|S5[0-9]{3}|S6[0-9]{3}|Aruba|EX[234][0-9]{3}/i, ['net48', 1]],
  [/KVM|TFT|LCD|Console|콘솔/i, ['console', 1]],   // 랙 콘솔을 장비 리스트에 등록한 경우
];
const RACK_TYPE_DEFAULT = {'서버': ['server', 2], '스토리지': ['storlff', 2], 'SAN Switch': ['san24', 1], '네트워크': ['net48', 1], '기타': ['generic', 1]};
// 확장 장치(본체에 딸린 드로어·셸프): 종류·모델 글자로 앞면 고르기, 기본 높이
const RK_EXT_TYPES = ['I/O 드로어', '디스크 인클로저', 'NVMe 드로어', '확장 셸프', '기타'];
const RK_EXT_MODELS = [   // [모델, 종류, 높이] — 고르면 종류·높이를 채움
  ['EMX0 PCIe Gen3 I/O Drawer', 'I/O 드로어', 4], ['EXP24SX SFF 디스크 드로어', '디스크 인클로저', 2],
  ['EXP12SX LFF 디스크 드로어', '디스크 인클로저', 2], ['NED24 NVMe 확장 드로어', 'NVMe 드로어', 2],
  ['확장 인클로저 2U 24 SFF', '확장 셸프', 2], ['확장 인클로저 2U 12 LFF', '확장 셸프', 2]];
function _rkExtShape(it){
  const t = `${it.label || ''} ${it.model || ''}`.toLowerCase();
  if(/i\/o|드로어 *i|emx0|pcie/.test(t) && !/nvme|ned24/.test(t)) return 'iodrawer';
  if(/lff|3\.5|exp12|12 *lff/.test(t)) return 'storlff';
  return 'stor2u';
}
const RACK_KIND_FACE = {'패치 패널': ['patch', 1], '블랭크': ['blank', 1], '선반': ['shelf', 1], 'PDU': ['pdu', 1], '콘솔': ['console', 1], '기타': ['generic', 1]};
function _rkProfile(model, type){   // → [모양, 높이]
  const p = RACK_PROFILES.find(([re]) => re.test(model || ''));
  if(p) return typeof p[1] === 'function' ? p[1](model) : p[1];
  return RACK_TYPE_DEFAULT[type] || ['generic', 1];
}
function rackDefaultU(dev){ return _rkProfile(dev.model, dev.dev_type)[1]; }
function _rkFace(it){   // 랙 항목 → 앞면 SVG
  const u = it.u_size, d = it.device;
  if(d){
    const [shape] = _rkProfile(d.model, d.dev_type);
    return `<svg viewBox="0 0 ${RK_W} ${u*RK_U}" preserveAspectRatio="none">${RACK_FACES[shape](d.model || d.dev_type || '', u)}</svg>`;
  }
  if(it.kind === '확장 장치') return `<svg viewBox="0 0 ${RK_W} ${u*RK_U}" preserveAspectRatio="none">${RACK_FACES[_rkExtShape(it)]((it.model || '').split(' ')[0] || it.label || '', u)}</svg>`;
  if(it.kind === '콘솔') return `<svg viewBox="0 0 ${RK_W} ${u*RK_U}" preserveAspectRatio="none">${RACK_FACES.console(`${it.label || ''} ${it.model || ''}`, u)}</svg>`;
  const [shape] = RACK_KIND_FACE[it.kind] || ['generic'];
  return `<svg viewBox="0 0 ${RK_W} ${u*RK_U}" preserveAspectRatio="none">${RACK_FACES[shape](it.kind === '기타' ? (it.label || '기타') : (it.label || ''), u)}</svg>`;
}
const _rkName = it => it.device ? it.device.name
  : it.kind === '확장 장치' ? `${it.parent ? it.parent.name : '(본체 없음)'} · ${it.label || '확장 장치'}` : (it.label || it.kind);
const _rkModel = it => it.device ? (it.device.model || '') : it.kind === '확장 장치' || it.kind === '콘솔' ? (it.model || '') : '';   // 장비명 칸
const _rkMain = it => !!it.device || it.kind === '확장 장치';                                                    // 장비처럼 강조

async function loadRacks(){
  const sid = currentSiteId;
  let d;
  try {
    d = await _apiSend('GET', `/api/engineers/${ENG_ID}/sites/${sid}/racks`);
  } catch(e){ $('rk-racks').innerHTML = `<div class="empty" style="color:var(--red-600)">${esc(e.message)}</div>`; return; }
  if(sid !== currentSiteId) return;
  _rkData = d;
  _siteTabCnt('racks', d.racks.length || '');
  if(_rkRoom !== '_none' && !d.rooms.some(r => r.id === _rkRoom)) _rkRoom = d.rooms.length ? d.rooms[0].id : '';
  if(_rkSel && !d.racks.some(r => r.id === _rkSel)) _rkSel = '';
  drawRacks();
}
function rackZoom(z){ _rkZoom = z; try { localStorage.setItem('rkZoom', z); } catch(e){} drawRacks(); }
const _rkInRoom = r => _rkRoom === '_none' ? !r.room_id : r.room_id === _rkRoom;
function drawRacks(){
  const {unplaced, rooms} = _rkData, z = _rkZoom, uh = RK_U * z, w = RK_W * z;
  document.querySelectorAll('[data-rkz]').forEach(b => b.classList.toggle('active', Number(b.dataset.rkz) === z));
  drawRackFloor();
  // 아래 실장도는 랙 하나만: 배치도(또는 랙 탭)에서 고른 랙. 고른 게 없거나 이 전산실 랙이 아니면 첫 랙(배치도 위쪽·왼쪽부터)
  const all = _rkData.racks, inRoom = rooms.length ? all.filter(_rkInRoom) : all;
  if(!inRoom.some(r => r.id === _rkSel)){
    const onF = r => r.floor_x !== null && r.floor_x !== undefined;
    const first = inRoom.slice().sort((a, b) => (onF(b) - onF(a)) || ((a.floor_y ?? 0) - (b.floor_y ?? 0)) || ((a.floor_x ?? 0) - (b.floor_x ?? 0)))[0];
    _rkSel = first ? first.id : '';
    if(rooms.length && _rkRoom !== '_none') drawRackFloor();   // 배치도의 선택 표시도 맞춘다
  }
  const racks = all.filter(r => r.id === _rkSel);
  const floorShown = rooms.length && _rkRoom !== '_none';
  // 배치도가 없을 때(전산실 없음·전산실 미지정)는 랙 이름 탭으로 고른다
  $('rk-rack-tabs').style.display = !floorShown && inRoom.length > 1 ? '' : 'none';
  $('rk-rack-tabs').innerHTML = floorShown ? '' : inRoom.map(r => `<button class="svh-tab${r.id === _rkSel ? ' active' : ''}" onclick="rkSelect('${r.id}')">${esc(r.name)}</button>`).join('');
  const cur = racks[0], curUsed = cur ? cur.items.reduce((n, i) => n + i.u_size, 0) : 0;
  $('rk-print-btn').style.display = racks.length ? '' : 'none';
  $('rk-print-all').style.display = inRoom.length > 1 ? '' : 'none';
  $('rk-sum').innerHTML = !all.length ? '랙이 없습니다. <b>+ 랙 추가</b>로 시작하세요.'
    : !cur ? ''
    : `<b>${esc(cur.name)}</b> 실장도 · ${cur.size}U 중 <b>${curUsed}</b>U 사용`
      + (floorShown ? ' <span class="en-hint">배치도에서 랙을 누르면 바뀝니다</span>' : '');
  $('rk-un-cnt').textContent = unplaced.length;
  $('rk-unplaced').innerHTML = unplaced.length ? unplaced.map(d => `<div class="rk-un" draggable="true" data-dev="${d.id}" title="끌어서 랙에 놓기 · 누르면 위치를 골라 놓기" onclick="openRackItem('', '${d.id}')">
      <span class="rk-un-n">${esc(d.name)}</span><span class="rk-un-m">${esc(d.model || d.dev_type || '')} · ${rackDefaultU(d)}U</span></div>`).join('')
    : '<div class="empty" style="padding:14px 0">모든 장비가 랙에 있습니다</div>';
  $('rk-racks').innerHTML = RK_DEFS + (racks.length ? racks.map(r => {
    const used = r.items.reduce((n, i) => n + i.u_size, 0);
    let nums = '';
    for(let n = r.size; n >= 1; n--) nums += `<div style="height:${uh}px">${n}</div>`;
    let items = '', lbls = '';
    r.items.forEach(it => {
      const top = (r.size - it.u_pos - it.u_size + 1) * uh, d = it.device, pos = `top:${top}px;height:${it.u_size*uh}px`;
      const tip = esc([_rkName(it), d ? (d.model || '(모델 미입력)') : it.kind === '확장 장치' ? `확장 장치 · ${it.model || '모델 미입력'}` : it.kind, d && d.serial_no ? 'S/N ' + d.serial_no : '',
        `${it.u_pos}${it.u_size > 1 ? '~' + (it.u_pos + it.u_size - 1) : ''}U (${it.u_size}U)`, it.memo, '— 누르면 수정 · 끌어서 옮기기'].filter(Boolean).join('\n'));
      items += `<div class="rk-item${d && d.status === '철수' ? ' rk-off' : ''}" draggable="true" data-item="${it.id}" style="${pos}" title="${tip}" onclick="event.stopPropagation();openRackItem('${it.id}')">${_rkFace(it)}</div>`;
      lbls += `<div class="rk-lbl${_rkMain(it) ? (d ? '' : ' rk-lbl-ext') : ' rk-lbl-etc'}" style="${pos}" title="${tip}" onclick="openRackItem('${it.id}')"><b>${esc(_rkName(it))}</b>${_rkModel(it) && it.u_size*uh >= 26 ? `<span>${esc(_rkModel(it))}</span>` : ''}</div>`;
    });
    return `<div class="rk-rack"><div class="rk-stack">
      <div class="rk-frame" style="--uh:${uh}px">
        <div class="rk-nums">${nums}</div>
        <div class="rk-body" data-rack="${r.id}" style="width:${w}px;height:${r.size*uh}px" onclick="rackEmptyClick(event,'${r.id}')" title="빈 칸을 누르면 그 위치에 놓기">${items}<div class="rk-ghost"></div></div>
        <div class="rk-nums">${nums}</div>
      </div>
      <div class="rk-lbls" style="height:${r.size*uh}px">${lbls}</div></div></div>` + _rkInfo(r);
  }).join('') : (all.length ? '<div class="empty" style="padding:30px 0">이 전산실에 랙이 없습니다. <b>+ 랙 추가</b>로 만들거나 랙 수정 창에서 전산실을 고르세요.</div>' : ''));
  _rkBindDrag();
}

// 실장도 오른쪽 '랙 정보': 기본 정보(테두리 표 .pjo-tbl) + 실장 목록(.dev-tbl, 위 U 부터, 줄 클릭 = 수정)
function _rkInfo(r){
  const used = r.items.reduce((n, i) => n + i.u_size, 0), taken = new Set();
  r.items.forEach(i => { for(let u = i.u_pos; u < i.u_pos + i.u_size; u++) taken.add(u); });
  let run = 0, best = 0;
  for(let u = 1; u <= r.size; u++){ run = taken.has(u) ? 0 : run + 1; best = Math.max(best, run); }
  const room = _rkData.rooms.find(x => x.id === r.room_id), nDev = r.items.filter(i => i.device).length;
  const none = '<span class="dev-muted">-</span>';
  const kv = (a, b, c, d) => `<tr><th>${a}</th><td>${b}</td><th>${c}</th><td>${d}</td></tr>`;
  const hasModel = r.items.some(i => !_rkMain(i) || _rkModel(i));   // 모델이 모두 비면 모델 열을 뺀다
  const rows = r.items.slice().sort((a, b) => b.u_pos - a.u_pos).map(it => { const d = it.device;
    return `<tr class="clickable" onclick="openRackItem('${it.id}')" title="누르면 수정">
      <td class="rk-u">${it.u_size > 1 ? `${it.u_pos + it.u_size - 1}~${it.u_pos}` : it.u_pos}</td>
      <td class="dev-name" title="${esc(_rkName(it))}">${esc(_rkName(it))}${d && d.status && d.status !== '운영중' ? ` <span class="badge b-gray">${esc(d.status)}</span>` : ''}</td>
      ${hasModel ? `<td title="${esc(_rkModel(it) || (_rkMain(it) ? '' : it.kind))}">${_rkModel(it) ? esc(_rkModel(it)) : _rkMain(it) ? none : `<span class="dev-muted">${esc(it.kind)}</span>`}</td>` : ''}
      <td class="mono" title="${esc(d && d.serial_no || '')}">${d && d.serial_no ? esc(d.serial_no) : none}</td></tr>`; }).join('');
  return `<div class="rk-info">
    <div class="pj-tbar"><span class="pj-tbar-t"><b>${esc(r.name)}</b> 랙 정보</span>
      <button class="btn btn-sm" onclick="openRack('${r.id}')">랙 수정</button></div>
    <div class="cl-panel"><table class="pjo-tbl">
      <colgroup><col style="width:72px"><col><col style="width:72px"><col></colgroup>
      ${kv('크기', `${r.size}U`, '사용', `${used}U <span class="dev-muted">(${Math.round(used / r.size * 100)}%)</span>`)}
      <tr><th>빈 칸</th><td colspan="3">${r.size - used}U <span class="dev-muted">· 이어진 빈 칸 최대 ${best}U</span></td></tr>
      ${kv('장비', `${nDev}대`, '앞면', room && r.floor_x !== null && r.floor_x !== undefined ? esc(r.facing) : none)}
      ${kv('전산실', room ? esc(room.name) : none, '위치', r.location ? esc(r.location) : none)}
      ${r.memo ? `<tr><th>메모</th><td colspan="3" style="white-space:pre-wrap">${esc(r.memo)}</td></tr>` : ''}
    </table></div>
    <div class="cl-panel rk-info-list">${r.items.length ? `<div class="dev-wrap"><table class="dev-tbl">
      <colgroup><col style="width:62px"><col>${hasModel ? '<col style="width:24%">' : ''}<col style="width:30%"></colgroup>
      <thead><tr><th>U</th><th>장비명</th>${hasModel ? '<th>모델</th>' : ''}<th>S/N</th></tr></thead><tbody>${rows}</tbody></table></div>`
      : '<div class="empty" style="padding:18px 0">랙이 비어 있습니다. 왼쪽 장비를 끌어다 놓거나 빈 칸을 누르세요.</div>'}</div>
  </div>`;
}

// ── 전산실 배치도 (격자 1칸 = _rkC px — 보이는 폭에 맞춰 RK_CELL ~ RK_CELL_MAX) ──
const RK_CELL = 24, RK_CELL_MAX = 46, RK_FLOOR_MAXH = 520;
let _rkC = RK_CELL;
function _rkCellSize(room){
  const sc = document.querySelector('#rk-floor-panel .rk-floor-scroll'), side = document.querySelector('#rk-floor-panel .rk-floor-side');
  let wAvail = sc ? sc.clientWidth - 26 : 0;
  if(wAvail <= 0){   // 탭이 아직 안 보일 때: 창 폭으로 어림
    const m = document.querySelector('#modal-site-detail .modal');
    wAvail = (m ? m.clientWidth : 0) - 48 - (side ? 180 : 0) - 26;
  }
  if(wAvail <= 0) return RK_CELL;
  const c = Math.min(Math.floor(wAvail / room.cols), Math.floor(RK_FLOOR_MAXH / room.rows), RK_CELL_MAX);
  return Math.max(RK_CELL, c);
}
const _rkFoot = f => (f === '왼쪽' || f === '오른쪽') ? [2, 1] : [1, 2];
function rkSelect(id){ _rkSel = id; drawRacks(); }
function rkRoomTab(id){ _rkRoom = id; _rkSel = ''; drawRacks(); }
function drawRackFloor(){
  const {rooms, racks} = _rkData, panel = $('rk-floor-panel');
  const noRoom = racks.filter(r => !r.room_id);
  $('rk-room-tabs').style.display = rooms.length ? '' : 'none';
  $('rk-room-tabs').innerHTML = rooms.map(r => `<button class="svh-tab${r.id === _rkRoom ? ' active' : ''}" onclick="rkRoomTab('${r.id}')">${esc(r.name)}</button>`).join('')
    + (rooms.length && noRoom.length ? `<button class="svh-tab${_rkRoom === '_none' ? ' active' : ''}" onclick="rkRoomTab('_none')" title="전산실을 고르지 않은 랙">전산실 미지정 ${noRoom.length}</button>` : '');
  const room = rooms.find(r => r.id === _rkRoom);
  panel.style.display = room ? '' : 'none';
  if(!room) return;
  const C = _rkC = _rkCellSize(room), inRoom = racks.filter(r => r.room_id === room.id), onFloor = inRoom.filter(r => r.floor_x !== null && r.floor_x !== undefined);
  const offFloor = racks.filter(r => r.room_id === room.id && !onFloor.includes(r)).concat(noRoom);
  $('rk-floor-sum').innerHTML = `<b>${esc(room.name)}</b> · ${room.cols}×${room.rows}칸 · 랙 <b>${inRoom.length}</b>개${room.memo ? ' · ' + esc(room.memo.split('\n')[0]) : ''}`
    + ` <span class="en-hint">랙을 누르면 아래에 실장도 · 끌어서 옮기기</span>`;
  $('rk-nofloor-cnt').textContent = offFloor.length;
  $('rk-nofloor').innerHTML = offFloor.length ? offFloor.map(r => `<div class="rk-un" draggable="true" data-frack="${r.id}" title="끌어서 배치도에 놓기 · 누르면 실장도 보기" onclick="rkSelect('${r.id}')">
      <span class="rk-un-n">${esc(r.name)}</span><span class="rk-un-m">${r.size}U${r.room_id ? '' : ' · 전산실 미지정'}</span></div>`).join('')
    : '<div class="empty" style="padding:14px 0">모든 랙이 배치도에 있습니다</div>';
  const objs = room.objects.map(o => `<div class="rk-obj rk-obj-${{'기둥':'col','출입문':'door','벽':'wall'}[o.kind] || 'eq'}" draggable="true" data-fobj="${o.id}"
      style="left:${o.x*C}px;top:${o.y*C}px;width:${o.w*C}px;height:${o.h*C}px" title="${esc(o.label || o.kind)} — 누르면 수정 · 끌어서 옮기기" onclick="openRoomObj('${o.id}')"><span>${esc(o.label || (o.kind === '기둥' || o.kind === '벽' ? '' : o.kind))}</span></div>`).join('');
  const rks = onFloor.map(r => {
    const [fw, fh] = _rkFoot(r.facing), used = r.items.reduce((n, i) => n + i.u_size, 0), nd = r.items.filter(i => i.device).length;
    return `<div class="rk-fr rk-face-${{'위':'t','아래':'b','왼쪽':'l','오른쪽':'r'}[r.facing] || 'b'}${r.id === _rkSel ? ' on' : ''}" draggable="true" data-frack="${r.id}"
      style="left:${r.floor_x*C}px;top:${r.floor_y*C}px;width:${fw*C}px;height:${fh*C}px"
      title="${esc([r.name, `${r.size}U 중 ${used}U 사용 · 장비 ${nd}대`, '앞면: ' + r.facing, r.location, '— 누르면 실장도 · 끌어서 옮기기'].filter(Boolean).join('\n'))}"
      onclick="rkSelect('${r.id}')"><span>${esc(r.name)}</span></div>`;
  }).join('');
  const f = $('rk-floor');
  f.style.width = room.cols * C + 'px'; f.style.height = room.rows * C + 'px'; f.style.setProperty('--cell', C + 'px');
  f.innerHTML = (room.bg_url ? `<img class="rk-bg" src="${room.bg_url}" alt="" draggable="false">` : '') + objs + rks + '<div class="rk-fghost"></div>';
  _rkBindFloor();
}
// 배치도 겹침 검사: 랙끼리, 랙과 표시는 겹치면 안 됨 (표시끼리는 허용). skip = 지금 옮기는 랙/표시 id
function _rkFloorBusy(room, x, y, w, h, skip){
  const hit = (ax, ay, aw, ah) => x < ax + aw && ax < x + w && y < ay + ah && ay < y + h;
  const rack = _rkData.racks.find(o => o.id !== skip && o.room_id === room.id && o.floor_x !== null && o.floor_x !== undefined
    && hit(o.floor_x, o.floor_y, ..._rkFoot(o.facing)));
  if(rack) return `'${rack.name}' 랙`;
  return null;
}
function _rkObjBusy(room, x, y, w, h, skip){   // 표시를 놓을 때: 랙과만 검사
  return _rkFloorBusy(room, x, y, w, h, skip);
}
function _rkRackBusy(room, x, y, w, h, skip){   // 랙을 놓을 때: 다른 랙 + 표시
  const r = _rkFloorBusy(room, x, y, w, h, skip); if(r) return r;
  const o = room.objects.find(o => x < o.x + o.w && o.x < x + w && y < o.y + o.h && o.y < y + h);
  return o ? `'${o.label || o.kind}' 표시` : null;
}
function _rkBindFloor(){
  const f = $('rk-floor');
  const curRoom = () => _rkData.rooms.find(r => r.id === _rkRoom);
  // 끌기 시작: 다시 그릴 때마다 새로 생기는 요소들이라 매번 붙인다
  document.querySelectorAll('#rk-nofloor [draggable], #rk-floor [draggable]').forEach(el => el.addEventListener('dragstart', ev => {
    const room = curRoom(); if(!room) return;
    const r = el.getBoundingClientRect(), inFloor = f.contains(el);
    const gx = inFloor ? Math.floor((ev.clientX - r.left) / _rkC) : 0, gy = inFloor ? Math.floor((ev.clientY - r.top) / _rkC) : 0;
    if(el.dataset.frack){
      const rk = _rkData.racks.find(x => x.id === el.dataset.frack), [w, h] = _rkFoot(rk.facing);
      _rkFDrag = {rack: rk, w, h, gx: Math.max(0, Math.min(w - 1, gx || 0)), gy: Math.max(0, Math.min(h - 1, gy || 0))};
    } else {
      const o = room.objects.find(x => x.id === el.dataset.fobj); if(!o) return;
      _rkFDrag = {obj: o, w: o.w, h: o.h, gx: Math.max(0, Math.min(o.w - 1, gx || 0)), gy: Math.max(0, Math.min(o.h - 1, gy || 0))};
    }
    ev.dataTransfer.effectAllowed = 'move'; ev.dataTransfer.setData('text/plain', 'floor');
  }));
  // 배치도 바탕(#rk-floor)은 다시 그려도 같은 요소 → 놓기 처리는 한 번만 붙이고, 놓는 순간의 전산실·목록을 읽는다
  if(f._rkBound) return;
  f._rkBound = true;
  const cellAt = (ev, g) => { const r = f.getBoundingClientRect(); return [Math.floor((ev.clientX - r.left) / _rkC) - g.gx, Math.floor((ev.clientY - r.top) / _rkC) - g.gy]; };
  const why = (room, g, x, y) => {   // 놓을 수 없는 까닭 (놓을 수 있으면 '')
    if(x < 0 || y < 0 || x + g.w > room.cols || y + g.h > room.rows) return '격자 밖입니다';
    const b = g.rack ? _rkRackBusy(room, x, y, g.w, g.h, g.rack.id) : _rkObjBusy(room, x, y, g.w, g.h, '');
    return b ? `그 자리에 ${b}이 있습니다` : '';
  };
  f.addEventListener('dragover', ev => {
    const g = _rkFDrag, room = curRoom(); if(!g || !room) return;
    ev.preventDefault();
    const [x, y] = cellAt(ev, g), ghost = f.querySelector('.rk-fghost'); if(!ghost) return;
    Object.assign(ghost.style, {display: 'block', left: Math.max(0, x) * _rkC + 'px', top: Math.max(0, y) * _rkC + 'px', width: g.w * _rkC + 'px', height: g.h * _rkC + 'px'});
    ghost.classList.toggle('bad', !!why(room, g, x, y));
  });
  f.addEventListener('dragleave', ev => { const gh = f.querySelector('.rk-fghost'); if(gh && !f.contains(ev.relatedTarget)) gh.style.display = 'none'; });
  f.addEventListener('drop', async ev => {
    ev.preventDefault();
    const gh = f.querySelector('.rk-fghost'); if(gh) gh.style.display = 'none';
    const g = _rkFDrag, room = curRoom(); _rkFDrag = null; if(!g || !room) return;
    const [x, y] = cellAt(ev, g), bad = why(room, g, x, y);
    if(bad){ toast(bad); return; }
    try {
      if(g.rack) await _apiSend('PATCH', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/${g.rack.id}/floor`, {room_id: room.id, x, y});
      else await _rkSaveObjs(room, room.objects.map(o => o.id === g.obj.id ? {...o, x, y} : o));
    } catch(e){ toast(e.message); return; }
    loadRacks();
  });
}
async function _rkSaveObjs(room, objects){
  await _apiSend('PUT', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/rooms/${room.id}`, {name: room.name, cols: room.cols, rows: room.rows, memo: room.memo, objects});
}
async function rackOffFloor(){
  const r = _rkData.racks.find(x => x.id === $('rk-id').value); if(!r) return;
  try { await _apiSend('PATCH', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/${r.id}/floor`, {room_id: r.room_id, x: null, y: null}); }
  catch(e){ toast(e.message); return; }
  closeModal('modal-rack'); loadRacks();
}

// 전산실 추가·수정
function openRoom(id){
  const r = id ? _rkData.rooms.find(x => x.id === id) : null;
  $('rr-title').textContent = r ? '전산실 수정' : '전산실 추가';
  $('rr-id').value = r ? r.id : '';
  $('rr-name').value = r ? r.name : (_rkData.rooms.length ? '' : '전산실');
  $('rr-cols').value = r ? r.cols : 30; $('rr-rows').value = r ? r.rows : 16;
  $('rr-memo').value = r ? r.memo : '';
  $('rr-bg-row').style.display = r ? '' : 'none';
  $('rr-bg-now').textContent = r && r.bg_url ? '올린 그림이 있습니다' : '없음';
  $('rr-bg-del').style.display = r && r.bg_url ? '' : 'none';
  $('rr-del').style.display = r ? '' : 'none';
  openModal('modal-rack-room');
}
async function saveRoom(){
  const id = $('rr-id').value, body = {name: $('rr-name').value.trim(), cols: Number($('rr-cols').value), rows: Number($('rr-rows').value), memo: $('rr-memo').value};
  if(!body.name){ toast('전산실 이름을 입력하세요'); return; }
  let d;
  try { d = await _apiSend(id ? 'PUT' : 'POST', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/rooms${id ? '/' + id : ''}`, body); }
  catch(e){ toast(e.message); return; }
  if(!id && d && d.id){ _rkRoom = d.id; _rkSel = ''; }
  closeModal('modal-rack-room'); toast(id ? '저장했습니다' : '전산실을 만들었습니다. 왼쪽 랙을 배치도에 끌어다 놓으세요'); loadRacks();
}
async function deleteRoom(){
  const r = _rkData.rooms.find(x => x.id === $('rr-id').value); if(!r) return;
  if(!confirm(`'${r.name}' 전산실을 삭제할까요?\n안에 있던 랙과 장비는 지우지 않고 '전산실 미지정'으로 남습니다.`)) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/rooms/${r.id}`); } catch(e){ toast(e.message); return; }
  closeModal('modal-rack-room'); _rkRoom = ''; loadRacks();
}
async function uploadRoomBg(ev){
  const file = ev.target.files[0], id = $('rr-id').value; ev.target.value = '';
  if(!file || !id) return;
  const fd = new FormData(); fd.append('file', file);
  const r = await fetch(`/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/rooms/${id}/bg`, {method: 'POST', body: fd});
  let d = null; try { d = await r.json(); } catch(e){}
  if(!r.ok){ toast(d && typeof d.detail === 'string' ? d.detail : `서버 오류 (HTTP ${r.status})`); return; }
  $('rr-bg-now').textContent = '올린 그림이 있습니다'; $('rr-bg-del').style.display = '';
  toast('배경 그림을 올렸습니다. 격자 칸 수를 그림에 맞추면 랙 위치를 맞추기 쉽습니다'); loadRacks();
}
async function deleteRoomBg(){
  const id = $('rr-id').value; if(!id || !confirm('배경 그림을 뺄까요?')) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/rooms/${id}/bg`); } catch(e){ toast(e.message); return; }
  $('rr-bg-now').textContent = '없음'; $('rr-bg-del').style.display = 'none'; loadRacks();
}

// 배치도 표시 (기둥·출입문·항온항습기 등)
const RK_OBJ_SIZE = {'기둥': [1, 1], '출입문': [3, 1], '항온항습기': [3, 2], 'UPS': [2, 2], '분전반': [2, 1], '벽': [10, 1], '기타': [2, 2]};
function openRoomObj(objId){
  const room = _rkData.rooms.find(r => r.id === _rkRoom); if(!room){ toast('먼저 전산실을 고르세요'); return; }
  const o = objId ? room.objects.find(x => x.id === objId) : null;
  $('ro-title').textContent = o ? '표시 수정' : '표시 추가';
  $('ro-id').value = o ? o.id : '';
  $('ro-kind').value = o ? o.kind : '기둥'; $('ro-label').value = o ? o.label : '';
  $('ro-w').value = o ? o.w : 1; $('ro-h').value = o ? o.h : 1;
  $('ro-kind').onchange = () => { if(!$('ro-id').value){ const [w, h] = RK_OBJ_SIZE[$('ro-kind').value] || [1, 1]; $('ro-w').value = w; $('ro-h').value = h; } };
  $('ro-del').style.display = o ? '' : 'none';
  openModal('modal-rack-obj');
}
async function saveRoomObj(){
  const room = _rkData.rooms.find(r => r.id === _rkRoom); if(!room) return;
  const id = $('ro-id').value, w = Math.max(1, Number($('ro-w').value) || 1), h = Math.max(1, Number($('ro-h').value) || 1);
  const v = {kind: $('ro-kind').value, label: $('ro-label').value.trim(), w, h};
  if(w > room.cols || h > room.rows){ toast(`배치도 격자(${room.cols}×${room.rows}칸)보다 큽니다`); return; }
  let objs;
  if(id){
    const cur = room.objects.find(o => o.id === id);
    const b = _rkObjBusy(room, cur.x, cur.y, w, h, '');
    if(b){ toast(`크기를 바꾸면 ${b}과(와) 겹칩니다. 먼저 옮기세요`); return; }
    objs = room.objects.map(o => o.id === id ? {...o, ...v} : o);
  } else {   // 새 표시는 왼쪽 위에서부터 랙·다른 표시와 겹치지 않는 빈 자리 (끌어서 옮김)
    const busy = (x, y) => _rkObjBusy(room, x, y, w, h, '') || room.objects.some(o => x < o.x + o.w && o.x < x + w && y < o.y + o.h && o.y < y + h);
    let at = null;
    outer: for(let y = 0; y + h <= room.rows; y++) for(let x = 0; x + w <= room.cols; x++) if(!busy(x, y)){ at = [x, y]; break outer; }
    if(!at){ toast('배치도에 빈 자리가 없습니다'); return; }
    objs = room.objects.concat([{id: Math.random().toString(36).slice(2, 10), ...v, x: at[0], y: at[1]}]);
  }
  try { await _rkSaveObjs(room, objs); } catch(e){ toast(e.message); return; }
  closeModal('modal-rack-obj'); loadRacks();
}
async function deleteRoomObj(){
  const room = _rkData.rooms.find(r => r.id === _rkRoom), id = $('ro-id').value; if(!room) return;
  try { await _rkSaveObjs(room, room.objects.filter(o => o.id !== id)); } catch(e){ toast(e.message); return; }
  closeModal('modal-rack-obj'); loadRacks();
}

// ── 위치 찾기: 이 사이트 (탭 안) ──
function rkFind(){
  const q = $('rk-q').value.trim().toLowerCase(), pop = $('rk-find-pop');
  if(!q){ pop.style.display = 'none'; return; }
  const m = d => [d.name, d.serial_no, d.model].some(v => (v || '').toLowerCase().includes(q));
  const roomName = id => (_rkData.rooms.find(r => r.id === id) || {}).name || '';
  const hits = _rkData.racks.flatMap(r => r.items.filter(i => i.device && m(i.device)).map(i => ({d: i.device, item: i, rack: r}))
      .concat(r.items.filter(i => (i.kind === '확장 장치' || i.kind === '콘솔') && [_rkName(i), i.model].some(v => (v || '').toLowerCase().includes(q)))
        .map(i => ({d: {name: _rkName(i), model: i.model}, item: i, rack: r}))))
    .concat(_rkData.unplaced.filter(m).map(d => ({d})));
  $('rk-find-list').innerHTML = hits.length ? hits.slice(0, 40).map(h => `<div class="rk-hit" onclick="${h.item ? `rkLocate('${h.item.id}')` : `rkLocateDev('${h.d.id}')`}">
      <b>${esc(h.d.name)}</b><span class="en-devmeta">${esc([h.d.serial_no && 'S/N ' + h.d.serial_no, h.d.model].filter(Boolean).join(' · '))}</span>
      <span class="rk-hit-at${h.item ? '' : ' none'}">${h.item ? esc([roomName(h.rack.room_id), h.rack.name, `${h.item.u_pos}${h.item.u_size > 1 ? '~' + (h.item.u_pos + h.item.u_size - 1) : ''}U`].filter(Boolean).join(' · ')) : '랙에 없음'}</span></div>`).join('')
    : '<div class="en-devnone" style="padding:12px">찾는 장비가 없습니다</div>';
  pop.style.display = '';
}
function rkLocate(itemId){
  const rack = _rkData.racks.find(r => r.items.some(i => i.id === itemId)); if(!rack) return;
  $('rk-find-pop').style.display = 'none';
  if(_rkData.rooms.length) _rkRoom = rack.room_id || '_none';
  _rkSel = rack.id; drawRacks();
  const el = document.querySelector(`#rk-racks .rk-item[data-item="${itemId}"]`), fl = document.querySelector(`#rk-floor .rk-fr[data-frack="${rack.id}"]`);
  [el, fl].forEach(x => { if(x){ x.classList.add('rk-flash'); setTimeout(() => x.classList.remove('rk-flash'), 4000); } });
  if(el) el.scrollIntoView({block: 'center', behavior: 'smooth'});
}
function rkLocateDev(devId){
  $('rk-find-pop').style.display = 'none';
  const el = document.querySelector(`#rk-unplaced .rk-un[data-dev="${devId}"]`);
  toast('아직 랙에 놓지 않은 장비입니다 — 왼쪽 목록에서 끌어다 놓으세요');
  if(el){ el.classList.add('rk-flash'); el.scrollIntoView({block: 'center', behavior: 'smooth'}); setTimeout(() => el.classList.remove('rk-flash'), 4000); }
}
// ── 위치 찾기: 모든 사이트 (사이트 관리 목록 위) ──
let _rkGT = null;
// 사이트 관리 위 '장비 위치 찾기': 평소에는 버튼, 누르면 입력 칸으로 바뀜 (비운 채 나가면 다시 버튼)
function rkFindOpen(){ $('rk-gbtn').hidden = true; $('rk-gq').hidden = false; $('rk-gq').focus(); }
function rkFindClose(){ setTimeout(() => { const q = $('rk-gq'); if(q.value.trim() || document.activeElement === q) return; q.hidden = true; $('rk-gbtn').hidden = false; }, 200); }
function rkFindAll(){
  clearTimeout(_rkGT);
  _rkGT = setTimeout(async () => {
    const q = $('rk-gq').value.trim(), pop = $('rk-gfind-pop');
    if(q.length < 2){ pop.style.display = 'none'; return; }
    let hits;
    try { hits = await _apiSend('GET', `/api/engineers/${ENG_ID}/rack-search?q=${encodeURIComponent(q)}`); } catch(e){ toast(e.message); return; }
    if($('rk-gq').value.trim() !== q) return;
    $('rk-gfind-list').innerHTML = hits.length ? hits.map(h => `<div class="rk-hit" onclick="rkGo('${h.site_id}','${h.item_id}','${h.device_id}')">
        <b>${esc(h.name)}</b><span class="en-devmeta">${esc([h.serial_no && 'S/N ' + h.serial_no, h.model].filter(Boolean).join(' · '))}</span>
        <span class="rk-hit-at${h.rack_id ? '' : ' none'}">${esc([h.site_name, h.room_name, h.rack_name, h.rack_id ? `${h.u_pos}${h.u_size > 1 ? '~' + (h.u_pos + h.u_size - 1) : ''}U` : '랙에 없음'].filter(Boolean).join(' · '))}</span></div>`).join('')
      : '<div class="en-devnone" style="padding:12px">찾는 장비가 없습니다</div>';
    pop.style.display = '';
  }, 250);
}
async function rkGo(siteId, itemId, devId){
  $('rk-gfind-pop').style.display = 'none';
  await openSiteDetail(siteId, 'racks');
  if(_rkLoading) await _rkLoading;
  itemId ? rkLocate(itemId) : rkLocateDev(devId);
}
document.addEventListener('mousedown', e => {   // 찾기 목록 밖을 누르면 접음
  document.querySelectorAll('.rk-findbox').forEach(b => { const p = b.querySelector('.en-devpop'); if(p && p.style.display !== 'none' && !b.contains(e.target)) p.style.display = 'none'; });
});
function _rkUAt(body, clientY, rack){ const r = body.getBoundingClientRect(); return rack.size - Math.floor((clientY - r.top) / (RK_U * _rkZoom)); }
function _rkFree(rack, pos, size, skip){
  if(pos < 1 || pos + size - 1 > rack.size) return false;
  return !rack.items.some(o => o.id !== skip && pos <= o.u_pos + o.u_size - 1 && o.u_pos <= pos + size - 1);
}
function rackEmptyClick(ev, rackId){
  const rack = _rkData.racks.find(r => r.id === rackId);
  openRackItem('', '', rackId, _rkUAt(ev.currentTarget, ev.clientY, rack));
}
function _rkBindDrag(){
  document.querySelectorAll('#rk-unplaced [draggable=true], #rk-racks [draggable=true]').forEach(el => el.addEventListener('dragstart', ev => {
    if(el.dataset.dev){
      const d = _rkData.unplaced.find(x => x.id === el.dataset.dev);
      _rkDrag = {dev: d, size: rackDefaultU(d), grab: 0};
    } else {
      const it = _rkData.racks.flatMap(r => r.items).find(x => x.id === el.dataset.item);
      const grab = Math.floor((ev.clientY - el.getBoundingClientRect().top) / (RK_U * _rkZoom));   // 잡은 칸 (위에서 몇 번째 U)
      _rkDrag = {item: it, size: it.u_size, grab: Math.max(0, Math.min(it.u_size - 1, grab || 0))};
    }
    ev.dataTransfer.effectAllowed = 'move'; ev.dataTransfer.setData('text/plain', 'rack');
  }));
  document.querySelectorAll('#rk-racks .rk-body').forEach(body => {
    const rack = _rkData.racks.find(r => r.id === body.dataset.rack), ghost = body.querySelector('.rk-ghost');
    const posAt = (ev, g) => _rkUAt(body, ev.clientY, rack) + g.grab - g.size + 1;   // 놓을 자리의 맨 아래 U
    body.addEventListener('dragover', ev => {
      if(!_rkDrag) return;
      ev.preventDefault();
      const pos = posAt(ev, _rkDrag), ok = _rkFree(rack, pos, _rkDrag.size, _rkDrag.item && _rkDrag.item.id);
      const uh = RK_U * _rkZoom, cl = Math.max(1, Math.min(pos, rack.size - _rkDrag.size + 1));
      Object.assign(ghost.style, {display: 'flex', top: (rack.size - cl - _rkDrag.size + 1) * uh + 'px', height: _rkDrag.size * uh + 'px'});
      ghost.classList.toggle('bad', !ok);
      ghost.textContent = ok ? `${pos}${_rkDrag.size > 1 ? '~' + (pos + _rkDrag.size - 1) : ''}U` : '놓을 수 없음';
    });
    body.addEventListener('dragleave', ev => { if(!body.contains(ev.relatedTarget)) ghost.style.display = 'none'; });
    body.addEventListener('drop', async ev => {
      ev.preventDefault(); ghost.style.display = 'none';
      const g = _rkDrag; _rkDrag = null; if(!g) return;
      const pos = posAt(ev, g);
      if(!_rkFree(rack, pos, g.size, g.item && g.item.id)){ toast(pos < 1 || pos + g.size - 1 > rack.size ? '랙 범위를 벗어납니다' : '그 자리에 다른 장비가 있습니다'); return; }
      try {
        if(g.item) await _apiSend('PATCH', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/items/${g.item.id}`, {rack_id: rack.id, u_pos: pos});
        else await _apiSend('POST', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/${rack.id}/items`, {device_id: g.dev.id, kind: '장비', u_pos: pos, u_size: g.size});
      } catch(e){ toast(e.message); return; }
      loadRacks();
    });
  });
}
document.addEventListener('dragend', () => { _rkDrag = _rkFDrag = null; document.querySelectorAll('.rk-ghost, .rk-fghost').forEach(g => g.style.display = 'none'); });

// 랙 추가·수정
function openRack(id){
  const r = id ? _rkData.racks.find(x => x.id === id) : null;
  $('rk-title').textContent = r ? '랙 수정' : '랙 추가';
  $('rk-id').value = r ? r.id : '';
  $('rk-name').value = r ? r.name : (_rkData.racks.length ? '' : 'RACK-01');
  $('rk-size').value = r ? r.size : 42;
  $('rk-loc').value = r ? r.location : '';
  $('rk-memo').value = r ? r.memo : '';
  $('rk-room').innerHTML = '<option value="">(전산실 미지정)</option>' + _rkData.rooms.map(x => `<option value="${x.id}">${esc(x.name)}</option>`).join('');
  $('rk-room').value = r ? (r.room_id || '') : (_rkData.rooms.some(x => x.id === _rkRoom) ? _rkRoom : '');
  $('rk-room').closest('.grid2').style.display = _rkData.rooms.length ? '' : 'none';
  $('rk-facing').value = r ? (r.facing || '아래') : '아래';
  $('rk-del').style.display = r ? '' : 'none';
  $('rk-unfloor').style.display = r && r.floor_x !== null && r.floor_x !== undefined ? '' : 'none';
  openModal('modal-rack');
}
async function saveRack(){
  const id = $('rk-id').value, body = {name: $('rk-name').value.trim(), size: Number($('rk-size').value), location: $('rk-loc').value.trim(), memo: $('rk-memo').value,
    room_id: $('rk-room').value, facing: $('rk-facing').value};
  if(!body.name){ toast('랙 이름을 입력하세요'); return; }
  let d;
  try { d = await _apiSend(id ? 'PUT' : 'POST', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks${id ? '/' + id : ''}`, body); }
  catch(e){ toast(e.message); return; }
  if(!id && d && d.id){ _rkSel = d.id; if(_rkData.rooms.length) _rkRoom = body.room_id || '_none'; }
  closeModal('modal-rack'); toast('저장했습니다'); loadRacks();
}
async function deleteRack(){
  const id = $('rk-id').value, r = _rkData.racks.find(x => x.id === id);
  if(!r || !confirm(`'${r.name}' 랙을 삭제할까요?${r.items.length ? `\n놓인 ${r.items.length}개는 랙에서 빠집니다 (장비 리스트의 장비는 그대로).` : ''}`)) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/${id}`); } catch(e){ toast(e.message); return; }
  closeModal('modal-rack'); loadRacks();
}

// 랙에 놓기·수정: itemId(수정) / devId(왼쪽 목록에서) / rackId+u(빈 칸 클릭)
function openRackItem(itemId, devId, rackId, u){
  const racks = _rkData.racks;
  if(!racks.length){ toast('먼저 랙을 추가하세요'); return; }
  const it = itemId ? racks.flatMap(r => r.items).find(x => x.id === itemId) : null;
  $('ri-title').textContent = it ? `${_rkName(it)} — 랙 위치` : '랙에 놓기';
  $('ri-id').value = it ? it.id : '';
  $('ri-rack').innerHTML = racks.map(r => `<option value="${r.id}">${esc(r.name)} (${r.size}U)</option>`).join('');
  $('ri-rack').value = it ? it.rack_id : (rackId || _rkSel || racks[0].id);
  $('ri-kind').value = it ? it.kind : '장비';
  $('ri-kind').disabled = !!it;
  // 확장 장치: 본체 = 이 사이트 장비(철수 제외, 지금 본체는 유지), 종류·모델
  $('ri-parent').innerHTML = '<option value="">-- 본체 장비 선택 --</option>' + _siteDevs
    .filter(d => d.status !== '철수' || (it && it.parent_device_id === d.id))
    .sort((a, b) => _devTypeIdx(a.dev_type) - _devTypeIdx(b.dev_type) || (a.name || '').localeCompare(b.name || '', 'ko', {numeric: true}))
    .map(d => `<option value="${d.id}">${esc(d.name)}${d.model ? ' · ' + esc(d.model) : ''} (${esc(d.dev_type || '기타')})</option>`).join('');
  $('ri-parent').value = it ? (it.parent_device_id || '') : '';
  $('ri-ext').value = it && it.kind === '확장 장치' ? it.label : '';
  $('ri-model').value = it ? (it.model || '') : '';
  $('ri-con').value = it && it.kind === '콘솔' ? it.label : '';
  $('ri-con-model').value = it && it.kind === '콘솔' ? (it.model || '') : '';
  const devs = it && it.device ? [it.device] : _rkData.unplaced;
  $('ri-dev').innerHTML = (it ? '' : '<option value="">-- 장비 선택 --</option>') + devs.map(d => `<option value="${d.id}">${esc(d.name)}${d.model ? ' · ' + esc(d.model) : ''}</option>`).join('');
  $('ri-dev').value = it && it.device ? it.device.id : (devId || '');
  $('ri-dev').disabled = !!it; $('ri-dev-hint').style.display = it ? 'none' : '';
  $('ri-label').value = it ? it.label : '';
  $('ri-memo').value = it ? it.memo : '';
  $('ri-size').value = it ? it.u_size : 1;
  $('ri-pos').value = it ? it.u_pos : (u || '');
  $('ri-del').style.display = it ? '' : 'none';
  $('ri-save').textContent = it ? '저장' : '랙에 놓기';
  rackItemKind(!!it);
  if(!it && devId) rackItemDev();
  _riWhere();
  openModal('modal-rack-item');
}
// 저장하면 어디에 놓이는지 창 아래에 한 줄로 (새로 놓을 때 시작 위치를 자동으로 채우므로 분명히 보여 준다)
function _riWhere(){
  const rack = _rkData.racks.find(r => r.id === $('ri-rack').value), p = Number($('ri-pos').value), n = Number($('ri-size').value) || 1;
  const isNew = !$('ri-id').value;
  $('ri-where').innerHTML = !rack || !p ? (isNew ? '시작 위치를 넣으면 그 자리에 놓입니다' : '')
    : `${isNew ? '<b>[랙에 놓기]</b>를 누르면' : '저장하면'} <b>${esc(rack.name)}</b> 랙 <b>${n > 1 ? `${p}~${p + n - 1}U` : `${p}U`}</b> 자리에 ${isNew ? '놓입니다' : '옮겨집니다'}`
      + (isNew ? ' · 높이는 랙에 놓인 자리의 값이라, 놓지 않고 높이만 저장할 수는 없습니다' : '');
}
function rackItemKind(keep){
  const k = $('ri-kind').value;
  $('ri-dev-row').style.display = k === '장비' ? '' : 'none';
  $('ri-label-row').style.display = k === '장비' || k === '확장 장치' || k === '콘솔' ? 'none' : '';
  $('ri-ext-row').style.display = k === '확장 장치' ? '' : 'none';
  $('ri-con-row').style.display = k === '콘솔' ? '' : 'none';
  if(keep !== true && k === '콘솔' && !$('ri-con').value) $('ri-con').value = 'TFT 콘솔';
  if(keep !== true && k === '확장 장치'){ if(!$('ri-ext').value) $('ri-ext').value = 'I/O 드로어'; riExtType(); }
  else if(keep !== true && k !== '장비') $('ri-size').value = (RACK_KIND_FACE[k] || [0, 1])[1];
  if(typeof _riWhere === 'function') _riWhere();
}
function riExtType(){ $('ri-size').value = $('ri-ext').value === 'I/O 드로어' ? 4 : 2; _riWhere(); }   // 종류 기본 높이
function riExtModel(){   // 목록의 모델을 고르면 종류·높이도
  const m = RK_EXT_MODELS.find(x => x[0] === $('ri-model').value.trim()); if(!m) return;
  $('ri-ext').value = m[1]; $('ri-size').value = m[2]; _riWhere();
}
function rackItemDev(){   // 장비를 고르면 높이 = 사진·모델 기본값, 위치가 비었으면 들어갈 첫 자리(위에서부터)
  const d = _rkData.unplaced.find(x => x.id === $('ri-dev').value); if(!d) return;
  const size = rackDefaultU(d); $('ri-size').value = size;
  setTimeout(_riWhere, 0);
  const rack = _rkData.racks.find(r => r.id === $('ri-rack').value);
  const want = Number($('ri-pos').value);
  if(want && rack && _rkFree(rack, want - size + 1, size) && want - size + 1 >= 1){ $('ri-pos').value = want - size + 1; return; }
  if(want && rack && _rkFree(rack, want, size)) return;
  for(let p = rack.size - size + 1; p >= 1; p--) if(_rkFree(rack, p, size)){ $('ri-pos').value = p; return; }
}
async function saveRackItem(){
  const id = $('ri-id').value, kind = $('ri-kind').value;
  const body = {rack_id: $('ri-rack').value, u_pos: Number($('ri-pos').value), u_size: Number($('ri-size').value), label: $('ri-label').value.trim(), memo: $('ri-memo').value.trim()};
  if(!body.u_pos){ toast('시작 위치(U)를 입력하세요'); return; }
  if(!id && kind === '장비' && !$('ri-dev').value){ toast('장비를 고르세요'); return; }
  if(kind === '확장 장치'){
    if(!$('ri-parent').value){ toast('확장 장치를 붙일 본체 장비를 고르세요'); return; }
    Object.assign(body, {parent_device_id: $('ri-parent').value, model: $('ri-model').value.trim(), label: $('ri-ext').value.trim() || '확장 장치'});
  }
  if(kind === '콘솔') Object.assign(body, {model: $('ri-con-model').value.trim(), label: $('ri-con').value.trim() || 'TFT 콘솔'});
  try {
    if(id) await _apiSend('PATCH', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/items/${id}`, body);
    else await _apiSend('POST', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/${body.rack_id}/items`, {...body, kind, device_id: kind === '장비' ? $('ri-dev').value : ''});
  } catch(e){ toast(e.message); return; }
  closeModal('modal-rack-item'); loadRacks();
}
async function deleteRackItem(){
  const id = $('ri-id').value;
  if(!confirm('랙에서 뺄까요? (장비 리스트의 장비는 그대로 남습니다)')) return;
  try { await _apiSend('DELETE', `/api/engineers/${ENG_ID}/sites/${currentSiteId}/racks/items/${id}`); } catch(e){ toast(e.message); return; }
  closeModal('modal-rack-item'); loadRacks();
}



