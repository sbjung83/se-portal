# CLAUDE.md
Always respond and explain everything in Korean. (모든 대답과 설명은 무조건 한국어로 할 것)
SE Portal — 서버 엔지니어 업무 관리 포탈 (사이트/장비/점검일정/이슈/프로젝트/작업계획/기술노트).
단일 페이지(SPA) 프론트 + FastAPI REST 백엔드 + SQLite. Rocky Linux 9 / systemd + nginx 로 운영.

## 실행 / 운영

```bash
# 개발 실행 (venv 사용)
/opt/se-portal/venv/bin/python app.py                      # 0.0.0.0:8000
/opt/se-portal/venv/bin/python -m uvicorn app:app --reload  # 자동 리로드

# 운영 (systemd, User=appuser)
sudo systemctl restart se-portal
journalctl -u se-portal -f

# 라우트 목록 확인
/opt/se-portal/venv/bin/python query_routes.py
```

- 최초 설치: `cd /opt/se-portal && sudo bash install.sh` (python3.11, nginx, venv, SELinux 설정)
- nginx(80→443 넘김, 443 HTTPS·자체 서명 인증서 `/etc/pki/nginx/se-portal.crt`) → uvicorn(127.0.0.1:8000, 외부 직접 접속 불가). 업로드 한도 50MB (`se-portal.nginx.conf`). `/docs`·`/openapi.json` 은 꺼져 있음.
- **테스트**: `venv/bin/python -m pytest -q` (`pytest.ini` → `tests/`, pytest 는 `requirements-dev.txt`). `tests/conftest.py` 가 어떤 라우터보다 먼저 `database.engine`/`SessionLocal` 을 메모리 SQLite 로 바꿔 끼우고 테스트마다 빈 DB(fixture `db`·`eng`·`make_site`)를 만든다 — **운영 DB 를 여는 테스트를 쓰지 말 것.** 파일: `test_weekly.py`(주간보고서 집계·여러 날·주 넘김·지원요약), `test_gcal.py`(제목·태그 해석, iCal 종료일, `sync_engineer(events=…)` 로 가져오기·연결·종료일 갱신), `test_textfit.py`(엑셀 줄 나눔 글자 보존), `test_rules.py`(지원 만료·EOS·점검 누락·체크리스트 주기·웹훅·멘션·접속 제한·비밀번호·파트·SAN 복구). **업무 규칙을 바꾸면 같은 커밋에서 테스트도 고치고, 반영 전에 모두 통과시킨다.** 루트의 `test_*.py` 는 예전 단발 스크립트(수집 안 됨).
- **API 스냅샷**(`tools/api_snapshot.py`, 큰 구조 변경 전후 비교): `freeze <DB>` → `prepare <커밋|WORKTREE> <실행 폴더> <DB>` → `run`(화면 GET 전부) / `scenario`(공통 입력 창·완료 체크·날짜 이동·삭제·구글 동기화 쓰기 45단계 후 스냅샷) → `diff <A> <B> [steps.json]`. 코드·data 사본 안에서만 돌고(서버·백그라운드 루프 없음, 외부 연결 차단) 실행 폴더는 한 번만 쓴다. 결과는 실데이터라 저장소 밖 `/root/se-portal-snap/`(기준: `frozen.db`, `base-bb56d4d/`, `scenario-bb56d4d/`).

## 디렉토리 구조

```
app.py               FastAPI 진입점: 라우터 등록, /static 마운트, "/" → templates/index.html
database.py          SQLAlchemy 엔진/세션(get_db), 전체 ORM 모델, init_db()
routers/<도메인>.py   도메인별 APIRouter (auth, dashboard, sites, projects, logs,
                     schedules, issues, site_checklist, technotes, development, incidents, reports, gcal, entries, lab, remote, leaves, carlog, notify, licenses, racks, contracts)
support.py           장비의 지금 지원(워런티·백계약·자체 유지보수) 계산·만료 판단 (sites·dashboard·notify·contracts 가 씀)
license_guide.py     라이선스 정책 설명 기본 내용(분류·항목·근거 주소, routers/licenses.py 가 씀)
eos_match.py         장비 OS 칸(자유 입력) → OS별 EOS 현황 제품·버전 맞추기 (sites·dashboard·notify 가 씀)
templates/index.html SPA 전체 마크업 (모든 page-* 섹션과 modal-* 오버레이)
static/js/app/       프론트 로직 (바닐라 JS, 프레임워크 없음) — 화면별 파일 `NN-이름.js`, 번호 순서대로 불러옴(아래 '프론트엔드')
static/css/style.css 공통 스타일
data/portal.db       SQLite DB (git 제외)
data/secret.key      접속 비밀번호 암호화 키 (git 제외, 분실 시 복구 불가)
secure_store.py      암호화 도구 (Fernet)
data/portal-development.json  개발 체크리스트 (JSON 파일 저장소, git 추적)
data/report_templates/weekly_report.xlsx  주간보고서 엑셀 양식 (사용자 제공, routers/reports.py가 채움)
uploads/             업로드 파일 (git 제외): 사이트 점검 보고서 `<eng_id>/<site_id>/`, 프로젝트 제출자료 `<eng_id>/projects/<project_id>/`
```

## 메뉴 구성 (서비스 지원)
- **기술지원** (`page-work-plan`) = WorkPlan(작업계획서/MOP, 엑셀 다운로드). URL·테이블명은 `workplans` 그대로.
  - 기술지원 화면 등록분은 id `wp-*`. 점검일정 모달이 만드는 작업자/결재자/MOP 보관 레코드는 `id = Schedule.id` 이며
    기술지원 실적(목록·월별 이력·대시보드)에서 제외. `GET /workplans?scope=support(기본)|schedule|all`, 백엔드는 `support_only()` 사용.
- **점검 일정·기술지원·장애처리 공통 입력 창** (`modal-add-workplan`, `openEntry`/`saveEntry`) = `routers/entries.py` (`/api/engineers/{eng_id}/entries`).
  구분 체크박스(점검/기술지원/장애처리/납품/유선원격/이전/기타, 여러 개 가능). **저장은 입력 1건 = `entries` 1줄**(아래 '점검·기술지원·장애 저장 구조'). 작업자는 새 창 기본값 = 본인, 비우고 저장해도 본인 이름(`_save`, 점검은 그래서 작업자(`has_plan`)가 늘 생김). '점검'이 있으면 `is_check`(+함께 한 지원은 `support` = Schedule.extra_types), 없으면 기술지원(`wp-*`).
  수정 중 구분이 점검 ↔ 기술지원 ↔ 장애처리만 사이로 바뀌면 예전처럼 id 가 바뀐다(`rekey`, 캘린더 연결도 옮김 — 화면이 `wp-` 로 기술지원을 구분). 주간보고서는 체크한 구분마다 해당 열에 1건.
  `GET /workplans`(scope=support)는 `extra_types`가 있는 점검 일정도 `from_schedule: true`로 함께 돌려준다.
  - 구분 **'장애처리'**를 체크하면 창 아래 탭(`세부 작업계획` / `장애처리 보고서`, `entryTab()`)에 보고서 탭이 생기고 Incident 가 함께 저장된다.
    점검/기술지원과 같이 고르면 `Incident.entry_id` = 그 일정 id, 장애처리만 고르면 Incident 1건만(일정 id = 장애 id, `kind: "incident"`).
    `GET /entries/{id}`는 장애 id 를 줘도 연결된 일정을 찾아 준다. 체크를 풀고 저장하면 보고서(Incident)는 삭제. 일정만 지우면 장애 기록은 단독으로 남는다.
    **상태는 하나**: '장애처리'를 체크하면 창의 상태 칸이 접수/처리중/완료가 되고(`inc_status`), 일정 쪽 status 는 완료일 때만 '완료'(그 외 '예정'). 점검 일정·기술지원 목록에서 완료 체크를 바꾸면(`PATCH /schedules|workplans/{id}` status) `incidents.sync_entry_status`가 연결된 장애도 완료 / (완료였으면) 처리중으로 바꾼다.
    장애처리만 체크하면 위의 날짜·시간이 발생 일시(따로 받지 않음). 창 제목은 구분에 따라 '점검 일정 / 기술지원 / 장애 등록·수정'.
  - **세 목록(점검 일정·기술지원·장애처리) 공통 형식** (`app.js` `_svcCols`/`_svcActs`/`_svcDate`/`_svcKind`/`_svcOthers`): 열 = 날짜 / 사이트 / 제목(+아래 작은 글씨 상세) / 구분 / 작업자 / [장애 시간] / 상태 / 관리. 관리 칸은 [Excel][수정][삭제] 자리를 늘 같게(없는 버튼은 숨긴 자리). 요약 카드 클릭 = 조건 필터, 줄 클릭 = 수정 창, 날짜 오름차순, 지연(장애는 '미처리') D+n. 날짜 칸(`_svcDate`)은 날짜만 — 시간은 넣지 않고 title(마우스 올림)로만, 서비스 지원 이력도 같음. 구분 칸에는 함께 등록된 구분도 같은 이름으로 표시(`_svcKind`: 점검=청록 `b-k-check` / 지원 구분=보라 / 장애처리=분홍 `b-k-inc`). 점검·기술지원 쪽 '장애처리'는 `_loadIncLinks`, 장애 쪽은 `GET /incidents` 의 `entry_types`(연결된 일정의 구분). 툴바의 '다른 달 지연/미완료 n건 →'(`_svcOthers`, 점검 일정은 보고 있는 해 안에서만). 툴바의 'YYYY년 M월'은 `label.sv-month` 안의 숨은 `<input type=month id=sm-ym|wp-ym|inc-ym>`(서비스 지원 이력 `svh-month`와 같은 방식, change → `smGo`/`wpGo`/`incGo`, draw 함수가 value 를 맞춤). month 입력을 지원하지 않는 브라우저(Firefox)는 숨기고 ◀ ▶ 로만.
- **장애처리** (`page-incidents`) = Incident 모델, `routers/incidents.py`. `GET /incidents/{id}/report` = 장애처리 보고서 엑셀(`build_incident_workbook`, 양식 파일 없이 코드로 그림: 개요 / 증상·원인·조치 / 사용 파트 / 재발 방지) — 작업계획서와 같은 `technotes._fit`(열 너비 `_R_WIDTHS`)로 줄을 나눠 행 높이 = 줄 수, 칸은 모두 세로 가운데). 보고서의 **사용 파트**는 `incidents.parts`(JSON 목록: 파트명 `name`·Part No. `part_no`·수량 `qty`·제거 S/N `old_sn`·장착 S/N `new_sn`·비고 `note`, 정리는 `clean_parts`/`load_parts`). 공통 입력 창은 `inc_parts`로 보내고, 안 보내면 기존 값 유지. 목록 검색·서비스 지원 이력 검색에 파트명·Part No.·S/N 포함. 등록·수정 창은 따로 없고 공통 입력 창을 쓴다(`openAddIncident`/`openEditIncident` → `openEntry`). 목록·삭제·주간보고서 집계는 `incidents` 표 그대로.
- **서비스 지원 이력** (`page-service-history`) = 점검·기술지원·장애처리를 월 단위로 합쳐 보는 화면 (프론트에서 조합). **입력 1건 = 1줄**(`buildSvcEntries`): 점검 일정(함께 체크한 지원·`from_schedule` 포함) / 기술지원 `wp-*` / 장애만 한 건, `entry_id` 장애는 그 일정 줄에 합쳐 구분 배지(`_svcKind`)·상태(장애 처리 상태 하나)·등급·장애 시간을 붙인다. 작업자 칸(점검은 `workplans?scope=schedule` 연동 레코드의 worker). 줄 클릭 = `openEntry`. 탭은 그 구분이 든 줄만 거름, 요약 숫자는 구분별 건수·합계는 줄 수. 아래 사이트별 투입 횟수(`renderSvhSiteStats`): 달 칸 = 합계 숫자 하나(title 에 구분별), 연간 = 구분별 열 + 합계(탭이 한 구분이면 그 열만). 검색어를 넣으면 그 해 전체에서 찾는다. 예전 "점검 이력" 화면과 "점검 일정" 메뉴 그룹은 없앴고(`GET /schedules/history` API 는 남아 있음), **점검**(`page-schedule-mgmt`, 메뉴·화면 이름은 '점검', 코드·문서에서는 점검 일정)은 서비스 지원 그룹 맨 위에 있다.
- **주간보고서** (`page-weekly-report`) = `routers/reports.py`. 주(월~일) 단위로 점검(완료)·기술지원(작업완료)·장애(발생)를 사이트+일자 1행으로 묶어 양식에 채움.
  **여러 날 일정**: `schedules`·`workplans`·`calendar_events` 의 `end_date`(마지막 날, 하루면 빈 값, `_ensure_column`). 구글 = `gcal._end_day`(종일은 DTEND-1일), 새로 만들거나 연결할 때 넣고, 동기화 때 구글 종료일이 바뀌면 포털 값이 이전 구글 값과 같을 때만 따라감(완료 건은 비어 있을 때만 채움). 공통 입력 창 `#wp-end`(`EntryIn.end_date`, None = 유지, 점검↔기술지원 이동 시 따라감, 장애만이면 숨김). `build_weekly` 의 `_span` → 줄 `end`(같은 줄 여러 건이면 가장 늦은 날), 화면 `_wrDay`, 엑셀 C칸은 글자 `date_span`('2026/11/30~12/01'), 팀은 `end` 최대값·`_page_sheet` 두 줄, `_core` 에 `end` 포함. 건수 = 그 주에 든 날 수(`_days_in`, 사용자 결정 — 이틀이면 2), 주를 넘어가면 겹치는 주마다 같은 줄(시작일 그대로)이 나온다.
  비고(O)는 자동으로 채우지 않는다 — 화면에서 직접 쓰면 `PUT /reports/weekly/remark {start,key,text}`로 `weekly_remarks`(엔지니어·주·줄 key 'YYYY-MM-DD|고객사')에 저장(0.6초 뒤 자동, 빈 값 = 삭제), `GET /weekly`·엑셀·제출이 저장된 비고를 쓴다(body.remarks 가 우선). 예전 localStorage `wrRemarks`는 화면이 처음 열 때 서버로 옮기고 지운다.
  지원요약: 점검 = 캘린더 건은 메모 줄(`_summary`, 설명이 없으면 제목 — 캘린더 [점검] 기본 제목 `gcal.SCHED_TITLES` 월간 = '정기점검', 예전 'PM' 은 2026-12-05 에 DB 에서 바꿈)·직접 등록은 제목 / 기술지원·장애 = **포털 제목**(캘린더 설명은 쓰지 않음), 한 줄 안 같은 문장은 하나만. 확인 안 한 캘린더 건은 응답 `review`(화면 위 노란 안내 + 줄 '내용 확인 필요').
  양식 열: F 정기점검 / G 장애지원 / H~L 은 WorkPlan.support_type(기술지원/납품/유선원격/이전/기타). E 교체파트 = 그 줄 장애의 `incidents.parts`를 `_part_lines`로 파트마다 `PN : 파트넘버` 줄 + `[ 파트명 ]` 줄(있는 것만, 수량은 넣지 않음). E 칸은 왼쪽 정렬(양식은 가운데)·글자 `PARTS_FONT`(12pt, 양식 15pt). 데이터 칸 정렬은 양식 값을 쓰지 않고 통일(D·E·O 왼쪽·들여쓰기 1, 나머지 가운데 — 양식은 10행부터 D 들여쓰기 0). 글자 폭은 픽셀로 어림(`_text_px`: 맑은 고딕 한글 1em·영문 글자별, 칸 = 너비×8+5px, `_avail_px` 여유 8% — **양식의 묶음 열(`<col min=9 max=12>`)은 `_ungroup_cols`로 열마다 나눈 뒤 계산**: 안 나누면 openpyxl 이 J·K·L 을 기본 13 으로 읽어 폭을 크게 어림하고 겹치는 `<col>` 을 저장해 엑셀이 확정사항을 다시 줄바꿈했음), 지원요약은 `_bullets`가 직접 줄을 나눠 둘째 줄부터 '- ' 뒤에 맞춤, 행 높이 = 줄 수 × 글자 크기 × `LINE_PT`(1.6, 양식의 15pt 2줄 48·5줄 120), 한 줄이면 25.05. 특이·확정 칸(20pt)도 들여쓰기 1·같은 계산, 긴 줄은 `_hang_text`('- '·'1. ' 줄의 둘째 줄을 그 뒤에 맞춤). 팀 엑셀 첫 시트(`team._page_sheet`)도 같은 함수(`_hang_text`/`_count_lines`, 폭 `team._avail`, 높이 `team._row_h`)를 쓴다.
  화면 제목은 'YYYY년 M월 n주차'(**월요일 기준**: 그 주 월요일이 든 달의 n번째 월요일, `_wrWeekNo`). 누르면 `#wr-pick` 고르기 창(해 ◀ ▶ / 12개월 / 주차 목록) — 주차 목록·건수는 `GET /reports/weekly/weeks?month=YYYY-MM`(주마다 `build_weekly` 의 total), ✎ = 특이·확정사항을 직접 고친 주(localStorage `wrTexts`).
  확정사항 기본값 = 다음 주(월~일)의 점검·기술지원(`wp-*`)·장애처리, 한 줄 `n. [구분·구분] 사이트 : 제목 (M/D)`. 일정과 함께 등록한 장애는 그 일정 줄 구분에 '장애처리'만 붙인다.
- **팀 주간보고서** (`page-team-report`, `data-lead`) = `routers/team.py` (`/api/team/weekly`, `/api/team/weekly/xlsx` — `eng_id` 없음, `Depends(require_lead)`로 등록). 팀장 = `users.is_lead`(`_ensure_column`), 관리자가 계정 관리 '팀장' 칸(`POST /api/auth/users/{id}/lead {on}`, 본인 지정 가능)에서 지정, `/me`·로그인 응답 `is_lead` → 프론트 `IS_LEAD`, `initApp()`이 `data-lead` 메뉴·페이지를 숨김.
  - 엔지니어 쪽: 주간보고서 [제출] `POST /reports/weekly/submit`(엑셀 다운로드와 같은 body `_wrBody()`) → `weekly_submissions`(엔지니어·주(월요일)당 1건, `data` = build_weekly 의 rows(비고 반영)·totals JSON, notes, confirmed, submitted_at). 다시 제출 = 덮어씀. `GET /reports/weekly/submission?start=` 의 `changed` = 제출 뒤 포털 내용(`_core`: 날짜·사이트·요약·파트·작업자·건수)이 바뀜 → '제출 후 바뀜'. `DELETE` 로 제출 취소(화면 버튼은 없음).
  - 취합(`build_team`, 사용자 결정: **일자별**): 제출분만, (날짜, 사이트) 같은 줄은 하나로 — 요약·파트·비고는 겹치지 않게 이어 붙이고 작업자 이름을 모으며 구분별 건수는 **최대값**(함께 간 점검을 두 번 세지 않음). 엔지니어 특이사항은 제출 현황 표에만, 아래 특이사항 = 팀장이 직접 씀(`team_weekly_notes` 주당 1건, `PUT /api/team/weekly/notes {start,text}` 0.6초 자동 저장·빈 값 삭제, 엑셀 두 시트 모두 이 값), 확정사항 = 번호 떼고 같은 줄 합쳐 (M/D) 순으로 다시 번호 + `— 이름`. 미제출 엔지니어는 목록에만. 화면에서 제출 현황 줄을 누르면 그 엔지니어만(`_trEng`, 다시 누르거나 '전체 보기'로 해제): 합친 줄 대신 줄마다 `by[eng_id]`(그 사람이 제출한 요약·파트·비고·작업자·건수)를 쓰고, 요약 칸 합계·확정사항('— 이름')도 그 사람 것만. 엑셀은 늘 팀 전체. 엑셀은 `write_weekly_xlsx` 그대로(특이·확정 칸은 줄 수만큼 행 높이 늘림) — `_team_workbook`: 첫 시트 '팀 주간보고서' = 화면과 같은 구성(`_page_sheet`: 요약 → 엔지니어별 제출 현황 → 지원 내역 → 특이사항·확정사항, 색은 화면 변수 값), 두 번째 시트 = 회사 주간보고서 양식(일자별 합친 내용). 화면을 바꾸면 `_page_sheet`도 맞출 것.
- **구글 캘린더 연동** (`page-gcal`) = `routers/gcal.py`. 엔지니어별 iCal 비공개 주소(`calendar_links.url`, 암호화 저장)를 10분마다 읽어(`app.py`의 `_calendar_loop`)
  제목 `[종류] 고객사 - 엔지니어` 중 본인 이름이 든 일정만 점검 일정(Schedule)/기술지원(WorkPlan)으로 등록. `calendar_events`가 구글 일정↔포털 레코드 연결(중복 방지, 변경·삭제 반영, 완료 건은 보존).
  `calendar_links.start_date`(기본: 연동한 날) 이후 ~ 오늘+180일만 다룸. 포털에 같은 날·같은 사이트 건이 이미 있으면 새로 만들지 않고 연결(`adopted`, 구글에서 지워도 포털 건은 유지).
  `[장애처리]` = Incident(접수·보통, 발생일=일정 날짜, 설명→증상, `target_type='incident'`). `[점검/장애처리]`·`[기술지원 및 장애처리]`는 그 일정 + `entry_id`로 연결된 Incident(`classify()` 네 번째 값). 구글에서 지워질 때 `_inc_in_use`(상태가 접수가 아니거나 원인·조치·파트 등 입력)인 장애는 지우지 않고 남긴다(연결 장애는 `entry_id`만 비움). 공통 입력 창에서 구분을 바꾸면 `calendar_events` 연결도 새 레코드(장애 포함)로 옮긴다.
  **제목·내용 확인**: 기술지원·장애처리(연결 장애 포함)의 포털 제목 = 캘린더 설명 첫 줄(`desc_title`, 머리 기호 제거, 없으면 '고객사 기술지원/장애처리'). 가져오면 `calendar_events.need_review=True` → 목록 제목 옆 '내용 확인' 배지(`GET /calendar/review` → `_reviewIds`/`_svcReview`), 공통 입력 창 위 안내(`entries` 응답 `need_review`, `#wp-review-note`). 공통 입력 창에서 저장하면 `need_review=False`(`entries._save`) — 그 뒤로 동기화는 제목·목적·증상을 덮어쓰지 않는다(`_sync_desc`, 날짜·사이트 이동은 반영). 확인 전에는 설명이 바뀌면 제목도 따라 바뀜(`_retitle`). NULL(예전 건)은 동기화 때 `_legacy_review`가 자동 제목을 설명 첫 줄로 바꾸고 손대지 않은 건만 확인 필요로 둔다.
  점검은 혼자 가도 작업자 연동 레코드(WorkPlan id = 일정 id, worker = 캘린더 작업자 또는 본인)를 만든다(예전에는 여러 명일 때만 만들어 작업자가 비었음).
  종류·사이트를 못 정하면 '확인 대기'. 의존 패키지: `httpx`, `icalendar`, `recurring-ical-events`.
- **사내 테스트서버** (`page-lab`, 시스템 메뉴) = `routers/lab.py` (`/api/engineers/{eng_id}/lab`). 서버(`lab_servers`: 분류·이름·OS·주소·메모) 1대에 계정(`lab_accounts`) 여러 개.
  비밀번호는 `secure_store`로 암호화 저장, 목록에는 내려주지 않고 `GET /lab/accounts/{id}/password`로만 돌려준다. 수정(PUT)은 계정 목록 통째로 교체(비밀번호 생략 = 기존 유지). **접속 정보는 DB에만 두고 코드·git에 넣지 말 것.**
- **결재 문서 관리** (`page-docs`, 사이드바 '결재 문서' 그룹 — 서비스 지원 아래) = 한 페이지에 문서 종류마다 탭 1개: 휴가원 / 차량 운행 일지 / 법인차량 점검 품의서 / 개인 경비. **문서 종류가 늘면 메뉴를 늘리지 말고 탭(`doc-tabs` 버튼 + `doc-pane-<키>` + `app.js`의 `DOC_TABS`)을 추가한다.** 탭 위 '2026년'/'2026년 11월' 글자는 `ymPick(el, cur, cb)`(cur 'YYYY'=년도만, 'YYYY-MM'=년도·월; body 에 붙는 `.wr-pick.ym-pop` 창, 브라우저 무관) — 다른 화면에서 년도·월 고르기가 필요하면 이것을 쓴다. **양식 파일은 화면에서 올리지 않고 서버의 `data/doc_templates/`에 직접 둔다** (실명이 들어 있어 git 제외).
  - **법인차량 점검 품의서** = `routers/carrepair.py` (`/api/engineers/{eng_id}/carrepairs`, 연도별 `?year=`). 저장 1건 = 정비 이력 1건(`car_repairs`, 품목은 `items` JSON: 품명·단가(부가세 별도)·수량). `GET /{id}/document`가 `data/doc_templates/car_repair.xlsx`에 채워 내려준다(칸 위치는 모듈 docstring, 대금지급조건·입고(예정)일은 기입하지 않음, 품목 16~21행 6줄, 특기사항 25~33행, 금액·소계·계·매입금액은 양식 수식). 담당 칸의 부서·직급·성명은 휴가원 내 정보(`leave_profiles`)를 쓴다. `car_repair.xlsx`는 사용자가 올린 `법인차량 점검_품의서.xlsx`에서 입력 칸을 비우고 G16~G21·D10을 수식으로 바꿔 만든 것.
  - **개인 경비** = `routers/expenses.py` (`/api/engineers/{eng_id}/expenses`, 월 단위 `?month=YYYY-MM`). `expense_reports`(그 달 제목·신청자·카드 번호) + `expense_items`(날짜·거래처·지출내용·법인카드/현금 금액·비고, 칸을 고치면 바로 PATCH). 신청자·카드 번호는 저장할 때마다 `expense_profiles`에 남아 새 달의 기본값이 된다(달마다 수정 가능). **카드 번호는 `secure_store`로 암호화 저장**, 양식(`data/doc_templates/expense.xlsx`, 6~38행 33줄)에는 끝 4자리만 `법인카드\n(1234)`로 넣는다. 날짜 칸은 엑셀 날짜 숫자로 써서 양식 서식(mm-dd-yy)을 그대로 쓴다.
  - **휴가원** = `routers/leaves.py` (`/api/engineers/{eng_id}/leaves`). 화면에서 종류·기간·일수·사유·신청일만 받아 `leave_records`에 저장 → 연차 사용 내역 목록 → `GET /{id}/document`가 `data/doc_templates/leave.docx`에 값을 채워 내려준다.
    채우기는 `build_leave_doc()`: 양식에 적힌 글자(부서·직위·성명·사유 칸, "부터"/"까지"/"일간", `종류( )`)로 자리를 찾으므로 **양식을 바꾸면 이 함수도 확인할 것.** `doc_fill.py`가 워드 XML의 글자만 고쳐 서식을 그대로 둔다(`lxml` 필요).
    leave_type: 연차/월차/생리휴가/경조휴가/공가/병가/조퇴/결근/대체휴무/기타 (양식의 번호 순). **연차·월차만 연차에서 뺀다.** `leave_quotas` = 연도별 총 연차(없으면 15일), `leave_profiles` = 휴가원에 넣을 부서·직위·성명(비면 양식 그대로, 성명은 로그인 이름). 연도는 기간 시작일 기준. 일수는 평일 수로 자동 계산(공휴일 모름).
  - **차량 운행 일지** = `routers/carlog.py` (`/api/engineers/{eng_id}/carlog`, 월 단위 `?month=YYYY-MM`). `car_profiles`(기본 정보: 성명·차종·차량번호·기본 출발지·사업자등록번호(양식 E3) — 한 번 넣으면 계속 쓰고 언제든 수정, 성명은 비면 로그인 이름), `car_months`(그 달 첫 출발 km), `car_trips`(운행 1줄: 일자·성명(`driver`, 비면 기본 성명)·출발지·운행목적·**거리 km**). 줄의 출발·도착 km 는 저장하지 않고 첫 출발 km 에서 거리를 이어 붙여 계산한다(지난달 마지막 값이 다음 달 첫 값).
    처음 여는 달은 점검 일정 + 기술지원(`wp-*`, 유선원격만 한 건 제외)을 운행 줄로 자동으로 가져온다(`src`로 중복 방지, `POST /import`로 다시). `POST /distribute {start_km, end_km}`는 그 사이 거리를 거래처별 다른 달 평균 거리 비율로 나눠 채운다(기록이 없으면 균등). `GET /download`는 `data/doc_templates/car_log.xlsx`(운행 줄 11~296행, F35~ 수식은 유지)에 써넣는다.
- **테스트 서버 원격 접속** = `routers/remote.py` + `templates/remote.html`(새 탭 접속 화면, `/remote?c=<conn_id>&k=ssh|rdp`). 접속 대상은 `lab_conns`(kind 웹/SSH/RDP, `account_id`=쓸 계정) — `routers/lab.py`의 서버 저장(PUT/POST `conns`, 계정은 `account_idx`=같이 보낸 accounts 순번)으로 관리.
  - 웹 = 새 탭으로 주소 열기(포털 경유 아님). SSH = `asyncssh` ↔ WebSocket `/api/remote/{conn_id}/ssh` ↔ xterm.js. RDP = guacd(127.0.0.1:4822) ↔ WebSocket `/api/remote/{conn_id}/rdp`(부프로토콜 `guacamole`) ↔ guacamole-common-js.
  - **WebSocket 은 `require_login` 을 못 쓰므로 `remote.router` 는 `_LOGIN` 없이 등록하고 `_prepare()`가 세션 쿠키·Origin·소유를 직접 확인한다.** 비밀번호는 서버에서만 풀어 쓴다. 접속마다 `lab_access_logs` 기록(`GET /lab/logs`).
  - guacd 는 podman quadlet 서비스(`/etc/containers/systemd/guacd.container`, 저장소 사본 `guacd.container`; `systemctl status guacd`). nginx 는 `location /api/remote/` 에 Upgrade 헤더·긴 타임아웃 필요(`se-portal.nginx.conf`).
  - **접속 중 감시**(`remote.py` `_watch`): 1분마다 포털 로그인(세션·승인 상태)을 다시 확인해 무효면 끊고(로그아웃·비밀번호 변경·사용 중지 즉시 반영), 키보드·마우스 입력이 30분(`IDLE_LIMIT`) 없으면 끊는다. RDP 는 `key`/`mouse` 명령만 입력으로 친다(sync 응답 제외).
  - **접속 대상 제한**(`blocked_target`): 루프백·컨테이너 내부망(podman0 10.88.0.0/16 등)·링크 로컬·멀티캐스트는 저장(lab.py)과 접속(remote.py, 이름을 풀어 확인) 모두 거부. 서버 자신의 LAN IP(10.10.10.241)로 SSH 하는 것은 허용.
  - 비밀번호 보기·복사(`GET /lab/accounts/{id}/password`)도 `lab_access_logs`에 kind '비밀번호 보기'로 남는다. 관리자는 `GET /lab/logs/all`(화면의 '모든 엔지니어의 기록 보기')로 전체 기록을 본다.
  - nginx 443 에 `X-Frame-Options SAMEORIGIN`·`X-Content-Type-Options nosniff`·`Referrer-Policy same-origin`. HSTS 는 자체 서명 인증서라 넣지 않는다(인증서 경고를 넘길 수 없게 되어 접속이 막힘).
  - 브라우저 라이브러리는 `static/vendor/`(xterm 5.3.0, xterm-addon-fit 0.8.0, guacamole-common-js 1.5.0 — 끝의 `module.exports` 를 떼어 낸 것)에 직접 보관, CDN 아님.
- **OS별 EOS 현황** (`page-eos`, 지식 창고 그룹) = `routers/eos.py` (`/api/eos` — 엔지니어 공용 데이터라 `eng_id` 없음, 로그인만 필요).
  OS·버전별 일반 지원 종료(`eoas`)·지원 종료(`eol`)·연장 지원 종료(`eoes`)를 `eos_products`/`eos_releases`에 저장. 대상 제품은 모듈의 `PRODUCTS`(분류 Windows/Linux/Unix/가상화/IBM — IBM 탭은 PowerVM(VIOS)·HMC·PowerVC, AIX 는 Unix). 탭은 API 의 `categories` 순서대로 화면에 생긴다.
  자료: endoflife.date v1 API(대부분) / Microsoft 수명 주기 페이지 직접 파싱(Hyper-V Server, 종료 시각이 오전이면 전날) / IBM FLRT JSON(`FLRT`: HMC·PowerVM(VIOS) — 레벨을 릴리스(V R / x.y.z)로 묶어 출시일 = 가장 이른 ga, 지원 종료 = 가장 늦은 EoSPS, 'NA'=미발표) / IBM PowerVC Lifecycle Information 페이지 표 파싱(`_fetch_powervc`: 2.3.x 등 릴리스별 EoSPS→eoas, EOS→eol) / `MANUAL`(HP-UX — HPE 사이트를 서버에서 못 읽어 직접 입력, 자동 갱신 안 됨).
  `app.py`의 `_eos_loop`가 1시간마다 `refresh_due()`(마지막 성공 24시간 전 + 마지막 시도 1시간 전)를 보고 갱신. 실패한 제품은 이전 값 유지·`error` 표시. 날짜가 바뀌면 `changes`에 이전 값(화면 '변경' 30일), 새 버전은 `added_at`('신규').
  날짜 칸 값: "YYYY-MM-DD" / "Y"(종료, 날짜 모름) / "N"(미발표) / ""(해당 없음). '지금 갱신'(`POST /api/eos/refresh`)은 5분 간격 제한.
- **사이트 관리** (`page-sites`, `renderSites`/`drawSites`) = `routers/sites.py`. 목록 표 `.st-tbl` 은 `table-layout:fixed`(검색으로 줄이 바뀌어도 열이 안 움직이게, 너비는 th). `.main` 은 `scrollbar-gutter:stable`(스크롤바가 생기고 없어져도 폭 유지 — 모든 화면). 목록 칸: 사이트 / 위치 / 담당자 / 연락처 / 장비 / 이번 달 점검(`month_sched` → `_stMonth`) / 확인할 것 / 관리. 상세 창(`modal-site-detail`, `openSiteDetail`)
  탭 = 개요 / 장비 리스트 / 지원 계약 / 랙 실장도 / 접속 정보 / 파일 / 특이사항.
  - **계약·보관**(`sites` 열 `contract_start`/`contract_end`/`check_cycle`(""/월간/분기)/`archived`, `_ensure_column`): `check_missing(s, today)` = 계약 중·주기 있음·이번 달(분기) 점검 일정 0건이면 "11월"/"4분기", `contract_days`, `CONTRACT_WARN`=60일 → 목록 `check_missing`/`contract_due`/`os_missing`(철수 제외·**서버만** OS 빈 장비)/`os_unknown`(`eos_match.os_unknown`: OS 는 썼는데 `match_os` 가 못 맞춤, 장비 dict 에도) 배지·요약 칸(`#site-summary` 6칸×2줄, 11칸이라 마지막 칸 2열). 아침 알림(`notify.build_digest`)에 점검 누락·계약 종료 30일 이내. 보관 사이트는 목록에서 숨김('보관한 사이트 n곳'), 사이트 선택 칸은 `_liveSites(sites, keep)`, 대시보드·알림의 워런티·EOS·계약에서 제외(데이터는 그대로).
  - **엑셀**: `GET /{site}/devices/export`(양식 겸용, 시트 '장비'+'안내', `DEV_COLS`) → `POST /{site}/devices/import`(form `file`, `apply`=false 미리 보기/true 반영, `_import_devices`: 1행 칸 이름으로 찾음, 관리번호(id) → S/N → 장비명 순 매칭, 빈 칸 = 기존 값 유지, 날짜 `_norm_date`, 유형·상태 값 검사, 오류 줄은 건너뜀, 삭제 없음). 화면 `devImportPick`/`devImportApply`(`modal-dev-import`). `GET /sites/export/all?archived=` = 사이트·장비(워런티·EOS) 두 시트.
  - **파일**(`reports.category` 점검표/구성도/기타, `REPORT_CATS`): 업로드 form `category`(지금 고른 구분 탭, 전체면 점검표), `PATCH /{site}/reports/{id}` 구분 변경(표 안 `select.rep-cat`), `download?inline=true` = 이미지·PDF 브라우저 보기(`INLINE_TYPES`, svg·html 제외). 탭 이름 옆 건수는 `_siteTabCnt(key, n)`(`tcnt-*`). 장비·접속 정보·점검표 파일·특이사항은 같은 형식: 위 `dev-bar`(검색 칸 + 추가 버튼) + `dev-tbl` 표(`load*`가 받아 `draw*`가 검색 반영해 그림), 줄 클릭 = 수정 창, 관리 칸은 `dev-act`(표 칸 그대로, flex 금지 — 여러 줄 행에서 구분선이 어긋남).
  - **지원 계약**(탭 `contracts`, `routers/contracts.py` `/sites/{site}/contracts`, 판단은 `support.py`): `support_contracts`(kind 워런티/백계약/자체 유지보수 = `support.KINDS`, title·vendor·contract_no·sla·start_date·end_date(필수)·memo) ↔ `support_contract_devices`(계약·장비 N:N, Device·Site 삭제 시 cascade). POST/PUT 은 `device_ids` 통째로(PUT 에서 None = 유지, 다른 사이트 장비 400). 워런티 계약 저장 = 연결 장비 `devices.warranty` 를 종료일로(`_sync_warranty`, 삭제해도 칸은 그대로). `support.device_support(d)` = 기간 안 계약 중 종료가 가장 늦은 것 → 없으면 최근 끝난 것 → 계약이 없으면 `devices.warranty`(source 'device'), `next` = 더 늦게 끝나는 다음 계약. `support.due(d)` = 철수 제외·`next` 없음·90일(`WARN_DAYS`) 안 → 장비 dict `support`, 사이트 `expiring_count`, 개요 `warranty`(kind 포함), 대시보드 `expiring_warranties`, 아침 알림(30일)이 모두 이것을 쓴다. 목록 응답 `renewed`(장비가 모두 더 늦은 계약으로 이어짐 → 흐리게), `no_support`, `site_contract`(자체 유지보수 기본 기간). 화면 `drawContracts`/`openContract`/`_ctDrawDevs`(장비 체크 목록, 공통 입력 창의 `en-dev*` 부품)/`_supBadge`(배지 색 `SUP_CLS` 워런티 b-blue·백계약 b-purple·자체 b-green).
  - **랙 실장도**(탭 `racks`, `routers/racks.py` `/sites/{site}/racks`): `racks`(name·size 42/36(`RACK_SIZES`)·location·memo) → `rack_items`(device_id 또는 kind 패치 패널/블랭크/선반/PDU/기타 + label, `u_pos`=맨 아래 U, `u_size`). 서버가 범위·겹침(`_check_fit`)·장비 하나 한 자리·이 사이트 장비만 검사, 랙 크기 줄일 때 넘치는 항목이 있으면 거부. Device·Site·Rack 삭제 시 함께 삭제(relationship cascade). 목록 응답 `unplaced` = 랙에 없는 장비(철수 제외).
    **전산실 배치도**: `rack_rooms`(사이트당 여러 곳, cols×rows 격자 1칸≈600mm(화면 1칸 = `_rkC`: 보이는 폭에 맞춰 `RK_CELL` 24 ~ `RK_CELL_MAX` 46px, 높이 `RK_FLOOR_MAXH` 520 이내, `_rkCellSize` — 끌기·놓기 계산도 `_rkC` 를 그 순간에 읽음), `bg_image` 배경 그림 `uploads/rack_rooms/`(`POST|DELETE|GET /racks/rooms/{id}/bg`, 10MB), `objects` JSON = 기둥·출입문·항온항습기·UPS·분전반·벽·기타 `{id,kind,label,x,y,w,h}` — `_clean_objs`로 정리, PUT 에서 objects 생략 = 유지). 랙 열 `room_id`·`floor_x`·`floor_y`(비면 배치도에 안 놓음)·`facing`(위/아래/왼쪽/오른쪽, `_ensure_column`) — 바닥 크기 1×`RACK_DEPTH`(2)칸, 왼쪽·오른쪽이면 2×1. `PATCH /racks/{id}/floor {room_id,x,y}`(x None = 빼기), `_check_floor` 격자·랙끼리·랙과 표시 겹침 금지(겹치면 표시가 랙 밑에 가려 안 보임, PUT rooms 의 objects 도 랙과 겹치면 400, 표시끼리는 허용), 격자 줄이기·돌리기도 검사. **`#rk-floor` 는 다시 그려도 같은 요소라 dragover/drop 은 `_rkBound` 로 한 번만 붙이고 놓는 순간 `_rkData`·`_rkRoom` 을 읽는다**(그리기마다 붙이면 옛 전산실·옛 표시 목록으로 저장돼 표시가 사라지거나 다른 전산실에 놓였음). 첫 전산실을 만들면 전산실 없는 랙을 모두 거기로, 다른 전산실로 옮기면 자리 초기화, 전산실 삭제 = 랙은 '전산실 미지정'으로 남음. 화면 `drawRackFloor`/`_rkBindFloor`(`_rkFDrag`), 실장도 = 랙 틀(`.rk-frame`) + 틀 밖 이름표(`.rk-lbls`, `.rk-stack`) + 오른쪽 '랙 정보'(`_rkInfo`: `.pjo-tbl` 크기·사용·빈 칸(이어진 빈 칸 최대)·장비·앞면·전산실·위치 + 실장 목록 `.dev-tbl`, 줄 클릭 = `openRackItem`), `_rkRoom`('_none' = 미지정 탭)·`_rkSel`(아래 실장도는 **늘 랙 하나** — 배치도·'배치도에 없는 랙' 목록에서 누른 랙, 없거나 다른 전산실 랙이면 배치도 위·왼쪽 첫 랙 자동, 새로 만든 랙은 바로 선택. 배치도가 없을 때(전산실 없음·미지정 탭)는 `#rk-rack-tabs` 랙 이름 탭으로 고름. '전체 보기'는 사용자 요청으로 없앰 — 장비를 다른 랙으로 옮길 때는 놓기 창의 랙 선택).
    **확장 장치**(`rack_items.kind='확장 장치'`, 열 `parent_device_id`(FK 없음 — Device.rack_items 와 겹치지 않게)·`model`, `_ensure_column`): 본체 = 이 사이트 장비(`_check_parent`), `label` = 장치 종류(I/O 드로어/디스크 인클로저/NVMe 드로어/확장 셸프/기타), 장비 리스트에 등록하지 않음. `sites.delete_device` 가 딸린 확장 장치를 지움, 장비 목록 응답 `ext`(본체 줄 '확장 n' 배지). 화면 `_rkName`(본체 · 종류)/`_rkModel`/`_rkMain`, 앞면 `_rkExtShape`(iodrawer/stor2u/storlff), 모델 목록 `RK_EXT_MODELS`(고르면 종류·높이), 이름표 `.rk-lbl-ext`(점선).
    **A4 출력**(`rkPrint(all)`, 랙 앞문 부착용): 새 창에 HTML 을 써서 브라우저 인쇄(서버 PDF 라이브러리 없음). 랙 1개 = `.sheet` 190×279mm(`@page` A4 세로 여백 9/10mm), 왼쪽 `_rkFace` 그림 + 오른쪽 U 줄에 맞춘 표(U·시스템명=Device.name·장비명=model, `--u = --h / size` 로 같은 높이), 이어진 빈 U 는 한 칸('빈 칸 nU')으로 묶음, U 칸 선은 배경 무늬 대신 `.ul` 선(소수점 px 에서 무늬가 들쭉날쭉), S/N 은 넣지 않음(사용자 결정), 엑셀 없음. all = 지금 전산실 탭의 랙(배치도 위·왼쪽 순). 글꼴·색은 인쇄용으로 창 안에 따로 둠.
    **위치 찾기**: 탭 안 `rkFind`(받아 둔 `_rkData`에서 장비명·S/N·모델) → `rkLocate(itemId)`(전산실 탭·랙 선택·`.rk-flash` 4초·스크롤). 모든 사이트 = 사이트 관리 목록 위 `#rk-gq` → `GET /api/engineers/{eng}/rack-search?q=`(`search_router`, 2자 이상·50건, 랙에 놓인 것 먼저) → `rkGo`(`openSiteDetail` 후 `_rkLoading` 기다림).
    앞면은 화면이 그린다(`app.js` `RACK_PROFILES` 모델명 정규식 → [모양, U] → `RACK_FACES` SVG, 19인치 480×1U 44 기준, 공통 부품 `RK.*`, 그라데이션·패턴 `RK_DEFS`, 모르면 `RACK_TYPE_DEFAULT` 유형별). **Lenovo `SR650` 안에 Dell `R650`이 들어 있으므로 규칙 순서 주의.** (모델 사진 기능은 사용자 요청으로 없앰 — 빈 `rack_models` 표만 DB 에 남아 있음.) 배치는 HTML5 끌어 놓기(`_rkBindDrag`: 잡은 칸 `grab` 유지, `.rk-ghost` 미리 보기) + 빈 칸 클릭/줄 클릭 = `modal-rack-item`. 그림 크기 작게/보통/크게(0.4/0.5/0.7, localStorage `rkZoom`). `loadDevices()`가 `loadRacks()`도 부른다.
  개요 카드는 `ov-card` + 대시보드 색 변수(`dc-week`/`dc-issue`/`dc-cl`/`dc-proj`/`dc-warr`). '최근 기술지원 · 장애처리'는 `_svcKind`로 구분 이름 표시, 기술지원과 함께 등록된 장애(overview `incidents[].entry_id`)는 그 기술지원 줄에 '장애처리'만 붙이고 따로 줄을 만들지 않는다.
- **라이선스 정책** (`page-license`, 지식 창고 그룹) = `routers/licenses.py` (`/api/licenses` — 공용 데이터, 로그인만). 기본 내용은 `license_guide.py`(`CATEGORIES`·`CAT_INTRO`·`ITEMS`: key/cat/name/vendor/summary/body(마크다운)/sources[(이름, 주소, watch)], `REVIEWED` 검토일). **가격은 넣지 않는다**(세는 방법·예시만).
  `sync_items`가 `lic_items`(관리자가 화면에서 고치면 `edited`, 기본 내용으로 덮어쓰지 않음 · `POST /items/{key}/reset` 으로 되돌림)·`lic_watch`(watch=True 근거 주소)에 맞춘다. `app.py` `_license_loop` 가 1시간마다 `check_due`(가장 오래된 확인이 24시간 지남) → `check_all`: HTML 은 스크립트·메뉴 등을 빼고 블록 단위 줄로 정리(`_page_text`, 추적 토큰 제거)해 sha256 비교, PDF 는 파일 비교. 바뀌면 `prev_text`·`changed_at`·`acked=False` → 화면 '변경 감지'·`GET /watch/{id}/diff`(없어진/새 줄)·`POST /watch/{id}/ack`(누구나). 읽기 실패는 `error` 만 남기고 이전 값 유지. 설명 글은 자동으로 고치지 않는다(AI 요약 안 씀 — 사용자 결정). 확인 안 한 변경은 아침 알림 '그 밖에'(`pending_changes`). '지금 확인' `POST /check` 5분 간격. 관리자 '설명 고치기' `PUT /items/{key}`(`require_admin`).
- **장비 OS ↔ EOS** (`eos_match.py`): `match_os(os, load_index(db))` 가 OS 글자에서 제품·버전을 찾아(ESXi `8.0`, AIX `7.2.5`·oslevel `7200-05-..`·`7.2-00-021614`(TL0), HMC `V10 R2`, Windows Server 연도, RHEL/Rocky 주버전, Ubuntu `22.04` 등) `eos_releases` 와 맞추고 상태(end/ext/soon/maint/ok, 화면 `eosStatus()`와 같은 기준)를 준다. 버전을 모르면 None. 표에 없는 옛 AIX TL 은 같은 릴리스의 더 높은 TL 이 모두 종료면 종료로 본다. `device_alert(dev, idx)` = 철수 장비 제외, end/ext/soon 만. 장비 dict 의 `eos`, 사이트 `eos_count`('확인할 것' OS n·요약 칸), overview `eos`, 대시보드 `eos_devices`(`#dash-eos-card`, `renderDashEos`가 사이트 1줄 + 제품·cycle 배지 `eos-chip`(장비 이름은 title), `.dash-body` 는 minmax(0,…) 로 칸 비율 고정, 이름은 `_eosName`). 프론트 배지 `_eosBadge`/`_eosTip`.
- **프로젝트 관리** (`page-projects`) = `routers/projects.py` (`/api/engineers/{eng_id}/projects`). `projects` 에 나중에 붙인 열(`_ensure_column`): `site_id`(사이트 연결 — 고르면 `customer`=사이트 이름, 비면 고객사 직접 입력)·`kind`(구축/증설/이전/교체/구매/기타)·`delivery_date`·`accept_date`(검수 예정)·`pm`·`sales`·`cust_contact`·`cust_phone`·`req_docs`(내야 할 산출물 = 제출자료 구분, 쉼표로 이어 씀, 기본 '완료보고서,검수확인서'). 목록 응답은 `_proj_dict`(site_name·next_task·docs{required,done}·device_count·device_unreg·log_count 포함), 목록을 읽을 때 `_match_sites`가 사이트 없는 예전 프로젝트를 고객사=사이트 이름(띄어쓰기 무시)으로 자동 연결. 템플릿 storage/server/virt/migration.
  - 장비 유형(Device·ProjectDevice `dev_type`): 서버/스토리지/SAN Switch/네트워크/기타 — 화면 `DEV_TYPES`(탭·정렬 순서)·`index.html` 의 `d-type`/`ed-type`/`pd-type` 선택지·`projects.py` `DEV_TYPES` 를 함께 고친다(서버 검증은 없음).
  - 장비(`devices`) `firmware` 열(`_ensure_column`, 자유 입력 문자열) — 장비 추가·수정 창 `d-fw`/`ed-fw`, 목록 '펌웨어' 칸, 장비 검색·이력 창 정보 줄에 포함. 프로젝트 장비(`project_devices`)에는 없음.
  - **SAN 설정**(`routers/sanconfig.py`, `/api/engineers/{eng_id}/sites/{site_id}/devices/{dev}/configs`, `GET .../sites/{site_id}/san/search?q=`): `device_configs`(장비당 버전 여러 개, `content`=secure_store 암호화 원문, `summary` JSON, Device 삭제 시 함께 삭제). `parse()`가 Brocade configupload([Zoning] `cfg.`/`zone.`/`alias.`/`enable:`)·cfgshow 출력·Cisco MDS running-config(device-alias/fcalias/zone/zoneset … vsan, zoneset activate)를 같은 모양(zones/aliases/active)으로 정리. 텍스트만 받음(NUL 이 있으면 거부, 5MB). `GET …/{id}/diff?base=` = 존·별칭·활성 cfg 변경 + 줄 비교. `GET …/{id}/restore[?txt=1]` = 복구 매뉴얼(`restore_plan`: 활성 cfg/zoneset 에 든 존 + 그 존이 쓰는 별칭만, Brocade `_restore_brocade` alicreate→zonecreate→cfgcreate+cfgadd(20개씩)→cfgsave→cfgenable — **확인 질문을 하는 cfgsave/cfgenable/cfgdisable/cfgclear 바로 다음 줄에 `y`**(여러 줄 붙여넣기 시 다음 명령이 답으로 먹혀 취소되는 것 방지), 경고: Defined↔Effective 차이(`_brocade_effective`), 포트 존 Domain ID, 정의 없는 별칭, 피어 존, 이름 글자 / Cisco `_restore_cisco`(`_cisco_raw`: member 원문 그대로 — init/target 속성 유지, Active/Full Zone Database 두 번 나오면 뒤의 것) device-alias(commit)·fcalias→zone→zoneset→activate(+enhanced 면 zone commit)→copy run start, 활성 정보가 없으면 전체 cfg·활성화 생략+warnings, '작업 전 확인' pre 블록(cfgclear 등)은 optional — 텍스트 파일에서는 주석, 화면 [전체 복사]에서 제외). 화면 SAN 창 '복구 매뉴얼' 탭 `drawSanRestore`/`sanCopyStep`. **바꾸면 역검증**: 생성 명령을 다시 읽어 원래 활성 cfg·존·멤버·별칭과 대조(실제 설정 + 특수 사례). 장비 목록에 `config_count`/`config_date`. 화면 `openSanConfig`(`modal-san`), 장비 추가·수정 창의 `#d-san-row`/`#ed-san-row`(`devTypeChanged`, 저장 후 `_sanSend`).
  - 장비 `project_devices`(`/{id}/devices`, `device_id`=연결된 사이트 Device): `POST /{id}/devices/register` = 미등록 장비를 사이트 장비로(같은 S/N → 없으면 같은 이름이면 연결, 아니면 Device 새로 만들고 memo 에 `[프로젝트] 이름`). 연결은 그 사이트 장비만. 프로젝트에서 빼도 사이트 장비는 남는다. 장비 이력(`sites.device_history`)에 kinds `['프로젝트']`·`open_project` 줄.
  - 작업 기록 `project_logs`(`/{id}/logs`, kind 회의/협의/이슈/결정/작업/메모). (예전의 '같은 사이트·기간의 점검·기술지원·장애처리 자동 표시'(`/related`)는 프로젝트와 관계없는 건까지 보여 없앴다.)
  - **상세 탭 공통 형식**(새 탭도 따를 것): 위 줄 `.pj-tbar`(왼쪽 `.pj-tbar-t` 요약 글자 · 오른쪽 버튼, 추가 = `btn-primary`) + `.cl-panel.pj-panel` 표 하나(일정 탭은 같은 틀의 간트 `.pj-gantt`), 줄 클릭 = 수정 창, 관리 칸 `_pjActs`([수정][삭제]), 빈 목록 `_pjEmpty`. 작업 기록 `modal-pj-log`(`openPjLog`/`savePjLog`), 제출자료 `modal-pj-file`(`openPjFile`/`savePjFile`, 첨부·구분/메모 수정 겸용, 탭에 끌어다 놓으면 그 파일로 창을 연다).
  - 화면: 등록 창 `modal-add-project`(`.pjf` 구역), 상세 창 탭 overview/tasks/devices/logs/files(`pjSwitchTab`, `drawPjOverview` = 테두리 표 `.pjo-tbl` 하나(칸 이름|값|칸 이름|값, 개요·범위는 마지막 줄 colspan, 시작일 외 날짜만 D-day, 별도 버튼 없음 — 수정은 '프로젝트 수정'), `loadPjDevs`/`drawPjDevs`, `loadPjLogs`/`drawPjLogs`), 장비 창 `modal-pj-dev`. 목록 요약 카드 6개(이번 달 마감 `_pjMonthDue`, 산출물 미제출 `_pjDocsDue` = 다 안 냈고 완료·지연·태스크 100% 중 하나). `openDeviceHistory(devId, siteId)` — siteId 생략 시 `currentSiteId`.
- **장비별 이력**: 연결 표 `entry_devices`(entry_id · device_id · pos(고른 순서) — 입력 한 줄에 하나, 점검과 함께 등록한 장애도 같은 연결). 읽기·쓰기는 `database.get_device_ids(db, obj)` / `set_device_ids(db, obj, ids)`(Entry 또는 보기), 입력을 지우면 `after_flush` 이벤트(`_drop_entry_links`)가, 장비를 지우면 `Device.entry_links` cascade 가 연결을 지우고, `query().delete()` 로 지운 경우는 시작할 때 `_prune_entry_devices` 가 정리. (마이그레이션 0003 전에는 각 표의 `device_ids` 쉼표 열, 0004 전에는 kind schedule/workplan/incident 칸.) API 는 그대로 `device_ids` 목록. 공통 입력 창의 '대상 장비'(`#wp-dev-row`: 고른 장비 칩 `_entryDrawDevs` + '장비 선택' 펼침 목록 `#wp-dev-pop`/`_entryDrawPop`(검색·유형별 묶음, 밖 클릭·Esc 로 접힘), `_entryLoadDevs`/`_entryDevSel`, 고른 장비 아래 `#wp-dev-sup` = 장비 dict 의 `support`(지원 계약 요약 한 줄씩, `_entryDrawDevs`), 사이트의 장비만 저장, 보내지 않으면 기존 값 유지, 장애 장비 칸이 비면 장비 이름으로 채움). `GET /sites/{id}/devices/{dev}/history` = device_ids 로 고른 기록 + 예전 장애(장애 장비 칸에 이름·S/N, 파트 S/N 일치 → `legacy`). 일정과 함께 등록한 장애는 그 일정 줄에 합침. 화면 `openDeviceHistory`(`modal-dev-history`), 줄 클릭 = `openEntry`.
- **아침 알림** (`routers/notify.py`, 계정 메뉴 '아침 알림 설정' `modal-notify`): `notify_settings`(엔지니어당 1건, 웹훅 `secure_store` 암호화, `send_time`, `weekdays_only`, `last_sent`, `last_result`). `app.py` `_notify_loop` 1분마다 `send_due()` — 시각이 지났고 오늘 안 보냈으면 보냄(실패해도 그날은 다시 안 보냄). 내용 `build_digest`(오늘·내일·지연 일정, 미처리 장애, 워런티 30일, OS EOL 90일, 미해결 이슈·이미 종료 장비 수). 형식은 주소로 고름 `hook_kind`(Slack/Discord/Google Chat/Teams MessageCard/Teams 워크플로 Adaptive Card/그 밖 `{"text"}`). https 만, `remote.blocked_target` 으로 내부 주소 거부. `GET /notify/preview`, `POST /notify/test`. `notify_settings.mention`(`clean_mention`: Slack 멤버 ID `U…`/`W…`, `@channel`, `@here`, Discord 숫자 ID) → `mention_tag`가 메신저별 글자(Slack `<@U…>`/`<!channel>`/`<!here>`, Discord, Google Chat `<users/all>`, Teams 는 없음)로 제목 앞에 붙인다 — 멘션 없는 웹훅 글은 Slack 기본 설정에서 핸드폰 푸시가 안 뜨기 때문.
- **대시보드** (`page-dashboard`, `routers/dashboard.py`, `renderDashboard`): 요약 칸 4개(이번 달 점검 / 체크리스트 / 미해결 이슈 / 미처리 장애 `open_incidents` — `_svcMetric`). 배치: 왼쪽 = 이번 주 일정 + **할 일** 카드(`#dash-task-card`, 탭 `switchDashTask`: 확인할 것 `todo` / 사이트 이슈 `issue` / 체크리스트 `cl`(안에 할 일·완료 탭과 사이트 선택), 탭 옆 건수 `_dashTaskCounts`, 사용자가 고르기 전(`_dashTaskPicked`)에는 건수 있는 첫 탭, '+ 추가' `dashTaskAdd` = 탭별(확인할 것 탭에서는 숨김), 요약 칸 클릭 = `dashTaskShow`) / 오른쪽 = 프로젝트 현황·지원 만료·OS 지원 종료. **확인할 것**(`_todo` → `todo[{key,label,count,detail,go,arg}]`, 건수 0 은 빼고 비면 '확인할 것이 없습니다', `renderDashTodo`/`dashTodoGo`: 메뉴 클릭으로 이동하며 sites=`_siteFilter`, projects=`_projTab`+`_projYearAll`(전체 연도), weekly/team-report=`_wrStart`/`_trStart` 를 미리 맞춤): 지연 점검·기술지원(`wp-*`, 오늘 전 미완료) / 캘린더에서 가져온 건 제목 확인(`need_review`, `go='entry'` — 누르면 가장 이른 건의 공통 입력 창을 바로 엶(장애면 보고서 탭), 저장하면 확인 끝) / 주간보고서 미제출(누군가 처음 제출한 주 이후 + 팀장이 있을 때만, 지난주 + 금요일부터 이번 주 — 팀원 제출 현황은 넣지 않음, 팀장은 팀 주간보고서 화면에서 봄) / 점검 누락·계약 임박(`sites.check_missing`·`contract_days`) / 산출물 미제출·이번 달 마감(화면 `_pjDocsDue`·`_pjMonthDue`와 같은 기준) / 라이선스 변경(`licenses.pending_changes`). 새 '할 일'은 `_todo`에 넣는다. 사이트 이슈는 같은 제목을 한 줄로 묶음(사이트 배지 클릭 = 그 이슈, D+n 은 7일 이상만). 이번 주 일정은 오늘 전 모두 완료한 날을 `<details class="wk-fold">` 한 줄로 접는다.
- **사이트 체크리스트** (`page-checklist`, `drawChecklist`) = 테두리 표(`#page-checklist` 범위 CSS로 사이트 관리와 같은 선 색). 마감 칸은 `_clDue`(D-n)만, 날짜는 title. 체크리스트 없는 사이트는 `<details class="cl-nosite">`(펼침 상태 `_clNoSiteOpen`).
- **포털 기획서** (`page-portal-plan`, 시스템 메뉴, `data-admin`) = `routers/development.py` `GET|PUT /api/dev/plan`(관리자만, 라우터 등록 시 `require_admin`). 본문은 `data/portal-plan.md`(마크다운, **git 제외** — 내부 문서), 화면은 `_tnRender`(기술 노트와 같은 마크다운 표시), 수정 창 `modal-portal-plan`. 기능·구조가 크게 바뀌면 이 문서의 현황·결정 기록도 맞춘다.
- 기존 "작업 현황/이력"(WorkLog, `/logs`) 메뉴와 "월간 보고서" 메뉴는 폐지. `/logs` API와 `worklogs` 테이블은 남아 있음.

## 아키텍처 규칙

### 백엔드
- **라우터 1파일 = 1도메인.** 새 라우터는 `routers/`에 만들고 `app.py`의 import 및 `app.include_router()`에 반드시 추가.
  (`routers/engineers.py`는 현재 등록되어 있지 않음.)
- **URL 규칙:** 엔지니어 소유 데이터는 `/api/engineers/{eng_id}/<리소스>` 하위에 둔다.
  모든 조회/수정/삭제 쿼리는 `engineer_id == eng_id` (또는 `_get_valid_site`로 소유 확인) 필터를 건다.
  예외: `/api/auth/*`, `/api/dev/*`.
- **라우터 작성 패턴** (`routers/issues.py`가 표준 예시):
  - `router = APIRouter(prefix=..., tags=[...])`
  - DB 세션은 `db: Session = Depends(get_db)`
  - 입력 스키마: 생성용 `XxxIn`(필수+기본값), 수정용 `XxxUpdate`(전부 Optional)
  - PATCH는 `data.dict(exclude_none=True)` 를 `setattr` 로 반영
  - 응답 직렬화는 모듈 내 `_xxx_dict(obj, ...)` 헬퍼로 dict 반환 (ORM 객체 직접 반환 금지)
  - 삭제/단순 처리 응답은 `{"ok": True}`, 없으면 `HTTPException(404)`
- **ID:** 모든 PK는 `str(uuid.uuid4())` 문자열.
- **날짜:** 대부분 `"YYYY-MM-DD"` 문자열 컬럼 (`created_at` 일부만 DateTime). 월 필터는 `startswith("YYYY-MM")`.
- **상태/구분 값은 한국어 문자열** — 기존 값과 정확히 일치시킬 것:
  - Schedule.status: 예정/완료, sched_type: 월간/분기/특별 — 서버에서 값 검증. `POST /schedules/bulk`는 이전 달 일정 복사용(여러 건 등록, `copy_plan_from`으로 작업자/MOP 보관 레코드도 복사) — 화면 버튼은 2026-11-20 제거(구글 캘린더가 기준, 연동은 구글→포털 한 방향이라 복사분은 구글에 안 생김). API·`openSchedCopy`/`modal-sched-copy` 는 남아 있음
  - Issue.severity: 긴급/높음/보통/낮음, status: 오픈/처리중/완료
  - Project.status: 진행 대기/진행 중/보류/완료, ProjectTask.status: 대기/진행중/완료
  - ProjectFile(프로젝트 제출자료).category: 완료보고서/검수확인서/구성도/회의록/기타 — `routers/projects.py`의 `/{proj_id}/files` (업로드 50MB 제한, 프로젝트 삭제 시 폴더도 삭제)
  - WorkPlan(기술지원).status: 예정/완료 (점검 일정과 같음, 예전 4단계는 `init_db()`가 자동 변환), support_type: 기술지원/납품/유선원격/이전/기타 — 여러 개면 쉼표로 이어 씀
  - Incident(장애처리).severity: 긴급/높음/보통/낮음, status: 접수/처리중/완료
  - 개발 체크리스트 status: 예정/진행중/완료
  - SiteChecklist.category: 일반/월간/분기 — 월간·분기는 `done_period`("YYYY-MM"/"YYYY-Qn")가 현재 주기와 같을 때만 완료로 응답(주기 바뀌면 자동 초기화, `routers/site_checklist.py` `period_info`)
- **사용자 메시지/에러 detail은 한국어.**
- **점검·기술지원·장애 저장 구조** (2026-12-06 마이그레이션 0004, 로드맵 6): 세 표(schedules·workplans(연동 레코드 포함)·incidents)를 **`entries` 한 표**로 합쳤다(`database.Entry`, 입력 1건 = 1줄 — 날짜·상태·제목·사이트가 한 곳이라 예전 `sync_linked_plan`·`_sync_linked_plans` 같은 맞추기 코드가 없다).
  - 칸: `is_check`(점검)·`sched_type`·`support`(지원 구분 쉼표)·`has_plan`(작업자·세부 작업계획 = 예전 WorkPlan 레코드)·`memo`(점검 메모/작업 목적)·작업자·MOP 칸 / 장애 `inc_id`(있으면 장애 보고서가 붙음)·`inc_title`·`inc_status`·`occurred_at`·`inc_worker`·`parts` 등. 사이트는 `site_id`, 사이트가 아닌 고객사는 `customer`(이름이 사이트와 같으면 저장할 때 `set_site_name` 이 사이트로 연결). 장애처리만 한 건은 `id == inc_id`, 날짜·시간 = 발생 일시.
  - **코드는 예전 이름 그대로 '보기'로 읽고 쓴다**: `Schedule` / `WorkPlan` / `Incident` 는 Entry 를 감싼 보기 클래스(ORM 아님). `Schedule.query(db).filter(Schedule.sched_date.startswith(m))` — 클래스 속성은 SQL 식(`WorkPlan.work_date` = day+'T'+time, `WorkPlan.site`·`Incident.site` = 사이트 이름 서브쿼리, `Incident.id` = inc_id, `Incident.entry_id` = 붙은 입력 id), 객체 속성은 값(쓰면 Entry 칸에 반영). `db.query(Schedule)`·`Schedule(id=…)`·`db.add`·`db.delete` 는 쓰지 않는다 → 만들기 `new_schedule`/`add_plan`/`new_workplan`/`new_incident`, 지우기 `remove(db, 보기)`(일정·기술지원을 지우면 붙은 장애는 '장애처리만'으로 남고 id = 장애 id, 장애를 지우면 일정은 남음), 장애 붙이기·떼기 `attach_incident`/`detach_incident`(구글 캘린더), id 바꾸기 `rekey`, id 또는 장애 id 로 찾기 `entry_of`. 연결 장애 상태 규칙(완료 체크 ↔ 장애 완료)은 `incidents.sync_entry_status`.
  - 옛 표는 `zz_schedules_0004` 등으로 보관(`migrations/env.py` `LEGACY_TABLES`), 0004 downgrade 는 entries 에서 세 표를 다시 만든다. 큰 구조 변경 전후 비교는 `tools/api_snapshot.py`(아래 테스트 항목).
- **모델 추가/변경:** 모델은 모두 `database.py`에. **스키마 변경은 Alembic 마이그레이션으로** (`migrations/versions/`, 2026-12-05부터):
  1. 모델을 고친다 (새 테이블·열·인덱스).
  2. `venv/bin/alembic revision -m "설명"` → 생성된 파일의 `upgrade()`/`downgrade()` 작성. SQLite 라 열 추가·변경은 `with op.batch_alter_table("표") as b: b.add_column(sa.Column(...))`. 초안이 필요하면 `--autogenerate`(운영 DB 를 읽기만 함, 꼭 검토).
  3. `venv/bin/python -m pytest -q` (`tests/test_migrations.py` 가 갈래 하나·새 DB/기존 DB 적용·적용 후 모델과 DB 일치를 확인).
  4. 재시작하면 `init_db()` → `_migrate()` 가 head 까지 적용(새로 만든 DB 는 create_all 후 head 로 표시만, 버전 표시가 없는 DB 는 기준점 `0001` 표시 후 적용). 파일 이름 `NNNN_설명.py`, `revision = "NNNN"` 처럼 번호를 이어 쓴다.
  - `_ensure_column` 은 2026-12-05 이전 열 추가 기록으로만 남겨 두고 **새로 붙이지 않는다.** 새 테이블도 마이그레이션에 `op.create_table` 로 넣는 것이 원칙(create_all 이 먼저 만들 수 있으니 `if not inspect(bind).has_table(...)` 확인).
  - 모델에 없는 옛 테이블 `rack_models`·`doc_templates` 는 `migrations/env.py` `LEGACY_TABLES` 로 무시(지우지 않음).
  Site 하위 자식 모델은 `Site`에 `relationship(..., cascade="all, delete")` 추가.
- **인증:** 로그인 시 `SessionToken`을 DB에 저장하고 `session_id` httponly 쿠키 발급(`routers/auth.py`).
  - `/api/auth/*` 외 모든 라우터는 `app.py`에서 `dependencies=[Depends(require_login)]`로 등록 — 로그인 필수 + 주소의 `eng_id`가 로그인한 본인이어야 함(아니면 403). **새 라우터도 같은 방식으로 등록할 것.**
  - **관리자:** `users.is_admin`(없으면 `init_db()`의 `_ensure_admin`이 가장 먼저 가입한 계정을 관리자로). `/api/auth/me`·로그인 응답에 `is_admin`. 관리자 전용 API는 `Depends(require_admin)`(현재 `/api/dev/*` 개발 체크리스트), 화면은 `data-admin` 속성이 붙은 메뉴·페이지를 `initApp()`이 숨긴다. 다른 계정을 관리자로 만들려면 DB에서 `UPDATE users SET is_admin=1`.
  - 세션은 마지막 사용 후 30일(`SESSION_DAYS`)에 만료, 사용 중이면 하루 한 번 연장. 만료/미로그인 응답은 401 → 프론트가 로그인 화면으로 전환.
  - 회원 가입(`POST /api/auth/register`)은 아이디·비밀번호·엔지니어 이름에 더해 **부서·직급·이메일**이 필수(`users.dept/position/email`). 부서·직급은 휴가원용 `leave_profiles`에도 같이 넣어 둔다. 가입 후에는 계정 메뉴 '내 정보 수정'(`modal-profile`, `GET/PUT /api/auth/profile`)에서 고친다(아이디·이름은 변경 불가).
  - **가입 승인:** 회원가입한 계정은 `users.approved = False`(승인 대기)라 로그인할 수 없고(403), 관리자가 **계정 관리**(`page-users`, `data-admin`; `GET /api/auth/users`, `POST /users/{id}/approve|suspend`, `DELETE /users/{id}`)에서 승인해야 한다. 상태는 `approved`+`approved_at`으로 구분: 승인 대기(False, 빈 값) / 사용 중(True) / 사용 중지(False, 값 있음 — 세션도 끊김, 데이터 유지). 삭제는 승인 대기만 가능. 계정이 하나도 없을 때의 첫 가입자는 바로 승인 + 관리자.
  - 비밀번호는 PBKDF2-SHA256(`hash_pw`/`verify_pw`). 예전 SHA-256 저장분은 로그인 성공 시 자동 교체. 최소 8자.
  - 로그인 5회 연속 실패 시 5분 잠금(메모리 보관, 재시작 시 초기화). 비밀번호 변경은 `POST /api/auth/password`(다른 세션 모두 종료).
  - `init_db()`의 `_ensure_column`이 `sessions.expires_at` 열을 자동 추가한다(`incidents.entry_id` 등 나중에 붙인 열도 같은 방식).
  - 쿠키는 HTTPS 요청이면 `Secure` 로 발급(nginx 의 `X-Forwarded-Proto`).
- **사이트 접속 비밀번호(Access.password)는 암호화 저장** — `secure_store.encrypt/decrypt`(Fernet, `cryptography`), 저장값은 `enc:v1:` 로 시작.
  키 파일은 `data/secret.key`(appuser 600, git 제외). **키를 잃으면 복구 불가 → DB 백업·이전 시 키 파일도 함께.** `init_db()`가 평문 저장분을 자동 암호화.
- **엑셀 다운로드:** `openpyxl` + `StreamingResponse` (`routers/technotes.py` 작업계획 다운로드). 파일명은 `urllib.parse.quote`.
  작업계획서(`_build_work_plan_workbook`)는 A4 가로·가로 1페이지 맞춤, 열 너비 `_XL_WIDTHS`(작업 내용 B=38, 작업 상세 C=78, 소요시간 D=12), MOP 작업 상세는 `f_cli`(Consolas). 칸은 모두 세로 가운데. 맑은 고딕 글은 `_fit`(주간보고서 `_hang_text`, 폭 `_avail` = 열 너비×7+5px, 8% 여유)로 직접 줄을 나눠 행 높이 = 줄 수×15+6, CLI 칸만 나누지 않고 `_line_count(mono=True)`로 어림. 입력 창 MOP 열 비율은 `app.js` `MOP_COLS`(작업 내용 28%·작업 상세 42%), 세부 작업계획의 사전 준비·확인·롤백은 `textarea.ta-grow`(내용 길이만큼 늘어남, `mopGrow`).
  `openpyxl`은 requirements.txt가 아닌 install.sh에서 설치됨.

### 프론트엔드 (SPA)
- 빌드 도구/프레임워크 없음. `index.html` 한 장 + `static/js/app/*.js` 전역 함수 방식 (2026-12-05 에 예전 `app.js` 한 파일을 순서 그대로 나눔 — 이 문서에서 'app.js `함수`' 라고 쓴 것은 이 폴더 안에서 함수 이름으로 찾는다: `grep -n "function 이름" static/js/app/*.js`).
  - 파일: 01-core(도우미·창 규칙·로그인·계정·알림·메뉴 이동) / 02-dashboard / 03-checklist / 04-sites / 05-svc-common(MOP·서비스 지원 목록 공통·기술지원) / 06-entry(공통 입력 창) / 07-incidents / 08-svc-history / 09-weekly / 10-schedules / 11-projects / 12-technotes / 13-gcal / 14-admin(개발 체크리스트·포털 기획서) / 15-lab / 16-docs(결재 문서·`ymPick`) / 17-eos / 18-licenses / 19-project-detail(프로젝트 장비·작업 기록) / 20-san / 21-team-report / 22-racks(실장도·배치도·위치 찾기) / 23-contracts / 24-rack-print / **99-boot(로그인 확인 → `initApp()`, 반드시 마지막)**.
  - 일반 `<script>`(모듈 아님)라 최상위 `function`·`let`/`const` 는 모든 파일이 함께 쓴다(HTML `onclick` 에서 바로 부름). **파일을 불러오는 순간 실행되는 최상위 코드(이벤트 등록 밖의 호출)에서 뒤 번호 파일의 함수·변수를 쓰지 말 것** — 아직 없다. 시작 처리는 99-boot 에만.
  - 새 화면은 새 파일 `NN-이름.js`(99 앞 빈 번호)를 만들고 `index.html` 의 script 목록에 같은 순서로 추가.
- **디자인을 고칠 때는 지금 포털의 스타일을 먼저 보고 그대로 따른다.** 새 모양(카드·칩·별도 상자·바로가기 링크)을 만들지 말고 기존 부품을 쓴다: 표 `.cl-panel`+`.cl-table`(제목 줄 `--head-bg`), 위 줄 = 왼쪽 요약 글자·오른쪽 버튼(추가 = `btn-primary`), 관리 칸 `icon-btn edit/del`, 줄 클릭 = 수정 창, 입력은 `openModal` 창, 배지 `badge b-*`, 색은 `:root` 변수. 비슷한 기존 화면과 나란히 캡처해 선·색·글자 크기·버튼 위치가 같은지 확인한다.
- **화면 추가 절차:**
  1. `index.html` 사이드바에 `<div class="nav-item" data-page="xxx">` 추가
  2. `<div class="page" id="page-xxx">` 섹션 추가
  3. `01-core.js` NAV 핸들러에 `if(page==='xxx') renderXxx();` 추가 (화면 코드는 새 파일 `static/js/app/NN-xxx.js`)
- **지금 화면은 주소 `#페이지`에 남는다**(메뉴 클릭 = `history.pushState`, `initApp()`이 `_navFromHash()`로 그 화면을 다시 엶, 뒤로/앞으로 = `popstate` → `_navTo`). 숨긴 메뉴(관리자·팀장)나 모르는 이름이면 대시보드. 화면 안 상태(고른 달·열린 창)는 남기지 않는다.
- 모달: `<div class="overlay" id="modal-xxx">` + `openModal(id)` / `closeModal(id)`.
  창 겹침: `openModal`이 이미 열린 맨 위 창보다 z-index 를 하나 올려 **나중에 연 창이 늘 위**(HTML 순서 무관, `_ovTop`), Esc 도 맨 위 창부터.
  닫기 규칙(`app.js` 맨 위 `_ovIsForm`/`_ovTryClose`): `.form-actions` + 입력 칸이 있으면 **입력 창** → 바깥 클릭은 흔들기만(`.ov-shake`), 없으면 보기 창 → 바깥 클릭으로 닫음(누른 곳·뗀 곳 모두 바깥일 때만). Esc = 맨 위 창. 사용자가 손댄 칸 값이 바뀌었으면(`openModal` 때 초기화, 검색 칸 제외) 닫기 전에 확인. `closeModal()`(저장·취소 버튼)은 확인 없이 닫음 → **모달은 꼭 `openModal`로 연다.** 창 구조는 `.modal` 바로 아래 첫 줄 `.modal-head`, 맨 끝 `.form-actions` — 둘 다 sticky(위·아래 고정)이므로 이 순서를 지킬 것.
- 헬퍼: `$(id)`, `api.get/post/patch/del`, `toast(msg)`, `renderPagination(...)` (PAGE_SIZE=5).
- 로그인 상태는 전역 `ENG_ID`, `ENG_NAME`; API URL은 `` `/api/engineers/${ENG_ID}/...` `` 형태.
- 함수 네이밍: `renderXxx` (목록 렌더), `openAddXxx`/`openEditXxx` (모달), `saveXxx`, `deleteXxx`.
- **색은 `style.css` 맨 위 `:root` 변수로 쓴다** (팔레트 `--slate-*`/`--blue-*`/`--red-*` 등, 용도 `--page-bg`/`--card-bg`/`--text`/`--accent`/`--line*`, 사이드바 `--sb-*`). 새 스타일에 hex 를 직접 쓰지 말 것. 회색은 slate 계열만(누런 회색 `#d4d4d0` 등은 없앴음), 파랑은 `--accent`(#2563eb) 하나(`--brand` 도 같은 값). 남색은 `--navy`(#2f3d56, 사이드바와 같은 채도 낮은 회청색 — 표 강조 칸·대시보드 막대에 씀)/`--navy-50`. 대시보드 카드 제목 띠(`dc-*`, 사이트 상세 개요 카드도 같이 씀)는 일정·체크리스트·프로젝트 = 남색, 이슈 = `--red-600`, 워런티 = `--amber-600` 만 색을 둔다(새 카드도 기본 남색, 주의가 필요한 것만 색). 표 제목 줄(`th`)·박스 머리(`wr-box-head` 등)는 `--head-bg`(#e2e8f0, 바탕 `--page-bg` 보다 한 단계 진하게)·`--head-text` 하나로 통일(style.css 맨 아래 묶음 규칙) — 새 표도 이 변수를 쓴다. 상태 배지 색은 아직 개별 hex.
- 외부 라이브러리는 CDN(cdnjs): marked(마크다운), highlight.js. JS 변경 후 캐시 무효화는 `index.html` 의 `static/js/app/*.js?v=N` 을 모두 같은 번호로 올린다.

## 문서 갱신 규칙
- **기능을 추가·변경·삭제하면 같은 커밋에서 `README.md`도 고친다**: 1부(사용 안내)의 해당 메뉴 항목, 운영에 영향이 있으면 2부(설치·백업·문제 해결), 맨 아래 **변경 이력** 표 맨 위에 한 줄. 개발용 상세(API·테이블·규칙)는 이 `CLAUDE.md`에 쓴다.
- README 는 GitHub 에 공개되므로 실명·내부 IP·계정·고객사 이름을 넣지 않는다.

## 주의 사항
- `patch*.py`, `split_frontend.py`, `update_tasks.py`, `query_db*.py` 는 과거 일회성 수정 스크립트(절대경로 하드코딩) — 재실행 금지.
- `*_bk` 파일은 백업본. 수정 대상 아님.
- `data/portal.db`, `data/secret.key`, `uploads/` 는 운영 데이터 — 삭제/덮어쓰기 금지.
- 파일 소유자는 `appuser`. root로 생성한 파일은 서비스가 쓰지 못할 수 있으니 권한 확인.
- 기본 브랜치: `main` (현재 작업 브랜치 `master`).
