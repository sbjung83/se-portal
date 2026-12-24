#!/bin/sh
# root 로 도는 읽기 작업(슬랙 /claude 읽기·정기 코드 리뷰)용 git.
# root 사본 /usr/local/lib/se-portal-claude/git-ro (root 755) 로 설치해 그것만 허용한다.
# 왜: 저장소와 .git/config 는 appuser 소유라, root 가 git 을 직접 돌리면 appuser 가 심은 설정
#     (core.fsmonitor·diff.external·filter·textconv 등)이 root 로 실행되고, git log/show/diff --output=파일 로
#     아무 곳에나 root 로 쓸 수 있었다. → appuser 로 낮춰 실행(무엇이 돌든 appuser 가 원래 할 수 있는 일까지),
#     하위 명령은 읽기만.
ROOT=/opt/se-portal
if [ "$1" = "-C" ]; then
    [ "$2" = "$ROOT" ] || [ "$2" = "." ] || { echo "git-ro: -C 는 $ROOT 만" >&2; exit 2; }
    shift 2
fi
case "$1" in
    status|diff|log|show|ls-files|blame|grep|rev-parse|shortlog) ;;
    config)
        case "$2" in --get|--get-all|--list|-l) ;; *) echo "git-ro: config 는 --get·--list 만" >&2; exit 2 ;; esac ;;
    *) echo "git-ro: 읽기 명령만 (status diff log show ls-files blame grep rev-parse shortlog config --get)" >&2; exit 2 ;;
esac
cd "$ROOT" || exit 1
# .git 은 root 소유라 appuser 로 읽으면 "dubious ownership" — 이 저장소만 명령줄로 허용(인덱스는 못 써도 읽기는 됨)
exec setpriv --reuid=appuser --regid=appuser --init-groups --reset-env git -c safe.directory=$ROOT --no-pager "$@"
