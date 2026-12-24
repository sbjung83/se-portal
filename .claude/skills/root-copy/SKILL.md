---
name: root-copy
description: tools/claude_bridge.py·tools/code_review.py·tools/ssh_analyze.py·tools/git-ro.sh 를 고친 뒤 root 서비스가 실제로 실행하는 사본(/usr/local/lib/se-portal-claude/)에 반영한다. 이 파일들을 고쳤을 때 쓴다.
---
# root 사본 반영

슬랙 `/claude` 연결(`se-portal-claude`)·정기 코드 리뷰(`se-portal-review*`)·SSH 작업 분석(`se-portal-sshana`)은 저장소 파일이 아니라 root 소유 사본을 실행한다(appuser 가 고친 코드가 그대로 root 로 돌지 않게 — 상세 `.claude/rules/features/claude-bridge.md`). 저장소만 고치면 반영되지 않는다.

1. 테스트: `venv/bin/python -m pytest -q tests/test_claude_bridge.py tests/test_code_review.py tests/test_ssh_analyze.py`.
2. 차이 확인: `diff /usr/local/lib/se-portal-claude/<파일> /opt/se-portal/tools/<파일>` — 이번에 고친 줄만 나오는지 본다. 모르는 차이가 있으면 덮어쓰기 전에 사용자에게 알린다.
3. 복사: `install -o root -g root -m 644 /opt/se-portal/tools/<파일> /usr/local/lib/se-portal-claude/<파일>` 후 `cmp` 로 같은지 확인.
4. 재시작: `claude_bridge.py` 면 `systemctl restart se-portal-claude` → `systemctl is-active se-portal-claude` 와 `journalctl -u se-portal-claude --since "-1 min"` 확인. 실행 중인 작업이 있으면(`/var/log/se-portal-claude.jsonl` 마지막 start 뒤 done 없음) 사용자에게 먼저 묻는다. `code_review.py`·`ssh_analyze.py` 는 타이머가 다음에 부를 때 쓰이므로 재시작이 없다(`ssh_analyze.py` 는 `claude_bridge.py` 를 import 하므로 그 파일을 고치면 둘 다 복사).
5. `tools/git-ro.sh`(읽기 git 래퍼)는 실행 파일이라 `install -o root -g root -m 755 /opt/se-portal/tools/git-ro.sh /usr/local/lib/se-portal-claude/git-ro`(이름에 .sh 없음). 이것이 없으면 읽기 작업의 git 이 모두 막히므로 `claude_bridge.py`·`code_review.py` 보다 먼저 넣는다.
6. 서비스 파일(`tools/se-portal-*.service|timer`)을 고쳤으면 `/etc/systemd/system/` 에 복사하고 `systemctl daemon-reload`.
