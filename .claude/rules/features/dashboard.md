---
paths:
  - "routers/dashboard.py"
  - "routers/todos.py"
  - "routers/personal.py"
  - "routers/notify.py"
  - "routers/site_checklist.py"
  - "routers/development.py"
  - "static/js/app/02-dashboard.js"
  - "static/js/app/03-checklist.js"
  - "static/js/app/14-admin.js"
  - "tests/test_todos.py"
  - "tests/test_personal.py"
  - "tests/test_dashboard_week.py"
---
# 대시보드 · 사이트 체크리스트 · 아침 알림 · 포털 기획서 · 폐지된 메뉴

> 아래 경로의 파일을 열면 자동으로 불러오는 기능별 상세. 이 기능을 바꾸면 같은 커밋에서 이 파일도 고친다.

- **대시보드** (`page-dashboard`, `routers/dashboard.py`, `renderDashboard`) — **주간 시간표 구성**. 예전 2×2 카드 대시보드(요약 띠 4칸·이번 주 일정 목록·프로젝트 현황·사이트 할 일·챙길 것 탭)는 git 태그 **`dashboard-before-b`** 에 있다(되돌리기: `git checkout dashboard-before-b -- templates/index.html static/js/app/01-core.js static/js/app/02-dashboard.js static/js/app/03-checklist.js static/js/app/06-entry.js static/css/style.css` 후 캐시 번호 올림).
  - **한 화면 구성**(`#page-dashboard.active` 높이 = 100vh − 64px, 넘치면 칸 안에서만 스크롤): ① 머리 `.dash-head` = 왼쪽 `#dash-title`(큰 날짜 'M월 D일 O요일' + 이름·사이트·장비 수 + `#dash-sub` '이번 주 n건 중 m건 완료', `_dashHead` 01-core), 오른쪽 `.kb-head-r`(다음 주일 때만 건수 `#dash-week-cnt`·기간·이번 주/다음 주 탭 `switchDashWeek`). ② `#dash-alert` = 진행 중 장애(발생일 오늘 이전·미완료)와 지연(이번 주 월요일 전 미완료) 띠, 있을 때만.
    ③ `#dash-week.kb-week` = **월~일 7칸 시간표**(`renderDashWeek`, 평일 1fr·주말 .6fr, 오늘 칸 파랑 바탕): 칸마다 일정 카드 `.kb-ev`(체크박스 = 완료 처리 `weekDoneSched`/`weekDonePlan`/`dashToggleCL`, 구분·시간, 제목 두 줄, 사이트; 누르면 입력 창; 왼쪽 선 = 기술지원 파랑·장애 빨강·체크리스트 주황·점검 회색). 점검·기술지원·이번 주 마감 체크리스트·완료한 장애·앞으로 예정된 장애. ④ 아래 `.kb-low` 왼쪽 = **프로젝트 현황**(예전 카드 그대로 `renderDashProjects`: 완료 전 프로젝트 진행률, 없으면 최근 완료 — 머리 '확인할 것 n' 버튼 `dashProjTodo` = 산출물 미제출·이번 달 마감(`project_todo`)을 목록 위에 펼침, 줄 클릭 = `openProjectDetail`; 카드 안 상자 없이 줄 목록.), 오른쪽 = **To Do**(`#dash-todo-card`, 아래 'To Do' 항목).
    OS 지원 종료 목록은 대시보드에서 뺐다(메뉴 'OS별 EOS 현황'·사이트 관리 'OS'). 1100px 이하는 시간표가 날짜별 세로 목록, 아래 두 칸은 한 줄씩.
  - **확인할 것**(서버 `_todo` → `todo[{key,label,count,detail,go,arg}]`, 건수 0 은 뺌): 지연 점검·기술지원 / 캘린더에서 가져온 건 제목 확인(`go='entry'` — 가장 이른 건의 입력 창을 바로 엶) / 주간보고서 미제출(누군가 처음 제출한 주 이후 + 팀장이 있을 때만) / 점검 누락·계약 임박(`sites.check_missing`·`contract_days`) / 라이선스 변경 / 보안 권고 / 테스트 VM 기한(go='lab' + arg 탭). 새 '할 일'은 `_todo`에 넣는다. 프로젝트 관련(산출물 미제출·이번 달 마감)은 `_project_todo` → 응답 `project_todo`. 화면에 있는 동안 1분마다·창으로 돌아올 때 다시 불러옴(`_dashAutoRefresh`, 입력 창이 열려 있으면 안 함).
- **사이트 체크리스트** (`page-checklist`, `drawChecklist`) = 테두리 표(`#page-checklist` 범위 CSS로 사이트 관리와 같은 선 색). 마감 칸은 `_clDue`(D-n)만, 날짜는 title. 체크리스트 없는 사이트는 `<details class="cl-nosite">`(펼침 상태 `_clNoSiteOpen`).
- **아침 알림** (`routers/notify.py`, 계정 메뉴 '아침 알림 설정' `modal-notify`): `notify_settings`(엔지니어당 1건, 웹훅 `secure_store` 암호화, `send_time`, `weekdays_only`, `last_sent`, `last_result`). `app.py` `_notify_loop` 1분마다 `send_due()` — 시각이 지났고 오늘 안 보냈으면 보냄(실패해도 그날은 다시 안 보냄). 내용 `build_digest`(오늘·내일·지연 일정, 미처리 장애, 워런티 30일, OS EOL 90일, 미해결 이슈·이미 종료 장비 수). 형식은 주소로 고름 `hook_kind`(Slack/Discord/Google Chat/Teams MessageCard/Teams 워크플로 Adaptive Card/그 밖 `{"text"}`). https 만, `remote.blocked_target` 으로 내부 주소 거부. `GET /notify/preview`, `POST /notify/test`. `notify_settings.mention`(`clean_mention`: Slack 멤버 ID `U…`/`W…`, `@channel`, `@here`, Discord 숫자 ID) → `mention_tag`가 메신저별 글자(Slack `<@U…>`/`<!channel>`/`<!here>`, Discord, Google Chat `<users/all>`, Teams 는 없음)로 제목 앞에 붙인다 — 멘션 없는 웹훅 글은 Slack 기본 설정에서 핸드폰 푸시가 안 뜨기 때문.
- **포털 기획서** (`page-portal-plan`, 관리자 그룹, `data-admin`) = `routers/development.py` `GET|PUT /api/dev/plan`(관리자만, 라우터 등록 시 `require_admin`). 본문은 `data/portal-plan.md`(마크다운, **git 제외** — 내부 문서), 화면은 `_tnRender`(기술 노트와 같은 마크다운 표시), 수정 창 `modal-portal-plan`. 기능·구조가 크게 바뀌면 이 문서의 현황·결정 기록도 맞춘다.
- 기존 "작업 현황/이력"(WorkLog, `/logs`) 메뉴와 "월간 보고서" 메뉴는 폐지. `/logs` API와 `worklogs` 테이블은 남아 있음.
- **대시보드 To Do** (`routers/todos.py` `GET/POST /api/engineers/{id}/todos`, `PATCH|DELETE /todos/{todo_id}`, `POST /todos/log`·`/todos/skip`, 표 `todos` 마이그레이션 0017, 화면 `loadTodos`/`renderTodos` 02-dashboard, 테스트 `tests/test_todos.py`): 오늘 손을 움직여야 끝나는 일을 **체크 목록 하나**로. 자동 항목은 `todos.compute` 가 지금 데이터로 계산(저장 안 함, 처리하면 저절로 빠짐), 항목 = `{key, kind, title, sub, site, when, bucket(late|week|any), act, ref, skip, go, arg, tab}`:
  일정(날짜 지났는데 예정인 점검·기술지원 — 대시보드 '지연'과 같은 기준, 체크 = 완료 처리) / MOP(오늘~3일 뒤 '기술지원' 이고 세부 작업계획 줄 없음 `_mop_empty`, 누르면 입력 창 계획 탭) / 장애(90일 안 완료한 장애인데 원인·조치 빈 칸, 누르면 장애 보고서) / 체크(사이트 체크리스트 이번 주기 남은 항목, 마감 7일 안 = 이번 주, 체크 = 완료) / 이슈(직접 등록한 미해결 이슈, 같은 제목 한 줄 `ref` = 쉼표 id, 긴급·높음 = 이번 주, 체크 = 확인 후 모두 '완료') / 보안('조치 필요'로 둔 권고만 — 미확인 권고는 **아침 팝업**(`modal-vuln-pop`, 25-vulns.js)에서 '조치 필요' 칸을 체크하고 [체크한 것 To Do 로] `vulPopToTodo` = '조치 필요' 저장, [나머지 해당 없음] `vulPopRest`; 악용 중·critical = 이번 주, 체크 = 확인 후 '조치 완료'(메모 유지 `arg`), 클릭 = 확인 상태 창 `vulPopOpen`)  / 확인(대시보드 `_todo` 중 위와 겹치지 않는 것 + `_project_todo` + 지원 만료 30일 안 → 그 화면 `dashTodoGo`) / 메모(개인 할 일 `todos.kind='memo'`, '+ 할 일', 줄 클릭 = 고치기).
  MOP·장애는 줄에 마우스를 올리면 **해당 없음**(`todos.kind='skip'`, ref = 항목 키, 다시 안 나옴 — 되돌리기 화면은 아직 없음, DB 에서 줄 삭제). 자동 항목을 To Do 에서 체크하면 `kind='log'` 를 남겨 **오늘 완료**에 흐리게(7일 지나면 지움). 묶음(기한 지남/이번 주/언제든) 안에서 같은 종류가 4건 넘으면 접힌 한 줄(`TD_FOLD`, 체크·메모 제외). 위 거르기 탭 = 작업(일정·MOP·장애)·체크리스트·이슈·보안·메모·확인. '+ 이슈' = 사이트 이슈 등록 창.
  사용자 결정으로 뺀 것: 점검표 미등록(점검표를 포털에 가끔만 올려 너무 많이 잡힘), 미확인 보안 권고(아침 팝업에서 골라 넘김).
- **개인 일정** (`routers/personal.py` `GET/POST /api/engineers/{id}/personal-events`(`start`·`end`·`q`·`category`), `PATCH|DELETE /{ev_id}`, 표 `personal_events` 마이그레이션 0018, 화면 02-dashboard `loadMyEvents`·`openMyEvent`·`openMyLog`, 창 `modal-my-event`·`modal-my-log`, 테스트 `tests/test_personal.py`·tests_ui `test_personal_event_windows`): 시간표 요일 칸의 **빈 곳**(`.kb-evs` 자체 클릭)을 누르면 그 날짜로 등록 창. 구분 = 개인 테스트/사내 업무/기타(`CATEGORIES`), **여러 날**(`end_day`, 마이그레이션 0020 — 비우면 하루, 종료일 < 시작일 거부, 같은 날이면 비움, 목록 `start` 는 기간이 겹치는 것까지 = 지난주 시작 일정도 이번 주에 나옴), 시간·끝 시간(선택 — 여러 날이면 첫날 시작·마지막 날 끝), 할 내용(`memo`), **기록**(`record` — 한 일·결과), 완료. `entries` 와 다른 표라 **주간보고서·서비스 지원 이력·알림·To Do 에 안 들어간다**(일부러). 시간표 카드는 `k-my`(남색 줄), 지연 표시 없음, 체크 = 완료, 머리 '이번 주 n건' 에는 셈. 머리 [개인 일정 기록] = 기간·구분·검색으로 지난 개인 일정과 기록을 보는 표(줄 클릭 = 수정 창).
- **시간표 줄 구성** (사용자 결정 — 구글 캘린더처럼, `renderDashWeek`): 7열 격자에 위에서부터 ① **개인 일정 줄** — 개인 일정 전부(하루짜리도) 남색 막대, 걸친 날만큼 ② **여러 날 줄** — 구글에서 가져온 이틀 이상 점검·기술지원(`entries.end_date`) 막대(점검 회색·기술지원 파랑) ── 가는 선(`.kb-sep`) ── ③ 하루 일정 카드(점검·기술지원·체크리스트 마감·장애, `.kb-evs`). 막대는 진한 색 + 흰 글씨(흰 카드와 구분, 마우스를 올려도 바탕 유지), 줄 높이 30px, 겹치면 그 묶음 안에서만 줄을 늘림(`toBars` lane), 이번 주에 없으면 그 줄은 안 생김. 하루짜리 막대는 구분 글자를 빼고 제목·시간만. 주 밖으로 이어지면 끝이 화살표 모양(`cont-l`/`cont-r`, clip-path). 지연은 마지막 날 기준. API `week.schedules/workplans` 에 `end_date`, 완료 일정은 종료일이 이번 주면 지난주 시작도 포함(테스트 `tests/test_dashboard_week.py`). 좁은 화면(1100px 이하)은 한 줄: 막대 먼저, 날짜 순(`order`).
