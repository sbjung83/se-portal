"""아침 알림 웹훅 전송 — 검사한 IP 로 접속(DNS 재바인딩 막기)."""
import pytest
from fastapi import HTTPException

from routers import notify


def test_send_uses_checked_ip(monkeypatch):
    sent = []

    class C:
        def __init__(self, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def request(self, method, url, **kw):
            sent.append((url, kw["headers"]["Host"], kw["extensions"]["sni_hostname"]))
            return type("R", (), {"status_code": 200, "text": "ok"})()
    monkeypatch.setattr(notify.httpx, "Client", C)
    answers = iter(["203.0.113.7", "127.0.0.1"])                    # 두 번째로 물으면 내부 주소 (재바인딩)
    monkeypatch.setattr(notify, "resolve_target", lambda h: (next(answers), ""))
    notify.send("https://hook.example.com:8443/a?b=1", "제목", [])
    assert sent == [("https://203.0.113.7:8443/a?b=1", "hook.example.com:8443", "hook.example.com")]
    monkeypatch.setattr(notify, "resolve_target", lambda h: ("", "내부 주소"))
    with pytest.raises(HTTPException):
        notify.send("https://hook.example.com/a", "제목", [])
    assert len(sent) == 1
