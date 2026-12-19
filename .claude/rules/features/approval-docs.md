---
paths:
  - "routers/leaves.py"
  - "routers/carlog.py"
  - "routers/carrepair.py"
  - "routers/expenses.py"
  - "doc_fill.py"
  - "data/doc_templates/**"
  - "static/js/app/16-docs.js"
  - "tests/test_carlog.py"
  - "tests/test_expenses.py"
---
# 결재 문서 관리 (휴가원·차량 운행 일지·법인차량 점검 품의서·개인 경비)

> 아래 경로의 파일을 열면 자동으로 불러오는 기능별 상세. 이 기능을 바꾸면 같은 커밋에서 이 파일도 고친다.

- **결재 문서** (`page-docs`, 사이드바 맨 아래 묶음 이름 없는 한 줄 — 관리자 묶음 위) = 한 페이지에 문서 종류마다 탭 1개: 휴가원 / 차량 운행 일지 / 법인차량 점검 품의서 / 개인 경비. **문서 종류가 늘면 메뉴를 늘리지 말고 탭(`doc-tabs` 버튼 + `doc-pane-<키>` + `app.js`의 `DOC_TABS`)을 추가한다.** 탭 위 '2026년'/'2026년 11월' 글자는 `ymPick(el, cur, cb)`(cur 'YYYY'=년도만, 'YYYY-MM'=년도·월; body 에 붙는 `.wr-pick.ym-pop` 창, 브라우저 무관) — 다른 화면에서 년도·월 고르기가 필요하면 이것을 쓴다. **양식 파일은 화면에서 올리지 않고 서버의 `data/doc_templates/`에 직접 둔다** (실명이 들어 있어 git 제외).
  - **법인차량 점검 품의서** = `routers/carrepair.py` (`/api/engineers/{eng_id}/carrepairs`, 연도별 `?year=`). 저장 1건 = 정비 이력 1건(`car_repairs`, 품목은 `items` JSON: 품명·단가(부가세 별도)·수량). `GET /{id}/document`가 `data/doc_templates/car_repair.xlsx`에 채워 내려준다(칸 위치는 모듈 docstring, 대금지급조건·입고(예정)일은 기입하지 않음, 품목 16~21행 6줄, 특기사항 25~33행, 금액·소계·계·매입금액은 양식 수식). 담당 칸의 부서·직급·성명은 휴가원 내 정보(`leave_profiles`)를 쓴다. `car_repair.xlsx`는 사용자가 올린 `법인차량 점검_품의서.xlsx`에서 입력 칸을 비우고 G16~G21·D10을 수식으로 바꿔 만든 것.
  - **개인 경비** = `routers/expenses.py` (`/api/engineers/{eng_id}/expenses`, 월 단위 `?month=YYYY-MM`). `expense_reports`(그 달 제목·신청자·카드 번호) + `expense_items`(날짜·거래처·지출내용·법인카드/현금 금액·비고, 칸을 고치면 바로 PATCH). 신청자·카드 번호는 저장할 때마다 `expense_profiles`에 남아 새 달의 기본값이 된다(달마다 수정 가능).
    - **카드 번호는 `secure_store`로 암호화 저장**, 양식(`data/doc_templates/expense.xlsx`, 6~38행 33줄)에는 끝 4자리만 `법인카드\n(1234)`로 넣는다. 날짜 칸은 엑셀 날짜 숫자로 써서 양식 서식(mm-dd-yy)을 그대로 쓴다. 새 줄(`add_item`, 날짜 없이)은 그 달의 가장 늦은 날짜로 넣어 날짜순 목록의 맨 아래에 생긴다(`tests/test_expenses.py`). 금액 칸은 type=number·`inputmode=numeric` 모두 금지(Windows 크롬이 입력기에 숫자 칸으로 알려 한국어 입력기가 영어로 바뀌고 다음 칸 비고가 영어로 시작) → 평범한 글자 칸 + `_exNum`(숫자만·쉼표), 날짜 칸은 `tabindex=-1`(같은 이유), 마지막 줄 비고 Enter·표 아래 버튼 = 새 줄. 화면은 칸을 고쳐도 **표를 다시 그리지 않고 합계만**(`_exTotals`) — 다시 그리면 Tab 으로 옮긴 칸이 사라지고 한글 조합이 끊겨 영어로 바뀌었음. 추가·삭제·날짜 변경만 `drawExpenses`(입력 중인 칸·값·커서를 `data-exid`/`data-exf` 로 되살림).
  - **휴가원** = `routers/leaves.py` (`/api/engineers/{eng_id}/leaves`). 화면에서 종류·기간·일수·사유·신청일만 받아 `leave_records`에 저장 → 연차 사용 내역 목록 → `GET /{id}/document`가 `data/doc_templates/leave.docx`에 값을 채워 내려준다.
    채우기는 `build_leave_doc()`: 양식에 적힌 글자(부서·직위·성명·사유 칸, "부터"/"까지"/"일간", `종류( )`)로 자리를 찾으므로 **양식을 바꾸면 이 함수도 확인할 것.** `doc_fill.py`가 워드 XML의 글자만 고쳐 서식을 그대로 둔다(`lxml` 필요).
    leave_type: 연차/월차/생리휴가/경조휴가/공가/병가/조퇴/결근/대체휴무/기타 (양식의 번호 순). **연차·월차만 연차에서 뺀다.** `leave_quotas` = 연도별 총 연차(없으면 15일), `leave_profiles` = 휴가원에 넣을 부서·직위·성명(비면 양식 그대로, 성명은 로그인 이름). 연도는 기간 시작일 기준. 일수는 평일 수로 자동 계산(공휴일 모름).
  - **차량 운행 일지** = `routers/carlog.py` (`/api/engineers/{eng_id}/carlog`, 월 단위 `?month=YYYY-MM`). `car_profiles`(기본 정보: 성명·차종·차량번호·기본 출발지·사업자등록번호(양식 E3) — 한 번 넣으면 계속 쓰고 언제든 수정, 성명은 비면 로그인 이름), `car_months`(그 달 첫 출발 km), `car_trips`(운행 1줄: 일자·성명(`driver`, 비면 기본 성명)·출발지·운행목적·**거리 km**). 줄의 출발·도착 km 는 저장하지 않고 첫 출발 km 에서 거리를 이어 붙여 계산한다(지난달 마지막 값이 다음 달 첫 값).
    처음 여는 달은 점검 일정 + 기술지원(`wp-*`, 유선원격만 한 건 제외)을 운행 줄로 자동으로 가져온다(`src`로 중복 방지, `POST /import`로 다시). `POST /distribute {start_km, end_km}`는 그 사이 거리를 줄마다 범위 안 무작위로 나눈다(`spread_km` — 합이 정확히 맞도록 범위 안에서 조정, 범위로 못 맞추면 가능한 범위를 알려 주는 400): 보통 `NORMAL_KM` 40~120, 먼 곳 `FAR_KM`(춘천 250~300 — 운행목적·비고 또는 같은 이름 사이트의 위치·이름에 지명, `km_range`). 사용자 결정: 평균 비율로 나누지 않음. `GET /download`는 `data/doc_templates/car_log.xlsx`(운행 줄 11~296행, F35~ 수식은 유지)에 써넣는다.
