# CLAUDE.md
Always respond and explain everything in Korean, including visible thinking, progress notes between tool calls, Bash command descriptions and code comments. (대답·설명뿐 아니라 화면에 보이는 생각 과정, 도구 사이 안내, 명령 설명, 코드 주석까지 모두 한국어로 할 것)

SE Portal — 서버 엔지니어 업무 관리 포털. FastAPI REST + SQLite + 바닐라 JS SPA(`templates/index.html` + `static/js/app/*.js`). Rocky Linux 9, systemd(User=appuser) + nginx.

## 명령
```bash
venv/bin/python -m pytest -q                 # 단위 테스트 (반영·커밋 전에 모두 통과)
venv/bin/pip-audit                           # 패키지 취약점
sudo systemctl restart se-portal             # 반영 (직후 몇 초 502)
journalctl -u se-portal -f                   # 로그 (주기 작업 실패도 여기)
venv/bin/python query_routes.py              # 라우트 목록
```
- 화면 점검 `tests_ui/`(playwright)는 운영 venv 가 아닌 별도 venv 로 돌린다.
- 커밋 전 hook `tools/git-hooks/pre-commit`(`.py`·requirements·pytest.ini 가 바뀐 커밋만 pytest, 실패하면 거부) — 저장소를 새로 받으면 `git config core.hooksPath tools/git-hooks`. GitHub Actions `.github/workflows/ci.yml` 이 push 마다·매주 월요일 pytest + pip-audit + 화면 점검.
- 큰 구조 변경 전후에는 `tools/api_snapshot.py` 로 API 응답을 비교한다(사용법은 파일 머리말).

## 운영
- nginx 443(자체 서명 인증서) → uvicorn 127.0.0.1:8000. 운영 nginx 설정은 `/etc/nginx/conf.d/se-portal.conf`(저장소 사본 `se-portal.nginx.conf`): 업로드 50MB, SSH 파일 주고받기 `/api/remote/ft/` 만 20GB. `/docs`·`/openapi.json` 은 꺼 둠.
- 처음 설치는 `sudo bash install.sh`. `openpyxl`·`libreoffice-writer`·한글 글꼴은 requirements.txt 가 아니라 여기서 설치한다.
- 백업은 서버 밖(PBS)에서 한다. `data/secret.key` 를 잃으면 암호화한 접속 비밀번호를 복구할 수 없으니 DB 를 옮길 때 키도 함께.

## 반드시 지킬 것
- `data/portal.db`, `data/secret.key`, `uploads/` 는 운영 데이터 — 지우거나 덮어쓰지 않는다.
- 파일 소유자는 `appuser`. root 로 만든 파일은 `chown appuser:appuser` (서비스가 못 씀).
- 업무 규칙을 바꾸면 같은 커밋에서 테스트도 고친다.
- `patch*.py`, `split_frontend.py`, `update_tasks.py`, `query_db*.py` 는 예전 일회성 스크립트 — 실행하지 않는다. `*_bk` 는 백업본 — 고치지 않는다.
- 작업 중 이슈(예상과 다른 동작, 실패, 원인을 따로 찾아야 했던 일, 우회한 일)가 생기면 작업을 마칠 때 `data/issue-notes/YYYY-MM-DD-<주제>.md` 에 자세히 정리한다(git 에 안 올라감 — 내부 IP·호스트 이름·명령 원문을 그대로 적어도 됨). 양식: 개요(무슨 작업 중·영향) → 이슈마다 증상(오류 원문)·확인한 것(명령과 결과)·원인·조치·결과 → 남은 일·다음에 주의할 것. 지어내지 않고 모르는 곳은 '확인 필요'. 보고할 때 파일 경로를 알린다(포털 '이슈 문서' 탭에 .md 그대로 올릴 수 있음).
- 코드를 고칠 때는 Read 로 열고 Edit 로 고친다. `.claude/rules/` 의 규칙은 Read·Write·Edit(또는 `cat`·`head` 로 파일 하나)를 쓸 때만 불러오므로, grep·`sed -n` 으로 읽고 스크립트로 고치면 그 파일의 규칙을 못 본다.

## 코드에서 헷갈리는 곳
- 점검·기술지원·장애처리는 `entries` 한 표다. `Schedule`·`WorkPlan`·`Incident` 는 ORM 이 아닌 보기 클래스라 `db.query(Schedule)` 를 쓰면 안 된다(`.claude/rules/backend.md`).
- URL·함수 이름에 예전 이름이 남아 있다: 기술지원 = `workplans`, 점검 화면 = `schedule-mgmt`, 사이드바 '점검·지원·장애' 하나 아래 네 화면이 탭으로 이어짐.
- `data/portal-development.json`(개발 체크리스트 저장소)과 `data/report_templates/`·`data/doc_templates/`(사용자가 준 엑셀·워드 양식)는 `data/` 안이지만 git 이 추적한다.
- `vmplat/` 은 가상화 플랫폼 호출만 하고 포털 규칙은 두지 않는다.

## 문서
- 규칙은 `.claude/rules/` 에 있고 경로(`paths`)에 맞는 파일을 열 때 불러온다: `backend.md`(모든 `.py`), `frontend.md`(`static/`·`templates/`), `tests.md`, 기능별 상세 `features/<기능>.md`(점검·기술지원·장애·공통 입력 창은 `service.md`).
- 여러 단계 절차는 `.claude/skills/` 의 스킬로 둔다(반영 `deploy`, 화면 캡처 `screenshot`, root 사본 배포 `root-copy`).
- 기능을 바꾸면 같은 커밋에서 그 기능 문서와 `README.md`(1부 사용 안내, 운영에 영향이 있으면 2부, 맨 아래 변경 이력 표 맨 위에 한 줄)를 고친다. 새 기능은 가까운 기능 문서에 넣거나 `paths` 를 붙인 새 파일을 만든다.
- README 는 GitHub 에 공개된다 — 실명·내부 IP·계정·고객사 이름을 넣지 않는다.
- 이 파일(CLAUDE.md)에는 어떤 작업에서든 필요한 것만 쓴다. 기능 하나의 사실은 기능 문서로, 코드를 읽으면 알 수 있는 것(파일 목록·함수 설명·값 목록)과 날짜가 붙은 변경 기록(git log·README 변경 이력이 맡음)은 어디에도 옮겨 적지 않는다.
