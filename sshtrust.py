"""SSH 서버 키 확인 (처음 접속 때 저장하고 다음부터 같은 키만 믿음 — OpenSSH known_hosts 와 같은 방식).

포털은 저장된 비밀번호로 SSH 에 로그인하므로, 같은 망에서 누가 그 IP 를 가로채면 비밀번호를 그쪽에 보내게 된다.
키는 `ssh_host_keys`(주소 = "IP:포트")에 두고, asyncssh 연결에 `Trust(...).kwargs()` 를 넘긴다:
- 저장된 키가 없음 → 받은 키를 저장하고 접속 (처음 한 번은 믿음)
- 저장된 키와 같음 → 접속
- 다름 → 로그인(비밀번호 전송) 전에 끊음(asyncssh.HostKeyNotVerifiable), `changed()`·`message()` 로 두 지문을 알림
  · `accept=<새 지문>` 이면 그 키일 때만 바꿔 저장하고 접속 (원격 접속 화면 [새 키로 접속])
  · `renew=True` 면 받은 키로 늘 바꿔 저장 (방금 만든 테스트 VM 의 첫 로그인 — IP 를 예전 VM 이 썼을 수 있음,
    NIM 서버 연결 시험 — PowerVC 인증서를 연결 시험 때 새로 받는 것과 같음)
비밀번호 없이 키만 바꾸는 일은 기록이 남도록 부르는 쪽이 lab_access_logs 에 적는다.
"""
from datetime import datetime

import asyncssh

import database
from database import SshHostKey


def _addr(host: str, port) -> str:
    return f"{host}:{int(port or 22)}"


def fingerprint(key) -> str:
    return key.get_fingerprint("sha256") if key else ""


def load(host: str, port=22):
    db = database.SessionLocal()
    try:
        row = db.get(SshHostKey, _addr(host, port))
        if not row or not row.key:
            return None
        try:
            return asyncssh.import_public_key(row.key)
        except (asyncssh.KeyImportError, ValueError):
            return None                         # 읽을 수 없는 값 = 저장된 키 없음 (다시 처음처럼)
    finally:
        db.close()


def save(host: str, port, key):
    db = database.SessionLocal()
    try:
        row = db.get(SshHostKey, _addr(host, port)) or SshHostKey(addr=_addr(host, port))
        row.key = key.export_public_key("openssh").decode().strip()
        row.saved_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        db.merge(row)
        db.commit()
    finally:
        db.close()


class Trust:
    """연결 한 번의 서버 키 확인. kwargs() 를 asyncssh.connect 에 넘기고, 실패하면 changed() 로 키가 바뀐 탓인지 본다."""

    def __init__(self, host: str, port=22, renew: bool = False, accept: str = ""):
        self.host, self.port, self.renew, self.accept = host, int(port or 22), renew, accept or ""
        self.stored = load(host, self.port)
        self.seen = None                        # 저장된 키와 달라 확인을 거친 키 (같으면 None 그대로)
        self.replaced = ""                      # 바꿔 저장했으면 예전 지문 (처음 저장은 '')

    def _check(self, key) -> bool:
        self.seen = key
        fp = fingerprint(key)
        if self.stored is None or self.renew or (self.accept and fp == self.accept):
            if self.stored is not None and fingerprint(self.stored) != fp:
                self.replaced = fingerprint(self.stored)
            save(self.host, self.port, key)
            return True
        return False

    def kwargs(self) -> dict:
        trust = self

        class _Client(asyncssh.SSHClient):
            def validate_host_public_key(self, host, addr, port, key):
                return trust._check(key)

        keep = [self.stored] if self.stored is not None and not self.renew else []
        # 신뢰 목록이 비면 받은 키는 모두 _check 로 간다 (처음·renew)
        return {"known_hosts": (keep, [], []), "client_factory": _Client}

    def changed(self) -> bool:
        return (self.stored is not None and self.seen is not None
                and fingerprint(self.seen) != fingerprint(self.stored))

    def message(self) -> str:
        return (f"{self.host} 의 SSH 서버 키가 처음 저장한 것과 다릅니다 — 다른 장비가 그 주소를 가로챘을 수 있어 "
                f"비밀번호를 보내지 않고 끊었습니다. 서버를 다시 설치했거나 SSH 키를 바꾼 것이 맞으면 새 키를 받아들이세요. "
                f"(저장된 키 {fingerprint(self.stored)} · 지금 키 {fingerprint(self.seen)})")
