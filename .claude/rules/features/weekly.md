---
paths:
  - "routers/reports.py"
  - "routers/team.py"
  - "static/js/app/09-weekly.js"
  - "static/js/app/21-team-report.js"
  - "data/report_templates/**"
  - "tests/test_weekly.py"
  - "tests/test_textfit.py"
---
# 주간보고서 · 팀 주간보고서

> 아래 경로의 파일을 열면 자동으로 불러오는 기능별 상세. 이 기능을 바꾸면 같은 커밋에서 이 파일도 고친다.

- **주간보고서** (`page-weekly-report`) = `routers/reports.py`. 주(월~일) 단위로 점검(완료)·기술지원(작업완료)·장애(발생)를 사이트+일자 1행으로 묶어 양식에 채움.
  **여러 날 일정**: `schedules`·`workplans`·`calendar_events` 의 `end_date`(마지막 날, 하루면 빈 값, `_ensure_column`). 구글 = `gcal._end_day`(종일은 DTEND-1일), 새로 만들거나 연결할 때 넣고, 동기화 때 구글 종료일이 바뀌면 포털 값이 이전 구글 값과 같을 때만 따라감(완료 건은 비어 있을 때만 채움). 공통 입력 창 `#wp-end`(`EntryIn.end_date`, None = 유지, 점검↔기술지원 이동 시 따라감, 장애만이면 숨김). `build_weekly` 의 `_span` → 줄 `end`(같은 줄 여러 건이면 가장 늦은 날), 화면 `_wrDay`, 엑셀 C칸은 글자 `date_span`('2026/11/30~12/01'), 팀은 `end` 최대값·`_page_sheet` 두 줄, `_core` 에 `end` 포함. 건수 = 그 주에 든 날 수(`_days_in`, 사용자 결정 — 이틀이면 2), 주를 넘어가면 겹치는 주마다 같은 줄(시작일 그대로)이 나온다.
  비고(O)는 자동으로 채우지 않는다 — 화면에서 직접 쓰면 `PUT /reports/weekly/remark {start,key,text}`로 `weekly_remarks`(엔지니어·주·줄 key 'YYYY-MM-DD|고객사')에 저장(0.6초 뒤 자동, 빈 값 = 삭제), `GET /weekly`·엑셀·제출이 저장된 비고를 쓴다(body.remarks 가 우선). 예전 localStorage `wrRemarks`는 화면이 처음 열 때 서버로 옮기고 지운다.
  **지원 내역 직접 수정**: 지원요약·교체파트·지원엔지니어 칸도 화면에서 고칠 수 있다(`EDIT_FIELDS`) — `PUT /reports/weekly/edit {start,key,field,text}`(0.6초 뒤 자동, `text` 없음 = 지워서 자동 내용으로) → `weekly_row_edits`(엔지니어·주·줄 key·칸, 마이그레이션 0022). `_weekly_full` = build_weekly + 저장 비고 + 저장 수정(+ 다운로드·제출 body 의 `remarks`·`edits` 가 우선, `edits` 값 None = 자동 내용)을 `GET /weekly`·엑셀·제출·제출 상태가 함께 쓴다. 줄에 `auto`(자동 내용 — 화면 '↺ 되돌리기'·같아지면 지움, 제출 사본에선 뺌)·`edited`(고친 칸). 요약은 줄마다 앞 '-•·' 를 떼고, 작업자는 공백 정리. 고친 값은 `_core` 비교에 들어가므로 제출 뒤 고치면 '제출 후 바뀜'. 화면 칸 표시 class 는 `wr-ed-on`(`.wr-edited` 는 특이·확정 '수정됨' 배지가 이미 씀).
  지원요약: 점검 = 캘린더 건은 메모 줄(`_summary`, 설명이 없으면 제목 — 캘린더 [점검] 기본 제목 `gcal.SCHED_TITLES` 월간 = '정기점검')·직접 등록은 제목 / 기술지원·장애 = **포털 제목**(캘린더 설명은 쓰지 않음), 한 줄 안 같은 문장은 하나만. 확인 안 한 캘린더 건은 응답 `review`(화면 위 노란 안내 + 줄 '내용 확인 필요').
  양식 열: F 정기점검 / G 장애지원 / H~L 은 WorkPlan.support_type(기술지원/납품/유선원격/이전/기타, **실사는 L(기타) 열 + 요약 앞 '[실사] '**).
  점검에 함께 체크한 지원과, 같은 줄(같은 날·고객사)에 따로 등록한 같은 열의 지원은 같은 작업으로 보고 더하지 않고 **큰 쪽**만 센다(`with_check`). 따로 등록한 지원끼리는 각각 센다.
  - **퍼콜**(`entries.percall`)은 요약 끝 `PERCALL_MARK` ' (퍼콜)'. E 교체파트 = 그 줄 장애의 `incidents.parts`를 `_part_lines`로 파트마다 `PN : 파트넘버` 줄 + `[ 파트명 ]` 줄(있는 것만, 수량은 넣지 않음). E 칸은 왼쪽 정렬(양식은 가운데)·글자 `PARTS_FONT`(12pt, 양식 15pt). 데이터 칸 정렬은 양식 값을 쓰지 않고 통일(D·E·O 왼쪽·들여쓰기 1, 나머지 가운데 — 양식은 10행부터 D 들여쓰기 0). 글자 폭은 픽셀로 어림(`_text_px`: 맑은 고딕 한글 1em·영문 글자별, 칸 = 너비×8+5px, `_avail_px` 여유 8% — **양식의 묶음 열(`<col min=9 max=12>`)은 `_ungroup_cols`로 열마다 나눈 뒤 계산**: 안 나누면 openpyxl 이 J·K·L 을 기본 13 으로 읽어 폭을 크게 어림하고 겹치는 `<col>` 을 저장해 엑셀이 확정사항을 다시 줄바꿈했음), 지원요약은 `_bullets`가 직접 줄을 나눠 둘째 줄부터 '- ' 뒤에 맞춤, 행 높이 = 줄 수 × 글자 크기 × `LINE_PT`(1.6, 양식의 15pt 2줄 48·5줄 120), 한 줄이면 25.05. 특이·확정 칸(20pt)도 들여쓰기 1·같은 계산, 긴 줄은 `_hang_text`('- '·'1. ' 줄의 둘째 줄을 그 뒤에 맞춤). 팀 엑셀 첫 시트(`team._page_sheet`)도 같은 함수(`_hang_text`/`_count_lines`, 폭 `team._avail`, 높이 `team._row_h`)를 쓴다. `_wrap` 은 폭을 한 글자 이상으로, `_hang_text` 는 줄 앞 들여쓰기를 칸 폭 절반까지로 자른다(공백 수백 개를 붙여 넣으면 폭이 음수가 되어 무한 루프 — 엑셀 받기마다 스레드가 묶여 포털 전체가 멈췄음).
  화면 제목은 'YYYY년 M월 n주차'(**월요일 기준**: 그 주 월요일이 든 달의 n번째 월요일, `_wrWeekNo`). 누르면 `#wr-pick` 고르기 창(해 ◀ ▶ / 12개월 / 주차 목록) — 주차 목록·건수는 `GET /reports/weekly/weeks?month=YYYY-MM`(주마다 `build_weekly` 의 total), ✎ = 특이·확정사항을 직접 고친 주(localStorage `wrTexts`).
  특이사항은 자동으로 채우지 않는다(사용자 결정 2026-12-21 — `build_weekly` 의 `notes` 는 늘 빈 값, 화면에 '자동 내용으로'·'수정됨' 없음, `_wrEdMark` 가 배지 없는 칸을 건너뜀). 쓴 내용은 확정사항처럼 localStorage `wrTexts:<엔지니어 id>`(주별, 최근 12주 — 엔지니어마다 따로, 예전 공용 `wrTexts` 는 처음 여는 계정 것으로 한 번 옮김)에만 남고 서버에는 [제출] 때 `weekly_submissions.notes` 로 간다.
  확정사항 기본값 = 다음 주(월~일)의 점검·기술지원(`wp-*`)·장애처리, 한 줄 `n. [구분/구분] 사이트 : 제목 (M/D)`. 같은 날·같은 고객사의 점검과 지원은 한 줄 `[점검/기술지원] 사이트 : 점검 제목 및 작업 제목`(작업이 여럿이면 쉼표, 장애처리만 한 건은 따로). 일정과 함께 등록한 장애는 그 일정 줄 구분에 '장애처리'만 붙인다.
  - **화면의 주 = 저장되는 주**: 비고·칸 수정·특이/확정사항·제출·엑셀은 `_wrStart`(고른 주)가 아니라 `_wrData.start`(그려진 주)를 쓴다 — 넘기는 중에는 둘이 다르다. 조회가 실패하면 `_wrFail` 이 앞 주 내용을 지우고 저장·제출·받기를 막는다. 팀 주간보고서 `_trFail`·`_trData.start`, 팀 야간 `_tnwData.month` 도 같은 규칙.
  - 엑셀에 사용자 글을 넣을 때는 `reports.set_text(칸, 값)`(제어 문자 제거 + '=' 로 시작해도 글자) — 개인·팀 두 시트·장애처리 보고서 공용.
- **팀 야간·휴일 지원** (`page-team-night`, `data-lead`, 사이드바 '팀 관리', `31-team-night.js`) = `routers/team.py` `GET /api/team/nightwork?month=`(엔지니어마다 `nightwork.sub_info` + 사본의 건수·총 시간·시간 미입력·비고, 줄 = 사본 rows + engineer, 날짜순) · `GET /api/team/nightwork/xlsx?month=&eng=`(그 사람 사본을 `nightwork.xlsx_response` 로). 엔지니어 줄 클릭 = 그 사람 줄만(`_tnwEng`). 제출·자동 제출 규칙은 `approval-docs.md` 야간·휴일 지원.
- **팀 주간보고서** (`page-team-report`, `data-lead`) = `routers/team.py` (`/api/team/weekly`, `/api/team/weekly/xlsx` — `eng_id` 없음, `Depends(require_lead)`로 등록). 팀장 = `users.is_lead`(`_ensure_column`), 관리자가 계정 관리 '팀장' 칸(`POST /api/auth/users/{id}/lead {on}`, 본인 지정 가능)에서 지정, `/me`·로그인 응답 `is_lead` → 프론트 `IS_LEAD`, `initApp()`이 `data-lead` 메뉴·페이지를 숨김.
  - 엔지니어 쪽: 주간보고서 [제출] `POST /reports/weekly/submit`(엑셀 다운로드와 같은 body `_wrBody()`) → `weekly_submissions`(엔지니어·주(월요일)당 1건, `data` = build_weekly 의 rows(비고 반영)·totals JSON, notes, confirmed, submitted_at). 다시 제출 = 덮어씀. `GET /reports/weekly/submission?start=` 의 `changed` = 제출 뒤 포털 내용(`_core`: 날짜·사이트·요약·파트·작업자·건수)이 바뀜 → '제출 후 바뀜'. `DELETE` 로 제출 취소(화면 버튼은 없음).
  - 취합(`build_team`, 사용자 결정: **일자별**): 제출분만, (날짜, 사이트) 같은 줄은 하나로 — 요약·파트·비고는 겹치지 않게 이어 붙이고 작업자 이름을 모으며 구분별 건수는 **최대값**(함께 간 점검을 두 번 세지 않음). 엔지니어 특이사항은 제출 현황 표에만, 아래 특이사항 = 팀장이 직접 씀(`team_weekly_notes` 주당 1건, `PUT /api/team/weekly/notes {start,text}` 0.6초 자동 저장·빈 값 삭제, 엑셀 두 시트 모두 이 값), 확정사항 = 번호 떼고 같은 줄 합쳐 (M/D) 순으로 다시 번호 + `— 이름`. 미제출 엔지니어는 목록에만. 제출한 뒤 사용 중지된 엔지니어는 `_gone` 이 실명 + ' (사용 중지)'(Engineer 이름은 남아 있음 — 예전에는 '(사용 중지된 계정)' 고정, 팀 야간·휴일도 같음). 화면에서 제출 현황 줄을 누르면 그 엔지니어만(`_trEng`, 다시 누르거나 '전체 보기'로 해제): 합친 줄 대신 줄마다 `by[eng_id]`(그 사람이 제출한 요약·파트·비고·작업자·건수)를 쓰고, 요약 칸 합계·확정사항('— 이름')도 그 사람 것만. 엑셀은 늘 팀 전체. 엑셀은 `write_weekly_xlsx` 그대로(특이·확정 칸은 줄 수만큼 행 높이 늘림) — `_team_workbook`: 첫 시트 '팀 주간보고서' = 화면과 같은 구성(`_page_sheet`: 요약 → 엔지니어별 제출 현황 → 지원 내역 → 특이사항·확정사항, 색은 화면 변수 값), 두 번째 시트 = 회사 주간보고서 양식(일자별 합친 내용). 화면을 바꾸면 `_page_sheet`도 맞출 것.
