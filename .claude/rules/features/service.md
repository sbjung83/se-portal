---
paths:
  - "routers/entries.py"
  - "routers/schedules.py"
  - "routers/incidents.py"
  - "static/js/app/05-svc-common.js"
  - "static/js/app/06-entry.js"
  - "static/js/app/07-incidents.js"
  - "static/js/app/08-svc-history.js"
  - "static/js/app/33-team-history.js"
  - "static/js/app/10-schedules.js"
  - "tests/test_entry_devices.py"
  - "tests/test_plan_doc.py"
  - "tests/test_service.py"
---
# 서비스 지원 — 점검·기술지원·장애처리·공통 입력 창·서비스 지원 이력·장비별 이력

> 아래 경로의 파일을 열면 자동으로 불러오는 기능별 상세. 이 기능을 바꾸면 같은 커밋에서 이 파일도 고친다.

- **메뉴**: 사이드바 '업무' 묶음(점검·지원·장애 / 프로젝트 / 작업 이슈 / 주간보고서 / 결재 문서)에는 `schedule-mgmt` 하나만 '점검·지원·장애'로 보이고, `work-plan`·`incidents`·`service-history` 메뉴는 `data-svc-sub`(CSS 로 숨김, `_navTo`·대시보드 이동용으로 남김). 네 화면 맨 위 `lab-top` 줄에 같은 탭 `.svc-tabs`(`svcTab(page)` = 숨긴 메뉴 클릭, 주소 `#화면` 그대로), `data-svc` 메뉴로 오면 보이는 메뉴를 켠다(`01-core.js` NAV). 화면 이름은 탭 이름(점검·기술지원·장애처리·전체 이력), 달 고르기는 화면마다 따로.
- **기술지원** (`page-work-plan`) = WorkPlan(작업계획서/MOP, 엑셀 다운로드). URL·테이블명은 `workplans` 그대로.
  - 기술지원 화면 등록분은 id `wp-*`. 점검일정 모달이 만드는 작업자/결재자/MOP 보관 레코드는 `id = Schedule.id` 이며
    기술지원 실적(목록·월별 이력·대시보드)에서 제외. `GET /workplans?scope=support(기본)|schedule|all`, 백엔드는 `support_only()` 사용.
- **점검 일정·기술지원·장애처리 공통 입력 창** (`modal-add-workplan`, `openEntry`/`saveEntry`) = `routers/entries.py` (`/api/engineers/{eng_id}/entries`).
  구분 체크박스(점검/기술지원/장애처리/납품/유선원격/이전/실사/기타, 여러 개 가능) + 따로 붙는 **퍼콜** 체크(`#wp-percall`, `#wp-types` 안에 있지만 `_entryTypes()`에서 뺌 → `EntryIn.percall`, None = 유지). **저장은 입력 1건 = `entries` 1줄**(아래 '저장 구조 상세', 공통 규칙 `.claude/rules/backend.md`). 작업자는 새 창 기본값 = 본인, 비우고 저장해도 본인 이름(`_save`, 점검은 그래서 작업자(`has_plan`)가 늘 생김). '점검'이 있으면 `is_check`(+함께 한 지원은 `support` = Schedule.extra_types), 없으면 기술지원(`wp-*`).
  수정 중 구분이 점검 ↔ 기술지원 ↔ 장애처리만 사이로 바뀌면 예전처럼 id 가 바뀐다(`rekey`, 캘린더 연결도 옮김 — 화면이 `wp-` 로 기술지원을 구분). `rekey`·`attach_incident`·`detach_incident` 는 장비 연결·올린 문서와 함께 기술 노트의 '만든 작업'(`technotes.entry_id`, `_move_notes`)도 옮긴다.
  - **예전 저장 API**(화면은 쓰지 않음 — 모두 공통 입력 창 `/entries`): `POST|PATCH /incidents`(`_check` 장애명·등급·상태, `_check_times` 형식·복구 ≥ 발생, 등록은 발생 일시 필수, 상태를 바꾸면 입력의 완료 여부도 `_sync_status` — 상태는 하나), `POST|PATCH /workplans`(`_check_wp` 제목·상태·작업일 형식, POST 의 id 수정은 **보낸 칸만**(`model_fields_set` — 예전에는 기본값이 안 보낸 칸을 지우고 완료를 예정으로 돌림), 지원 구분 정리, POST 의 없는 id 는 404 — 예전에는 그 id 로 새 기록을 만듦), `PATCH /schedules`(날짜는 'YYYY-MM-DD' 만, 사이트를 바꾸면 lead 비움)도 공통 입력 창과 같은 값만 받는다.
  - 점검 화면 사이트 고르기 `#sm-site` 의 값은 사이트 id 또는 'c:고객사 이름' — **`esc()` 필수**(이름은 구글 캘린더 제목에서도 옴). 주간보고서는 체크한 구분마다 해당 열에 1건.
  `GET /workplans`(scope=support)는 `extra_types`가 있는 점검 일정도 `from_schedule: true`로 함께 돌려준다.
  - **세부 작업계획 작성 방식**(마이그레이션 0021 `entries.plan_mode`): '' = 칸에 직접 입력(사전 준비·MOP 표·확인·롤백) / 'doc' = 정리해 둔 작업계획서 파일을 MOP 로 첨부. 탭 맨 위 전환(`.svh-tabs` `#wp-plan-mode`, `entryPlanMode`), 바꿔도 다른 쪽 내용은 지우지 않고 숨긴다(영향도는 두 방식 모두). 파일은 이슈 문서와 같은 `entry_files` 에 `kind='mop'`(`27-issuedocs.js` `mopDocsLoad`/`mopDocsAdd`, 보기 창 `modal-issue-doc` 재사용·후속 조치 숨김). 새 입력은 고른 파일을 `_mopPending` 에 두었다가 저장 뒤(`saveEntry`·`downloadEntryExcel`) 올린다. 'doc' 이면 작업계획서 엑셀은 MOP 표 대신 첨부 문서 이름(`mop_doc_names`), 사전 준비·확인·롤백은 '첨부한 작업계획 문서 참조'; To Do 'MOP 미작성'은 MOP 문서가 있으면 작성한 것으로 보고, 'doc' 인데 문서가 없으면 숨긴 예전 MOP 줄은 세지 않는다. 점검도 'doc' 만 골라 두면 `has_plan`.
  - 구분 **'장애처리'**를 체크하면 창 아래 탭(`세부 작업계획` / `장애처리 보고서`, `entryTab()`)에 보고서 탭이 생기고 Incident 가 함께 저장된다.
    점검/기술지원과 같이 고르면 `Incident.entry_id` = 그 일정 id, 장애처리만 고르면 Incident 1건만(일정 id = 장애 id, `kind: "incident"`).
    `GET /entries/{id}`는 장애 id 를 줘도 연결된 일정을 찾아 준다. 체크를 풀고 저장하면 보고서(Incident)는 삭제. 일정만 지우면 장애 기록은 단독으로 남는다.
    **상태는 하나**: '장애처리'를 체크하면 창의 상태 칸이 접수/처리중/완료가 되고(`inc_status`), 일정 쪽 status 는 완료일 때만 '완료'(그 외 '예정'). 점검 일정·기술지원 목록에서 완료 체크를 바꾸면(`PATCH /schedules|workplans/{id}` status) `incidents.sync_entry_status`가 연결된 장애도 완료 / (완료였으면) 처리중으로 바꾼다.
    구분을 '장애처리'만 남겨 저장하면 서버가 메모·세부 작업계획을 비우므로, 적어 둔 내용이 있으면 `_entrySave` 가 먼저 묻는다.
    장애처리만 체크하면 위의 날짜·시간이 발생 일시(따로 받지 않음). 창 제목은 구분에 따라 '점검 일정 / 기술지원 / 장애 등록·수정'.
  - **세 목록(점검 일정·기술지원·장애처리) 공통 형식** (`app.js` `_svcCols`/`_svcActs`/`_svcDate`/`_svcKind`/`_svcOthers`): 열 = 날짜 / 사이트 / 제목(+아래 작은 글씨 상세) / 구분 / 작업자 / [장애 시간] / 상태 / 관리. 관리 칸은 [Excel][수정][삭제] 자리를 늘 같게(없는 버튼은 숨긴 자리). 요약 카드 클릭 = 조건 필터, 줄 클릭 = 수정 창, **날짜 내림차순**(최신 일정이 맨 위 — 12-25 사용자 요청, 서비스 지원 이력도 같음, 같은 날은 사이트 이름 순), 지연(장애는 '미처리') D+n. **여러 날 일정(`end_date`)은 마지막 날 기준**: 날짜 칸 '12/22~12/24'(요일은 title), 마지막 날까지 '오늘', 그 뒤 지연 D+n(마지막 날부터) — 서버 `database.past_due(today)`(SQL)·`last_day(v)` 를 대시보드 확인할 것·To Do·아침 알림(진행 중이면 '오늘 일정'에 '(~12/24)')·사이트 목록 `late_sched`·개요가 같이 쓰고, 목록 응답(`schedules`·`workplans`·사이트 개요)에 `end_date`, 화면은 `_svcLast(day, end)`(예전에는 시작일만 봐서 진행 중인 일정이 지연, 시험 `tests/test_service.py`). 날짜 칸(`_svcDate`)은 날짜만 — 시간은 넣지 않고 title(마우스 올림)로만, 서비스 지원 이력도 같음. 구분 칸에는 함께 등록된 구분도 같은 이름으로 표시(`_svcKind`: 점검=청록 `b-k-check` / 지원 구분=보라 / 장애처리=분홍 `b-k-inc`). 점검·기술지원 쪽 '장애처리'는 `_loadIncLinks`, 장애 쪽은 `GET /incidents` 의 `entry_types`(연결된 일정의 구분). 툴바의 '다른 달 지연/미완료 n건 →'(`_svcOthers`, 점검 일정은 보고 있는 해 안에서만). 툴바의 'YYYY년 M월'은 `label.sv-month` 안의 숨은 `<input type=month id=sm-ym|wp-ym|inc-ym>`(서비스 지원 이력 `svh-month`와 같은 방식, change → `smGo`/`wpGo`/`incGo`, draw 함수가 value 를 맞춤). month 입력을 지원하지 않는 브라우저(Firefox)는 숨기고 ◀ ▶ 로만.
- **장애처리** (`page-incidents`) = Incident 모델, `routers/incidents.py`. `GET /incidents/{id}/report` = 장애처리 보고서 엑셀(`build_incident_workbook`, 양식 파일 없이 코드로 그림: 개요 / 증상·원인·조치 / 사용 파트 / 재발 방지) — 작업계획서와 같은 `technotes._fit`(열 너비 `_R_WIDTHS`)로 줄을 나눠 행 높이 = 줄 수, 칸은 모두 세로 가운데). 보고서의 **사용 파트**는 `incidents.parts`(JSON 목록: 파트명 `name`·Part No. `part_no`·수량 `qty`·제거 S/N `old_sn`·장착 S/N `new_sn`·비고 `note`, 정리는 `clean_parts`/`load_parts`). 공통 입력 창은 `inc_parts`로 보내고, 안 보내면 기존 값 유지. 목록 검색·서비스 지원 이력 검색에 파트명·Part No.·S/N 포함. 등록·수정 창은 따로 없고 공통 입력 창을 쓴다(`openAddIncident`/`openEditIncident` → `openEntry`). 목록·삭제·주간보고서 집계는 `incidents` 표 그대로.
- **서비스 지원 이력** (`page-service-history`) = 점검·기술지원·장애처리를 월 단위로 합쳐 보는 화면 (프론트에서 조합).
  - 점검·동행 등 조회가 하나라도 실패하면 적은 건수를 보여 주지 않고 오류로 알린다(사이트 이름 목록만 예외). 조회 중에 달·기간을 바꾸면 앞 호출은 그리지 않는다.
  - **입력 1건 = 1줄**(`buildSvcEntries`): 점검 일정(함께 체크한 지원·`from_schedule` 포함) / 기술지원 `wp-*` / 장애만 한 건, `entry_id` 장애는 그 일정 줄에 합쳐 구분 배지(`_svcKind`)·상태(장애 처리 상태 하나)·등급·장애 시간을 붙인다. 작업자 칸(점검은 `workplans?scope=schedule` 연동 레코드의 worker). 줄 클릭 = `openEntry`. 탭은 그 구분이 든 줄만 거름, 요약 숫자는 구분별 건수·합계는 줄 수. 아래 사이트별 투입 횟수(`renderSvhSiteStats`): 달 칸 = 합계 숫자 하나(title 에 구분별), 연간 = 구분별 열 + 합계(탭이 한 구분이면 그 열만).
    기간 탭 `#svh-period` 월간/연간(`svhPeriod`, `_svhPer` — 화면 상태라 저장 안 함): 요약·목록·검색 모두 고른 기간 안(`per` = 'YYYY-MM' 또는 'YYYY' 앞자리 비교), 연간은 ◀ ▶ 가 12달씩·'올해로', 제목 '2026년' 클릭 = `ymPick` 년도 고르기(월 입력 `svh-month` 는 숨김, 값의 달은 유지), 투입 횟수 표 달 이름(`svhGoMonth`) = 월간 탭으로. 목록은 `SVH_PAGE_SIZE` 10건씩(`svhGoPage`, `#svh-page`, 기간·구분·검색어가 같으면 보던 쪽 유지).
    투입 횟수는 월간이면 그 달에 간 사이트만 구분별 열(`.sv-stat-m`, 많은 순), 연간이면 사이트 × 12달. `GET /schedules/history` API 는 화면 없이 남아 있고, **점검**(`page-schedule-mgmt`, 메뉴·화면 이름은 '점검', 코드·문서에서는 점검 일정)은 서비스 지원 그룹 맨 위에 있다.
- **팀 지원이력** (`page-team-history`, `data-lead`, '팀 관리' 묶음, `33-team-history.js`) = 전체 이력과 같은 틀 + 엔지니어 체크. `GET /api/team/history?year=`(`routers/team.py`, 팀장만)가 엔지니어마다 그 해 `schedules`·`plans`·`sched_plans`·`incidents` 를 본인 목록 API 와 같은 모양으로(MOP 등 긴 칸은 뺌) 주고, 화면이 `buildSvcEntries`·`renderSvhSiteStats(…, {el, tab, go})` 를 같이 쓴다 — 전체 이력의 줄·건수 규칙을 바꾸면 여기도 바뀐다. 제출과 상관없이 등록된 그대로이고, **동행은 한 줄**이라 위 숫자·투입 횟수도 1건, 엔지니어별로는 각자 1건(아래 '동행 세기'). 체크 상태 `_thOff`(체크를 푼 사람)·맨 위 `#th-all` = 팀 전체, 줄 누르기 `thOnly` = 그 사람만. 남의 기록이라 고치지 않고 보기 창 `modal-team-entry` 만. 사용 중지된 사람은 그 해 기록이 있으면 '(사용 중지)'로.
- **동행 세기**(전체 이력·팀 지원이력 공용, 사용자 결정 2026-12-26: 함께 갔으면 두 사람 이력에 똑같이 나오고 센다): `08-svc-history.js` `svcGroup`(묶기) → `svcViews`(줄) → `svcCount`(건수)·`_svcStats`(투입 횟수). 같은 작업 = 같은 날·같은 고객사(띄어쓰기 무시)에 다른 엔지니어가 등록했고 제목·구분이 겹치거나 작업자 칸에 상대 이름이 있음 / 한 사람만 등록했어도 작업자 칸에 적힌 엔지니어. 구분은 묶음 전체를 합쳐 각자에게 센다(한쪽만 '기술지원'을 체크했어도 둘 다 점검 1·기술지원 1). 본인 화면은 `GET /entries/companions?year=`(`team.companion_records`, 화면과 같은 기준)로 **함께 간 기록만** 받고, 상대만 등록한 건은 '동행' 배지 + 보기 창(`svcShowRow`). 점검·기술지원·장애처리 목록과 주간보고서는 여전히 본인이 등록한 것만.
- **장비별 이력**: 연결 표 `entry_devices`(entry_id · device_id · pos(고른 순서) — 입력 한 줄에 하나, 점검과 함께 등록한 장애도 같은 연결). 읽기·쓰기는 `database.get_device_ids(db, obj)` / `set_device_ids(db, obj, ids)`(Entry 또는 보기), 입력을 지우면 `after_flush` 이벤트(`_drop_entry_links`)가, 장비를 지우면 `Device.entry_links` cascade 가 연결을 지우고, `query().delete()` 로 지운 경우는 시작할 때 `_prune_entry_devices` 가 정리.
  (마이그레이션 0003 전에는 각 표의 `device_ids` 쉼표 열, 0004 전에는 kind schedule/workplan/incident 칸.) API 는 그대로 `device_ids` 목록. 공통 입력 창의 '대상 장비'(`#wp-dev-row`: 고른 장비 칩 `_entryDrawDevs` + '장비 선택' 펼침 목록 `#wp-dev-pop`/`_entryDrawPop`(검색·유형별 묶음, 밖 클릭·Esc 로 접힘), `_entryLoadDevs`/`_entryDevSel`, 고른 장비 아래 `#wp-dev-sup` = 장비 dict 의 `support`(지원 계약 요약 한 줄씩, `_entryDrawDevs`), 사이트의 장비만 저장, 보내지 않으면 기존 값 유지, 장애 장비 칸이 비면 장비 이름으로 채움).
  `GET /sites/{id}/devices/{dev}/history` = device_ids 로 고른 기록 + 예전 장애(장애 장비 칸에 이름·S/N, 파트 S/N 일치 → `legacy`). 일정과 함께 등록한 장애는 그 일정 줄에 합침. 화면 `openDeviceHistory`(`modal-dev-history`), 줄 클릭 = `openEntry`.

## 저장 구조 상세 (`entries`, 공통 규칙은 `.claude/rules/backend.md`)

- 칸: `is_check`(점검)·`sched_type`·`support`(지원 구분 쉼표)·`has_plan`(작업자·세부 작업계획 = 예전 WorkPlan 레코드)·`memo`(점검 메모/작업 목적)·작업자·MOP 칸 / 장애 `inc_id`(있으면 장애 보고서가 붙음)·`inc_title`·`inc_status`·`occurred_at`·`inc_worker`·`parts` 등. 사이트는 `site_id`, 사이트가 아닌 고객사는 `customer`(이름이 사이트와 같으면 저장할 때 `set_site_name` 이 사이트로 연결).
  - **동행 점검**(마이그레이션 0007 `entries.lead` = 주 담당 이름): 다른 엔지니어 사이트 점검에 함께 간 것 — `is_check` + `site_id` 없음 + `customer` = 그 사이트 이름 + `lead`. 점검의 사이트 이름은 `Schedule.place`(`site_label`, 동행이면 customer)로 읽는다(주간보고서·알림·운행 일지·기술지원 목록·입력 창). 사이트 점검 현황·`check_missing` 은 `site_id` 로만 세므로 동행 건은 주 담당 쪽에만 잡힌다. 점검 유형(`#wp-sched-type`)은 사이트 지원 계약의 점검 주기로 기본값·안내(`entryCycleHint`, sites.md '점검 이행'). 입력 창: 점검 + '직접 입력'이면 `#wp-lead-row`(`_entryLeadShow`), `EntryIn.lead` 필수(내 사이트 이름이면 내 점검으로 연결되고 lead 비움). 화면 배지 `_leadBadge`(구분 칸).
  - **퍼콜**(마이그레이션 0008 `entries.percall`, 건당 유상 — 구분과 별개 표시): 점검이 사이트 없이 고객사 이름만으로 저장되는 세 번째 경우(내 사이트 / 동행·대신(lead) / 퍼콜). 응답 `percall`, 배지 `_pcBadge`(b-amber), 서비스 지원 이력 '퍼콜' 탭(`_svhTab='percall'`). 캘린더: 태그에 '퍼콜'(`PERCALL_WORDS`, `classify` 는 떼고 봄, `is_percall`)이면 표시, 퍼콜 점검은 사이트를 못 찾아도 고객사 이름으로 등록, 확인 대기 등록 `RegisterIn.percall`(화면 사이트 칸 '__percall__').
  - **야간·휴일**(마이그레이션 0023 `entries.night`·`night_from`·`night_to`·`night_content`·`night_sales`): 퍼콜과 같은 묶음(`.en-flags`)의 체크 `#wp-night`(`_entryTypes()`에서 뺌) → 켜면 지원 시간 시작~끝 칸(`#wp-night-row`, 시작이 비면 `#wp-time` 값). `EntryIn.night`·`night_from`·`night_to` 는 None = 유지(HH:MM 아니면 400). 주말·공휴일·야간 시작이면 체크 전 '구분' 줄에 안내(`entryNightShow`, 공휴일은 `GET /nightwork/holidays`). 목록 배지는 `_pcBadge` 가 함께 그림(b-gray '야간·휴일'), 응답 `night`. 쓰는 곳 = 결재 문서 '야간·휴일 지원' 탭(`.claude/rules/features/approval-docs.md`). `detach_incident` 는 남는 장애 기록으로 옮긴다(원래 입력은 곧 지워짐).
  - **동행/대신** = `database.lead_kind`(lead 가 작업자 칸에 있으면 '동행', 없으면 '대신', 응답 `lead_kind`). 대신 점검은 담당자 쪽 `inspection.site_checks`→`sites._covered`(`database.covered_checks`: 다른 엔지니어 Entry 중 site 없음·customer = 사이트 이름·lead = 담당자 이름, 띄어쓰기 무시)로 `check_missing` 을 채우고 `month_sched` 에 더함(`others` = ['이름 대신 M/D'], 화면 `_stMonth` 아래 줄) — 남의 데이터는 이 판단에만 쓰고 내용은 보여 주지 않음. 동행은 담당자 본인 점검이 있으므로 세지 않음. 장애처리만 한 건은 `id == inc_id`, 날짜·시간 = 발생 일시.
- 점검 복사: `POST /schedules/bulk`는 이전 달 일정 복사용(여러 건 등록, `copy_plan_from`으로 작업자/MOP 보관 레코드도 복사) — 화면 버튼은 없다(구글 캘린더가 기준, 연동은 구글→포털 한 방향이라 복사분은 구글에 안 생김). API·`openSchedCopy`/`modal-sched-copy` 는 남아 있음
