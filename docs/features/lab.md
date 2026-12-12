# 사내 테스트서버 · 테스트 서버 원격 접속

> `CLAUDE.md` 에서 옮긴 기능별 상세(API·표·화면 함수·사용자 결정). 이 기능을 고치기 전에 읽고, 바꾸면 같은 커밋에서 이 파일도 고친다. 공통 규칙(저장 구조·라우터·화면 규칙)은 `CLAUDE.md`.

- **사내 테스트서버** (`page-lab`, 사이드바 '도구' 그룹) = `routers/lab.py` (`/api/engineers/{eng_id}/lab`). 서버(`lab_servers`: 분류·이름·OS·주소·메모) 1대에 계정(`lab_accounts`) 여러 개.
  비밀번호는 `secure_store`로 암호화 저장, 목록에는 내려주지 않고 `GET /lab/accounts/{id}/password`로만 돌려준다. 수정(PUT)은 계정 목록 통째로 교체(비밀번호 생략 = 기존 유지). **접속 정보는 DB에만 두고 코드·git에 넣지 말 것.**
- **테스트 서버 원격 접속** = `routers/remote.py` + `templates/remote.html`(새 탭 접속 화면, `/remote?c=<conn_id>&k=ssh|rdp`). 접속 대상은 `lab_conns`(kind 웹/SSH/RDP, `account_id`=쓸 계정) — `routers/lab.py`의 서버 저장(PUT/POST `conns`, 계정은 `account_idx`=같이 보낸 accounts 순번)으로 관리.
  - 웹 = 새 탭으로 주소 열기(포털 경유 아님). SSH = `asyncssh` ↔ WebSocket `/api/remote/{conn_id}/ssh` ↔ xterm.js. RDP = guacd(127.0.0.1:4822) ↔ WebSocket `/api/remote/{conn_id}/rdp`(부프로토콜 `guacamole`) ↔ guacamole-common-js.
  - **WebSocket 은 `require_login` 을 못 쓰므로 `remote.router` 는 `_LOGIN` 없이 등록하고 `_prepare()`가 세션 쿠키·Origin·소유를 직접 확인한다.** 비밀번호는 서버에서만 풀어 쓴다. 접속마다 `lab_access_logs` 기록(`GET /lab/logs`).
  - guacd 는 podman quadlet 서비스(`/etc/containers/systemd/guacd.container`, 저장소 사본 `guacd.container`; `systemctl status guacd`). nginx 는 `location /api/remote/` 에 Upgrade 헤더·긴 타임아웃 필요(`se-portal.nginx.conf`).
  - **접속 중 감시**(`remote.py` `_watch`): 1분마다 포털 로그인(세션·승인 상태)을 다시 확인해 무효면 끊고(로그아웃·비밀번호 변경·사용 중지 즉시 반영), 키보드·마우스 입력이 30분(`IDLE_LIMIT`) 없으면 끊는다. RDP 는 `key`/`mouse` 명령만 입력으로 친다(sync 응답 제외).
  - **접속 대상 제한**(`blocked_target`): 루프백·컨테이너 내부망(podman0 10.88.0.0/16 등)·링크 로컬·멀티캐스트는 저장(lab.py)과 접속(remote.py, 이름을 풀어 확인) 모두 거부. podman 기본 대역 10.88.0.0/16 은 인터페이스가 없어도 늘 포함(`_inner_nets` — 포털이 podman 보다 먼저 뜨면 못 읽던 문제, CI 에서 발견). 서버 자신의 LAN IP(10.10.10.241)로 SSH 하는 것은 허용.
  - 비밀번호 보기·복사(`GET /lab/accounts/{id}/password`)도 `lab_access_logs`에 kind '비밀번호 보기'로 남는다. 관리자는 `GET /lab/logs/all`(화면의 '모든 엔지니어의 기록 보기')로 전체 기록을 본다.
  - nginx 443 에 `X-Frame-Options SAMEORIGIN`·`X-Content-Type-Options nosniff`·`Referrer-Policy same-origin`. HSTS 는 자체 서명 인증서라 넣지 않는다(인증서 경고를 넘길 수 없게 되어 접속이 막힘).
  - 브라우저 라이브러리는 `static/vendor/`(xterm 5.3.0, xterm-addon-fit 0.8.0, guacamole-common-js 1.5.0 — 끝의 `module.exports` 를 떼어 낸 것)에 직접 보관, CDN 아님.
