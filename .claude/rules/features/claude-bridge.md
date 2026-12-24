---
paths:
  - "tools/claude_bridge.py"
  - "tools/code_review.py"
  - "tools/ssh_analyze.py"
  - "tools/se-portal-*"
  - "tests/test_claude_bridge.py"
  - "tests/test_code_review.py"
---
# 슬랙 /claude → Claude Code (`tools/claude_bridge.py`)

포털 기능이 아니라 **운영 도구**다. 포털(appuser, uvicorn)과 따로 도는 root 서비스 `se-portal-claude`(`tools/se-portal-claude.service`)가 **별도 슬랙 앱**(Socket Mode — 테스트 VM 봇 앱과 같은 앱을 쓰면 연결 둘이 요청을 나눠 받음)으로 `/claude` 를 받아 `claude -p` 를 `/opt/se-portal` 에서 실행하고, 결과를 허용한 사용자 DM 으로 보낸다. 포털이 재시작돼도 작업이 안 끊긴다.

- **설정**: `/etc/se-portal-claude.env`(root 600) `SLACK_BOT_TOKEN`·`SLACK_APP_TOKEN`·`SLACK_ALLOWED_USER`(관리자 한 명의 슬랙 멤버 ID — 처음 설치 때 포털 관리자 계정의 `users.slack_id` 로 채움). 앱 manifest·설치 순서는 README 2부 '슬랙으로 Claude 작업 시키기'.
- **root 소유 사본으로 실행**: 저장소와 포털 venv 는 appuser 소유라, root 서비스가 그대로 실행하면 appuser 가 고친 코드가 root 로 돈다 → 서비스는 `/usr/local/lib/se-portal-claude/claude_bridge.py` + 전용 venv(`slack_sdk==3.49.0` 만)를 실행. `tools/claude_bridge.py` 를 고치면 `install -m 644 … /usr/local/lib/se-portal-claude/` 후 `systemctl restart se-portal-claude`. (Claude 자체는 저장소 안에서 root 로 돌므로 저장소의 `.claude/` 설정·hook 이 root 로 실행될 수 있다는 점은 남는다 — root 로 대화형 Claude 를 쓸 때와 같음.)
- **명령**(`parse`): `/claude <작업>` 읽기 = 바로 / `수정 <작업>` = DM 의 [실행] 버튼(`claude_ok_run`, 10분 `APPROVE_TTL`) 뒤 / `이어서 …`(`--resume` 마지막 session_id, 메모리 보관 — 서비스 재시작하면 없음) / `재시작` = 버튼 → `open_remote_sessions`(portal.db 읽기 전용, `lab_access_logs.result='접속 중'`)가 비었을 때만 `systemctl restart se-portal` / `상태`·`중지`(프로세스 그룹 SIGTERM)·`도움말`. 허용 사용자가 아니면 명령·버튼 모두 거절 + 기록. 작업은 한 번에 하나, `JOB_TIMEOUT` 30분(시작 알림·`changed_files` 도 try 안 — 밖에 있으면 슬랙이 실패할 때 `_state.job` 이 남아 이후 모든 작업이 막혔음).
- **읽기 git = `GIT_RO`**(`/usr/local/lib/se-portal-claude/git-ro` ← `tools/git-ro.sh`, root 755): `setpriv` 로 appuser 로 낮춰 `git -c safe.directory=/opt/se-portal --no-pager` 실행, 하위 명령은 status·diff·log·show·ls-files·blame·grep·rev-parse·shortlog·config --get/--list 만, `-C` 는 저장소만. 예전에는 root 로 `git log/show/diff` 를 그대로 허용해 `--output=<파일>` 로 아무 곳에나 root 로 쓸 수 있었고(`git config core.hooksPath …` 도 허용), 허용 규칙이 명령 앞부분만 보므로 글자로는 막을 수 없음(git 은 줄임 옵션도 받음). 스크립트 안의 git(`changed_files`, 리뷰의 `git()`)도 `git_cmd()` 로 래퍼를 씀(사본이 없는 시험·CI 는 그냥 git). 수정 모드의 git add/commit 은 그대로 root(버튼이 마지막 확인).
- **권한**(`claude_args`): `--permission-mode dontAsk`(목록에 없는 도구는 묻지 않고 거부) + `TRUST_ARGS`(`--setting-sources user --strict-mcp-config` — 저장소 `.claude/settings*.json`·`.mcp.json` 은 appuser 가 바꿀 수 있어 root 실행에서 읽지 않음, 정기 리뷰·`/usage` 도 같음. 그래서 저장소에 hook·허용 규칙을 넣어도 이 두 서비스에는 안 먹는다) + `--allowedTools` 읽기 `READ_TOOLS`(Read·Grep·Glob, **git 은 `GIT_RO` 래퍼만**, ls, systemctl status/is-active, journalctl -u se-portal, df, free, ss) / 수정 `EDIT_TOOLS`(+ Edit·Write, pytest, git add/commit, node --check) + `--disallowedTools DENY_TOOLS`(git push, systemctl restart/stop, rm, sudo, data/·uploads/·/etc 쓰기). `--append-system-prompt SYSTEM_NOTE`(되물을 수 없으니 판단해 진행, 짧은 한국어 요약, 커밋은 요청 때만). 수정 작업은 pytest 로 저장소 코드를 실행할 수 있어 사실상 root 실행 — 버튼이 마지막 확인.
- **결과**: 시작 글 → 그 스레드에 `result`(`chunks` 2900자씩, 4개 넘으면 `files_upload_v2`) + 끝줄(모드·걸린 시간·바뀐 파일(`changed_files` 전후 차이)·`fix_owner` 로 root 소유가 된 파일을 appuser 로 되돌린 수·막힌 도구 `permission_denials`).
- **기록**: `/var/log/se-portal-claude.jsonl`(event = start/command/denied_user/denied_action/approve/cancel/done/restart/error, 요청 글·session·`api_usd_est` = API 로 했다면의 어림값 — 서버는 claude.ai 구독 로그인이라 청구되지 않고 구독 사용 한도를 씀). 시험 `tests/test_claude_bridge.py`(슬랙·claude 안 부름).

## SSH 작업 분석 (`tools/ssh_analyze.py`)

테스트 VM SSH 작업 기록의 2단계 — 같은 root 사본 폴더·venv(`claude_bridge` 의 `CLAUDE`·`TRUST_ARGS`·`FILE_OWNER` 를 씀, 슬랙 안 씀)로 **oneshot 서비스** `se-portal-sshana.service` + 타이머 `se-portal-sshana.timer`(매분, `StateDirectory` `/var/lib/se-portal-sshana` root 700 = Claude 실행 폴더·`run.lock`). 포털이 놓은 `data/ssh-records/analysis/queue/` 요청을 도구 없는 Claude(`--tools ""`)로 처리해 결과 파일을 씀 — 요청의 `mode`(`MODES`): all = 2단계 분석 → 3단계 더 나은 방법 → 4단계 확인 계획(호출 세 번), improve·plan = 그 단계부터(`prev` = 앞 결과), judge = 포털이 확인용 VM 에서 돌린 결과(`run_text`) 판정, manual = 5단계 매뉴얼(기술 노트 초안). **명령 실행은 이 서비스가 아니라 포털 `sshverify.py`**(appuser)가 사람이 누른 뒤 확인용 VM 에서만 한다. 규칙·파일 형식은 `lab.md` '2단계 작업 분석'. 한도면 30분 쉼(`limited_until`). 손으로 `… ssh_analyze.py --dry-run`.

## 정기 코드 리뷰 (`tools/code_review.py`)

같은 root 사본 폴더·venv·`/etc/se-portal-claude.env`(봇 토큰·허용 사용자)를 쓰는 **oneshot 서비스** `se-portal-review.service` + 타이머 `se-portal-review.timer`(매일 03:00, `RandomizedDelaySec` 10분, `Persistent=false` — 놓친 것을 낮에 돌리지 않음). 슬랙 연결 서비스와 별개로 돈다(Socket Mode 안 씀, `chat_postMessage`·`files_upload_v2` 만).

- **할 일 고르기** `pick_job`: 일요일(`AREA_WEEKDAY`) = `AREAS` 14개 중 `state.area_idx` 차례 영역 전체 / 그 밖 = `state.last_commit..HEAD` 새 커밋이 있으면 변경분(오래된 것부터 `MAX_COMMITS` 40개, 나머지는 다음 날). 처음 실행은 HEAD 를 기준점으로만 저장. 상태 `/var/lib/se-portal-review/state.json`(root 700) — 성공했을 때만 영역 차례·`last_commit` 을 넘기고 `history`(최근 60건)에 요약을 남김. `--area KEY` 로 손으로 돌려도 그 영역이 차례면 넘어감, `--diff`·`--dry-run`.
- **영역** `AREAS`: (키, 이름, `.claude/rules/features` 문서, 따로 볼 파일) — lab → testvm → auth(auth.md + app.py) → ops(이 문서) → sites → service → issuedocs → projects → docs → technotes → dashboard → weekly → gcal → policy. 새 기능 문서를 만들면 여기에도 넣는다.
- **읽기 전용** `claude_args`: `--permission-mode dontAsk` + `READ_TOOLS`(Read·Grep·Glob·ls·`GIT_RO` 래퍼 — 프롬프트가 git-ro 로 보라고 알림) + `DENY_TOOLS`(Edit·Write·NotebookEdit·rm·sudo·git push/commit/add/checkout/reset·systemctl). pytest 도 안 돌린다(root 로 돌면 `__pycache__` 등이 root 소유로 생김).
- **프롬프트** `build_prompt`: `RULES`(읽는 사람은 비개발자 관리자, 찾을 것 = 실제 버그·권한 누락·보안·데이터 손실·500·문서와 다른 동작 / 찾지 말 것 = 모양·리팩터링·추측, 근거 파일:줄 필수) + 범위 + `FORMAT`(요약 줄, 항목마다 [높음|보통|낮음]·언제·영향·고치면·추천·위치, 최대 8개).
- **한도** `is_limited`: 결과가 오류이고 글에 사용 한도 낱말이 있으면 저장·슬랙 없이 기록(`event: limited`)만 하고 끝 — 상태를 안 넘기므로 다음 날 같은 일을 함. 시간 제한 `JOB_TIMEOUT` 40분(서비스 `TimeoutStartSec` 50분).
- **결과**: `/var/lib/se-portal-review/날짜-영역키|diff.md` + 슬랙 DM 에 파일(`initial_comment` = 제목·`headline`·높음이면 표시) — 파일 권한이 없으면 글로 나눠 보냄. 기록 `/var/log/se-portal-review.jsonl`(event done/limited). 시험 `tests/test_code_review.py`(claude·슬랙·git 안 부름).
- 고칠 때: 보고서 번호를 받아 시험용 포털(운영 DB 사본)에서 재현 → 고침 + 테스트 → 보고. 자동 수정은 하지 않는다.
- **수요일 전체 리뷰** `--full`(`se-portal-review-full.service`/`.timer`, 수 23:00, `TimeoutStartSec` 8h): `read_usage` = 공식 `claude -p /usage --output-format json`(토큰 0, `result` 글의 'Current session: N% used … resets Mon D, H(:MM)am' / 'Current week (all models): …' 를 `parse_usage` 가 읽음 — 이 글 모양이 바뀌면 week=None → '사용량을 읽지 못함'으로 시작 안 함). 영역마다 `full_step`: 주간 초기화 `FULL_CUTOFF_MIN` 30분 전부터·주간 `FULL_WEEK_STOP` 95%↑ = 멈춤, 5시간 `FULL_SESSION_WAIT` 85%↑ = 그 창 초기화 +2분까지 sleep(마감을 넘으면 멈춤). 순서는 일요일 순번과 따로 `state.full_idx` — 영역이 실패해도 그 밤에는 다음 영역으로 넘어가고(예전에는 차례를 안 넘겨 같은 영역을 최대 14번 다시 돌림), `full_idx` 는 처음 실패한 영역에 멈춰 다음 주는 거기부터, 끝 요약에 '실패: …'. 슬랙: 시작 글 + 그 스레드에 영역별 파일 + 끝 요약(한 영역 수·멈춘 이유·지금 사용량·다음 시작 영역). 보고서 파일 `날짜-full-영역.md`. `run_lock`(`run.lock` flock)으로 리뷰는 한 번에 하나 — 03시 리뷰가 겹치면 `event: busy` 기록하고 건너뜀. 토큰을 직접 써서 사용량 API 를 부르는 방식은 쓰지 않는다(공식 명령만).
