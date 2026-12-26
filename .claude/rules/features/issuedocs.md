---
paths:
  - "routers/issuedocs.py"
  - "static/js/app/27-issuedocs.js"
  - "docpdf.py"
  - "tests/test_issuedocs.py"
---
# 작업 이슈 / 이슈 문서

> 아래 경로의 파일을 열면 자동으로 불러오는 기능별 상세. 이 기능을 바꾸면 같은 커밋에서 이 파일도 고친다.

- **작업 이슈 / 이슈 문서** (`page-work-issues`, 서비스 지원 그룹, `27-issuedocs.js`) = `routers/issuedocs.py`. 점검·기술지원·장애처리 입력 1건에 붙이는 '작업 중 이슈 정리' 파일 — **정리는 포털 밖(사용자가 Claude 와 대화로)에서 하고 포털은 보관·보기·검색·후속 표시만**(포털 안 AI 기능 없음, 사용자 결정). 표 `entry_files`(마이그레이션 0013: entry_id(FK 아님)·filename·stored_name·size·`text`(검색용 본문: 워드 `mammoth.extract_raw_text`·텍스트 utf-8/cp949)·`follow_up`·`follow_note`·uploaded_at), 파일 `uploads/<eng>/entries/<uuid+확장자>`(`database.entry_file_path`, 테스트는 `database.UPLOAD_ROOT` 를 바꿔 끼움).
  - **입력 id 가 바뀌면 따라감**: `rekey`·`attach_incident` 가 entry_files 도 옮기고, 입력이 없어진 줄은 시작할 때 `_prune_entry_files` 가 파일과 함께 지움. API: `POST|GET /entries/{입력 id 또는 장애 id}/files`(허용 확장자 `ALLOWED`, 50MB), `GET /issue-docs?q=&follow=`(모든 문서, 띄어 쓴 말 모두 포함 = 파일 이름·본문·사이트·제목·메모, 본문 일치면 `hit` 앞뒤 글), `GET /issue-docs/links`(입력 id·장애 id → {n, follow} — 목록 배지), `GET /issue-docs/{id}/view`(kind html = 워드를 `mammoth.convert_to_html` → `safe_html`(허용 태그·속성만, a 는 http/https/mailto/#, img 는 data:image png/jpeg/gif/webp/bmp 만 — svg·스크립트·이벤트 속성 제거) / text / pdf / image / none(.hwp 등은 원본 받기만)), `download?inline=`, `PATCH {follow_up, follow_note}`, `DELETE`(파일도).
    화면: 공통 입력 창 세 번째 탭 '이슈 문서'(`entryTab('docs')`, `openEntry(id, types, 'docs')`, 저장 전에는 올리기 막음, 탭에 끌어 놓기), 목록 제목 옆 배지 `_svcDocs`(점검·기술지원·장애처리·서비스 지원 이력, `_loadReview` 가 `_loadDocLinks` 도 부름, 후속이 남으면 b-amber, 누르면 입력 창 docs 탭), 보기 창 `modal-issue-doc`(`openIssueDoc`: 후속 조치 단추·메모, [인쇄] = 워드·텍스트는 새 창에 써서 / PDF·그림은 inline 새 탭), 작업 이슈 화면(`renderWorkIssues`: 전체 / 후속 조치 남음 탭, 서버 검색, 15건씩).
    대시보드 `_todo` 'issue_follow'(go='work-issues', arg 'follow' → `_wiFollow`).
  - 일정·장애를 지우면 붙은 문서도 지워지므로(다음 시작 때 파일까지) 세 목록의 삭제 확인 문구에 `idocDelWarn(id)` 가 이슈·작업계획 문서 건수를 붙인다. 함께 등록한 장애나 일정이 남는 삭제는 문서도 그쪽에 남아 붙이지 않는다.
- **워드 → PDF 보기 사본**(`docpdf.py`): .docx/.doc/.odt/.rtf 는 올릴 때 LibreOffice(`libreoffice-writer`, 한글 글꼴 Noto Sans CJK KR — 맑은 고딕이 없어 글자 폭이 조금 다를 수 있음)로 PDF 사본을 만들어 원본 옆 `<uuid>.view.pdf` 에 둔다(DB 칸 없음, `database.entry_file_extras`). 예전 파일은 처음 볼 때 만든다. 실패하면 `<uuid>.view.fail` 을 남겨 다시 시도하지 않고 .docx 는 아래 HTML 보기로 대신. 보기 응답 `kind=pdf, pdf_view=true` → 화면은 `GET /issue-docs/{id}/pdf`(inline), [원본 받기]는 그대로 원본. 변환은 파일당 몇 초(동기, 변환마다 임시 프로필 폴더). 삭제·`_prune_entry_files`·파일 바꾸기 때 사본도 지움. 테스트: `conftest` 가 `docpdf.to_pdf` 를 '실패'로 바꿔 끼우고, 화면 점검 서버는 `SE_PORTAL_NO_PDF=1`(CI 에는 LibreOffice 가 없음).
- **파일 바꾸기**(`PUT /issue-docs/{id}/file`, 화면 `idocSwap`/`idocSwapDo` — 세 목록 관리 칸 아이콘·보기 창 버튼, 숨긴 `#idoc-swap-file`): 같은 줄(입력·종류·후속 조치 유지)의 파일·이름·본문·올린 때만 새것으로, 예전 파일·사본은 지움. 형식·크기 검사는 올리기와 같음(`_receive`).
- **워드 보기 모양**: mammoth 가 버리는 것을 원본 XML 에서 직접 읽어 살린다(`_docx_layout`) — 표 열 너비(`w:gridCol` → `<colgroup>` 비율 + `table.idoc-fixed` 고정 배치, 표·열 개수가 다르면 그 표는 그대로, `_apply_widths`), 고정폭 글꼴(Consolas 등 `_MONO`) 문단 스타일 → `<pre>`(이어진 문단 한 상자, 표 안에서는 줄 바꿈), 'Title' → `p.idoc-title`, 가운데 정렬 스타일 → `p.idoc-center`(`safe_html` 은 이 두 class 만 남김). 브라우저가 글자 양으로 열을 다시 잡아 줄이 문서와 다르게 넘어가던 문제.
- **문서 종류 `entry_files.kind`**(마이그레이션 0021): `issue`(기본) = 이슈 문서, `mop` = 세부 작업계획을 정리한 문서(service.md '세부 작업계획 작성 방식'). `POST|GET /entries/{id}/files?kind=mop` 으로 나눠 올리고 읽으며, 모아 보기(`/issue-docs`)·검색·배지(`links`)·후속 조치(`follow_count`)·입력 창 '이슈 문서' 탭은 `issue` 만. `note` = 기술 노트 첨부(entry_id = 노트 id, `technotes.md` — 입력용 API 의 `kind` 로는 못 씀). 보기·받기·삭제는 같은 API, 응답 `doc_kind` 로 구분(보기 응답의 `kind`(html/pdf…)와 겹치지 않게 이름을 따로 둠).
