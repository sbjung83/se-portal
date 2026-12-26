// SE Portal 화면 스크립트 — 마크다운 그리기 (기술 노트·프로젝트·라이선스·기획서 + SSH 터미널 창의 작업 매뉴얼)
// index.html 과 templates/remote.html 이 함께 불러온다 — 다른 app/*.js 의 함수를 쓰지 않는다.
// 마크다운 → HTML. **남길 것 목록**으로 거른다(지울 것 목록은 svg 링크·<base>·'java<탭>script:' 등이 빠져나갔음).
// 기술 노트·프로젝트 설명·라이선스 설명(관리자가 쓰고 모두가 봄)·포털 기획서가 같이 쓰고, 노트 초안에는 구글 캘린더 일정 설명도 들어온다.
const _TN_TAGS = new Set(('p br hr h1 h2 h3 h4 h5 h6 ul ol li blockquote pre code em strong b i u s del ins sup sub kbd mark '
  + 'a img table thead tbody tfoot tr th td input details summary span div').split(' '));
const _TN_DROP = 'script,style,iframe,frame,frameset,object,embed,applet,base,meta,link,form,button,select,textarea,'
  + 'svg,math,template,noscript,noembed,xmp,title,head,audio,video,source,track,canvas,dialog,portal';   // 안의 내용째 지움
const _TN_ATTRS = new Set(['href', 'src', 'alt', 'title', 'class', 'colspan', 'rowspan', 'align', 'start', 'type', 'checked', 'disabled', 'open']);
// 주소는 http·https·mailto 또는 스킴 없는 상대 주소만 (브라우저처럼 제어 문자·공백을 먼저 뺀 뒤 판단)
function _tnSafeUrl(v){
  const u = String(v).replace(/[\u0000- \u007f-\u009f]/g, '');
  return /^(https?:|mailto:)/i.test(u) || /^[^:/?#]*(?:[/?#]|$)/.test(u);
}
function _tnClean(root){
  root.querySelectorAll(_TN_DROP).forEach(x => x.remove());
  [...root.querySelectorAll('*')].reverse().forEach(x => {          // 안쪽부터 — 껍데기를 벗겨도 순회가 꼬이지 않게
    const tag = x.localName;
    if(!_TN_TAGS.has(tag) || x.namespaceURI !== 'http://www.w3.org/1999/xhtml'
       || (tag === 'input' && (x.getAttribute('type') || '').toLowerCase() !== 'checkbox')){
      x.replaceWith(...x.childNodes);                                // 모르는 태그(<vmid> 같은 글)는 글자만 남김
      return;
    }
    [...x.attributes].forEach(at => {
      const n = at.name.toLowerCase();
      if(!_TN_ATTRS.has(n) || ((n === 'href' || n === 'src') && !_tnSafeUrl(at.value))) x.removeAttribute(at.name);
    });
    if(tag === 'input') x.disabled = true;                           // 할 일 목록 체크칸은 보기만
  });
}
function _tnRender(el, body){
  if(!window.marked){ el.textContent = body || ''; return; }
  const tpl = document.createElement('template');
  tpl.innerHTML = marked.parse(body || '', {breaks: true, gfm: true});   // 줄바꿈은 쓴 그대로 유지
  _tnClean(tpl.content);
  tpl.content.querySelectorAll('a').forEach(x => { x.target = '_blank'; x.rel = 'noopener noreferrer'; });
  el.innerHTML = ''; el.appendChild(tpl.content);
  if(window.hljs) el.querySelectorAll('pre code').forEach(c => hljs.highlightElement(c));
}
