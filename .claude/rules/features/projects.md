---
paths:
  - "routers/projects.py"
  - "routers/sanconfig.py"
  - "static/js/app/11-projects.js"
  - "static/js/app/19-project-detail.js"
  - "static/js/app/20-san.js"
  - "tests/test_projects.py"
---
# 프로젝트 관리 (장비·SAN 설정·작업 기록·제출자료)

> 아래 경로의 파일을 열면 자동으로 불러오는 기능별 상세. 이 기능을 바꾸면 같은 커밋에서 이 파일도 고친다.

- **프로젝트 관리** (`page-projects`) = `routers/projects.py` (`/api/engineers/{eng_id}/projects`). `projects` 에 나중에 붙인 열(`_ensure_column`): `site_id`(사이트 연결 — 고르면 `customer`=사이트 이름, 비면 고객사 직접 입력)·`kind`(구축/증설/이전/교체/구매/기타)·`delivery_date`·`accept_date`(검수 예정)·`pm`·`sales`·`cust_contact`·`cust_phone`·`req_docs`(내야 할 산출물 = 제출자료 구분, 쉼표로 이어 씀, 기본 '완료보고서,검수확인서'). 목록 응답은 `_proj_dict`(site_name·next_task·docs{required,done}·device_count·device_unreg·log_count 포함), 목록을 읽을 때 `_match_sites`가 사이트 없는 예전 프로젝트를 고객사=사이트 이름(띄어쓰기 무시)으로 자동 연결. 템플릿 storage/server/virt/migration(`TEMPLATES`·`_add_template_tasks`: 시작일부터 한 주에 하나, 이름 앞 `_month_week` '12월 1주차' — 그 달 첫 월요일이 1주차, 시작일이 날짜 형식이 아니면 400(예전에는 조용히 템플릿만 빠짐), 처음부터 '완료'로 등록하면 태스크도 완료). 테스트 `tests/test_projects.py`.
  - 장비 유형(Device·ProjectDevice `dev_type`): 서버/스토리지/SAN Switch/네트워크/기타 — 화면 `DEV_TYPES`(탭·정렬 순서)·`index.html` 의 `d-type`/`ed-type`/`pd-type` 선택지·`projects.py` `DEV_TYPES` 를 함께 고친다(서버 검증은 없음).
  - 장비(`devices`) `firmware` 열(`_ensure_column`, 자유 입력 문자열) — 장비 추가·수정 창 `d-fw`/`ed-fw`, 목록 '펌웨어' 칸, 장비 검색·이력 창 정보 줄에 포함. 프로젝트 장비(`project_devices`)에는 없음.
  - **SAN 설정**(`routers/sanconfig.py`, `/api/engineers/{eng_id}/sites/{site_id}/devices/{dev}/configs`, `GET .../sites/{site_id}/san/search?q=`): `device_configs`(장비당 버전 여러 개, `content`=secure_store 암호화 원문, `summary` JSON, Device 삭제 시 함께 삭제). `parse()`가 Brocade configupload([Zoning] `cfg.`/`zone.`/`alias.`/`enable:`)·cfgshow 출력·Cisco MDS running-config(device-alias/fcalias/zone/zoneset … vsan, zoneset activate)를 같은 모양(zones/aliases/active)으로 정리.
    텍스트만 받음(NUL 이 있으면 거부, 5MB). `GET …/{id}/diff?base=` = 존·별칭·활성 cfg 변경 + 줄 비교. `GET …/{id}/restore[?txt=1]` = 복구 매뉴얼(`restore_plan`: 활성 cfg/zoneset 에 든 존 + 그 존이 쓰는 별칭만, Brocade `_restore_brocade` alicreate→zonecreate→cfgcreate+cfgadd(20개씩)→cfgsave→cfgenable — **확인 질문을 하는 cfgsave/cfgenable/cfgdisable/cfgclear 바로 다음 줄에 `y`**(여러 줄 붙여넣기 시 다음 명령이 답으로 먹혀 취소되는 것 방지), 경고: Defined↔Effective 차이(`_brocade_effective`), 포트 존 Domain ID, 정의 없는 별칭, 피어 존, 이름 글자 / Cisco `_restore_cisco`(`_cisco_raw`: member 원문 그대로 — init/target 속성 유지, Active/Full Zone Database 두 번 나오면 뒤의 것) device-alias(commit)·fcalias→zone→zoneset→activate(+enhanced 면 zone commit)→copy run start, 활성 정보가 없으면 전체 cfg·활성화 생략+warnings, '작업 전 확인' pre 블록(cfgclear 등)은 optional — 텍스트 파일에서는 주석, 화면 [전체 복사]에서 제외).
    화면 SAN 창 '복구 매뉴얼' 탭 `drawSanRestore`/`sanCopyStep`.
    - **바꾸면 역검증**: 생성 명령을 다시 읽어 원래 활성 cfg·존·멤버·별칭과 대조(실제 설정 + 특수 사례). 장비 목록에 `config_count`/`config_date`. 화면 `openSanConfig`(`modal-san`), 장비 추가·수정 창의 `#d-san-row`/`#ed-san-row`(`devTypeChanged`, 저장 후 `_sanSend`).
  - 장비 `project_devices`(`/{id}/devices`, `device_id`=연결된 사이트 Device): `POST /{id}/devices/register` = 미등록 장비를 사이트 장비로(같은 S/N(띄어쓰기·대소문자 무시) → 없으면 같은 이름이 **하나뿐이고 S/N 이 서로 다르지 않을 때만** 연결 — 이번에 새로 만든 장비는 이름 후보에서 빼서 같은 이름·S/N 없는 두 줄은 두 대(12-25 리뷰) — 교체 프로젝트에서 같은 이름의 옛 서버(다른 S/N)에 붙던 것을 막음, 사이트 엑셀 올리기와 같은 규칙; 아니면 Device 새로 만들고 memo 에 `[프로젝트] 이름`). 연결은 그 사이트 장비만 — 프로젝트 사이트를 바꾸면 `_unlink_other_site` 가 다른 사이트 장비 연결을 끊는다(미등록으로 돌아가 새 사이트에 등록 가능, 남기면 이력 버튼이 404). 사이트·장비를 지우면 `sites.delete_site`·`delete_device` 가 연결을 끊는다. 프로젝트에서 빼도 사이트 장비는 남는다. 장비 이력(`sites.device_history`)에 kinds `['프로젝트']`·`open_project` 줄.
  - 진척 `progress` = 완료 태스크 비율. `PATCH /{id}` 로 상태가 '완료'로 **바뀌는** 순간 `finish_tasks` 가 남은 태스크를 모두 완료로(이미 완료였던 것을 다시 저장할 때는 그대로).
  - 작업 기록 `project_logs`(`/{id}/logs`, kind 회의/협의/이슈/결정/작업/메모). (같은 사이트·기간의 점검·기술지원·장애처리를 자동으로 보여 주는 것은 프로젝트와 관계없는 건까지 보여 넣지 않는다 — 사용자 결정)
  - **상세 탭 공통 형식**(새 탭도 따를 것): 위 줄 `.pj-tbar`(왼쪽 `.pj-tbar-t` 요약 글자 · 오른쪽 버튼, 추가 = `btn-primary`) + `.cl-panel.pj-panel` 표 하나(일정 탭은 같은 틀의 간트 `.pj-gantt`), 줄 클릭 = 수정 창, 관리 칸 `_pjActs`([수정][삭제]), 빈 목록 `_pjEmpty`. 작업 기록 `modal-pj-log`(`openPjLog`/`savePjLog`), 제출자료 `modal-pj-file`(`openPjFile`/`savePjFile`, 첨부·구분/메모 수정 겸용, 탭에 끌어다 놓으면 그 파일로 창을 연다).
  - 화면: 등록 창 `modal-add-project`(`.pjf` 구역), 상세 창 탭 overview/tasks/devices/logs/files(`pjSwitchTab`, `drawPjOverview` = 테두리 표 `.pjo-tbl` 하나(칸 이름|값|칸 이름|값, 개요·범위는 마지막 줄 colspan, 시작일 외 날짜만 D-day, 별도 버튼 없음 — 수정은 '프로젝트 수정'), `loadPjDevs`/`drawPjDevs`, `loadPjLogs`/`drawPjLogs`), 장비 창 `modal-pj-dev`. 목록 요약 카드 6개(이번 달 마감 `_pjMonthDue`, 산출물 미제출 `_pjDocsDue` = 다 안 냈고 완료·지연·태스크 100% 중 하나). `openDeviceHistory(devId, siteId)` — siteId 생략 시 `currentSiteId`.
