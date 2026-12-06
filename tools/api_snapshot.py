"""API 응답 스냅샷 — 큰 구조 변경(로드맵 6번: 점검·기술지원·장애 표 통합) 전후로 화면에 나가는 값이 같은지 비교한다.

운영 DB·키·업로드는 건드리지 않는다: 코드와 data 를 '실행 폴더'에 복사해 그 안에서만 돌린다.
서버를 띄우지 않고(백그라운드 동기화·알림 발송 없음) 프로세스 안에서 GET(+엑셀 POST)을 부르며,
외부 네트워크 연결은 막는다. 결과에는 실제 업무 데이터가 들어가므로 저장소 밖(기본 /root/se-portal-snap)에 둔다.

  venv/bin/python tools/api_snapshot.py freeze <DB 파일>                         # 운영 DB 를 한 번 떠 둠
  venv/bin/python tools/api_snapshot.py prepare <git 커밋 | WORKTREE> <실행 폴더> <DB 파일>
  venv/bin/python tools/api_snapshot.py run <실행 폴더> <결과 폴더>
  venv/bin/python tools/api_snapshot.py scenario <실행 폴더> <결과 폴더>             # 쓰기 동작 후 스냅샷
  venv/bin/python tools/api_snapshot.py diff <결과 A> <결과 B> [파일 이름]

같은 날(대시보드·알림은 '오늘' 기준) 같은 DB(freeze 로 떠 둔 파일)로 옛 코드·새 코드를 나란히 돌려 비교한다.
운영 DB 는 10분마다 캘린더 동기화로 바뀌므로 두 쪽이 각자 운영 DB 를 뜨면 안 된다.
"""
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys

PROD = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_SRC = os.environ.get("SNAP_DATA") or os.path.join(PROD, "data")   # git 작업 폴더에서 돌릴 때는 운영 data 를 읽기만
DATA_COPY = ["secret.key", "report_templates", "doc_templates", "portal-development.json", "portal-plan.md"]
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


# ── prepare ──────────────────────────────────────────────
def freeze(path):
    if os.path.exists(path):
        sys.exit(f"이미 있음: {path}")
    src = sqlite3.connect(f"file:{os.path.join(PROD, 'data', 'portal.db')}?mode=ro", uri=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600); os.close(fd)
    dst = sqlite3.connect(path)
    src.backup(dst)
    dst.close(); src.close()
    print(path)


def prepare(ref, rundir, dbfile):
    rundir = os.path.abspath(rundir)
    if os.path.exists(rundir):
        sys.exit(f"이미 있음: {rundir}")
    os.makedirs(rundir, mode=0o700)
    if ref == "WORKTREE":                       # 지금 작업 중인 코드 (추적 + 새 파일, .gitignore 제외)
        files = subprocess.check_output(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=PROD).split(b"\0")
        for f in filter(None, files):
            src, dst = os.path.join(PROD, f.decode()), os.path.join(rundir, f.decode())
            if os.path.isfile(src):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
    else:
        tar = subprocess.check_output(["git", "archive", ref], cwd=PROD)
        subprocess.run(["tar", "-x", "-C", rundir], input=tar, check=True)
    data = os.path.join(rundir, "data")
    os.makedirs(data, exist_ok=True)
    os.makedirs(os.path.join(rundir, "uploads"), exist_ok=True)
    if os.path.realpath(dbfile) == os.path.realpath(os.path.join(PROD, "data", "portal.db")):
        sys.exit("운영 DB 를 바로 쓰지 말고 freeze 로 뜬 파일을 주세요")
    shutil.copyfile(dbfile, os.path.join(data, "portal.db"))
    for name in DATA_COPY:
        p = os.path.join(DATA_SRC, name)
        if os.path.isdir(p):
            shutil.copytree(p, os.path.join(data, name), dirs_exist_ok=True)
        elif os.path.isfile(p):
            shutil.copy2(p, os.path.join(data, name))
    print(rundir)


# ── run ──────────────────────────────────────────────────
def _block_network():
    import socket
    real = socket.socket.connect

    def guard(self, addr):
        host = addr[0] if isinstance(addr, tuple) else addr
        if host not in ("127.0.0.1", "::1", "localhost") and not str(host).startswith("/"):
            raise OSError(f"스냅샷 중 외부 연결 차단: {host}")
        return real(self, addr)
    socket.socket.connect = guard


def _xlsx_dump(raw):
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(raw))
    out = {}
    for ws in wb.worksheets:
        cells = {c.coordinate: c.value for row in ws.iter_rows() for c in row if c.value not in (None, "")}
        out[ws.title] = {
            "cells": {k: str(v) for k, v in cells.items()},
            "merged": sorted(str(r) for r in ws.merged_cells.ranges),
            "heights": {str(k): v.height for k, v in ws.row_dimensions.items() if v.height},
        }
    return out


class _Ctx:
    """실행 폴더 하나: 그 안의 코드·DB 로 앱을 불러 API 를 부르고, 새로 생긴 id 를 이름표로 가린다."""

    def __init__(self, rundir):
        rundir = os.path.abspath(rundir)
        used = os.path.join(rundir, ".snapshot-used")
        if os.path.exists(used):                # 차량 일지처럼 GET 이 DB 에 쓰는 화면이 있어 같은 사본을 두 번 쓰면 결과가 달라진다
            sys.exit("이미 한 번 쓴 실행 폴더입니다 — prepare 로 새로 만드세요")
        open(used, "w").close()
        os.chdir(rundir)
        sys.path.insert(0, rundir)
        _block_network()
        import database
        if not os.path.realpath(database.DB_PATH).startswith(rundir + os.sep):
            sys.exit(f"DB 경로가 실행 폴더 밖: {database.DB_PATH}")
        import secure_store
        if not os.path.realpath(secure_store.KEY_PATH).startswith(rundir + os.sep):
            sys.exit("키 경로가 실행 폴더 밖")
        database.init_db()                      # 새 코드면 이 사본에 마이그레이션 적용
        from fastapi.testclient import TestClient
        import app as appmod
        from routers.auth import get_current_user
        self.database, self.appmod, self.get_current_user = database, appmod, get_current_user
        self.con = sqlite3.connect(database.DB_PATH)
        self.known = set()                      # 원래 DB 에 있던 id — 실행 중 새로 생긴 uuid 만 가린다
        for (t,) in self.q("select name from sqlite_master where type='table'"):
            for c in [r[1] for r in self.q(f"pragma table_info('{t}')")]:
                if c == "id" or c.endswith("_id"):
                    self.known |= {r[0] for r in self.q(f'select distinct "{c}" from "{t}"') if isinstance(r[0], str)}
        self.labels = {}                        # 시나리오가 만든 id → "<이름표>" (옛·새 코드가 다른 id 를 줘도 같은 이름)
        self.client = TestClient(appmod.app)    # with 를 쓰지 않음 = lifespan(백그라운드 루프) 안 돌림
        self.result = {}

    def q(self, sql, *a):
        return self.con.execute(sql, a).fetchall()

    # 표 구조(0004 전: schedules·workplans·incidents / 뒤: entries)에 상관없이 같은 id 집합을 뽑는다
    def unified(self):
        return bool(self.q("select 1 from sqlite_master where type='table' and name='entries'"))

    def ids_all(self, E):
        if self.unified():
            return sorted({r[0] for r in self.q("select id from entries where engineer_id=? union "
                                                "select inc_id from entries where engineer_id=? and inc_id!=''", E, E)})
        return [r[0] for r in self.q("select id from schedules where engineer_id=? union select id from workplans where engineer_id=? "
                                     "union select id from incidents where engineer_id=? order by 1", E, E, E)]

    def ids_plans(self, E):
        if self.unified():
            return [r[0] for r in self.q("select id from entries where engineer_id=? and has_plan=1 order by id", E)]
        return [r[0] for r in self.q("select id from workplans where engineer_id=? order by id", E)]

    def ids_incidents(self, E):
        if self.unified():
            return [r[0] for r in self.q("select inc_id from entries where engineer_id=? and inc_id!='' order by inc_id", E)]
        return [r[0] for r in self.q("select id from incidents where engineer_id=? order by id", E)]

    def linked_incident_hosts(self, E):
        """장애가 함께 등록된 점검·기술지원 id (이름순)."""
        if self.unified():
            return [r[0] for r in self.q("select id from entries where engineer_id=? and inc_id!='' and "
                                         "(is_check=1 or has_plan=1) order by id", E)]
        return [r[0] for r in self.q("select entry_id from incidents where engineer_id=? and coalesce(entry_id,'')!='' "
                                     "order by entry_id", E)]

    def incidents_of(self, host_id):
        if self.unified():
            return [r[0] for r in self.q("select inc_id from entries where id=? and inc_id!='' and (is_check=1 or has_plan=1)", host_id or "-")]
        return [r[0] for r in self.q("select id from incidents where entry_id=?", host_id or "-")]

    def status_of(self, rid):
        """(종류 'schedules'/'workplans', 상태)"""
        if self.unified():
            r = self.q("select is_check, status from entries where id=?", rid)
            return ("schedules" if r[0][0] else "workplans", r[0][1]) if r else ("workplans", "예정")
        if self.q("select 1 from schedules where id=?", rid):
            return "schedules", self.q("select status from schedules where id=?", rid)[0][0]
        return "workplans", (self.q("select status from workplans where id=?", rid) or [("예정",)])[0][0]

    def users(self):
        return self.q("select u.id, u.username, e.id, e.name from users u "
                      "join engineers e on e.id = u.engineer_id where u.approved = 1 order by u.username")

    def login(self, uid, uname, eid, ename):
        self.appmod.app.dependency_overrides[self.get_current_user] = lambda: {
            "user_id": uid, "username": uname, "engineer_id": eid, "engineer_name": ename,
            "is_admin": True, "is_lead": True, "session_id": "SNAPSHOT"}

    def label(self, v, name):
        if isinstance(v, str) and v and v not in self.known and v not in self.labels:
            self.labels[v] = f"<{name}>"

    def mask(self, v):
        if isinstance(v, dict):
            return {self.mask(k): self.mask(x) for k, x in v.items()}
        if isinstance(v, list):
            return [self.mask(x) for x in v]
        if isinstance(v, str):
            if v in self.labels:
                return self.labels[v]
            if UUID.match(v) and v not in self.known:
                return "<새 uuid>"
            for raw, lab in self.labels.items():   # 주소·문자열 안에 든 id (wp-… 포함)
                if raw in v:
                    v = v.replace(raw, lab)
        return v

    def call(self, key, url, method="GET", body=None):
        r = self.client.request(method, url, json=body)
        ct = r.headers.get("content-type", "")
        if "spreadsheetml" in ct:
            val = _xlsx_dump(r.content)
        elif "json" in ct:
            val = r.json()
        else:
            val = {"sha256": hashlib.sha256(r.content).hexdigest(), "type": ct}
        body = self.mask(val)
        if url.endswith("/calendar") and isinstance(body, dict) and body.get("last_sync"):
            body["last_sync"] = "<동기화 시각>"                # 시나리오의 동기화가 '지금' 시각을 적는다
        if url.endswith("/calendar/review") and isinstance(body, dict):   # id 순 정렬이라 이름표로 바꾼 뒤 다시 정렬
            body["ids"] = sorted(body.get("ids") or [])
        self.result[self.mask(key)] = {"status": r.status_code, "body": body}
        return r.status_code, val

    def save(self, outdir, name):
        os.makedirs(outdir, mode=0o700, exist_ok=True)
        with open(os.path.join(outdir, name), "w") as f:
            json.dump(self.result, f, ensure_ascii=False, indent=1, sort_keys=True, default=str)
        bad = {k: v["status"] for k, v in self.result.items() if v["status"] >= 500}
        print(f"{len(self.result)}개 응답 저장 → {outdir}/{name}" + (f" · 500 오류 {len(bad)}개" if bad else ""))
        for k, st in list(bad.items())[:10]:
            print("  ", st, k)


def _snap_all(cx):
    """화면이 읽는 GET 전부 (+주간보고서 엑셀 POST)."""
    import datetime as dt
    mondays, d = [], dt.date(2026, 6, 1)
    while d <= dt.date(2027, 6, 28):
        mondays.append(d.isoformat()); d += dt.timedelta(days=7)
    months = [f"{y}-{m:02d}" for y in (2026, 2027) for m in range(1, 13) if "2026-05" <= f"{y}-{m:02d}" <= "2027-06"]
    call, q = cx.call, cx.q
    for uid, tag, E, ename in cx.users():
        cx.login(uid, tag, E, ename)
        B = f"/api/engineers/{E}"
        call(f"{tag} dashboard", f"{B}/dashboard")
        call(f"{tag} sites", f"{B}/sites")
        call(f"{tag} sites/export", f"{B}/sites/export/all?archived=false")
        for (sid,) in q("select id from sites where engineer_id=? order by id", E):
            for part in ("summary", "overview", "devices", "contracts", "racks"):
                call(f"{tag} site {sid} {part}", f"{B}/sites/{sid}/{part}")
            call(f"{tag} site {sid} devices/export", f"{B}/sites/{sid}/devices/export")
            for (did,) in q("select id from devices where site_id=? order by id", sid):
                call(f"{tag} device {did} history", f"{B}/sites/{sid}/devices/{did}/history")
        for m in months:
            call(f"{tag} schedules {m}", f"{B}/schedules?month={m}")
            call(f"{tag} incidents {m}", f"{B}/incidents?month={m}")
            call(f"{tag} weeks {m}", f"{B}/reports/weekly/weeks?month={m}")
            call(f"{tag} carlog {m}", f"{B}/carlog?month={m}")
            call(f"{tag} carlog/download {m}", f"{B}/carlog/download?month={m}")
        for y in (2026, 2027):
            call(f"{tag} schedules year {y}", f"{B}/schedules?year={y}")
            call(f"{tag} schedules/all {y}", f"{B}/schedules/all?year={y}")
            for qt in (1, 2, 3, 4):
                call(f"{tag} schedules {y} Q{qt}", f"{B}/schedules?year={y}&quarter={qt}")
        call(f"{tag} schedules/history", f"{B}/schedules/history")
        for scope in ("support", "schedule", "all"):
            call(f"{tag} workplans {scope}", f"{B}/workplans?scope={scope}")
        call(f"{tag} incidents", f"{B}/incidents")
        for st in ("접수", "처리중", "완료"):
            call(f"{tag} incidents status {st}", f"{B}/incidents?status={st}")
        for i in cx.ids_all(E):
            call(f"{tag} entry {i}", f"{B}/entries/{i}")
        for i in cx.ids_plans(E):
            call(f"{tag} workplan download {i}", f"{B}/workplans/{i}/download")
        for i in cx.ids_incidents(E):
            call(f"{tag} incident report {i}", f"{B}/incidents/{i}/report")
        for w in mondays:
            call(f"{tag} weekly {w}", f"{B}/reports/weekly?start={w}")
            call(f"{tag} weekly/xlsx {w}", f"{B}/reports/weekly/xlsx", "POST", {"start": w})
            call(f"{tag} submission {w}", f"{B}/reports/weekly/submission?start={w}")
        call(f"{tag} calendar", f"{B}/calendar")
        call(f"{tag} calendar/review", f"{B}/calendar/review")
        call(f"{tag} notify/preview", f"{B}/notify/preview")
        call(f"{tag} projects", f"{B}/projects")
    for w in mondays:                            # 팀 주간보고서 (eng_id 없음)
        call(f"team weekly {w}", f"/api/team/weekly?start={w}")
        call(f"team weekly/xlsx {w}", f"/api/team/weekly/xlsx?start={w}")


def run(rundir, outdir):
    cx = _Ctx(rundir)
    _snap_all(cx)
    cx.save(outdir, "snapshot.json")


# ── scenario: 쓰기 동작 ───────────────────────────────────
def scenario(rundir, outdir):
    """화면이 하는 쓰기(공통 입력 창 저장·구분 변경·완료 체크·날짜 이동·삭제)와 구글 캘린더 동기화를
    정해진 순서로 실행. 단계마다 응답 + 관련 목록을 남기고(steps.json), 끝난 뒤 전체 GET 스냅샷(snapshot.json)."""
    cx = _Ctx(rundir)
    steps = cx.result
    # 시나리오 계정: SNAP_USER(아이디) 또는 사이트가 가장 많은 계정 (계정 이름은 코드에 넣지 않음)
    want = os.environ.get("SNAP_USER")
    users = cx.users()
    uid, uname, E, ename = (next(u for u in users if u[1] == want) if want else
                            max(users, key=lambda u: (cx.q("select count(*) from sites where engineer_id=?", u[2])[0][0], u[1])))
    cx.login(uid, uname, E, ename)
    B = f"/api/engineers/{E}"
    # 장비가 3대 이상인 첫 사이트(이름순)
    S, SNAME = cx.q("select s.id, s.name from sites s where s.engineer_id=? and coalesce(s.archived,0)=0 and "
                    "(select count(*) from devices d where d.site_id=s.id) >= 3 order by s.name limit 1", E)[0]
    D = [r[0] for r in cx.q("select id from devices where site_id=? order by name, id limit 3", S)]
    cx.labels[S], cx.labels[SNAME] = "<사이트>", "<사이트명>"
    for n, d in enumerate(D):
        cx.labels[d] = f"<장비{n + 1}>"
    no = [0]

    def do(name, method, url, body=None, tag=None):
        no[0] += 1
        k = f"{no[0]:02d} {name}"
        resp = cx.client.request(method, url, json=body)
        val = resp.json() if "json" in resp.headers.get("content-type", "") else None
        if tag and isinstance(val, dict):
            cx.label(val.get("id"), tag)
            if val.get("inc_id"):
                cx.label(val.get("inc_id"), tag + ":장애")
        steps[k] = {"status": resp.status_code, "body": cx.mask(val)}
        state(k)
        return val if isinstance(val, dict) else {}

    def state(k):
        """단계 뒤 상태: 이름표 붙은 기록의 입력 창 + 그 달 목록·이력."""
        for raw, lab in sorted(cx.labels.items(), key=lambda x: x[1]):
            if lab.startswith("<e") and not lab.endswith(":장애>"):
                cx.call(f"{k} · entry {raw}", f"{B}/entries/{raw}")
        cx.call(f"{k} · schedules/all 2027", f"{B}/schedules/all?year=2027")
        cx.call(f"{k} · workplans all", f"{B}/workplans?scope=all")
        cx.call(f"{k} · incidents", f"{B}/incidents")
        for d in D:
            cx.call(f"{k} · history {d}", f"{B}/sites/{S}/devices/{d}/history")

    base = {"title": "시나리오 점검", "day": "2027-02-03", "site_id": S, "sched_type": "월간", "status": "예정"}
    inc = {"inc_title": "디스크 장애", "inc_severity": "높음", "inc_status": "처리중", "symptom": "디스크 경고",
           "cause": "HDD 불량", "action": "교체", "inc_parts": [{"name": "600GB HDD", "part_no": "PN-1", "qty": 1,
                                                                "old_sn": "OLD1", "new_sn": "NEW1"}]}
    # ── A: 점검 → 점검+기술지원+장애 → 완료/예정 → 날짜 이동 → 점검 빼기(기술지원으로) → 장애 빼기
    a = do("A 점검 등록(장비 2대)", "POST", f"{B}/entries", {**base, "types": ["점검"], "device_ids": D[:2]}, "e:A")
    A = a.get("id")
    a = do("A 기술지원·장애처리 추가", "PUT", f"{B}/entries/{A}", {**base, **inc, "types": ["점검", "기술지원", "장애처리"],
                                                            "worker": "작업자1", "mop_content": "1\t확인\tshow"}, "e:A")
    do("A 목록에서 완료 체크", "PATCH", f"{B}/schedules/{A}", {"status": "완료"})
    do("A 완료 해제", "PATCH", f"{B}/schedules/{A}", {"status": "예정"})
    do("A 날짜·제목 이동", "PATCH", f"{B}/schedules/{A}", {"sched_date": "2027-02-10", "title": "시나리오 점검(이동)"})
    a = do("A 점검 빼기 → 기술지원", "PUT", f"{B}/entries/{A}", {**base, **inc, "day": "2027-02-10", "end_date": "2027-02-11",
                                                            "types": ["기술지원", "장애처리"]}, "e:A2")
    A2 = a.get("id")
    do("A2 기술지원 목록 완료 체크", "PATCH", f"{B}/workplans/{A2}", {"status": "완료"})
    do("A2 장애처리 빼기(보고서 삭제)", "PUT", f"{B}/entries/{A2}", {**base, "day": "2027-02-10", "types": ["기술지원"],
                                                              "status": "완료"})
    # ── B: 장애처리만 → 상태 변경 → 점검 추가 → 장애만 지우기
    b = do("B 장애처리만 등록(장비 1대)", "POST", f"{B}/entries", {**base, **inc, "title": "시나리오 장애", "day": "2027-02-17",
                                                           "time": "09:30", "inc_status": "접수", "types": ["장애처리"],
                                                           "device_ids": [D[2]]}, "e:B")
    Bid = b.get("id")
    do("B 상태 처리중", "PUT", f"{B}/entries/{Bid}", {**base, **inc, "title": "시나리오 장애", "day": "2027-02-17",
                                                    "types": ["장애처리"], "inc_status": "처리중"}, "e:B")
    b = do("B 점검 추가", "PUT", f"{B}/entries/{Bid}", {**base, **inc, "title": "시나리오 장애", "day": "2027-02-17",
                                                     "types": ["점검", "장애처리"], "inc_status": "완료"}, "e:B2")
    B2 = b.get("id")
    inc_b = b.get("inc_id") or Bid
    do("B2 장애 기록만 삭제", "DELETE", f"{B}/incidents/{inc_b}")
    do("B2 입력 창 다시 저장", "PUT", f"{B}/entries/{B2}", {**base, "title": "시나리오 장애", "day": "2027-02-17", "types": ["점검"]})
    # ── C: 사이트 없는 고객사 기술지원 → 삭제 / D: 주를 넘는 여러 날 점검 → 삭제
    c = do("C 미등록 고객사 기술지원", "POST", f"{B}/entries", {**base, "site_id": "", "site_name": "미등록고객",
                                                         "types": ["기술지원", "납품"], "title": "납품 지원"}, "e:C")
    do("C 삭제", "DELETE", f"{B}/workplans/{c.get('id')}")
    d = do("D 여러 날 점검(주 넘김)", "POST", f"{B}/entries", {**base, "types": ["점검", "유선원격"], "day": "2027-03-05",
                                                         "end_date": "2027-03-09"}, "e:D")
    do("D 완료", "PATCH", f"{B}/schedules/{d.get('id')}", {"status": "완료"})
    # ── 기존 데이터: 기록과 연결된 장애가 있는 일정 완료 토글, 첫 wp-* 완료 토글
    hosts = cx.linked_incident_hosts(E)
    if hosts:
        eid = hosts[0]
        kind, cur = cx.status_of(eid)
        do("기존 장애 연결 기록 완료 토글", "PATCH", f"{B}/{kind}/{eid}", {"status": "예정" if cur == "완료" else "완료"})
        do("기존 장애 연결 기록 되돌림", "PATCH", f"{B}/{kind}/{eid}", {"status": cur})
    # ── 잘못된 입력
    do("오류: 구분 없음", "POST", f"{B}/entries", {**base, "types": []})
    do("오류: 제목 없음", "POST", f"{B}/entries", {**base, "types": ["점검"], "title": " "})
    do("오류: 잘못된 상태 PATCH", "PATCH", f"{B}/schedules/{d.get('id')}", {"status": "없는상태"})
    # ── 장비 삭제 → 연결 정리
    do("장비1 삭제", "DELETE", f"{B}/sites/{S}/devices/{D[0]}")
    do("A2 삭제", "DELETE", f"{B}/workplans/{A2}")
    do("B2 일정 삭제", "DELETE", f"{B}/schedules/{B2}")

    # ── 구글 캘린더 동기화 (지금 DB 에 기록된 구글 일정을 그대로 되살려 입력으로 씀 — 주소는 읽지 않음)
    from routers import gcal
    import datetime as dt
    w = (dt.date.today().replace(day=1).isoformat(), (dt.date.today() + dt.timedelta(days=180)).isoformat())
    for guid, gname, GE, gename in cx.users():
        cx.login(guid, gname, GE, gename)
        GB = f"/api/engineers/{GE}"
        evs = [{"key": k, "summary": sm, "date": d, "end": en or "", "desc": ds or ""} for k, sm, d, en, ds in cx.q(
            "select event_key, summary, event_date, end_date, description from calendar_events where engineer_id=? "
            "and state != ? order by event_key", GE, gcal.ST_GONE)]
        sites = [r[0] for r in cx.q("select name from sites where engineer_id=? and coalesce(archived,0)=0 order by name", GE)]

        def sync(name, events):
            no[0] += 1
            k = f"{no[0]:02d} {gname} 캘린더 {name}"
            db = cx.database.SessionLocal()
            try:
                r = gcal.sync_engineer(db, GE, events=(events, len(events), w))
                db.commit()
            except Exception as e:                       # 옛·새 코드가 같은 오류를 내는지도 비교 대상
                db.rollback(); r = {"error": str(e)}
            finally:
                db.close()
            for kk, tt, tid in cx.q("select event_key, target_type, target_id from calendar_events where engineer_id=? "
                                    "and event_key like 'snap-%'", GE):
                cx.label(tid, f"g:{kk}")
                for iid in cx.incidents_of(tid):
                    cx.label(iid, f"g:{kk}:장애")
            r = {kk: vv for kk, vv in r.items() if kk not in ("last_sync",)} if isinstance(r, dict) else r
            steps[k] = {"status": 200, "body": cx.mask(r)}
            cx.call(f"{k} · calendar", f"{GB}/calendar")
            cx.call(f"{k} · calendar/review", f"{GB}/calendar/review")
            cx.call(f"{k} · schedules/all 2027", f"{GB}/schedules/all?year=2027")
            cx.call(f"{k} · schedules/all 2026", f"{GB}/schedules/all?year=2026")
            cx.call(f"{k} · workplans all", f"{GB}/workplans?scope=all")
            cx.call(f"{k} · incidents", f"{GB}/incidents")
            for raw, lab in sorted(cx.labels.items(), key=lambda x: x[1]):
                if lab.startswith(f"<g:snap-{gname}") and not lab.endswith(":장애>"):
                    cx.call(f"{k} · entry {raw}", f"{GB}/entries/{raw}")

        sync("그대로(변화 없음)", evs)
        s1, s2 = sites[0], sites[1 % len(sites)]
        day = lambda n: (dt.date.today() + dt.timedelta(days=n)).isoformat()
        new = [
            {"key": f"snap-{gname}-1", "summary": f"[점검] {s1} - {gename}", "date": day(20), "end": "", "desc": ""},
            {"key": f"snap-{gname}-2", "summary": f"[기술지원] {s2} - {gename}", "date": day(21), "end": "", "desc": "- 펌웨어 업데이트\n상세"},
            {"key": f"snap-{gname}-3", "summary": f"[장애처리] {s1} - {gename}", "date": day(22), "end": "", "desc": "전원 장애"},
            {"key": f"snap-{gname}-4", "summary": f"[점검/장애처리] {s2} - {gename}", "date": day(23), "end": "", "desc": "점검 중 장애"},
            {"key": f"snap-{gname}-5", "summary": f"[기술지원 및 장애처리] {s1} - {gename}", "date": day(24), "end": day(26), "desc": "여러 날"},
            {"key": f"snap-{gname}-6", "summary": f"[점검] 없는고객사 - {gename}", "date": day(25), "end": "", "desc": ""},
            {"key": f"snap-{gname}-7", "summary": f"[점검] {s1} - 다른사람", "date": day(25), "end": "", "desc": ""},
        ]
        sync("새 일정 7건", evs + new)
        sync("같은 입력 다시(중복 안 생김)", evs + new)
        mod = [dict(x) for x in new]
        mod[0]["date"] = day(27)                              # 날짜 이동
        mod[1]["desc"] = "- 펌웨어 업데이트 v2\n상세"           # 확인 전 설명 변경 → 제목 따라감
        mod[3]["summary"] = f"[점검] {s2} - {gename}"          # 장애 빠짐
        mod[4]["end"] = day(28)                               # 종료일 변경
        sync("날짜·설명·구분·종료일 변경", evs + mod)
        # 확인 대기 건 등록, 하나는 입력 창에서 저장(확인 끝) 뒤 설명 변경
        for (ev_id,) in cx.q("select id from calendar_events where engineer_id=? and event_key=?", GE, f"snap-{gname}-6"):
            no[0] += 1
            st, _ = cx.call(f"{no[0]:02d} {gname} 확인 대기 등록", f"{GB}/calendar/events/{ev_id}/register", "POST",
                            {"kind": "점검", "sub_type": "월간", "site_id": cx.q("select id from sites where engineer_id=? and name=?", GE, s2)[0][0]})
        tid = cx.q("select target_id from calendar_events where engineer_id=? and event_key=?", GE, f"snap-{gname}-2")
        if tid and tid[0][0]:
            ent = cx.client.get(f"{GB}/entries/{tid[0][0]}").json()
            body = {kk: ent.get(kk) for kk in ("types", "title", "day", "time", "site_id", "site_name", "sched_type", "status",
                                               "memo", "worker", "reviewer")}
            body["title"] = "사용자가 고친 제목"
            no[0] += 1
            cx.call(f"{no[0]:02d} {gname} 기술지원 입력 창 저장(확인 끝)", f"{GB}/entries/{tid[0][0]}", "PUT", body)
            mod[1]["desc"] = "- 확인 뒤 바뀐 설명"
            mod[1]["date"] = day(29)
        sync("확인 뒤 설명·날짜 변경", evs + mod)
        # 장애 진행 후 구글에서 지움 → 장애는 남아야 함
        for (iid,) in cx.q("select target_id from calendar_events where engineer_id=? and event_key=?", GE, f"snap-{gname}-3"):
            if iid:
                no[0] += 1
                cx.call(f"{no[0]:02d} {gname} 장애 처리중으로", f"{GB}/incidents/{iid}", "PATCH", {"status": "처리중", "cause": "원인"})
        sync("새 일정 모두 구글에서 삭제", evs)
        done = {k for (k,) in cx.q("select event_key from calendar_events where engineer_id=? and state=? and "
                                   "coalesce(adopted,0)=0", GE, gcal.ST_DONE)}
        inw = [x for x in evs if w[0] <= x["date"] <= w[1] and x["key"] in done]
        if inw:                                               # 동기화 범위 안의 기존 일정 하나를 구글에서 지움
            sync("기존 일정 하나 삭제", [x for x in evs if x["key"] != inw[0]["key"]])

    cx.save(outdir, "steps.json")
    cx.result = {}
    _snap_all(cx)
    cx.save(outdir, "snapshot.json")
    with open(os.path.join(outdir, "labels.json"), "w") as f:
        json.dump(sorted(cx.labels.values()), f, ensure_ascii=False, indent=1)


# ── diff ─────────────────────────────────────────────────
def _walk(a, b, path, out):
    if type(a) != type(b):
        out.append((path, a, b)); return
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b), key=str):
            if k not in a:   out.append((f"{path}.{k}", "<없음>", b[k]))
            elif k not in b: out.append((f"{path}.{k}", a[k], "<없음>"))
            else: _walk(a[k], b[k], f"{path}.{k}", out)
    elif isinstance(a, list):
        if len(a) != len(b):
            out.append((f"{path} (개수 {len(a)}→{len(b)})", a, b)); return
        for n, (x, y) in enumerate(zip(a, b)):
            _walk(x, y, f"{path}[{n}]", out)
    elif a != b:
        out.append((path, a, b))


def diff(a_dir, b_dir, name="snapshot.json"):
    A = json.load(open(os.path.join(a_dir, name)))
    B = json.load(open(os.path.join(b_dir, name)))
    only_a, only_b = sorted(set(A) - set(B)), sorted(set(B) - set(A))
    changed = []
    for k in sorted(set(A) & set(B)):
        d = []
        _walk(A[k], B[k], "", d)
        if d:
            changed.append((k, d))
    short = lambda v: (json.dumps(v, ensure_ascii=False, default=str)[:160])
    print(f"응답 {len(A)} / {len(B)}개 · 같음 {len(set(A) & set(B)) - len(changed)} · 다름 {len(changed)}"
          f" · A에만 {len(only_a)} · B에만 {len(only_b)}")
    for k in only_a: print("  A에만:", k)
    for k in only_b: print("  B에만:", k)
    for k, d in changed:
        print(f"\n■ {k}  ({len(d)}곳)")
        for p, x, y in d[:8]:
            print(f"   {p}\n     A: {short(x)}\n     B: {short(y)}")
    return 1 if (changed or only_a or only_b) else 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "freeze" and len(sys.argv) == 3:
        freeze(sys.argv[2])
    elif cmd == "prepare" and len(sys.argv) == 5:
        prepare(sys.argv[2], sys.argv[3], sys.argv[4])
    elif cmd == "scenario" and len(sys.argv) == 4:
        scenario(sys.argv[2], sys.argv[3])
    elif cmd == "run" and len(sys.argv) == 4:
        run(sys.argv[2], sys.argv[3])
    elif cmd == "diff" and len(sys.argv) in (4, 5):
        sys.exit(diff(*sys.argv[2:]))
    else:
        sys.exit(__doc__)
