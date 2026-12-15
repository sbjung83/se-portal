---
paths:
  - "tests/**"
  - "tests_ui/**"
  - "pytest.ini"
  - "tools/git-hooks/**"
  - ".github/**"
---
# 테스트 규칙

- `tests/conftest.py` 가 어떤 라우터보다 먼저 `database.engine`/`SessionLocal` 을 메모리 SQLite 로 바꿔 끼우고 테스트마다 빈 DB 를 만든다(fixture `db`·`eng`·`make_site`). **운영 DB 를 여는 테스트를 쓰지 않는다.** 워드 → PDF 변환(`docpdf.to_pdf`)도 conftest 가 끈다.
- CI(GitHub Actions)는 운영 데이터 없이 돈다 — 테스트에 `data/` 의 git 제외 파일을 쓰지 않는다.
- 구조 검사: `test_migrations`(마이그레이션 갈래·모델 일치), `test_frontend_names`(화면 JS 최상위 이름 겹침).
- 루트의 `test_*.py` 는 예전 단발 스크립트다(수집 안 됨).

## 화면 점검 `tests_ui/test_screens.py`
- CI 의 `ui` 작업에서만 돈다(hook·기본 pytest 에는 안 들어감, `requirements-ui.txt` playwright). git 파일만 임시 폴더로 복사해 빈 DB 로 서버를 띄우고(`SE_PORTAL_NO_BG=1` 주기 작업 끔, `SE_PORTAL_NO_PDF=1` PDF 변환 끔), API 로 샘플을 넣은 뒤 Chromium 으로 모든 `.nav-item[data-page]`(`_navTo`)·사이트 상세 탭·프로젝트 상세 탭·공통 입력 창·보기 창을 열어 스크립트 오류·콘솔 오류·API 4xx/5xx·화면 안 켜짐을 잡는다.
- **새 화면·탭·창을 만들면 여기에도 넣는다.**
- 서버에서 직접 돌리려면 별도 venv(운영 venv 에 playwright 를 넣지 않음) + `libatomic`(설치됨).
