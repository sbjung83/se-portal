"""AIX 서버(테스트 VM·NIM 서버)에 SSH 로 명령 한 번 (포털 규칙 없음 — testvm_aix.py 가 부른다).

비밀번호 로그인만 쓴다(포털 웹 SSH 와 같은 방식). 결과 글자에서 비밀번호는 지운다.
"""
import asyncio


class SshError(Exception):
    pass


def run(host: str, user: str, password: str, cmd: str, timeout: float = 120) -> tuple:
    """→ (종료 코드, 출력 글자). 연결이 안 되면 SshError."""
    import asyncssh

    async def _go():
        async with asyncssh.connect(host, username=user, password=password, known_hosts=None, connect_timeout=10,
                                    client_keys=None, agent_path=None) as cn:
            r = await cn.run(cmd, timeout=timeout)
            return r.exit_status, (r.stdout or "") + (r.stderr or "")
    try:
        rc, out = asyncio.run(asyncio.wait_for(_go(), timeout + 20))
    except Exception as e:  # noqa: BLE001 — 연결·인증·시간 초과 모두 같은 오류로
        msg = f"{host} SSH 실패: {type(e).__name__} {e}"
        raise SshError(msg.replace(password, "***") if password else msg) from None
    return rc, (out.replace(password, "***") if password else out)
