---
name: deploy
description: SE Portal 코드 변경을 운영에 반영한다 — 테스트 확인, 파일 소유자 appuser, 서비스 재시작, 응답·로그 확인. 코드를 고친 뒤 "반영", "재시작", "운영에 올려" 할 때 쓴다.
---
# 운영 반영

순서대로 하고, 단계가 실패하면 멈추고 결과를 그대로 보고한다.

1. 테스트: `venv/bin/python -m pytest -q` 가 모두 통과해야 한다. 화면(JS·CSS·HTML)을 고쳤으면 `index.html` 의 `?v=` 번호를 올렸는지 확인한다(모든 `static/js/app/*.js?v=` 가 같은 번호, `style.css?v=` 도).
2. 소유자: root 가 만든 파일을 찾아 appuser 로 바꾼다(`.git` 은 제외).
   ```bash
   find /opt/se-portal -path /opt/se-portal/.git -prune -o -path /opt/se-portal/venv -prune -o -user root -print
   chown appuser:appuser <위에서 나온 파일들>
   ```
   `data/`·`uploads/` 의 파일이 목록에 나오면 바꾸기 전에 사용자에게 알린다(운영 데이터).
3. 재시작: `systemctl restart se-portal` (재시작 직후 몇 초는 nginx 가 502 를 준다).
4. 응답: 200 이 나올 때까지 1초 간격으로 최대 20번 확인한다.
   ```bash
   for i in $(seq 20); do c=$(curl -sk -o /dev/null -w '%{http_code}' https://127.0.0.1/); [ "$c" = 200 ] && break; sleep 1; done; echo $c
   ```
5. 로그: `journalctl -u se-portal --since "-2 min" --no-pager` 에서 `Traceback`·`ERROR`·'주기 작업 실패' 를 찾는다. 마이그레이션을 넣었으면 시작 로그에서 적용됐는지 본다.
6. 보고: 재시작 시각, 응답 코드, 로그에서 본 것(없으면 "오류 없음").

하지 않는 것: `data/portal.db`·`data/secret.key`·`uploads/` 를 지우거나 덮어쓰기, `git push`(사용자가 요청할 때만).
