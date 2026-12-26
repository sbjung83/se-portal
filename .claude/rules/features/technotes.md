---
paths:
  - "routers/technotes.py"
  - "static/js/app/12-technotes.js"
  - "static/js/app/00-markdown.js"
  - "tests/test_technotes.py"
---
# 기술 노트 (`page-technotes`)

라우터 `routers/technotes.py`(앞부분), 화면 `static/js/app/12-technotes.js`, 창 `modal-add-technote`(작성·수정) / `modal-view-technote`(보기). 테스트 `tests/test_technotes.py`.

## 표 `technotes`
- `id`(`tn-xxxxxxxx`)·`engineer_id`·`title`·`category`(`TN_CATEGORIES`: OS/서버구축·HW장애/교체·펌웨어/패치·Storage/SAN·네트워크/케이블·기타 — 화면 `TN_CATS`·index.html 선택지와 함께)·`tags`(쉼표, `_clean_tags` 가 `#`·빈칸·중복 정리)·`body`(마크다운)·`created_at`.
- 마이그레이션 0016: `updated_at`(제목·분류·태그·본문 값이 실제로 바뀐 때만 새로 적음 — 고정만 바꾸면 그대로, 예전 노트는 빈 값이라 응답은 `created_at` 으로 채움), `pinned`(맨 위 고정), `entry_id`(노트를 만든 작업 = `entries.id`, 없으면 빈 값 — 작업의 구분을 바꿔 id 가 바뀌면 `database.rekey` 가 함께 옮김).
- 시각은 모두 UTC ISO 문자열, 화면 `_tnDate` 가 이곳 날짜로 바꿈.

## API
- `GET /technotes[?entry_id=]` — 고정 먼저, 그다음 `updated_at`(없으면 `created_at`) 최근 순. 응답 `entry` = 만든 작업 `{id, day, title, site}`(작업이 지워졌으면 `null`, `entry_id` 는 남음).
- `POST /technotes` — `entry_id` 를 주면 내 작업인지 확인(없으면 404). 제목·본문 빈 값은 400.
- `PATCH /technotes/{id}` — `pinned` 포함 부분 수정. `DELETE` 는 `{"ok": True}`.
- `GET /entries/{entry_id}/technote-draft` — 작업 기록 → 노트 초안(저장하지 않음) `{title, category, tags, body, entry_id, existing:[{id,title}]}`. `entry_note_draft`: 맨 위 `> 작업: 날짜 / 사이트 / 구분 / 장비`, 그다음 작업 내용(memo)·장애 증상·원인·조치·사용 파트(표)·재발 방지·영향도·사전 준비·작업 절차(MOP 줄마다 `### n. 작업 내용 (소요 …)` + 작업 상세 코드 상자)·확인사항·비상 계획 중 내용 있는 것만. 제목은 장애명(있으면) 또는 작업 제목, 태그 = 사이트 이름(+장애처리). 분류는 `guess_category`(`_CAT_WORDS` 낱말 수가 가장 많은 분류, 영문은 단어 단위, 사용 파트가 있으면 HW장애/교체, 없으면 기타).

- **첨부 파일**: 새 표 없이 이슈 문서의 `entry_files` 를 `kind='note'`, `entry_id` = 노트 id 로 쓴다(`issuedocs.py`). 올리기·목록 `POST|GET /technotes/{id}/files`, 보기·받기·바꾸기·삭제는 `/issue-docs/{fid}…` 같은 API. 이슈 문서 허용 형식에 스크립트·설정·압축(`NOTE_TEXTS`·`NOTE_ETC`)을 더 받는다. 노트 응답 `files`(검색용 본문은 안 읽음), 첨부만 바꾸면 `updated_at` 은 그대로.
  - 노트를 지우면 `delete_note_files` + commit 뒤 `_remove_files`. 시작할 때 `database._prune_entry_files` 는 note 를 **technotes 와** 비교한다 — entries 와만 비교하면 노트 첨부가 재시작 때 모두 지워진다(이 기능 이전 코드로 되돌려 시작해도 마찬가지이니 되돌리기 전에 `uploads/` 와 DB 를 먼저 챙길 것).

## 화면
- 첨부 칸은 작성 창(`tn-files`)·보기 창(`view-tn-files`)이 `_tnFilesDraw` 를 같이 씀. 새 노트는 `_tnPending` 에 두었다가 저장 뒤 올리고, 저장한 노트는 고르는 즉시 올린다([취소]해도 남음). 바뀌면 `tnFilesReload`(쓰던 본문은 건드리지 않음). 복제는 첨부를 옮기지 않는다.
- 목록: 분류·태그·정렬(`tn-sort`: 최근 수정순/작성순/제목순, 고정은 늘 위)·검색(띄어 쓴 낱말 모두 포함, 제목·본문·태그·분류·첨부 파일 이름). 고정 노트는 제목 앞 `고정` 배지, 관리 칸 `icon-btn pin`(누르면 고정/해제). 만든 작업이 있으면 미리보기 줄 앞에 '작업 12/01 사이트 - 제목'.
- 작성 창: '양식 넣기'(`TN_TEMPLATES` 트러블슈팅·작업 절차·명령어 모음 — 빈 본문이면 그대로, 아니면 커서 자리에), Tab = 빈칸 2개 들여쓰기(여러 줄 선택 시 줄마다 — 줄바꿈까지 고르면 그 뒤 줄은 빼고, Shift+Tab 내어쓰기), Ctrl+S = 저장. 작업에서 만든 초안이면 위에 안내(`tn-from`)와 숨은 `tn-entry-id`.
- **본문 그리기 `_tnRender`**(`00-markdown.js` — SSH 창 작업 매뉴얼 `remote.html` 도 불러오므로 다른 화면 파일의 함수를 쓰지 않음, marked → `_tnClean`): **남길 것 목록**으로 거른다 — 태그 `_TN_TAGS`(마크다운이 만드는 것 + `details`/`summary`, 체크칸 input 은 보기만), 속성 `_TN_ATTRS`, 주소 `_tnSafeUrl`(제어 문자·공백을 뺀 뒤 http·https·mailto·상대 주소만), `_TN_DROP`(svg·base·meta·form·button 등)은 내용째 지우고 그 밖의 모르는 태그(`<vmid>` 같은 글)는 글자만 남김. 지울 것 목록이던 예전 방식은 svg 링크·`<base>`(이후 API 요청이 다른 서버로)·'java<탭>script:' 가 빠져나갔음. 프로젝트 설명·라이선스 설명(관리자가 쓰고 모두가 봄)·포털 기획서도 이 함수를 쓰고, 노트 초안에는 구글 캘린더 일정 설명이 들어오므로 허용 목록을 넓힐 때 조심(시험 tests_ui `test_markdown_render_is_sanitized`).
- 저장은 `_tnSaving` 으로 한 번만(응답 전에 Ctrl+S·버튼을 또 누르면 같은 노트가 두 건 생겼음). 분류를 null·빈 값으로 보내면 '기타'.
- 보기 창: 작성·수정일, 만든 작업 줄 + [작업 열기](`openEntry`), [맨 위에 고정], [.md 내려받기](브라우저에서 만듦), [복제](사본으로 작성 창), [본문 복사], [수정].
- 테스트 VM SSH 작업 분석 5단계의 [기술 노트로 남기기](`15-lab.js` `labRecToNote`)도 이 작성 창을 매뉴얼 초안으로 연다(`lab.md`).
- 공통 입력 창 머리의 [기술 노트로 남기기](`noteFromEntry`, 초안은 `_apiSend('GET')` — 실패하면 빈 창 대신 안내, 초안의 `parts` 가 목록이 아닌 JSON 이어도 500 없음): 창 내용을 먼저 저장(`_entrySave`, 작업계획서 Excel 버튼과 같은 방식) → 초안 → 이미 이 작업으로 만든 노트가 있으면 확인 → 노트 작성 창이 입력 창 위에 열림.

## 작업계획서 엑셀 (기술지원 다운로드 — 코드는 이 파일 `routers/technotes.py`)

작업계획서(`_build_work_plan_workbook`)는 A4 가로·가로 1페이지 맞춤, 열 너비 `_XL_WIDTHS`(작업 내용 B=38, 작업 상세 C=78, 소요시간 D=12), MOP 작업 상세는 `f_cli`(Consolas). 칸은 모두 세로 가운데. 맑은 고딕 글은 `_fit`(주간보고서 `_hang_text`, 폭 `_avail` = 열 너비×7+5px, 8% 여유)로 직접 줄을 나눠 행 높이 = 줄 수×15+6, CLI 칸만 나누지 않고 `_line_count(mono=True)`로 어림. 입력 창 MOP 열 비율은 `app.js` `MOP_COLS`(작업 내용 28%·작업 상세 42%), 세부 작업계획의 사전 준비·확인·롤백은 `textarea.ta-grow`(내용 길이만큼 늘어남, `mopGrow`). `put` 은 '=' 로 시작하는 글(CLI 출력 '=====' 등)을 `data_type='s'` 로 — openpyxl 이 계산식으로 저장해 엑셀이 복구 안내 후 빈칸으로 만들었음(`test_excel_keeps_lines_starting_with_equals`).
