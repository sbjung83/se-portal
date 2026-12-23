---
paths:
  - "routers/lab.py"
  - "routers/remote.py"
  - "templates/remote.html"
  - "static/js/app/15-lab.js"
  - "tests/test_lab.py"
---
# 사내 테스트서버 · 테스트 서버 원격 접속

> 아래 경로의 파일을 열면 자동으로 불러오는 기능별 상세. 이 기능을 바꾸면 같은 커밋에서 이 파일도 고친다.

- **사내 테스트서버** (`page-lab`, 사이드바 '도구' 묶음의 메뉴·화면 제목 **테스트 서버·VM** — 탭 서버 목록 / 테스트 VM / AIX VM / 사용법) = `routers/lab.py` (`/api/engineers/{eng_id}/lab`). 서버(`lab_servers`: 분류·이름·OS·주소·메모) 1대에 계정(`lab_accounts`) 여러 개.
  비밀번호는 `secure_store`로 암호화 저장, 목록에는 내려주지 않고 `GET /lab/accounts/{id}/password`로만 돌려준다. 수정(PUT)은 계정 목록 통째로 교체(비밀번호 생략 = 기존 유지). 수정 창의 접속 대상 계정 칸(`labFillConnAcc`)은 계정 줄의 `data-key`(기존 = 계정 id, 새 줄 = 임시 값)로 기억하고 저장할 때만 순번(`account_idx`)으로 바꾼다 — 줄 번호로 기억하면 위 줄을 지웠을 때 다른 계정으로 저장됐음(화면 점검 `test_lab_delete_account_row_keeps_conn_account`). **접속 정보는 DB에만 두고 코드·git에 넣지 말 것.**
- **테스트 서버 원격 접속** = `routers/remote.py` + `templates/remote.html`(새 탭 접속 화면, `/remote?c=<conn_id>&k=ssh|rdp`). 접속 대상은 `lab_conns`(kind 웹/SSH/RDP, `account_id`=쓸 계정) — `routers/lab.py`의 서버 저장(PUT/POST `conns`, 계정은 `account_idx`=같이 보낸 accounts 순번)으로 관리.
  - 웹 = 새 탭으로 주소 열기(포털 경유 아님). SSH = `asyncssh` ↔ WebSocket `/api/remote/{conn_id}/ssh` ↔ xterm.js. TERM 은 `xterm-256color`(키가 xterm.js 와 맞음), 접속 때 `_remote_os`(`uname -s`, 실패하면 '')를 `ready` 의 `os` 로 보내고 **AIX 면 `remote.html` 이 대체 화면 전환(`?47/1047/1049 h·l`)을 무시** — smitty 가 명령 실행 중 rmcup 으로 대체 화면에서 나와 결과를 찍어 예전 셸 화면 위에 덮어쓰던 문제. **지우기 키**는 `_erase_char(os)`: 보통 DEL(0x7f, `PTY_VERASE`), AIX 는 terminfo 백스페이스(kbs)가 ^H 라 DEL 이면 smitty(curses)에서 안 지워짐 → 서버는 ^H 로 맞추고 `remote.html` 도 백스페이스(`\x7f`)를 `bsKey`(^H)로 바꿔 보냄. RDP = guacd(127.0.0.1:4822) ↔ WebSocket `/api/remote/{conn_id}/rdp`(부프로토콜 `guacamole`) ↔ guacamole-common-js.
  - **WebSocket 은 `require_login` 을 못 쓰므로 `remote.router` 는 `_LOGIN` 없이 등록하고 `_prepare()`가 세션 쿠키·Origin·소유를 직접 확인한다.** 비밀번호는 서버에서만 풀어 쓴다. 접속마다 `lab_access_logs` 기록(`GET /lab/logs`).
  - guacd 는 podman quadlet 서비스(`/etc/containers/systemd/guacd.container`, 저장소 사본 `guacd.container`; `systemctl status guacd`). nginx 는 `location /api/remote/` 에 Upgrade 헤더·긴 타임아웃 필요(`se-portal.nginx.conf`).
  - **접속 중 감시**(`remote.py` `_watch`): 1분마다 포털 로그인(세션·승인 상태)을 다시 확인해 무효면 끊고(로그아웃·비밀번호 변경·사용 중지 즉시 반영), 키보드·마우스 입력이 30분(`IDLE_LIMIT`) 없으면 끊는다. RDP 는 `key`/`mouse` 명령만 입력으로 친다(sync 응답 제외).
  - **접속 대상 제한**(`blocked_target`): 루프백·컨테이너 내부망(podman0 10.88.0.0/16 등)·링크 로컬·멀티캐스트는 저장(lab.py)과 접속(remote.py, 이름을 풀어 확인) 모두 거부. IPv6 안에 IPv4 를 넣은 표기(`::ffff:10.88.0.2`)는 안의 IPv4 로 검사(`_bad_ip` `ipv4_mapped`). podman 기본 대역 10.88.0.0/16 은 인터페이스가 없어도 늘 포함(`_inner_nets` — 포털이 podman 보다 먼저 뜨면 못 읽던 문제, CI 에서 발견). 서버 자신의 LAN IP(10.10.10.241)로 SSH 하는 것은 허용.
  - 비밀번호 보기·복사(`GET /lab/accounts/{id}/password`)도 `lab_access_logs`에 kind '비밀번호 보기'로 남는다. 관리자는 `GET /lab/logs/all`(화면의 '모든 엔지니어의 기록 보기')로 전체 기록을 본다.
  - nginx 443 에 `X-Frame-Options SAMEORIGIN`·`X-Content-Type-Options nosniff`·`Referrer-Policy same-origin`. HSTS 는 자체 서명 인증서라 넣지 않는다(인증서 경고를 넘길 수 없게 되어 접속이 막힘).
  - **접속 가능 표시**(`GET /lab/status[?fresh=1]`, `conn_status`): 내 SSH·RDP 접속 대상(테스트 VM 줄 포함)마다 `_probe` = `blocked_target` 이면 null(확인 안 함), 아니면 TCP 연결만 열고 닫음(`STATUS_TIMEOUT` 2초, 로그인 안 함) → `{conns: {접속 id: true|false|null}, checked_at}`, 엔지니어마다 `STATUS_CACHE_SEC` 60초 재사용(`_status_cache`, 서버 저장 직후 화면은 fresh). 화면 `labLoadStatus`(renderLab·저장 후)/`labApplyStatus`(`drawLab`·`drawTv` 끝): 버튼 `.lab-go[data-conn]` 안 `<i class="lab-dot">` 에 `st-on`(초록 `--green-400`)/`st-off`(빨강 `--red-400`, 버튼 흐리게) + title 에 확인 시각.
  - **파일 주고받기**(SFTP, `remote.html` [파일] 오른쪽 창 `#ft`): SSH 터미널이 열리면 `ssh_ws` 가 토큰을 만들어 `_FT[토큰]` = {conn(그 터미널의 asyncssh 연결 — 새로 로그인하지 않음), sftp(처음 쓸 때 `start_sftp_client`), sid, eng, state, …} 에 두고 `ready` 의 `ft` 로 보냄, 터미널이 닫히면 지움. HTTP `GET /api/remote/ft/{토큰}/list?path=`(비면 홈, 폴더 먼저·`FT_MAX_LIST` 2000, 링크는 가리키는 곳으로 폴더 판단) / `download?path=`(StreamingResponse, 폴더 400, 받기 시작할 때 크기 = `Content-Length` 만큼만 보냄 — 받는 사이 커지는 로그도 그 시점까지 온전히, 기록은 다 보낸 뒤에 남기고 끊기면 '중단 · 보낸 양 / 전체') / `POST upload?dir=&name=&overwrite=`(본문 = 파일 그대로, `FT_MAX_UP` 20GB = nginx `location /api/remote/ft/` 의 `client_max_body_size 20G`·`proxy_request_buffering off`(받는 대로 흘려보내 포털 디스크에 안 쌓임 — 다른 업로드는 서버 전체 50MB 그대로), 임시 이름 `.이름.se-portal-xxxx` 로 받은 뒤 rename — 같은 이름은 409 → 화면이 덮어쓸지 묻고 overwrite=1 — 바꿔치기는 `_ft_replace`: posix-rename(OpenSSH 확장) 한 번, 없는 서버만 지우기 → 이름 바꾸기이고 그 이름 바꾸기가 실패하면 임시 파일을 남기고 경로를 알림(`_KeepTmp`, 예전에는 둘 다 없어질 수 있었음) — 덮어쓰면 원래 파일의 권한(chmod)·소유자(chown, root 접속일 때만 됨)를 새 파일에 옮기고, 링크면 링크는 두고 가리키는 파일을 바꿈).
    `_ft_entry`: 세션 쿠키 = 터미널을 연 세션이어야(403), 쓰기는 Origin 도 같아야, 요청마다 `state["last"]` 갱신(30분 무입력 끊김에 입력으로 침). `lab_access_logs` kind '파일 받기'·'파일 올리기'(target = 경로, result = 크기 / '실패: …', 409 는 기록 안 함). 화면: 폴더 클릭 = 들어감, 파일 클릭 = `<a download>`, 끌어 놓기(문서 전체 dragover/drop) = 지금 폴더에 올림(XHR 진행률), [터미널에서 이 폴더로] = 터미널 입력으로 `cd '경로'`.
    SFTP 를 막은 장비는 400 '쓸 수 없습니다'. 시험 `tests/test_lab.py`(asyncssh SFTP 서버를 띄워 실제 주고받기).
  - **터미널 색**(`remote.html` `TERM_THEMES`·`setTermTheme`, 위 막대 `#b-theme`, SSH 일 때만 보임, localStorage `termTheme`): soft(기본, Gruvbox Dark — 눈 피로 적게: 바탕 #282828·글자 #ebdbb2 대비 약 11:1, 16색까지 지정해 서버 LS_COLORS 를 안 건드려도 ls·오류 색이 부드러움) / light(Gruvbox Light) / classic(예전 남색 + xterm 기본 16색). 바꾸면 `term.options.theme` 와 바탕·스크롤바 CSS 변수(`--t-bg`·`--t-thumb`)를 함께 바꿈. 막대에서 고르면(`pickTermTheme`) 키보드를 터미널로 돌려줌(고르기 칸에 남으면 친 글자가 안 가고 방향키가 색을 바꿨음). 화면 점검 `test_remote_terminal_theme`(WebSocket 을 `route_web_socket` 으로 가로채 가짜 SSH).
  - 브라우저 라이브러리는 `static/vendor/`(xterm 5.3.0, xterm-addon-fit 0.8.0, guacamole-common-js 1.5.0 — 끝의 `module.exports` 를 떼어 낸 것)에 직접 보관, CDN 아님.
