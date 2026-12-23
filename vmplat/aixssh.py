"""AIX 서버(테스트 VM·NIM 서버)에 SSH 로 명령 한 번 (포털 규칙 없음 — testvm_aix.py 가 부른다).

비밀번호 로그인만 쓴다(포털 웹 SSH 와 같은 방식). 결과 글자에서 비밀번호는 지운다.
서버 키 확인은 부르는 쪽이 `trust`(sshtrust.Trust — kwargs()·changed()·message())로 넘긴다.
"""
import asyncio


class SshError(Exception):
    pass


def run(host: str, user: str, password: str, cmd: str, timeout: float = 120, *, trust, port: int = 22) -> tuple:
    """→ (종료 코드, 출력 글자). 연결이 안 되면 SshError (서버 키가 저장된 것과 다르면 trust.message())."""
    import asyncssh

    async def _go():
        async with asyncssh.connect(host, port, username=user, password=password, connect_timeout=10,
                                    client_keys=None, agent_path=None, **trust.kwargs()) as cn:
            r = await cn.run(cmd, timeout=timeout)
            return r.exit_status, (r.stdout or "") + (r.stderr or "")
    try:
        rc, out = asyncio.run(asyncio.wait_for(_go(), timeout + 20))
    except Exception as e:  # noqa: BLE001 — 연결·인증·시간 초과 모두 같은 오류로
        msg = trust.message() if trust.changed() else f"{host} SSH 실패: {type(e).__name__} {e}"
        raise SshError(msg.replace(password, "***") if password else msg) from None
    return rc, (out.replace(password, "***") if password else out)
