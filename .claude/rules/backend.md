---
paths:
  - "**/*.py"
  - "migrations/**"
---
# 백엔드 규칙 (FastAPI · SQLAlchemy · SQLite)

## 라우터
- 라우터 1파일 = 1도메인(`routers/`). 새 라우터는 `app.py` 의 import 와 `app.include_router(..., dependencies=[Depends(require_login)])` 에 넣는다. 관리자 전용은 `Depends(require_admin)`. `routers/engineers.py` 는 등록되어 있지 않다.
- 엔지니어 소유 데이터는 `/api/engineers/{eng_id}/<리소스>` 아래. 조회·수정·삭제 쿼리마다 `engineer_id == eng_id` 필터(또는 `_get_valid_site` 로 소유 확인). 예외 `/api/auth/*`, `/api/dev/*`.
- 표준 예시 `routers/issues.py`: `APIRouter(prefix=..., tags=[...])`, `db: Session = Depends(get_db)`, 생성 `XxxIn`(필수+기본값)·수정 `XxxUpdate`(전부 Optional), PATCH 는 `data.dict(exclude_none=True)` 를 `setattr`, 응답은 `_xxx_dict(obj)` 로 dict(ORM 객체를 그대로 돌려주지 않음), 삭제·단순 처리 `{"ok": True}`, 없으면 `HTTPException(404)`.
- PK 는 `str(uuid.uuid4())`. 날짜는 대부분 `"YYYY-MM-DD"` 문자열(`created_at` 일부만 DateTime), 월 필터는 `startswith("YYYY-MM")`.
- 사용자 메시지·에러 detail 은 한국어.
- 엑셀: `openpyxl` + `StreamingResponse`, 파일명은 `urllib.parse.quote`. `openpyxl` 은 requirements.txt 가 아니라 `install.sh` 에서 설치.

## 상태·구분 값 (한국어 문자열 — 기존 값과 정확히 같게)
- Schedule.status 예정/완료, sched_type 월간/분기/특별 (서버에서 검증)
- Issue.severity 긴급/높음/보통/낮음, status 오픈/처리중/완료
- Project.status 진행 대기/진행 중/보류/완료, ProjectTask.status 대기/진행중/완료
- ProjectFile.category 완료보고서/검수확인서/구성도/회의록/기타
- WorkPlan.status 예정/완료. support_type 기술지원/납품/유선원격/이전/실사/기타(여러 개면 쉼표) — 목록이 `entries`·`technotes`·`gcal` 의 `SUPPORT_TYPES`, 화면 `WP_TYPES`·`GC_SUPPORT`, `index.html` 체크박스에 따로 있으니 함께 고친다.
- Incident.severity 긴급/높음/보통/낮음, status 접수/처리중/완료
- 개발 체크리스트 status 예정/진행중/완료
- SiteChecklist.category 일반/월간/분기 — 월간·분기는 `done_period`("YYYY-MM"/"YYYY-Qn")가 지금 주기와 같을 때만 완료로 응답(`site_checklist.period_info`)

## 점검·기술지원·장애 = `entries` 한 표
- 입력 1건 = `database.Entry` 1줄(점검 `is_check`, 지원 구분 `support`, 작업자·MOP `has_plan`, 장애 `inc_id`…). 칸·동행·퍼콜·대신 상세는 `.claude/rules/features/service.md`.
- `Schedule` / `WorkPlan` / `Incident` 는 Entry 를 감싼 **보기 클래스(ORM 아님)**: `Schedule.query(db).filter(Schedule.sched_date.startswith(m))` 처럼 쓴다. 클래스 속성은 SQL 식, 객체 속성은 값(쓰면 Entry 에 반영).
- `db.query(Schedule)`·`Schedule(id=…)`·`db.add`·`db.delete` 를 쓰지 않는다 → 만들기 `new_schedule`/`add_plan`/`new_workplan`/`new_incident`, 지우기 `remove(db, 보기)`, 장애 붙이기·떼기 `attach_incident`/`detach_incident`, id 바꾸기 `rekey`, id·장애 id 로 찾기 `entry_of`. 완료 ↔ 장애 상태 맞추기는 `incidents.sync_entry_status`.
- 옛 표는 `zz_schedules_0004` 등으로 보관(`migrations/env.py` `LEGACY_TABLES`). 큰 구조 변경 전후 비교는 `tools/api_snapshot.py`(사용법은 파일 머리말, 결과는 실데이터라 저장소 밖 `/root/se-portal-snap/` — 기준: `frozen.db`, `base-bb56d4d/`, `scenario-bb56d4d/`).

## 모델·마이그레이션
- 모델은 모두 `database.py`. 스키마 변경은 Alembic(`migrations/versions/NNNN_설명.py`, `revision = "NNNN"` 로 번호를 이어 씀):
  1. 모델을 고친다. 2. `venv/bin/alembic revision -m "설명"` → `upgrade()`/`downgrade()` 작성 — SQLite 라 열 추가·변경은 `with op.batch_alter_table("표") as b:`, 새 표는 `op.create_table` 앞에 `if not inspect(bind).has_table(...)`(create_all 이 먼저 만들 수 있음). `--autogenerate` 초안은 운영 DB 를 읽기만 하니 꼭 검토. 3. pytest(`test_migrations` 가 갈래 하나·적용·모델 일치 확인). 4. 재시작하면 `init_db()` → `_migrate()` 가 head 까지 적용.
- `_ensure_column` 은 옛 기록이다 — 새로 쓰지 않는다. 모델에 없는 옛 표 `rack_models`·`doc_templates` 는 `LEGACY_TABLES` 로 무시(지우지 않음).
- Site 아래 자식 모델은 `Site` 에 `relationship(..., cascade="all, delete")`.

## 주기 작업 (`app.py`)
- 루프는 모두 `await _bg("이름", 함수, ...)` 로 돌린다: 실패하면 `journalctl -u se-portal` 에 '주기 작업 실패 [이름]' + traceback(같은 오류는 처음 한 번), 다시 되면 '회복'. `try/except: pass` 로 감싸지 않는다.
- `SE_PORTAL_NO_BG=1` 이면 주기 작업을 켜지 않는다(화면 점검이 씀).
