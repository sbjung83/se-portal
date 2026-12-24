---
paths:
  - "routers/eos.py"
  - "routers/vulns.py"
  - "routers/licenses.py"
  - "eos_match.py"
  - "vuln_ko.py"
  - "license_guide.py"
  - "static/js/app/17-eos.js"
  - "static/js/app/18-licenses.js"
  - "static/js/app/25-vulns.js"
  - "tests/test_vulns.py"
---
# 정책 및 보안 권고 (OS별 EOS·장비 OS ↔ EOS·보안 권고·라이선스 정책)

> 아래 경로의 파일을 열면 자동으로 불러오는 기능별 상세. 이 기능을 바꾸면 같은 커밋에서 이 파일도 고친다.

- **OS별 EOS 현황** (`page-eos`, 정책 및 보안 권고 그룹) = `routers/eos.py` (`/api/eos` — 엔지니어 공용 데이터라 `eng_id` 없음, 로그인만 필요).
  OS·버전별 일반 지원 종료(`eoas`)·지원 종료(`eol`)·연장 지원 종료(`eoes`)를 `eos_products`/`eos_releases`에 저장. 대상 제품은 모듈의 `PRODUCTS`(분류 Windows/Linux/Unix/가상화/IBM — IBM 탭은 PowerVM(VIOS)·HMC·PowerVC, AIX 는 Unix). 탭은 API 의 `categories` 순서대로 화면에 생긴다.
  자료: endoflife.date v1 API(대부분) / Microsoft 수명 주기 페이지 직접 파싱(Hyper-V Server, 종료 시각이 오전이면 전날) / IBM FLRT JSON(`FLRT`: HMC·PowerVM(VIOS) — 레벨을 릴리스(V R / x.y.z)로 묶어 출시일 = 가장 이른 ga, 지원 종료 = 가장 늦은 EoSPS, 'NA'=미발표) / IBM PowerVC Lifecycle Information 페이지 표 파싱(`_fetch_powervc`: 2.3.x 등 릴리스별 EoSPS→eoas, EOS→eol) / `MANUAL`(HP-UX — HPE 사이트를 서버에서 못 읽어 직접 입력, 자동 갱신 안 됨).
  `app.py`의 `_eos_loop`가 1시간마다 `refresh_due()`(마지막 성공 24시간 전 + 마지막 시도 1시간 전)를 보고 갱신. 실패한 제품은 이전 값 유지·`error` 표시. 날짜가 바뀌면 `changes`에 이전 값(화면 '변경' 30일), 새 버전은 `added_at`('신규').
  날짜 칸 값: "YYYY-MM-DD" / "Y"(종료, 날짜 모름) / "N"(미발표) / ""(해당 없음). '지금 갱신'(`POST /api/eos/refresh`)은 5분 간격 제한.
- **장비 OS ↔ EOS** (`eos_match.py`): `match_os(os, load_index(db))` 가 OS 글자에서 제품·버전을 찾아(ESXi `8.0`, AIX `7.2.5`·oslevel `7200-05-..`·`7.2-00-021614`(TL0), HMC `V10 R2`, Windows Server 연도, RHEL/Rocky 주버전, Ubuntu `22.04` 등) `eos_releases` 와 맞추고 상태(end/ext/soon/maint/ok, 화면 `eosStatus()`와 같은 기준)를 준다. 버전을 모르면 None. 표에 없는 옛 AIX TL 은 같은 릴리스의 더 높은 TL 이 모두 종료면 종료로 본다. `device_alert(dev, idx)` = 철수 장비 제외, end/ext/soon 만. 장비 dict 의 `eos`, 사이트 `eos_count`('확인할 것' OS n·요약 칸), overview `eos`, 대시보드 `eos_devices`(`#dash-eos-card`, `renderDashEos`가 사이트 1줄 + 제품·cycle 배지 `eos-chip`(장비 이름은 title), `.dash-body` 는 minmax(0,…) 로 칸 비율 고정, 이름은 `_eosName`). 프론트 배지 `_eosBadge`/`_eosTip`.
- **보안 권고** (`page-vulns`, 정책 및 보안 권고 그룹 맨 위, `25-vulns.js`) = `routers/vulns.py` (`/api/engineers/{eng_id}/vulns` — 목록 `vuln_advisories` 는 공용, 확인 상태 `vuln_checks` 는 엔지니어별, 마이그레이션 0005). 출처 `SOURCES`: vmware = Broadcom 보안 권고 목록 API(POST `getSecurityAdvisoryList`, segment VC, 50건, 심각도 CRITICAL/IMPORTANT→critical/high, `updated` 가 바뀌면 `revised_at`) / kisa = 보호나라 보안공지 RSS + 새 글만 본문(`div.content_html`, `parse_kisa_detail`)을 한 번 읽어 설명·CVE / kev = CISA KEV JSON 중 관심 제품·최근 `KEV_DAYS`(365)일만, 다른 출처 권고의 CVE 가 KEV 에 있으면 `exploited`(화면 '악용 중'). `app.py` `_vuln_loop` 1시간마다 `refresh_due`(마지막 시도 24시간) → `refresh_all`(출처별 실패해도 나머지 계속, `vuln_sources.error`), '지금 가져오기' `POST /refresh` 5분 간격.
  관심 제품 `PRODUCTS`(키·이름·권고 정규식·장비 규칙(os/model/name 칸, 정규식) 또는 None = 회사 단위 표시만), 정규식은 `re.I|re.A`(한글이 붙어도 `\b` 가 맞게). `product_tags(제목, 본문)`: **제목에서 먼저 찾고 관심 회사 글일 때만 본문으로 제품을 좁힌다**(본문만 보면 TeamViewer 'Windows·Linux 용' 같은 글이 잡힘). `device_matches` = 철수 장비·보관 사이트 제외, 버전 비교 없음. 상태 `STATUSES` 해당 없음/조치 필요/조치 완료, PUT `/{id}/check` status '' = 미확인으로(줄 삭제 — 메모도 지워지므로 화면 `saveVuln` 이 미확인 + 메모면 먼저 묻는다). `vulPopOpen`(To Do 의 '조치 필요'는 기간 제한이 없음)은 1년 안에서 못 찾으면 `days=3650` 으로 한 번 더 읽고, 그래도 없으면 안내(예전에는 1년 넘은 권고를 눌러도 창이 안 열림). `todo_counts` → 대시보드 `_todo` 'vuln_new'(최근 `TODO_DAYS` 30일·내 장비 해당·미확인)/'vuln_action'(조치 필요) → `dashTodoGo` `_vulPreset`, 아침 알림 `build_digest` 한 묶음. 화면: 출처 탭 / 상태 요약 칸(`wr-sum`) / 검색·범위(내 장비·관심 제품·모든 글)·기간 / `cl-table`, 줄 클릭 = `openVuln`(`modal-vuln`). '신규' = 처음 가져온 날 이후 들어온 3일 안의 미확인 글.
  **확인할 권고 `pending`**(최근 `TODO_DAYS`·내 장비 해당·미확인 → 권고별 사이트·장비, `todo_counts` 도 이것을 씀) → ① **아침 팝업** `GET /vulns/pending`(부를 때 `sync_issues` 도 함) → `25-vulns.js` `vulPopCheck`(`initApp` 1.5초 뒤 + 1분마다, `VUL_POP_HOUR` 9시 이후·localStorage `vulPopDay` 하루 한 번), `modal-vuln-pop`(줄 클릭 `vulPopOpen` → 기존 `openVuln` 창이 위에 열림, `saveVuln` 이 팝업 목록 다시 읽음, `vulPopGo` = 미확인 프리셋으로 화면 이동) ② **사이트 이슈 자동 등록** `sync_issues`(app.py `_vuln_loop` 매시간 `sync_issues_all` + 팝업 API): 권고×사이트마다 Issue 1건(`_issue_title` '[보안 권고] …', `_issue_body` 장비·내용·원문, 심각도 `ISSUE_SEV`·악용 중 = 긴급), 기록 표 `vuln_issues`(마이그레이션 0012, 이슈를 지워도 줄이 남아 다시 안 만듦, 새로 해당 장비가 생긴 사이트는 새로), `set_check` → `_issue_status`(`ISSUE_ST`: '' 오픈 / 조치 필요 처리중 / 조치 완료·해당 없음 완료).
  이슈 쪽에서 상태를 바꿔도 권고 확인 상태는 안 바뀜. 자동 이슈(`vuln_issues.issue_id`)는 대시보드 목록·To Do·사이트 '이슈' 배지·아침 알림 '미해결 이슈 n건'에서 빼고(사이트 목록은 '권고 n'), 주간보고서 특이사항 기본값은 '보안 권고 미조치 이슈 n건 (사이트 m곳)' 한 줄(`reports.build_weekly`).
  **영어 글은 한국어로 바꿔 저장**(`vuln_ko.py`, AI 번역 없음): 취약점 유형 사전 `TYPES`(긴 말부터 찾고 찾은 자리는 지움 — 새 유형이 '… — 취약점'으로만 나오면 여기에 추가), VMSA 제목 `vmware_title`('<제품> 업데이트 — <유형> 취약점'), KEV 제목 `kev_title`(이름에 유형이 없으면 설명에서)·설명 `kev_summary`(유형/공격 조건 `_COND`/공격 결과 `_EFFECT`/필요한 조치 `ACTIONS`/조치 기한), 원문(영어)은 설명 맨 아래 '원문 제목'·'원문 (영어)' 줄로 남겨 검색된다. 제품 이름은 영어 그대로. 가져올 때마다 제목·설명을 다시 만들므로 규칙을 고치면 다음 가져오기에 반영.
- **라이선스 정책** (`page-license`, 정책 및 보안 권고 그룹) = `routers/licenses.py` (`/api/licenses` — 공용 데이터, 로그인만). 기본 내용은 `license_guide.py`(`CATEGORIES`·`CAT_INTRO`·`ITEMS`: key/cat/name/vendor/summary/body(마크다운)/sources[(이름, 주소, watch)], `REVIEWED` 검토일). **가격은 넣지 않는다**(세는 방법·예시만).
  `sync_items`가 `lic_items`(관리자가 화면에서 고치면 `edited`, 기본 내용으로 덮어쓰지 않음 · `POST /items/{key}/reset` 으로 되돌림)·`lic_watch`(watch=True 근거 주소)에 맞춘다. `app.py` `_license_loop` 가 1시간마다 `check_due`(가장 오래된 확인이 24시간 지남) → `check_all`: HTML 은 스크립트·메뉴 등을 빼고 블록 단위 줄로 정리(`_page_text`, 추적 토큰 제거)해 sha256 비교, PDF 는 파일 비교. 바뀌면 `prev_text`·`changed_at`·`acked=False` → 화면 '변경 감지'·`GET /watch/{id}/diff`(없어진/새 줄)·`POST /watch/{id}/ack`(누구나). 읽기 실패는 `error` 만 남기고 이전 값 유지. 설명 글은 자동으로 고치지 않는다(AI 요약 안 씀 — 사용자 결정). 확인 안 한 변경은 아침 알림 '그 밖에'(`pending_changes`). '지금 확인' `POST /check` 5분 간격. 관리자 '설명 고치기' `PUT /items/{key}`(`require_admin`).
