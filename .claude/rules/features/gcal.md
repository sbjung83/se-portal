---
paths:
  - "routers/gcal.py"
  - "static/js/app/13-gcal.js"
  - "tests/test_gcal.py"
---
# 구글 캘린더 연동 (캘린더 가져오기)

> 아래 경로의 파일을 열면 자동으로 불러오는 기능별 상세. 이 기능을 바꾸면 같은 커밋에서 이 파일도 고친다.

- **구글 캘린더 연동** (`page-gcal`, 메뉴 이름 **캘린더 가져오기**, '도구' 묶음) = `routers/gcal.py`. **알림**: `calendar_links.last_ok`(마지막 성공, 마이그레이션 0006) → `sync_trouble`(실패 중이고 한 번도 성공 못 했거나 마지막 성공에서 `FAIL_HOURS` 24시간 넘음), `waiting_events`(state '확인 대기') → 대시보드 `_todo` 'gcal_fail'·'gcal_wait'(go='gcal'), 아침 알림 `build_digest` 묶음. 엔지니어별 iCal 비공개 주소(`calendar_links.url`, 암호화 저장)를 10분마다 읽어(`app.py`의 `_calendar_loop`)
  제목 `[종류] 고객사 - 엔지니어` 중 본인 이름이 든 일정만 점검 일정(Schedule)/기술지원(WorkPlan)으로 등록. `calendar_events`가 구글 일정↔포털 레코드 연결(중복 방지, 변경·삭제 반영, 완료 건은 보존).
  `calendar_links.start_date`(기본: 연동한 날) 이후 ~ 오늘+180일만 다룸. 포털에 같은 날·같은 사이트 건이 이미 있으면 새로 만들지 않고 연결(`adopted`, 구글에서 지워도 포털 건은 유지).
  **동행 점검**: [점검] 고객사가 내 사이트에 없으면 `companion_site`가 제목에 함께 적힌 다른 엔지니어(앞에 쓴 사람부터)의 사이트에서 `match_site` → 찾으면 `_set_companion`(site_id 없음·customer·lead), 기존 건 찾기는 같은 날·같은 고객사 이름(`_find_existing` comp), 동기화 때 고객사가 바뀌면 다시 찾음. 제목에 다른 사람이 없으면(대신 점검) 다른 엔지니어 전체 사이트에서 `match_site` 가 한 곳만 고를 때만 — 다른 사람 이름을 적었는데 그 사람 사이트에 없으면(오타·계정 없는 사람) 전체에서 찾지 않음(예전에는 찾아서 제3의 엔지니어 '대신 점검'으로 등록, 그 사람 점검 누락이 가려졌음). 못 찾으면 '확인 대기'.
  **반복 일정 고침**: 회차 키 = `UID|원래 날짜` 라 구글에서 '모든 일정'으로 날짜를 옮기거나(원래 날짜가 바뀜) '이 일정 및 향후 일정'으로 고치면(새 UID `…_R<날짜>`) 키가 바뀜 → `_rekey_moved` 가 동기화 앞에서 같은 묶음(`_series` = UID 에서 `_R…` 뗌)·같은 고객사·31일 안 가장 가까운 사라진 기록을 새 키로 옮겨 날짜 이동으로 반영(예전에는 빈 건을 새로 만들고 메모·작업자·MOP 를 적어 둔 원래 건을 지움).
  `[장애처리]` = Incident(접수·보통, 발생일=일정 날짜, 설명→증상, `target_type='incident'`). `[점검/장애처리]`·`[기술지원 및 장애처리]`는 그 일정 + `entry_id`로 연결된 Incident(`classify()` 네 번째 값). 구글에서 지워질 때 `_inc_in_use`(상태가 접수가 아니거나 원인·조치·파트 등 입력)인 장애는 지우지 않고 남긴다(연결 장애는 `entry_id`만 비움 = `detach_incident`, 올린 문서 entry_files 도 남는 장애로 옮김). 이슈 문서·MOP 문서를 올린 입력(`_has_files`)은 지우지 않고 `calendar_events` 연결만 끊는다(지우면 `_prune_entry_files` 가 파일까지 지움). 공통 입력 창에서 구분을 바꾸면 `calendar_events` 연결도 새 레코드(장애 포함)로 옮긴다.
  **제목·내용 확인**: 기술지원·장애처리(연결 장애 포함)의 포털 제목 = 캘린더 설명 첫 줄(`desc_title`, 머리 기호 제거, 없으면 '고객사 기술지원/장애처리'). 가져오면 `calendar_events.need_review=True` → 목록 제목 옆 '내용 확인' 배지(`GET /calendar/review` → `_reviewIds`/`_svcReview`), 공통 입력 창 위 안내(`entries` 응답 `need_review`, `#wp-review-note`). 공통 입력 창에서 저장하면 `need_review=False`(`entries._save`) — 그 뒤로 동기화는 제목·목적·증상을 덮어쓰지 않는다(`_sync_desc`, 날짜·사이트 이동은 반영). 확인 전에는 설명이 바뀌면 제목도 따라 바뀜(`_retitle`). NULL(예전 건)은 동기화 때 `_legacy_review`가 자동 제목을 설명 첫 줄로 바꾸고 손대지 않은 건만 확인 필요로 둔다.
  점검은 혼자 가도 작업자 연동 레코드(WorkPlan id = 일정 id, worker = 캘린더 작업자 또는 본인)를 만든다(예전에는 여러 명일 때만 만들어 작업자가 비었음).
  기술지원 날짜 비교는 **날짜 부분만**(`work_date` 는 시간을 넣으면 'YYYY-MM-DDTHH:MM' — 예전에는 == 로 비교해 구글에서 옮겨도 그대로, 같은 날 일정을 추가하면 중복 생성): `_find_existing` 은 `work_date.startswith(날짜)`, 동기화 이동은 `e.day` 만 바꿔 시간 유지.
  시간 일정의 마지막 날(`_end_day`)은 DTEND 1초 전 날짜 — 다음 날 00:00 에 끝나는 일정이 이틀짜리가 되던 것. '확인 대기'를 [등록](`register_event`)하면 제목 태그를 다시 `classify` 해 고른 종류가 태그와 같으면 함께 한 지원 구분, 점검·기술지원이면 장애처리 연결도 살림(예전에는 빠짐).
  종류·사이트를 못 정하면 '확인 대기'. 의존 패키지: `httpx`, `icalendar`, `recurring-ical-events`.
