---
paths:
  - "routers/inventory.py"
  - "static/js/app/32-inventory.js"
  - "tests/test_inventory.py"
  - "migrations/versions/0029_inventory.py"
---
# 재고 관리 (`page-inventory`)

> 아래 경로의 파일을 열면 자동으로 불러오는 기능별 상세. 이 기능을 바꾸면 같은 커밋에서 이 파일도 고친다.

라우터 `routers/inventory.py`(`/api/inventory`, **팀 공용** — `eng_id` 없는 주소, `app.py` 에 `_LOGIN` 으로 등록), 화면 `static/js/app/32-inventory.js`, 창 `modal-inv-item`(품목 추가·수정) / `modal-inv-view`(품목 보기: 시리얼·이력·버튼) / `modal-inv-move`(입고·출고·반납·조정) / `modal-inv-unit`(시리얼 고치기) / `modal-inv-loc`(보관 위치). 테스트 `tests/test_inventory.py`, 화면 점검 `test_inventory_windows`. 마이그레이션 0029.

## 사용자 결정 (2026-12-25)
- 재고는 **팀 공용**, 관리 **담당 엔지니어**가 있음(나중에 지정) → `users.is_inv`, 관리자가 계정 관리 '재고 담당' 칸으로 지정(`POST /api/auth/users/{id}/inv`). 지정 전에는 관리자만 고침.
- 관리 단위는 **수량 + 시리얼 둘 다**(품목마다 `track`), 출고는 **사이트·작업에 연결**, 처음부터 입출고 이력·최소 수량 알림·보관 위치·엑셀.

## 권한 (`can_manage` = 관리자 또는 `is_inv`)
- 누구나: 보기, **출고·반납** — 부품을 쓴 사람이 **자기** 사이트·그 사이트 장비·자기 작업에 연결(`_target` 이 본인 것만 받음 — 사이트가 엔지니어별이라 담당자가 대신 고를 수 없어서 이렇게 나눔). 사이트가 없으면 `to_text`(출고처·사유) 필수. 수량 품목 반납은 **나간 만큼만** — 담당·관리자는 품목 전체 `_outstanding`(출고 − 반납 이력), 그 밖의 사람은 **자기가 출고한 만큼만**(`_outstanding(it, engineer_id)` — 품목 전체로 세면 남이 꺼내 설치한 부품을 '반납'해 실물 없이 재고를 만들 수 있었음). 반납 때 보관 위치는 담당·관리자만 정함(그 밖의 사람은 원래 자리, 화면도 위치 칸을 숨김).
- 담당·관리자만(`_need_manage` 403): 품목 추가·수정·삭제, 입고, 수량 조정(`adjust`), 시리얼 고치기·상태(재고/불량/폐기, `PUT /units/{id}` — 출고는 출고로, 출고된 것은 반납으로만), 보관 위치. 화면 버튼도 `can_manage` 일 때만.

## 표
- `inv_items`: kind 장비/부품(`KINDS`), category(`CATEGORIES[kind]` — 구분에 맞는 것만), vendor·model(필수)·part_no·spec, track 수량/시리얼, `qty`(수량 품목 재고)·`location_id`(수량 품목 위치 하나), `min_qty`(0 = 안 봄).
- `inv_units`(시리얼 품목 한 대): serial_no(품목 안에서 겹치지 않음), status 재고/출고/불량/폐기, location_id, 출고면 site_name·device_name·out_at.
- `inv_moves`(이력): kind 입고/출고/반납/조정/상태 변경, `qty`(늘면 +, 줄면 −, 불량 반납·상태 변경은 재고 변화만큼), `stock_after`, 사이트·장비·작업은 **id 와 그때 이름을 같이** 남김(`site_name`·`device_name`(S/N 포함)·`entry_label` = `_entry_label` '날짜 [구분] 제목'), 담당자 이름, `at` = 초까지 — 정렬은 `_NEW`(at desc, 같은 초면 rowid desc).
- 재고 = 수량 품목 `qty`, 시리얼 품목 '재고' 상태 수(`_stock`). 부족 = `min_qty` 있고 재고 < min_qty(`_low`, `low_items`).
- 품목 삭제는 재고 0 일 때만. **이력·시리얼이 있으면 지우지 않고 보관(숨김)**(`inv_items.archived`, 마이그레이션 0030 — 지우면 cascade 로 장비 이력의 '재고 출고'가 사라지고, 소모성 부품은 반납이 없어 '나가 있는 수'로 막으면 영원히 못 지웠음), 이력이 없으면 진짜 삭제. 응답 `archived`. 보관 품목: 목록·요약·부족 To Do·엑셀 현황에서 빠짐, 입고·출고 거부(`_not_archived`), `POST /items/{id}/restore` 로 되살림(담당·관리자), 화면은 목록 위 [보관한 품목 n] 토글(`_invArch` — 표 제목 '보관한 품목', 이름 옆 '보관' 배지, 관리 칸 비움)·보기 창 [되살리기]. 0030 전에 만든 품목은 `archived` 가 NULL 이었으므로 마이그레이션이 0 으로 채우고, 코드도 SQL `archived != 1` 대신 파이썬 `not it.archived` 로 거른다(NULL 이 빠지지 않게). 재고·시리얼·이력 중 하나라도 있으면 관리 방식(track)을 못 바꿈. 출고 중 위치가 지워진 시리얼은 반납 때 위치를 비움. 위치 삭제는 둔 것(수량 품목·출고 아닌 시리얼)이 없을 때만.

## 다른 기능과 이어짐
- **장비 이력**(`sites.device_history`): `inventory.device_moves(device_id)` 줄을 '재고 출고'/'재고 반납'으로 넣음(`open_inventory` → 화면 `invOpenFrom` 이 재고 화면 + 품목 보기).
- **대시보드 To Do**(`todos.compute` 8-1): 재고 담당(없으면 관리자)에게 `go:inv_low` '재고 부족 n품목' → `dashTodoGo` 가 `_invPreset='low'` 로 부족만.
- 출고 대상 고르기 `GET /targets`(본인 사이트 보관 제외 / `site_id` 면 장비 + 최근 작업 60건).

## 화면
- 탭 재고 현황(`drawInvItems`·`drawInvRows`: 검색·구분·위치·부족만, 20줄씩) / 입출고 이력(`invLoadMoves`, 서버 검색 `GET /moves?q=&kind=&month=` 최근 500) / 보관 위치(`drawInvLocs`, 건수 누르면 그 위치 품목). 위 요약 띠 = 품목·장비 재고·부품 재고·최소 수량 부족(누르면 부족만)·이번 달 출고·보관 위치. 줄 클릭 = 품목 보기 창.
- **재고 0**(12-25 사용자 지적 — 회색으로 꺼진 출고 버튼이 고장처럼 보였음): 출고 버튼은 늘 눌리고, 재고가 없으면 `openInvMove` 가 창 대신 안내 toast(담당·관리자 '먼저 [입고]', 그 밖 '재고 담당에게 입고 요청'). 목록 재고 칸은 '재고 없음' 배지 하나(최소 수량이 있으면 빨강, '부족' 대신), 보기 창은 재고가 없으면 [입고]가 기본(파랑) 버튼.
- 엑셀 `GET /export` = 재고 현황·시리얼·입출고 이력 세 시트(`sites._xl_head`). 누구나 쓰는 메모·출고처가 들어가므로 `put` 이 제어 문자를 빼고(`sites.xl_safe` — 있으면 500) `=` 로 시작하는 글자를 계산식이 아닌 글자(`data_type='s'`)로 둠.
- 재고 0 안내 전에 `openInvMove` 가 품목을 다시 읽음(화면을 연 뒤 다른 사람이 입고했을 수 있음).
