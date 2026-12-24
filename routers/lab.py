"""사내 테스트 서버 접속 정보.

서버 1대(LabServer)에 계정 여러 개(LabAccount). 비밀번호는 secure_store 로 암호화해 저장하고,
목록에는 내려주지 않으며 '보기/복사'를 누를 때만 따로 돌려준다.
원격 접속 대상(LabConn: 웹/SSH/RDP)도 여기서 관리하고, 실제 접속은 routers/remote.py 가 맡는다.
테스트 VM SSH 작업 기록(sshrec, ssh_records)은 접속 기록에 붙여 본인만 본다(/logs/{id}/record).
"""
import asyncio
import os
import time
import uuid
from typing import List, Optional

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

import secure_store
import sshrec
import sshverify
from database import Engineer, LabAccessLog, LabAccount, LabConn, LabServer, SshRecord, TestVM, get_db
from routers.auth import require_admin
from routers.remote import NO_DNS, blocked_target, resolve_target

router = APIRouter(prefix="/api/engineers/{eng_id}/lab", tags=["lab"])


class AccountIn(BaseModel):
    id:       Optional[str] = None      # 수정 시 기존 계정 id
    label:    str = ""
    username: str = ""
    password: Optional[str] = None      # None = 기존 유지, "" = 지움


CONN_KINDS = ("웹", "SSH", "RDP")


class ConnIn(BaseModel):
    id:          Optional[str] = None
    kind:        str = "SSH"
    label:       str = ""
    host:        str = ""
    port:        Optional[int] = None
    account_idx: Optional[int] = None   # 같이 보낸 accounts 목록에서 몇 번째 계정으로 접속할지


class ServerIn(BaseModel):
    group_name: str = ""
    name:       str
    os:         str = ""
    address:    str = ""
    memo:       str = ""
    accounts:   List[AccountIn] = []
    conns:      Optional[List[ConnIn]] = None   # None = 기존 유지


def _server_dict(s: LabServer, testvm: bool = False):
    return {"id": s.id, "group_name": s.group_name or "", "name": s.name, "os": s.os or "",
            "testvm": testvm,           # 테스트 VM 이 만든 줄 — 서버 목록 화면에는 안 보이고 테스트 VM 탭의 접속 버튼이 씀
            "address": s.address or "", "memo": s.memo or "", "order_idx": s.order_idx or 0,
            "accounts": [{"id": a.id, "label": a.label or "", "username": a.username or "",
                          "has_password": bool(a.password)} for a in s.accounts],
            "conns": [{"id": c.id, "kind": c.kind, "label": c.label or "", "host": c.host or "",
                       "port": c.port, "account_id": c.account_id or ""} for c in s.conns]}


def _get_server(eng_id: str, srv_id: str, db: Session) -> LabServer:
    s = db.query(LabServer).filter(LabServer.id == srv_id, LabServer.engineer_id == eng_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="서버 정보를 찾을 수 없습니다")
    return s


def _apply(s: LabServer, data: ServerIn):
    name = data.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="이름을 입력해주세요")
    s.group_name = data.group_name.strip()
    s.name = name
    s.os = data.os.strip()
    s.address = data.address.strip()
    s.memo = data.memo.strip()
    old = {a.id: a for a in s.accounts}
    kept = []
    by_idx = {}             # 보낸 순번 → 계정 (접속 대상의 account_idx 를 풀 때 사용)
    for i, a in enumerate(data.accounts):
        if not (a.label.strip() or a.username.strip() or a.password or (a.id and a.id in old)):
            continue
        acc = old.get(a.id) if a.id else None
        if acc is None:
            acc = LabAccount(id=str(uuid.uuid4()), password="")
        acc.label = a.label.strip()
        acc.username = a.username.strip()
        if a.password is not None:
            acc.password = secure_store.encrypt(a.password)
        acc.order_idx = i
        kept.append(acc)
        by_idx[i] = acc
    s.accounts = kept       # 빠진 계정은 delete-orphan 으로 삭제
    kept_ids = {a.id for a in kept}
    if data.conns is None:
        for c in s.conns:   # 지워진 계정을 가리키던 접속 대상은 계정만 비운다
            if c.account_id and c.account_id not in kept_ids:
                c.account_id = ""
        return
    old_c = {c.id: c for c in s.conns}
    conns = []
    for i, c in enumerate(data.conns):
        host = c.host.strip()
        if not host:
            continue
        if c.kind not in CONN_KINDS:
            raise HTTPException(status_code=400, detail="접속 방식은 웹/SSH/RDP 중 하나여야 합니다")
        if c.kind == "웹" and not host.lower().startswith(("http://", "https://")):
            raise HTTPException(status_code=400, detail="웹 접속 주소는 http:// 또는 https:// 로 시작해야 합니다")
        if c.kind != "웹" and (" " in host or "/" in host):
            raise HTTPException(status_code=400, detail=f"{c.kind} 접속 주소에는 IP 또는 호스트 이름만 적어주세요")
        why = blocked_target(host, resolve=False) if c.kind != "웹" else None
        if why:
            raise HTTPException(status_code=400, detail=why)
        if c.port is not None and not (1 <= c.port <= 65535):
            raise HTTPException(status_code=400, detail="포트는 1~65535 사이여야 합니다")
        conn = old_c.get(c.id) if c.id else None
        if conn is None:
            conn = LabConn(id=str(uuid.uuid4()))
        acc = by_idx.get(c.account_idx) if c.account_idx is not None else None
        conn.kind, conn.label, conn.host = c.kind, c.label.strip(), host
        conn.port = None if c.kind == "웹" else c.port
        conn.account_id = acc.id if (acc and c.kind != "웹") else ""
        conn.order_idx = i
        conns.append(conn)
    s.conns = conns


@router.get("")
def list_servers(eng_id: str, db: Session = Depends(get_db)):
    rows = (db.query(LabServer).filter(LabServer.engineer_id == eng_id)
            .order_by(LabServer.order_idx, LabServer.name).all())
    tv = {i for (i,) in db.query(TestVM.lab_server_id).filter(TestVM.engineer_id == eng_id, TestVM.lab_server_id != "",
                                                                TestVM.lab_server_id.isnot(None)).all()}
    return [_server_dict(s, s.id in tv) for s in rows]


# ── 접속 가능 표시: SSH·RDP 포트가 열려 있는지 (목록의 접속 버튼 점) ──
STATUS_TIMEOUT = 2.0        # 초 — 응답이 이보다 늦으면 '응답 없음'
STATUS_CACHE_SEC = 60       # 같은 엔지니어가 이 안에 다시 물으면 지난 결과 (화면을 열 때마다 서버들에 접속하지 않게)
_status_cache = {}          # eng_id → (시각, 결과)


async def _probe(host: str, port: int) -> Optional[bool]:
    """포트가 열려 있으면 True, 안 열리면 False, 접속 금지 대상이면 None. 연결만 열고 바로 닫는다(로그인 안 함).
    검사한 IP 로 붙는다(resolve_target — 이름을 다시 풀면 그 사이 답이 바뀔 수 있음). 이름을 못 풀면 False."""
    addr, why = await asyncio.to_thread(resolve_target, host)
    if not addr:
        return False if NO_DNS in why else None
    try:
        _, w = await asyncio.wait_for(asyncio.open_connection(addr, port), STATUS_TIMEOUT)
    except (OSError, asyncio.TimeoutError, ValueError):
        return False
    w.close()
    try:
        await w.wait_closed()
    except OSError:
        pass
    return True


@router.get("/status")
async def conn_status(eng_id: str, fresh: bool = False, db: Session = Depends(get_db)):
    """내 SSH·RDP 접속 대상마다 포트가 열려 있는지 {conns: {접속 id: true|false|null}, checked_at}.
    테스트 VM 이 만든 줄도 포함(테스트 VM 탭 버튼). fresh = 저장 직후처럼 지난 결과를 쓰지 않을 때."""
    hit = _status_cache.get(eng_id)
    if hit and not fresh and time.time() - hit[0] < STATUS_CACHE_SEC:
        return hit[1]
    rows = (db.query(LabConn).join(LabServer).filter(LabServer.engineer_id == eng_id, LabConn.kind.in_(("SSH", "RDP"))).all())
    targets = [(c.id, c.host, c.port or (3389 if c.kind == "RDP" else 22)) for c in rows if c.host]
    found = await asyncio.gather(*(_probe(h, p) for _, h, p in targets))
    out = {"conns": {cid: ok for (cid, _, _), ok in zip(targets, found)}, "checked_at": datetime.now().strftime("%H:%M:%S")}
    _status_cache[eng_id] = (time.time(), out)
    return out


@router.post("")
def create_server(eng_id: str, data: ServerIn, db: Session = Depends(get_db)):
    last = (db.query(LabServer).filter(LabServer.engineer_id == eng_id)
            .order_by(LabServer.order_idx.desc()).first())
    s = LabServer(id=str(uuid.uuid4()), engineer_id=eng_id, order_idx=(last.order_idx or 0) + 1 if last else 1)
    _apply(s, data)
    db.add(s); db.commit(); db.refresh(s)
    return _server_dict(s)


def _log_dict(r: LabAccessLog, names: dict = None, recs: dict = None):
    d = {"id": r.id, "server_name": r.server_name, "kind": r.kind, "target": r.target, "username": r.username,
         "client_ip": r.client_ip, "started_at": r.started_at, "ended_at": r.ended_at, "result": r.result}
    if names is not None:
        d["engineer"] = names.get(r.engineer_id, "")
    rec = (recs or {}).get(r.id)
    if rec:
        a = _ana(r.id)
        d["rec"] = {"size": rec.size or 0, "truncated": bool(rec.truncated), "ask": rec.ask or "", "ana": a["state"],
                    # 진행 한 줄(접속 기록 배지 — 분석 대기·단계·확인 실행 n/m·완료·실패, busy 면 화면이 다시 읽음)
                    "prog": sshverify.progress(a, live=r.result == "접속 중", ask=bool(rec.ask))}
    else:
        d["rec"] = None
    return d


@router.get("/logs")
def list_logs(eng_id: str, db: Session = Depends(get_db)):
    """내 접속·비밀번호 보기 기록 최근 100건. 테스트 VM SSH 는 작업 기록(rec)이 붙는다."""
    rows = (db.query(LabAccessLog).filter(LabAccessLog.engineer_id == eng_id)
            .order_by(LabAccessLog.started_at.desc()).limit(100).all())
    recs = {x.log_id: x for x in db.query(SshRecord).filter(SshRecord.engineer_id == eng_id,
                                                              SshRecord.log_id.in_([r.id for r in rows])).all()}
    return [_log_dict(r, recs=recs) for r in rows]


def _record(eng_id: str, log_id: str, db: Session):
    """내 작업 기록과 그 파일 경로 (작업 기록은 본인만 — 관리자 전체 기록 보기에도 내용은 안 보임)."""
    r = db.query(SshRecord).filter(SshRecord.log_id == log_id, SshRecord.engineer_id == eng_id).first()
    if not r:
        raise HTTPException(404, "작업 기록을 찾을 수 없습니다")
    try:
        path = sshrec.abs_path(r.path)
    except ValueError:
        raise HTTPException(404, "작업 기록을 찾을 수 없습니다")
    if not os.path.isfile(path):
        raise HTTPException(404, "작업 기록 파일이 없습니다 (지워졌거나 옮겨짐)")
    return r, path


@router.get("/logs/{log_id}/record")
def get_record(eng_id: str, log_id: str, db: Session = Depends(get_db)):
    """작업 기록 → 명령 타임라인 (명령마다 결과는 앞·뒤 몇 줄만 — 전부는 text 로 받기)."""
    r, path = _record(eng_id, log_id, db)
    log = db.query(LabAccessLog).filter(LabAccessLog.id == log_id).first()
    tl = sshrec.timeline(path)
    return {"log": _log_dict(log, recs={log_id: r}) if log else None, "items": tl["items"], "end": tl["end"],
            "truncated": tl["truncated"] or bool(r.truncated), "start": tl["head"].get("timestamp") or 0,
            "ana": _ana(log_id), "live": bool(log and log.result == "접속 중")}


def _ana(log_id: str) -> dict:
    """분석 상태 + 4단계 확인 진행(sshverify.state)."""
    a = sshrec.ana_state(log_id)
    a["verify"] = sshverify.state(log_id, a)
    a["prog"] = sshverify.progress(a)
    return a


@router.get("/logs/{log_id}/record/analysis")
def get_record_analysis(eng_id: str, log_id: str, db: Session = Depends(get_db)):
    """분석 상태·결과만 (화면이 '대기·분석 중'일 때 몇 초마다 다시 읽음 — 타임라인은 다시 그리지 않음)."""
    _record(eng_id, log_id, db)
    log = db.query(LabAccessLog).filter(LabAccessLog.id == log_id).first()
    a = _ana(log_id)
    a["live"] = bool(log and log.result == "접속 중")      # 창을 닫으면 화면이 알아채고 '분석 대기'로 바뀌게
    return a


@router.post("/logs/{log_id}/record/verify")
def verify_record(eng_id: str, log_id: str, db: Session = Depends(get_db)):
    """4단계 [테스트 VM 으로 확인] — 확인 계획을 본 사람이 누름. 확인용 VM 을 만들고(한도에 넣음), 다 되면 포털이 명령을 실행."""
    r, _ = _record(eng_id, log_id, db)
    try:
        d = sshverify.start(db, r)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True, "verify": d}


@router.post("/logs/{log_id}/record/verify/judge")
def rejudge_record(eng_id: str, log_id: str, db: Session = Depends(get_db)):
    """[판정 다시] — 명령은 다 돌았는데 판정만 못 했을 때(사용 한도·오류·요청 사라짐). 지난 실행 결과로 판정만 다시(VM 새로 안 만듦)."""
    r, _ = _record(eng_id, log_id, db)
    try:
        d = sshverify.rejudge(db, r)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True, "verify": d}


@router.post("/logs/{log_id}/record/analyze")
def analyze_record(eng_id: str, log_id: str, part: str = "all", db: Session = Depends(get_db)):
    """작업 분석 요청(2단계 분석 → 3단계 개선안) — 창을 닫은 뒤에도, 실패했을 때 다시. 아직 접속 중이면 표시만 하고 끝날 때 요청.
    part=improve = 분석은 그대로 두고 개선안부터(→ 확인 계획) 다시, part=plan = 확인 계획만 다시,
    part=manual = 5단계 매뉴얼(기술 노트 초안) — 테스트 VM 확인 판정이 있어야."""
    r, _ = _record(eng_id, log_id, db)
    st = sshrec.ana_state(log_id)["state"]
    if st in ("대기", "분석 중"):
        raise HTTPException(409, "이미 분석을 기다리거나 분석 중입니다")
    r.ask, r.asked_at = "요청", datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    db.commit()
    log = db.query(LabAccessLog).filter(LabAccessLog.id == log_id).first()
    if log and log.result == "접속 중":
        return {"ok": True, "state": "", "msg": "접속이 끝나면 분석을 시작합니다"}
    if sshverify.busy(log_id):
        raise HTTPException(409, "테스트 VM 확인이 진행 중입니다 — 끝난 뒤 다시 해 주세요")
    if part in ("improve", "plan"):
        sshverify.drop(log_id)                             # 계획이 바뀌면 지난 확인은 맞지 않음 (VM 은 기한까지 남음)
    why = sshrec.queue_for(db, r, mode=part if part in ("improve", "plan", "manual") else "all")
    if why:
        raise HTTPException(400, why)
    return {"ok": True, "state": sshrec.ana_state(log_id)["state"]}


@router.get("/logs/{log_id}/record/file")
def get_record_file(eng_id: str, log_id: str, fmt: str = "text", db: Session = Depends(get_db)):
    """작업 기록 받기: text = 명령·결과 전부(읽기용), cast = 원본(asciinema play 로 다시 보기)."""
    r, path = _record(eng_id, log_id, db)
    name = f"ssh-{(r.started_at or '')[:16].replace(' ', '_').replace(':', '')}-{log_id[:8]}"
    if fmt == "cast":
        return FileResponse(path, media_type="application/octet-stream", filename=name + ".cast")
    return Response(sshrec.as_text(path), media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}.txt"'})


@router.get("/logs/all")
def list_all_logs(eng_id: str, admin=Depends(require_admin), db: Session = Depends(get_db)):
    """관리자 전용: 모든 엔지니어의 기록 최근 300건."""
    names = {e.id: e.name for e in db.query(Engineer).all()}
    rows = db.query(LabAccessLog).order_by(LabAccessLog.started_at.desc()).limit(300).all()
    return [_log_dict(r, names) for r in rows]


@router.put("/{srv_id}")
def update_server(eng_id: str, srv_id: str, data: ServerIn, db: Session = Depends(get_db)):
    s = _get_server(eng_id, srv_id, db)
    _apply(s, data)
    db.commit(); db.refresh(s)
    return _server_dict(s)


@router.delete("/{srv_id}")
def delete_server(eng_id: str, srv_id: str, db: Session = Depends(get_db)):
    s = _get_server(eng_id, srv_id, db)
    db.delete(s); db.commit()
    return {"ok": True}


@router.get("/accounts/{acc_id}/password")
def get_password(eng_id: str, acc_id: str, request: Request, db: Session = Depends(get_db)):
    """비밀번호 보기·복사. 볼 때마다 접속 기록(lab_access_logs)에 '비밀번호 보기'로 남긴다."""
    acc = (db.query(LabAccount).join(LabServer)
           .filter(LabAccount.id == acc_id, LabServer.engineer_id == eng_id).first())
    if not acc:
        raise HTTPException(status_code=404, detail="계정을 찾을 수 없습니다")
    ip = request.headers.get("x-real-ip") or (request.headers.get("x-forwarded-for") or "").split(",")[0].strip() \
        or (request.client.host if request.client else "")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    db.add(LabAccessLog(id=str(uuid.uuid4()), engineer_id=eng_id, server_name=acc.server.name, kind="비밀번호 보기",
                        target=acc.label or "", username=acc.username or "", client_ip=ip,
                        started_at=now, ended_at=now, result="조회"))
    db.commit()
    try:
        return {"password": secure_store.decrypt(acc.password)}
    except ValueError:
        raise HTTPException(status_code=500, detail="저장된 비밀번호를 풀 수 없습니다. 암호화 키 파일(data/secret.key)을 확인해주세요")
