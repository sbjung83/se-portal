---
paths:
  - "routers/auth.py"
  - "secure_store.py"
  - "static/js/app/01-core.js"
---
# 로그인·계정·권한 (`routers/auth.py`)

> 아래 경로의 파일을 열면 자동으로 불러오는 기능별 상세. 이 기능을 바꾸면 같은 커밋에서 이 파일도 고친다.

- **세션:** 로그인하면 `SessionToken` 을 DB 에 두고 `session_id` httponly 쿠키(samesite=lax, HTTPS 요청이면 `Secure` — nginx 의 `X-Forwarded-Proto`). 마지막 사용 후 `SESSION_DAYS`(30일)에 만료, 쓰는 중이면 하루 한 번 연장. 만료·미로그인은 401 → 화면이 로그인으로 바뀜.
- **로그인 필수:** `/api/auth/*` 밖의 라우터는 `app.py` 에서 `dependencies=[Depends(require_login)]` 로 등록 — 로그인 + 주소의 `eng_id` 가 본인(아니면 403).
- **관리자:** `users.is_admin`(없으면 `init_db()` `_ensure_admin` 이 첫 가입 계정을 관리자로). `/api/auth/me`·로그인 응답에 `is_admin`. 관리자 API 는 `Depends(require_admin)`(`/api/dev/*`, 테스트 VM 설정, 라이선스 설명 고치기, 테스트서버 전체 기록). 화면은 `data-admin` 메뉴·페이지와 사이드바 '관리자' 그룹(`.nav-group[data-admin]` — 새 관리자 메뉴도 여기)을 `initApp()` 이 숨김. 다른 계정을 관리자로 = DB `UPDATE users SET is_admin=1`.
- **팀장:** 사이드바 '팀 관리' 묶음(`.nav-group[data-lead]` — 팀 주간보고서·팀 야간·휴일 지원·팀 지원이력, 새 팀장 메뉴도 여기), `require_lead`, 계정 관리에서 관리자가 지정.
- **재고 담당:** `users.is_inv`(마이그레이션 0029), 계정 관리 '재고 담당' 칸 → `POST /users/{id}/inv`(사용 중 계정만). 메뉴는 숨기지 않고 재고 API 가 고치기만 막음(`inventory.can_manage` — `features/inventory.md`).
- **가입:** `POST /api/auth/register` 는 아이디·비밀번호·이름 + 부서·직급·이메일 필수(`users.dept/position/email`, 부서·직급은 휴가원용 `leave_profiles` 에도). 가입 뒤 고치기는 '내 정보 수정'(`modal-profile`, `GET/PUT /api/auth/profile`, 아이디·이름은 못 바꿈).
- **가입 승인:** 새 계정은 `approved = False` 라 로그인 403. 관리자가 계정 관리(`page-users`, `GET /api/auth/users`, `POST /users/{id}/approve|suspend`, `DELETE /users/{id}`)에서 승인. 상태 = `approved` + `approved_at`: 승인 대기(False, 빈 값) / 사용 중(True) / 사용 중지(False, 값 있음 — 세션 끊김, 데이터 유지). 삭제는 승인 대기만. 계정이 하나도 없을 때 첫 가입자는 바로 승인 + 관리자.
- **비밀번호:** PBKDF2-SHA256(`hash_pw`/`verify_pw`), 예전 SHA-256 저장분은 로그인 성공 때 바꿈. 최소 8자. 5회 연속 실패 = 5분 잠금(메모리, 재시작하면 풀림) — 잠금 단위는 (아이디, 접속 IP = nginx `X-Real-IP`)(아이디만이면 남이 5번 틀려 본인을 계속 막을 수 있었음). 변경 `POST /api/auth/password` 는 다른 세션을 모두 끊음.
- **접속 비밀번호 암호화:** 사이트 접속 정보 `Access.password` 등은 `secure_store.encrypt/decrypt`(Fernet), 저장값은 `enc:v1:` 로 시작, 키는 `data/secret.key`(appuser 600, git 제외). `init_db()` 가 평문 저장분을 암호화.
