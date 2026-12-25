"""점검표 보관 (routers/checkscan.py): 파일 이름 해석·사이트 맞추기·수동 수집(NAS 저장·복합기에서 지움·같은 달 _1 _2 _3 을 하나로 합침)·NAS 목록.
NAS 가 유일한 저장소 — 포털 DB 에는 점검표 줄이 생기지 않는다."""
import io, json, types
from datetime import datetime, timedelta
from urllib.parse import quote, unquote

import pytest
from fastapi import HTTPException
from pypdf import PdfReader, PdfWriter

import database
from routers import checkscan as cs

NOW = datetime(2026, 12, 31, 18, 30)


def _pdf(pages=1, width=200) -> bytes:
    w = PdfWriter()
    for _ in range(pages): w.add_blank_page(width=width, height=200)
    b = io.BytesIO(); w.write(b); return b.getvalue()


class FakeShare:
    def __init__(self, files):
        self.files = dict(files)            # 이름 → (bytes, mtime)
        self.deleted = []
    def list(self):
        return [{"name": n, "size": len(d), "mtime": t} for n, (d, t) in self.files.items()]
    def read(self, name): return self.files[name][0]
    def delete(self, name): self.files.pop(name); self.deleted.append(name)


class FakeNas:
    """nas_dir 아래 파일을 dict 로: 'a/b/c.pdf' → bytes."""
    def __init__(self, fail_put=False): self.files, self.fail_put = {}, fail_put
    def tree(self, parts):
        pre = "/".join(parts) + "/"
        return [{"parts": k[len(pre):].split("/"), "size": len(v), "modified": "2026-12-31 18:30"}
                for k, v in self.files.items() if k.startswith(pre)]
    def get(self, parts): return self.files["/".join(parts)]
    def put(self, parts, data):
        if self.fail_put: raise RuntimeError("연결 안 됨")
        self.files["/".join(parts)] = data; return "점검표/" + "/".join(parts)
    def delete(self, parts): self.files.pop("/".join(parts), None)
    def close(self): pass


def _pages(nas, key): return len(PdfReader(io.BytesIO(nas.files[key])).pages)


@pytest.mark.parametrize("name,exp", [
    ("가나병원_12_점검표.pdf", ("가나병원", "2026-12")),
    ("가나 병원_12월_점검표_2.pdf", ("가나 병원", "2026-12")),
    ("가나병원_3_점검표 (2).PDF", ("가나병원", "2026-03")),
    ("가나병원_2025-07_점검표.pdf", ("가나병원", "2025-07")),
    ("가나병원_202511_점검표.pdf", ("가나병원", "2025-11")),
    ("가나병원_10월_점검표.pdf.pdf", ("가나병원", "2026-10")),      # 확장자 숨김 상태에서 이름 바꾼 것
    ("가나병원_정보센터_06월_점검표.pdf", ("가나병원_정보센터", "2026-06")),
    ("SCAN_20261214_093012.pdf", None),
    ("가나병원_13_점검표.pdf", None),
    ("가나병원_12_보고서.pdf", None),
])
def test_parse_name(name, exp):
    assert cs.parse_name(name, NOW) == exp


def test_year_from_month():
    jan = datetime(2027, 1, 3)
    assert cs.parse_name("가나병원_12_점검표.pdf", jan) == ("가나병원", "2026-12")   # 1월에 가져온 12월 = 작년
    assert cs.parse_name("가나병원_1_점검표.pdf", jan) == ("가나병원", "2027-01")


def test_run_puts_on_nas_and_deletes_from_printer(db, eng, make_site):
    make_site("가나 병원")
    make_site("보관 사이트", archived=True)
    old = NOW - timedelta(hours=2)
    share = FakeShare({
        "가나병원_12월_점검표_1.pdf": (_pdf(2, 201), old),
        "가나병원_12월_점검표_3.pdf.pdf": (_pdf(3, 203), old),
        "가나병원_12월_점검표_2.pdf": (_pdf(1, 202), old),
        "가나병원_11월_점검표.pdf": (_pdf(1), old),
        "가나병원_10월_점검표_1.pdf": (_pdf(1), old),       # 번호 붙은 것 하나뿐 → 번호만 뗌
        "다라의원_12_점검표.pdf": (_pdf(1), old),           # 없는 사이트
        "보관사이트_12_점검표.pdf": (_pdf(1), old),         # 보관 사이트는 안 맞춤
        "SCAN_0001.pdf": (_pdf(1), old),                    # 이름 안 바꿈
        "메모.txt": (b"x", old),
    })
    nas = FakeNas()
    res = cs.run(db, eng.id, share, nas, NOW)
    assert len(res["imported"]) == 5 and res["deleted"] == 5 and not res["errors"]
    assert {x["name"] for x in res["skipped"]} == {"다라의원_12_점검표.pdf", "보관사이트_12_점검표.pdf", "SCAN_0001.pdf"}
    assert sorted(share.files) == sorted(["SCAN_0001.pdf", "다라의원_12_점검표.pdf", "메모.txt", "보관사이트_12_점검표.pdf"])
    assert sorted(nas.files) == ["가나 병원/2026/10월/가나병원_10월_점검표.pdf", "가나 병원/2026/11월/가나병원_11월_점검표.pdf",
                                 "가나 병원/2026/12월/가나병원_12월_점검표.pdf"]          # 한 달 = 파일 하나
    merged = PdfReader(io.BytesIO(nas.files["가나 병원/2026/12월/가나병원_12월_점검표.pdf"]))
    assert [round(p.mediabox.width) for p in merged.pages] == [201, 201, 202, 203, 203, 203]   # _1(2쪽) → _2(1쪽) → _3(3쪽)
    assert db.query(database.Report).count() == 0                                         # 포털에는 안 남김
    assert [x["path"] for x in cs.site_files(nas, "가나 병원")] == ["2026/10월/가나병원_10월_점검표.pdf",
        "2026/11월/가나병원_11월_점검표.pdf", "2026/12월/가나병원_12월_점검표.pdf"]

    # 이미 합친 달에 _4 가 들어오면 기존 파일 뒤에 붙임, 번호 없는 같은 이름이 또 와도 덮어쓰지 않고 뒤에 붙임
    share.files["가나병원_12월_점검표_4.pdf"] = (_pdf(1, 204), old)
    share.files["가나병원_11월_점검표.pdf"] = (_pdf(1, 205), old)
    res2 = cs.run(db, eng.id, share, nas, NOW)
    assert len(res2["imported"]) == 2 and not res2["errors"]
    assert sorted(nas.files) == ["가나 병원/2026/10월/가나병원_10월_점검표.pdf", "가나 병원/2026/11월/가나병원_11월_점검표.pdf",
                                 "가나 병원/2026/12월/가나병원_12월_점검표.pdf"]
    assert [round(p.mediabox.width) for p in PdfReader(io.BytesIO(nas.files["가나 병원/2026/12월/가나병원_12월_점검표.pdf"])).pages] \
        == [201, 201, 202, 203, 203, 203, 204]
    assert [round(p.mediabox.width) for p in PdfReader(io.BytesIO(nas.files["가나 병원/2026/11월/가나병원_11월_점검표.pdf"])).pages] == [200, 205]


def test_piece_order_and_names():
    names = ["A_12월_점검표_10.pdf", "A_12월_점검표 (2).pdf", "A_12월_점검표.pdf", "A_12월_점검표_1.pdf"]
    assert sorted(names, key=cs.piece_key) == ["A_12월_점검표.pdf", "A_12월_점검표_1.pdf", "A_12월_점검표 (2).pdf", "A_12월_점검표_10.pdf"]
    assert cs.merged_name(["A_12월_점검표_2.pdf", "A_12월_점검표_1.pdf"], "A", "2026-12") == "A_12월_점검표.pdf"
    assert cs.merged_name(["스캔1.pdf", "스캔2.pdf"], "가나", "2026-05") == "가나_05월_점검표.pdf"
    assert cs.free_name("A_12월_점검표.pdf", ["A_12월_점검표.pdf"]) == "A_12월_점검표_1.pdf"
    assert cs.free_name("A_12월_점검표_1.pdf", ["A_12월_점검표.pdf"]) == "A_12월_점검표_1.pdf"


def test_nas_failure_keeps_printer_file(db, eng, make_site):
    make_site("가나병원")
    share = FakeShare({"가나병원_12_점검표.pdf": (_pdf(1), NOW - timedelta(hours=1))})
    res = cs.run(db, eng.id, share, FakeNas(fail_put=True), NOW)
    assert res["imported"] == [] and "NAS 저장 실패" in res["skipped"][0]["reason"]
    assert list(share.files) == ["가나병원_12_점검표.pdf"] and not share.deleted
    res = cs.run(db, eng.id, share, None, NOW)                                 # NAS 미설정 → 아무것도 안 함
    assert res["imported"] == [] and "NAS" in res["errors"][0] and list(share.files)


def test_bad_pdf_skipped(db, eng, make_site):
    make_site("가나병원")
    share = FakeShare({"가나병원_12_점검표.pdf": (b"not a pdf", NOW - timedelta(hours=1))})
    res = cs.run(db, eng.id, share, FakeNas(), NOW)
    assert res["imported"] == [] and "PDF" in res["skipped"][0]["reason"]
    assert "가나병원_12_점검표.pdf" in share.files


def test_site_api_upload_list_delete(db, eng, make_site, monkeypatch):
    s = make_site("가나병원")
    db.add(database.SupportContract(id="c-q", site_id=s.id, kind="자체 유지보수", check_cycle="분기", end_date="2099-12-31"))
    db.commit()                                                     # 점검표 띠 칸은 계약의 점검 주기를 따름
    nas = FakeNas()
    monkeypatch.setattr(cs, "open_nas", lambda st: nas)

    class Up:
        def __init__(self, name, data): self.filename, self.file = name, io.BytesIO(data)
    cs.upload_check(eng.id, s.id, "2026-05", Up("가나병원_05월_점검표_1.pdf", _pdf(2)), db)
    assert list(nas.files) == ["가나병원/2026/05월/가나병원_05월_점검표.pdf"]            # 하나뿐이어도 번호는 뗌
    cs.upload_check(eng.id, s.id, "2026-05", Up("스캔2.pdf", _pdf(1)), db)
    got = cs.list_checks(eng.id, s.id, db)
    assert got["nas"] and got["cycle"] == "분기"
    assert [x["filename"] for x in got["items"]] == ["가나병원_05월_점검표.pdf"]
    assert _pages(nas, "가나병원/2026/05월/가나병원_05월_점검표.pdf") == 3
    r = cs.get_check(eng.id, s.id, "2026/05월/가나병원_05월_점검표.pdf", True, db)
    assert r.body == nas.files["가나병원/2026/05월/가나병원_05월_점검표.pdf"] and r.headers["content-disposition"].startswith("inline")
    for bad in ("../x/05월/a.pdf", "2026/13월/a.pdf", "2026/05월/../../a.pdf", "2026/05월/.."):
        with pytest.raises(HTTPException): cs.get_check(eng.id, s.id, bad, False, db)
    with pytest.raises(HTTPException):                                       # PDF 아님
        cs.upload_check(eng.id, s.id, "2026-05", Up("a.pdf", b"x"), db)
    cs.delete_check(eng.id, s.id, "2026/05월/가나병원_05월_점검표.pdf", db)
    assert nas.files == {} and db.query(database.Report).count() == 0


def test_list_without_nas(db, eng, make_site):
    s = make_site("가나병원")
    assert cs.list_checks(eng.id, s.id, db) == {"cycle": "", "spans": [], "nas": False, "items": [], "error": ""}


def test_settings_keep_password(db, eng):
    r = cs.put_settings(eng.id, cs.SettingIn(smb_path=r"\\192.0.2.5\share", smb_user="scan", smb_password="pw1"), db)
    assert r["smb_has_pw"] and "pw1" not in json.dumps(r)
    st = db.get(database.ScanSetting, eng.id)
    assert st.smb_password.startswith("enc:v1:")
    cs.put_settings(eng.id, cs.SettingIn(smb_path=r"\\192.0.2.5\share", smb_user="scan"), db)
    assert cs.secure_store.decrypt(db.get(database.ScanSetting, eng.id).smb_password) == "pw1"
    with pytest.raises(HTTPException):
        cs.put_settings(eng.id, cs.SettingIn(smb_path="share"), db)


def test_share_uses_person_folder(monkeypatch):
    """주소가 공유 이름까지면 그 안의 엔지니어 이름 폴더, 폴더까지 적었으면 그대로."""
    import sys
    class E:
        def __init__(self, n): self.name = n
        def is_dir(self): return True
    fake = types.SimpleNamespace(ClientConfig=lambda **k: None, register_session=lambda *a, **k: None,
                                 scandir=lambda p: [E("홍길동"), E("다른사람")])
    monkeypatch.setitem(sys.modules, "smbclient", fake)
    assert cs.SmbShare(r"\\192.0.2.5\share", "u", "p", person="홍길동").root == r"\\192.0.2.5\share\홍길동"
    assert cs.SmbShare(r"\\192.0.2.5\share\scan", "u", "p", person="홍길동").root == r"\\192.0.2.5\share\scan"
    with pytest.raises(RuntimeError, match="'없는이름' 폴더가 없습니다"):
        cs.SmbShare(r"\\192.0.2.5\share", "u", "p", person="없는이름")


def test_nas_tree_parses_nextcloud_xml(monkeypatch):
    """Nextcloud PROPFIND 응답(소문자 %ec 인코딩)에서 nas_dir 기준 경로를 뽑는다."""
    n = cs.NasDav("http://nas.example:8080", "user1", "pw", "점검표")
    enc = lambda s: quote(s).lower()
    body = f"""<?xml version="1.0"?><d:multistatus xmlns:d="DAV:">
<d:response><d:href>/remote.php/dav/files/user1/{enc('점검표')}/{enc('가나 병원')}/</d:href><d:propstat><d:prop><d:resourcetype><d:collection/></d:resourcetype></d:prop></d:propstat></d:response>
<d:response><d:href>/remote.php/dav/files/user1/{enc('점검표')}/{enc('가나 병원')}/2026/12{enc('월')}/{enc('가나_12_점검표.pdf')}</d:href><d:propstat><d:prop>
<d:resourcetype/><d:getcontentlength>1234</d:getcontentlength><d:getlastmodified>Thu, 31 Dec 2026 09:30:00 GMT</d:getlastmodified></d:prop></d:propstat></d:response>
</d:multistatus>""".encode()
    class R: status_code = 207; content = body
    monkeypatch.setattr(n.cl, "request", lambda *a, **k: R())
    got = n.tree(["가나 병원"])
    assert [g["parts"] for g in got] == [["2026", "12월", "가나_12_점검표.pdf"]] and got[0]["size"] == 1234
    assert got[0]["modified"].startswith("2026-12-31")
    nas = types.SimpleNamespace(tree=lambda parts: got)
    files = cs.site_files(nas, "가나 병원")
    assert files[0]["path"] == "2026/12월/가나_12_점검표.pdf" and files[0]["period"] == "2026-12"


def test_nas_unreachable_is_explained(db, eng, make_site, monkeypatch):
    """NAS 에 닿지 못하면(httpx 오류) 이유를 알려 줌 — 예전에는 처리되지 않아 '서버 오류' 500."""
    import httpx
    from fastapi import HTTPException
    n = cs.NasDav("http://nas.example:8080", "user1", "pw", "점검표")
    def boom(*a, **k): raise httpx.ConnectError("refused")
    monkeypatch.setattr(n.cl, "request", boom)
    monkeypatch.setattr(cs, "open_nas", lambda st: n)
    s = make_site("가나병원")
    with pytest.raises(HTTPException) as ei:
        cs.get_check(eng.id, s.id, "2026/12월/a.pdf", db=db)
    assert ei.value.status_code == 502 and "접속하지 못했습니다" in ei.value.detail
    assert "접속하지 못했습니다" in cs.list_checks(eng.id, s.id, db=db)["error"]


def test_site_rename_moves_nas_folder(db, eng, make_site, monkeypatch):
    """사이트 이름을 바꾸면 NAS 사이트 폴더도 MOVE — 못 옮기면 nas_warning (이름 바꾸기는 그대로)."""
    from routers import sites
    n = cs.NasDav("http://nas.example:8080", "user1", "pw", "점검표")
    calls, code = [], {"v": 201}
    def req(method, url, **kw):
        calls.append((method, unquote(url), unquote(kw.get("headers", {}).get("Destination", ""))))
        return types.SimpleNamespace(status_code=code["v"])
    monkeypatch.setattr(n.cl, "request", req)
    monkeypatch.setattr(cs, "open_nas", lambda st: n)
    s = make_site("가나병원")
    r = sites.update_site(eng.id, s.id, sites.SiteUpdate(name="가나병원 본원"), db)
    assert r["name"] == "가나병원 본원" and not r["nas_warning"]
    assert calls == [("MOVE", "http://nas.example:8080/remote.php/dav/files/user1/점검표/가나병원",
                      "http://nas.example:8080/remote.php/dav/files/user1/점검표/가나병원 본원")]
    code["v"] = 412
    r = sites.update_site(eng.id, s.id, sites.SiteUpdate(name="가나"), db)
    assert r["name"] == "가나" and "이미 있습니다" in r["nas_warning"]
    calls.clear()
    assert "nas_warning" not in sites.update_site(eng.id, s.id, sites.SiteUpdate(memo="x"), db) and not calls
