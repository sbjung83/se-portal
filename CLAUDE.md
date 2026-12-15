# CLAUDE.md
Always respond and explain everything in Korean, including visible thinking, progress notes between tool calls, Bash command descriptions and code comments. (대답·설명뿐 아니라 화면에 보이는 생각 과정, 도구 사이 안내, 명령 설명, 코드 주석까지 모두 한국어로 할 것)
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

- 주기 작업(app.py `_calendar_loop` 등)은 모두 `_bg(이름, 함수)` 로 돌린다: 실패하면 `journalctl -u se-portal` 에 '주기 작업 실패 [이름]' + traceback(같은 오류는 처음 한 번), 다시 되면 '회복'. 새 주기 작업도 `_bg` 로.
- 최초 설치: `cd /opt/se-portal && sudo bash install.sh` (python3.11, nginx, venv, SELinux 설정)
- nginx(80→443 넘김, 443 HTTPS·자체 서명 인증서 `/etc/pki/nginx/se-portal.crt`) → uvicorn(127.0.0.1:8000, 외부 직접 접속 불가). 업로드 한도 50MB (`se-portal.nginx.conf`, 운영 사본 `/etc/nginx/conf.d/se-portal.conf` — SSH 파일 주고받기 `location /api/remote/ft/` 만 20GB·`proxy_request_buffering off`). `/docs`·`/openapi.json` 은 꺼져 있음.
- **테스트**: `venv/bin/python -m pytest -q` (`pytest.ini` → `tests/`, pytest·pip-audit 는 `requirements-dev.txt`; 패키지 취약점은 `venv/bin/pip-audit`, 2026-12-06 에 FastAPI 0.111→0.165·Starlette 0.37→1.10 으로 올림 — 올릴 때는 API 스냅샷으로 옛/새 venv 응답 비교). `tests/conftest.py` 가 어떤 라우터보다 먼저 `database.engine`/`SessionLocal` 을 메모리 SQLite 로 바꿔 끼우고 테스트마다 빈 DB(fixture `db`·`eng`·`make_site`)를 만든다 — **운영 DB 를 여는 테스트를 쓰지 말 것.** 파일: `test_weekly.py`(주간보고서 집계·여러 날·주 넘김·지원요약), `test_gcal.py`(제목·태그 해석, iCal 종료일, `sync_engineer(events=…)` 로 가져오기·연결·종료일 갱신), `test_textfit.py`(엑셀 줄 나눔 글자 보존), `test_rules.py`(지원 만료·EOS·점검 누락·체크리스트 주기·웹훅·멘션·접속 제한·비밀번호·파트·SAN 복구), 그 밖에 기능별 `test_claude_bridge`(슬랙 /claude 명령 해석·허용 사용자·승인·도구 목록)·`test_code_review`(정기 리뷰 할 일 고르기·영역 순서·한도 판단·읽기 전용 도구)·`test_lab`(접속 가능 표시·SFTP 파일 주고받기 — asyncssh 서버를 띄움)·`test_entry_devices`·`test_issuedocs`·`test_plan_doc`(세부 작업계획 문서 첨부 — 작성 방식·MOP 문서 나누기·To Do·엑셀)·`test_racks`·`test_bg`(app.py 주기 작업 `_bg` — 실패 로그 한 번·회복)·`test_vulns`·`test_carlog`·`test_expenses`·`test_testvm`·`test_testvm_aix`·`test_technotes`(고정·수정일·작업 → 노트 초안·분류 어림)·`test_todos`(대시보드 To Do 자동 항목·해당 없음·개인 할 일)·`test_personal`(개인 일정 — 주간보고서 제외·여러 날)·`test_dashboard_week`(시간표 여러 날 일정)·`test_checkscan`(점검표 스캔 이름 해석·수동 수집·NAS 목록·같은 달 조각 하나로 합치기·이름 충돌 — 가짜 공유 폴더·NAS), 구조 검사 `test_migrations`(마이그레이션 갈래·모델 일치)·`test_frontend_names`(화면 JS 최상위 이름 겹침). **업무 규칙을 바꾸면 같은 커밋에서 테스트도 고치고, 반영 전에 모두 통과시킨다.** **자동 검사**(Claude 사용 안 함): ① 커밋 전 hook `tools/git-hooks/pre-commit`(`git config core.hooksPath tools/git-hooks` — 저장소를 새로 받으면 다시 켤 것): `.py`·requirements·pytest.ini 가 바뀐 커밋만 pytest, 실패하면 커밋 거부(`--no-verify` 로 건너뜀) ② GitHub Actions `.github/workflows/ci.yml`: push 마다 + 매주 월 09시(KST) pytest + pip-audit(Python 3.11, 운영 데이터 없이 통과해야 함 — 테스트에 `data/` 의 git 제외 파일을 쓰지 말 것), 실패 시 GitHub 메일. ③ **화면 점검** `tests_ui/test_screens.py`(CI 의 `ui` 작업만, hook·기본 pytest 에는 안 들어감 — `requirements-ui.txt` playwright): git 파일만 임시 폴더로 복사해 빈 DB 로 서버를 띄우고(`SE_PORTAL_NO_BG=1` = app.py 주기 작업 끔) API 로 샘플(사이트·장비·점검+장애·기술지원·이슈·체크리스트·프로젝트·기술 노트)을 넣은 뒤, Chromium 으로 모든 `.nav-item[data-page]`(`_navTo`)·사이트 상세 8탭·프로젝트 상세 5탭·공통 입력 창(이슈 문서 탭·세부 작업계획 문서 첨부·보기 창·작업 이슈 화면 포함)·장비 이력 창을 열어 스크립트 오류·콘솔 오류·API 4xx/5xx·화면 안 켜짐을 잡는다. **새 화면·탭·창을 만들면 여기에도 추가.** 서버에서 직접 돌리려면 별도 venv(운영 venv 에 넣지 않음) + `libatomic`(설치됨). 루트의 `test_*.py` 는 예전 단발 스크립트(수집 안 됨).
- **API 스냅샷**(`tools/api_snapshot.py`, 큰 구조 변경 전후 비교): `freeze <DB>` → `prepare <커밋|WORKTREE> <실행 폴더> <DB>` → `run`(화면 GET 전부) / `scenario`(공통 입력 창·완료 체크·날짜 이동·삭제·구글 동기화 쓰기 45단계 후 스냅샷) → `diff <A> <B> [steps.json]`. 코드·data 사본 안에서만 돌고(서버·백그라운드 루프 없음, 외부 연결 차단) 실행 폴더는 한 번만 쓴다. 결과는 실데이터라 저장소 밖 `/root/se-portal-snap/`(기준: `frozen.db`, `base-bb56d4d/`, `scenario-bb56d4d/`).

## 디렉토리 구조

```
app.py               FastAPI 진입점: 라우터 등록, /static 마운트, "/" → templates/index.html
database.py          SQLAlchemy 엔진/세션(get_db), 전체 ORM 모델, init_db()
routers/<도메인>.py   도메인별 APIRouter (auth, dashboard, sites, sanconfig, racks, contracts, projects, logs,
                     schedules, issues, site_checklist, technotes, development, incidents, reports, team, gcal, entries,
                     issuedocs, lab, remote, testvm, leaves, carlog, carrepair, expenses, notify, eos, licenses, vulns, todos, personal, checkscan)
slackbot.py          테스트 VM 슬랙 봇 (Socket Mode)
testvm_aix.py        AIX 테스트 VM 규칙·단계 (PowerVC)
vmplat/              가상화 플랫폼 호출만 (proxmox.py, powervc.py, aixssh.py — 포털 규칙 없음)
doc_fill.py          워드 양식 글자 채우기 (휴가원)
docpdf.py            워드 → 보기용 PDF (LibreOffice `libreoffice-writer`, issuedocs 가 씀 — 테스트는 conftest 가 끔, 화면 점검은 SE_PORTAL_NO_PDF=1)
support.py           장비의 지금 지원(워런티·백계약·자체 유지보수) 계산·만료 판단 (sites·dashboard·notify·contracts 가 씀)
license_guide.py     라이선스 정책 설명 기본 내용(분류·항목·근거 주소, routers/licenses.py 가 씀)
vuln_ko.py           보안 권고 영어 글(VMSA 제목·CISA KEV) → 한국어 제목·설명 (규칙 기반, routers/vulns.py 가 씀)
eos_match.py         장비 OS 칸(자유 입력) → OS별 EOS 현황 제품·버전 맞추기 (sites·dashboard·notify 가 씀)
templates/index.html SPA 전체 마크업 (모든 page-* 섹션과 modal-* 오버레이)
static/js/app/       프론트 로직 (바닐라 JS, 프레임워크 없음) — 화면별 파일 `NN-이름.js`, 번호 순서대로 불러옴(아래 '프론트엔드')
static/css/style.css 공통 스타일
migrations/versions/ Alembic 마이그레이션 (NNNN_설명.py)
tests/               pytest (conftest 가 메모리 SQLite), tests_ui/ 화면 점검(playwright)
tools/               api_snapshot.py, git-hooks/pre-commit
docs/features/       기능별 상세 문서 (아래 '기능별 상세 문서')
data/portal.db       SQLite DB (git 제외)
data/secret.key      접속 비밀번호 암호화 키 (git 제외, 분실 시 복구 불가)
secure_store.py      암호화 도구 (Fernet)
data/portal-development.json  개발 체크리스트 (JSON 파일 저장소, git 추적)
data/report_templates/weekly_report.xlsx  주간보고서 엑셀 양식 (사용자 제공, routers/reports.py가 채움)
uploads/             업로드 파일 (git 제외): 사이트 점검 보고서 `<eng_id>/<site_id>/`, 프로젝트 제출자료 `<eng_id>/projects/<project_id>/`
```

## 기능별 상세 문서 (`docs/features/`)

화면·API·표·사용자 결정 같은 기능별 상세는 아래 파일에 있다. **그 기능을 고치기 전에 해당 파일을 먼저 읽는다.** 아래 목록에서 화면 id·라우터·JS 파일 이름으로 찾는다.

| 파일 | 내용 (화면 id · 라우터 · 화면 JS) |
|---|---|
| `service.md` | 점검·지원·장애 메뉴 하나 + 화면 위 탭 `.svc-tabs` · 기술지원 `page-work-plan`(workplans) · 공통 입력 창 `modal-add-workplan`(entries, `06-entry.js`) · 장애처리 `page-incidents`(incidents, 보고서 엑셀·사용 파트) · 서비스 지원 이력 `page-service-history` · 세 목록 공통 형식 `_svc*` · 장비별 이력 `entry_devices` |
| `issuedocs.md` | 작업 이슈 `page-work-issues` · 이슈 문서(issuedocs, `entry_files`, `27-issuedocs.js`) |
| `weekly.md` | 주간보고서 `page-weekly-report`(reports — 엑셀 칸·줄 나눔·여러 날 일정·비고·확정사항) · 팀 주간보고서 `page-team-report`(team, 제출·취합) |
| `gcal.md` | 캘린더 가져오기 `page-gcal`(gcal — 제목 규칙·동행 점검·장애·내용 확인·알림) |
| `lab.md` | 사내 테스트서버 `page-lab`(lab) · 원격 접속(remote, `remote.html`, SSH/RDP·guacd·감시·접속 대상 제한) |
| `testvm.md` | 테스트 VM(testvm, `vmplat/proxmox.py`, `slackbot.py`, `26-testvm.js`) · 클러스터 세트·공유 디스크 · AIX VM(`testvm_aix.py`, `vmplat/powervc.py`, `28-aixvm.js`) |
| `approval-docs.md` | 결재 문서 `page-docs`(leaves·carlog·carrepair·expenses, 양식 `data/doc_templates/`, `ymPick`) |
| `sites.md` | 사이트 관리 `page-sites`(sites — 계약·보관·엑셀·파일) · 점검표 보관(checkscan, `29-checkscan.js` — 복합기 공유 폴더 → NAS 만, 월간 병합) · 지원 계약(contracts, `support.py`) · 랙 실장도·전산실 배치도·A4 출력·위치 찾기(racks, `22-racks.js`) |
| `policy.md` | OS별 EOS `page-eos`(eos) · 장비 OS ↔ EOS(`eos_match.py`) · 보안 권고 `page-vulns`(vulns, `vuln_ko.py`) · 라이선스 정책 `page-license`(licenses) |
| `projects.md` | 프로젝트 관리 `page-projects`(projects — 장비·작업 기록·제출자료·상세 탭 형식) · SAN 설정(sanconfig, 복구 매뉴얼) |
| `claude-bridge.md` | 슬랙 `/claude` → 이 서버에서 Claude Code (`tools/claude_bridge.py`, root 서비스 `se-portal-claude`, 포털과 별개) · 정기 코드 리뷰(`tools/code_review.py`, 타이머 `se-portal-review.timer`) |
| `technotes.md` | 기술 노트 `page-technotes`(technotes 앞부분, `12-technotes.js` — 고정·수정일·정렬·양식, 작업 기록 → 노트 초안 `technote-draft`·`entry_id`) |
| `dashboard.md` | 대시보드 `page-dashboard`(dashboard, `_todo`, To Do = todos, 개인 일정 = personal) · 사이트 체크리스트 `page-checklist` · 아침 알림(notify) · 포털 기획서 `page-portal-plan` · 폐지된 메뉴(`/logs`) |

새 기능은 가까운 파일에 넣거나 새 파일을 만들고 이 표에 한 줄 더한다.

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
  - WorkPlan(기술지원).status: 예정/완료 (점검 일정과 같음, 예전 4단계는 `init_db()`가 자동 변환), support_type: 기술지원/납품/유선원격/이전/실사/기타 — 여러 개면 쉼표로 이어 씀 (목록은 `entries`·`technotes`·`gcal` 의 `SUPPORT_TYPES`, 화면 `WP_TYPES`·`GC_SUPPORT`, `index.html` 체크박스를 함께)
  - Incident(장애처리).severity: 긴급/높음/보통/낮음, status: 접수/처리중/완료
  - 개발 체크리스트 status: 예정/진행중/완료
  - SiteChecklist.category: 일반/월간/분기 — 월간·분기는 `done_period`("YYYY-MM"/"YYYY-Qn")가 현재 주기와 같을 때만 완료로 응답(주기 바뀌면 자동 초기화, `routers/site_checklist.py` `period_info`)
- **사용자 메시지/에러 detail은 한국어.**
- **점검·기술지원·장애 저장 구조** (2026-12-06 마이그레이션 0004, 로드맵 6): 세 표(schedules·workplans(연동 레코드 포함)·incidents)를 **`entries` 한 표**로 합쳤다(`database.Entry`, 입력 1건 = 1줄 — 날짜·상태·제목·사이트가 한 곳이라 예전 `sync_linked_plan`·`_sync_linked_plans` 같은 맞추기 코드가 없다).
  - 칸: `is_check`(점검)·`sched_type`·`support`(지원 구분 쉼표)·`has_plan`(작업자·세부 작업계획 = 예전 WorkPlan 레코드)·`memo`(점검 메모/작업 목적)·작업자·MOP 칸 / 장애 `inc_id`(있으면 장애 보고서가 붙음)·`inc_title`·`inc_status`·`occurred_at`·`inc_worker`·`parts` 등. 사이트는 `site_id`, 사이트가 아닌 고객사는 `customer`(이름이 사이트와 같으면 저장할 때 `set_site_name` 이 사이트로 연결). **동행 점검**(마이그레이션 0007 `entries.lead` = 주 담당 이름): 다른 엔지니어 사이트 점검에 함께 간 것 — `is_check` + `site_id` 없음 + `customer` = 그 사이트 이름 + `lead`. 점검의 사이트 이름은 `Schedule.place`(`site_label`, 동행이면 customer)로 읽는다(주간보고서·알림·운행 일지·기술지원 목록·입력 창). 사이트 점검 현황·`check_missing` 은 `site_id` 로만 세므로 동행 건은 주 담당 쪽에만 잡힌다. 입력 창: 점검 + '직접 입력'이면 `#wp-lead-row`(`_entryLeadShow`), `EntryIn.lead` 필수(내 사이트 이름이면 내 점검으로 연결되고 lead 비움). 화면 배지 `_leadBadge`(구분 칸). **퍼콜**(마이그레이션 0008 `entries.percall`, 건당 유상 — 구분과 별개 표시): 점검이 사이트 없이 고객사 이름만으로 저장되는 세 번째 경우(내 사이트 / 동행·대신(lead) / 퍼콜). 응답 `percall`, 배지 `_pcBadge`(b-amber), 서비스 지원 이력 '퍼콜' 탭(`_svhTab='percall'`). 캘린더: 태그에 '퍼콜'(`PERCALL_WORDS`, `classify` 는 떼고 봄, `is_percall`)이면 표시, 퍼콜 점검은 사이트를 못 찾아도 고객사 이름으로 등록, 확인 대기 등록 `RegisterIn.percall`(화면 사이트 칸 '__percall__'). **동행/대신** = `database.lead_kind`(lead 가 작업자 칸에 있으면 '동행', 없으면 '대신', 응답 `lead_kind`). 대신 점검은 담당자 쪽 `sites._covered`(`database.covered_checks`: 다른 엔지니어 Entry 중 site 없음·customer = 사이트 이름·lead = 담당자 이름, 띄어쓰기 무시)로 `check_missing` 을 채우고 `month_sched` 에 더함(`others` = ['이름 대신 M/D'], 화면 `_stMonth` 아래 줄) — 남의 데이터는 이 판단에만 쓰고 내용은 보여 주지 않음. 동행은 담당자 본인 점검이 있으므로 세지 않음. 장애처리만 한 건은 `id == inc_id`, 날짜·시간 = 발생 일시.
  - **코드는 예전 이름 그대로 '보기'로 읽고 쓴다**: `Schedule` / `WorkPlan` / `Incident` 는 Entry 를 감싼 보기 클래스(ORM 아님). `Schedule.query(db).filter(Schedule.sched_date.startswith(m))` — 클래스 속성은 SQL 식(`WorkPlan.work_date` = day+'T'+time, `WorkPlan.site`·`Incident.site` = 사이트 이름 서브쿼리, `Incident.id` = inc_id, `Incident.entry_id` = 붙은 입력 id), 객체 속성은 값(쓰면 Entry 칸에 반영). `db.query(Schedule)`·`Schedule(id=…)`·`db.add`·`db.delete` 는 쓰지 않는다 → 만들기 `new_schedule`/`add_plan`/`new_workplan`/`new_incident`, 지우기 `remove(db, 보기)`(일정·기술지원을 지우면 붙은 장애는 '장애처리만'으로 남고 id = 장애 id, 장애를 지우면 일정은 남음), 장애 붙이기·떼기 `attach_incident`/`detach_incident`(구글 캘린더), id 바꾸기 `rekey`, id 또는 장애 id 로 찾기 `entry_of`. 연결 장애 상태 규칙(완료 체크 ↔ 장애 완료)은 `incidents.sync_entry_status`.
  - 옛 표는 `zz_schedules_0004` 등으로 보관(`migrations/env.py` `LEGACY_TABLES`), 0004 downgrade 는 entries 에서 세 표를 다시 만든다. 큰 구조 변경 전후 비교는 `tools/api_snapshot.py`(위 '실행 / 운영'의 API 스냅샷).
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
  - **관리자:** `users.is_admin`(없으면 `init_db()`의 `_ensure_admin`이 가장 먼저 가입한 계정을 관리자로). `/api/auth/me`·로그인 응답에 `is_admin`. 관리자 전용 API는 `Depends(require_admin)`(`/api/dev/*` 개발 체크리스트·포털 기획서, 테스트 VM 설정, 라이선스 설명 고치기, 테스트서버 전체 기록), 화면은 `data-admin` 속성이 붙은 메뉴·페이지와 사이드바 '관리자' 그룹(`.nav-group[data-admin]`: 계정 관리·포털 기획서·개발 체크리스트 — 새 관리자 전용 메뉴도 여기에)을 `initApp()`이 숨긴다. 다른 계정을 관리자로 만들려면 DB에서 `UPDATE users SET is_admin=1`.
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
  - 파일: 01-core(도우미·창 규칙·로그인·계정·알림·메뉴 이동) / 02-dashboard / 03-checklist / 04-sites / 05-svc-common(MOP·서비스 지원 목록 공통·기술지원) / 06-entry(공통 입력 창) / 07-incidents / 08-svc-history / 09-weekly / 10-schedules / 11-projects / 12-technotes / 13-gcal / 14-admin(개발 체크리스트·포털 기획서) / 15-lab / 16-docs(결재 문서·`ymPick`) / 17-eos / 18-licenses / 19-project-detail(프로젝트 장비·작업 기록) / 20-san / 21-team-report / 22-racks(실장도·배치도·위치 찾기) / 23-contracts / 24-rack-print / 25-vulns / 26-testvm / 27-issuedocs(이슈 문서·작업 이슈) / 28-aixvm(AIX VM 만들기·설정) / 29-checkscan(사이트 점검표 탭·점검표 수집) / **99-boot(로그인 확인 → `initApp()`, 반드시 마지막)**.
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
  닫기 규칙(`01-core.js` 맨 위 `_ovIsForm`/`_ovTryClose`): `.form-actions` + 입력 칸이 있으면 **입력 창** → 바깥 클릭은 흔들기만(`.ov-shake`), 없으면 보기 창 → 바깥 클릭으로 닫음(누른 곳·뗀 곳 모두 바깥일 때만). Esc = 맨 위 창. 사용자가 손댄 칸 값이 바뀌었으면(`openModal` 때 초기화, 검색 칸 제외) 닫기 전에 확인. `closeModal()`(저장·취소 버튼)은 확인 없이 닫음 → **모달은 꼭 `openModal`로 연다.** 창 구조는 `.modal` 바로 아래 첫 줄 `.modal-head`, 맨 끝 `.form-actions` — 둘 다 sticky(위·아래 고정)이므로 이 순서를 지킬 것.
- 헬퍼: `$(id)`, `api.get/post/patch/del`, `toast(msg)`, `renderPagination(...)` (PAGE_SIZE=5).
- 로그인 상태는 전역 `ENG_ID`, `ENG_NAME`; API URL은 `` `/api/engineers/${ENG_ID}/...` `` 형태.
- 함수 네이밍: `renderXxx` (목록 렌더), `openAddXxx`/`openEditXxx` (모달), `saveXxx`, `deleteXxx`.
- **색은 `style.css` 맨 위 `:root` 변수로 쓴다** (팔레트 `--slate-*`/`--blue-*`/`--red-*` 등, 용도 `--page-bg`/`--card-bg`/`--text`/`--accent`/`--line*`, 사이드바 `--sb-*`). 새 스타일에 hex 를 직접 쓰지 말 것. 회색은 slate 계열만(누런 회색 `#d4d4d0` 등은 없앴음), 파랑은 `--accent`(#2563eb) 하나(`--brand` 도 같은 값). 남색은 `--navy`(#2f3d56, 사이드바와 같은 채도 낮은 회청색 — 표 강조 칸·대시보드 막대에 씀)/`--navy-50`. 대시보드 카드 제목 띠(`dc-*`, 사이트 상세 개요 카드도 같이 씀)는 일정·체크리스트·프로젝트 = 남색, 이슈 = `--red-600`, 워런티 = `--amber-600` 만 색을 둔다(새 카드도 기본 남색, 주의가 필요한 것만 색). 표 제목 줄(`th`)·박스 머리(`wr-box-head` 등)는 `--head-bg`(#e2e8f0, 바탕 `--page-bg` 보다 한 단계 진하게)·`--head-text` 하나로 통일(style.css 맨 아래 묶음 규칙) — 새 표도 이 변수를 쓴다. 상태 배지 색은 아직 개별 hex. **공통 부품**(2026-12-14, `style.css` 맨 아래 묶음): 글꼴 Pretendard(`static/vendor/pretendard`, OFL), 화면 위 숫자 칸은 요약 띠 하나(`.pj-summary`·`#dash-metrics` — 칸 사이 가는 선, 새 화면도 이것), 관리 칸 아이콘은 회색(마우스 올리면 수정 파랑·삭제 빨강)·한 줄(`.cl-act` nowrap), **구분(분류) 배지는 무채색 `b-gray`** — 색은 상태(위험 빨강·주의 주황·완료 초록·진행 파랑)에만(서비스 구분은 기술지원 파랑·장애 빨강·점검 회색·프로젝트 `b-navy`). 기술 노트 목록 태그는 4개 + '+N'(`_tnTagCell`). 점검·기술지원·장애처리 12개월 `.sm-months` 도 같은 한 줄 띠, 관리 칸 Excel(`.sm-xls`)도 회색(마우스 올리면 초록).
- 외부 라이브러리는 CDN(cdnjs): marked(마크다운), highlight.js. JS 변경 후 캐시 무효화는 `index.html` 의 `static/js/app/*.js?v=N` 을 모두 같은 번호로 올린다.

## 문서 갱신 규칙
- **기능을 추가·변경·삭제하면 같은 커밋에서 `README.md`도 고친다**: 1부(사용 안내)의 해당 메뉴 항목, 운영에 영향이 있으면 2부(설치·백업·문제 해결), 맨 아래 **변경 이력** 표 맨 위에 한 줄. 개발용 상세(API·테이블·규칙)는 **기능별은 `docs/features/<파일>.md`**, 여러 기능에 걸친 공통 규칙은 이 `CLAUDE.md`에 쓴다.
- README 는 GitHub 에 공개되므로 실명·내부 IP·계정·고객사 이름을 넣지 않는다.

## 주의 사항
- `patch*.py`, `split_frontend.py`, `update_tasks.py`, `query_db*.py` 는 과거 일회성 수정 스크립트(절대경로 하드코딩) — 재실행 금지.
- `*_bk` 파일은 백업본. 수정 대상 아님.
- `data/portal.db`, `data/secret.key`, `uploads/` 는 운영 데이터 — 삭제/덮어쓰기 금지.
- 파일 소유자는 `appuser`. root로 생성한 파일은 서비스가 쓰지 못할 수 있으니 권한 확인.
- 기본 브랜치: `master` (원격 `origin/master` 도 같음).
