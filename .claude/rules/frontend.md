---
paths:
  - "static/**"
  - "templates/**"
---
# 화면 규칙 (바닐라 JS SPA)

## 파일과 불러오는 순서
- 빌드·프레임워크 없음. `templates/index.html` 한 장 + `static/js/app/NN-이름.js` 를 번호 순서대로 일반 `<script>`(모듈 아님)로 불러온다. 최상위 `function`·`let`/`const` 는 모든 파일이 함께 쓴다(HTML `onclick` 에서 바로 부름) — 이름이 겹치면 `test_frontend_names` 가 잡는다.
- 파일을 불러오는 순간 실행되는 최상위 코드에서 **뒤 번호 파일의 함수·변수를 쓰지 않는다**(아직 없음). 시작 처리는 `99-boot.js`(반드시 마지막)에만.
- 새 화면은 새 파일(99 앞 빈 번호)을 만들고 `index.html` script 목록에 같은 순서로 넣는다. 문서의 'app.js `함수`' 는 `grep -n "function 이름" static/js/app/*.js` 로 찾는다.
- JS·CSS 를 고치면 `index.html` 의 `static/js/app/*.js?v=N` 을 **모두 같은 번호로** 올리고, `style.css?v=N` 도 올린다.
- 외부 라이브러리는 CDN(cdnjs): marked, highlight.js. (`templates/remote.html` 은 `static/vendor/` 것만 — `00-markdown.js` 도 함께 쓰니 번호를 올리면 그 `?v=` 도)

## 화면·메뉴
- 화면 추가: ① 사이드바 `<div class="nav-item" data-page="xxx">` ② `<div class="page" id="page-xxx">` ③ `01-core.js` NAV 핸들러에 `if(page==='xxx') renderXxx();`. 새 화면·탭·창은 `tests_ui/test_screens.py` 에도 넣는다.
- 지금 화면은 주소 `#페이지`에 남는다(메뉴 클릭 = `pushState`, `initApp()` 이 `_navFromHash()` 로 다시 엶, 뒤로/앞으로 = `popstate` → `_navTo`). 숨긴 메뉴(관리자·팀장)나 모르는 이름이면 대시보드. 화면 안 상태(고른 달·열린 창)는 남기지 않는다.
- 관리자 전용 메뉴·페이지는 `data-admin`, 팀장 전용은 `data-lead`(`initApp()` 이 숨김, 서버도 거절).
- 헬퍼 `$(id)`, `api.get/post/patch/del`(**쓰기 post/patch/del 은 4xx·5xx 면 서버 detail 로 오류를 던짐**(`_apiWrite`) → 저장·삭제는 `try { await api.…; } catch(e){ toast(e.message); return; }` 로 감싸 실패 때 창을 닫거나 '저장됨'을 띄우지 않는다. PUT 등 다른 방식은 `_apiSend(method, url, body)` — 같은 규칙. `api.get` 은 응답 JSON 을 그대로 돌려줌), `toast(msg[, ms])`(기본 2.2초, 긴 안내는 ms 로 길게), `renderPagination(...)`(PAGE_SIZE=5), `esc()`. 로그인 정보는 전역 `ENG_ID`·`ENG_NAME`, API 주소는 `` `/api/engineers/${ENG_ID}/...` ``. 이름은 `renderXxx`·`openAddXxx`/`openEditXxx`·`saveXxx`·`deleteXxx`.

## 창(모달)
- `<div class="overlay" id="modal-xxx">` 를 **꼭 `openModal(id)` 로 연다**(`closeModal(id)` 로 닫음). 나중에 연 창이 늘 위(`_ovTop`), Esc 는 맨 위 창부터.
- 닫기(`01-core.js` 맨 위 `_ovIsForm`/`_ovTryClose`): `.form-actions` + 입력 칸이 있으면 입력 창 → 바깥 클릭은 흔들기만, 없으면 보기 창 → 바깥 클릭으로 닫음. 손댄 칸 값이 바뀌었으면 닫기 전에 확인(검색 칸 제외), `closeModal()`(저장·취소 버튼)은 확인 없이 닫음.
- 창 구조: `.modal` 바로 아래 첫 줄 `.modal-head`, 맨 끝 `.form-actions` — 둘 다 sticky 라 이 순서를 지킨다.

## 디자인
- **지금 포털의 스타일을 먼저 보고 그대로 따른다.** 새 모양(카드·칩·별도 상자·바로가기 링크)을 만들지 않고 기존 부품을 쓴다: 표 `.cl-panel`+`.cl-table`, 위 줄 = 왼쪽 요약 글자·오른쪽 버튼(추가 = `btn-primary`), 관리 칸 `icon-btn edit/del`(회색, `.cl-act` 한 줄), 줄 클릭 = 수정 창, 화면 위 숫자 칸 = 요약 띠 `.pj-summary`·`#dash-metrics`, 화면 안 탭 = `.svh-tabs`/`.svh-tab`(제목 옆은 `lab-top`), 배지 `badge b-*`. 비슷한 기존 화면과 나란히 캡처해 선·색·글자 크기·버튼 위치를 맞춘다.
- 색은 `style.css` 맨 위 `:root` 변수만 쓴다(새 hex 금지, `#fff` 도 — 카드·표 바탕은 `--card-bg`): 회색은 `--slate-*`, 파랑은 `--accent` 하나, 남색 `--navy`, 표 제목 줄·박스 머리는 `--head-bg`/`--head-text`.
- 팔레트는 **눈부심 줄임**(사용자 결정): 흰색 대신 미색 카드 `--card-bg`, 베이지 바탕·선, `--slate-*` 는 이름만 slate 이고 값은 따뜻한 회색. 글자 대비는 본문 약 11:1, 작은 보조 글자도 4.5:1 안팎(`--slate-300` 은 빈칸 '-' 같은 일부러 옅은 표시에만). 어두운 테마는 두지 않음. 인쇄용(랙 A4 출력 창)·엑셀·워드는 흰 종이 그대로.
- 표·요약 띠·도구 줄·카드 상자는 **모서리 직각 + `--line-strong` 테두리, 그림자 없음**(사용자 결정 — `style.css` 맨 끝 '표·상자 모서리 통일' 목록, 새 상자는 거기에 넣거나 radius 를 주지 않음). 둥근 모서리는 버튼·입력 칸·배지·칩·창(모달) 바깥 틀·입력 창 안 구역만.
- 색은 상태에만(위험 빨강·주의 주황·완료 초록·진행 파랑). 구분(분류) 배지는 무채색 `b-gray`(서비스 구분만 기술지원 파랑·장애 빨강·점검 회색·프로젝트 `b-navy`). 대시보드 카드 제목 띠(`dc-*`)는 기본 남색, 이슈 `--red-600`, 워런티 `--amber-600`.
- 글꼴은 Pretendard(`static/vendor/pretendard`).
