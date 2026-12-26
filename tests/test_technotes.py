"""기술 노트 — 수정일·고정·정렬, 태그 정리, 작업 기록(Entry) → 노트 초안·연결, 분류 어림."""
import io
import json
import os
import time

import pytest
from fastapi import HTTPException
from starlette.datastructures import UploadFile

import database
from database import EntryFile, TechNote
from routers import issuedocs as idoc
from routers.entries import EntryIn, _save
from routers.technotes import (TechNoteIn, TechNoteUpdate, create_tech_note, update_tech_note, get_tech_notes,
                               delete_tech_note, technote_draft, guess_category)


def new(db, eng, title="노트", **kw):
    return create_tech_note(eng.id, TechNoteIn(title=title, body=kw.pop("body", "본문"), **kw), db)


def test_create_sets_dates_and_cleans_tags(db, eng):
    n = new(db, eng, tags=" #Linux, DB,linux , ,#DB")
    assert n["created_at"] and n["updated_at"] == n["created_at"]
    assert n["tags"] == "Linux, DB, linux"          # '#'·빈칸·겹친 것 정리 (대소문자는 다른 태그)
    assert n["pinned"] is False and n["entry_id"] == "" and n["entry"] is None


def test_empty_body_rejected(db, eng):
    with pytest.raises(HTTPException) as e:
        new(db, eng, body="  \n ")
    assert e.value.status_code == 400


def test_missing_category_is_etc(db, eng):
    """분류를 null·빈 값으로 보내면 그대로 저장하지 않고 '기타' (화면 선택지에 없는 값이 남지 않게)."""
    assert new(db, eng, category=None)["category"] == "기타"
    assert new(db, eng, category="")["category"] == "기타"
    with pytest.raises(HTTPException):
        new(db, eng, category="아무거나")


def test_pin_does_not_touch_updated_at(db, eng):
    n = new(db, eng)
    time.sleep(0.002)
    p = update_tech_note(eng.id, n["id"], TechNoteUpdate(pinned=True), db)
    assert p["pinned"] is True and p["updated_at"] == n["updated_at"]
    same = update_tech_note(eng.id, n["id"], TechNoteUpdate(title=" 노트 ", body="본문"), db)   # 값이 같으면 수정 아님
    assert same["updated_at"] == n["updated_at"]
    time.sleep(0.002)
    u = update_tech_note(eng.id, n["id"], TechNoteUpdate(body="고친 본문"), db)
    assert u["updated_at"] > n["updated_at"] and u["created_at"] == n["created_at"]


def test_list_order_pinned_then_recent(db, eng):
    a = new(db, eng, "가")
    time.sleep(0.002)
    b = new(db, eng, "나")
    time.sleep(0.002)
    c = new(db, eng, "다")
    time.sleep(0.002)
    update_tech_note(eng.id, a["id"], TechNoteUpdate(body="가 고침"), db)       # 가 = 가장 최근 수정
    update_tech_note(eng.id, b["id"], TechNoteUpdate(pinned=True), db)          # 나 = 고정
    assert [n["title"] for n in get_tech_notes(eng.id, "", db)] == ["나", "가", "다"]


def _entry(db, eng, site, **kw):
    data = EntryIn(types=kw.pop("types", ["기술지원"]), title=kw.pop("title", "작업"), day="2026-12-02",
                   site_id=site.id, status="완료", **kw)
    return _save(db, eng.id, data, None)


def test_draft_from_incident_entry(db, eng, make_site):
    s = make_site("가나병원")
    r = _entry(db, eng, s, types=["기술지원", "장애처리"], title="DB01 디스크 교체",
               inc_device="DB01", symptom="디스크 LED 주황", cause="HDD 불량", action="핫스왑 교체 후 리빌드",
               inc_parts=[{"name": "600GB SAS HDD", "part_no": "00YK013", "qty": 1, "old_sn": "A|1", "new_sn": "B2"}],
               mop_content=json.dumps([{"task": "리빌드 확인", "detail": "storcli /c0 show rebuild", "time": "10분"}]))
    d = technote_draft(eng.id, r["id"], db)
    assert d["title"] == "DB01 디스크 교체" and d["entry_id"] == r["id"]
    assert d["category"] == "HW장애/교체"                      # 사용 파트가 있으면 부품 교체
    assert d["tags"] == "가나병원, 장애처리"
    body = d["body"]
    for part in ("2026-12-02", "가나병원", "장비 DB01", "## 장애 증상", "HDD 불량", "## 조치 내용",
                 "| 600GB SAS HDD | 00YK013 | 1 | A\\|1 | B2 |", "### 1. 리빌드 확인 (소요 10분)", "storcli /c0 show rebuild"):
        assert part in body
    assert d["existing"] == []


def test_note_linked_to_entry(db, eng, make_site):
    s = make_site("가나병원")
    r = _entry(db, eng, s, title="vCenter 패치", memo="vCenter 8.0 U3 패치 적용")
    d = technote_draft(eng.id, r["id"], db)
    assert d["category"] == "펌웨어/패치"
    n = create_tech_note(eng.id, TechNoteIn(title=d["title"], body=d["body"], category=d["category"], entry_id=r["id"]), db)
    assert n["entry"] == {"id": r["id"], "day": "2026-12-02", "title": "vCenter 패치", "site": "가나병원"}
    assert [x["id"] for x in technote_draft(eng.id, r["id"], db)["existing"]] == [n["id"]]
    assert [x["id"] for x in get_tech_notes(eng.id, r["id"], db)] == [n["id"]]
    delete_tech_note(eng.id, n["id"], db)
    assert technote_draft(eng.id, r["id"], db)["existing"] == []


def test_note_entry_must_be_mine(db, eng):
    with pytest.raises(HTTPException) as e:
        new(db, eng, entry_id="없는-작업")
    assert e.value.status_code == 404
    with pytest.raises(HTTPException):
        technote_draft(eng.id, "없는-작업", db)


@pytest.mark.parametrize("text, cat", [
    ("RHEL 9 설치 및 커널 파라미터 설정", "OS/서버구축"),
    ("FC 스위치 조닝 변경, LUN 매핑", "Storage/SAN"),
    ("XCC 펌웨어 업데이트", "펌웨어/패치"),
    ("코어 스위치 VLAN 추가, 케이블 정리", "네트워크/케이블"),
    ("파워 서플라이 불량 교체", "HW장애/교체"),
    ("정기 회의", "기타"),
    ("cost 검토 (os 아님)", "OS/서버구축"),          # 영문은 단어 단위: 'cost' 의 'os' 는 세지 않음
    ("cost 검토", "기타"),
])
def test_guess_category(text, cat):
    assert guess_category(text) == cat


# ── 첨부 파일 (entry_files kind=note) ──
@pytest.fixture
def uploads(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "UPLOAD_ROOT", str(tmp_path))
    return tmp_path


def attach(db, eng, note_id, name="setup.sh", data=b"#!/bin/bash\necho ok\n"):
    return idoc.upload_note_file(eng.id, note_id, UploadFile(file=io.BytesIO(data), filename=name), db)


def test_attach_view_replace_delete(db, eng, uploads):
    n = new(db, eng)
    assert n["files"] == []
    d = attach(db, eng, n["id"])
    assert d["doc_kind"] == "note" and d["entry_id"] == n["id"]
    got = get_tech_notes(eng.id, "", db)[0]
    assert [f["filename"] for f in got["files"]] == ["setup.sh"] and got["updated_at"] == n["updated_at"]
    assert update_tech_note(eng.id, n["id"], TechNoteUpdate(pinned=True), db)["files"]          # 고정해도 첨부가 응답에 남음
    v = idoc.view_issue_doc(eng.id, d["id"], db)
    assert v["kind"] == "text" and "echo ok" in v["text"]
    r = idoc.replace_issue_doc(eng.id, d["id"], UploadFile(file=io.BytesIO(b"Get-Disk"), filename="new.ps1"), db)
    assert r["filename"] == "new.ps1" and len(os.listdir(uploads / eng.id / "entries")) == 1     # 예전 파일은 지움
    idoc.delete_issue_doc(eng.id, d["id"], db)
    assert idoc.list_note_files(eng.id, n["id"], db) == [] and not os.listdir(uploads / eng.id / "entries")


def test_attachments_stay_out_of_issue_docs(db, eng, uploads):
    attach(db, eng, new(db, eng)["id"])
    assert idoc.list_issue_docs(eng.id, "", False, db) == []
    assert idoc.issue_doc_links(eng.id, db)["ids"] == {} and idoc.follow_count(db, eng.id)[0] == 0


def test_attach_checks(db, eng, uploads):
    n = new(db, eng)
    for name, data, code in (("a.exe", b"x", 400), ("a.html", b"x", 400), ("a.txt", b"", 400)):
        with pytest.raises(HTTPException) as e:
            attach(db, eng, n["id"], name, data)
        assert e.value.status_code == code
    with pytest.raises(HTTPException) as e:
        attach(db, eng, "tn-없음")
    assert e.value.status_code == 404
    with pytest.raises(HTTPException) as e:                       # 남의 노트에는 못 붙임
        idoc.upload_note_file("다른사람", n["id"], UploadFile(file=io.BytesIO(b"x"), filename="a.txt"), db)
    assert e.value.status_code == 404
    with pytest.raises(HTTPException):                            # 스크립트는 기술 노트만 — 이슈 문서 허용 목록은 그대로
        idoc._receive(eng.id, UploadFile(file=io.BytesIO(b"x"), filename="a.sh"))


def test_delete_note_removes_only_its_files(db, eng, uploads):
    a, b = new(db, eng, "가"), new(db, eng, "나")
    attach(db, eng, a["id"])
    keep = attach(db, eng, b["id"])
    delete_tech_note(eng.id, a["id"], db)
    assert [f.id for f in db.query(EntryFile).all()] == [keep["id"]]
    assert len(os.listdir(uploads / eng.id / "entries")) == 1


def test_startup_prune_keeps_note_files(db, eng, uploads):
    """시작할 때 주인 없는 파일 정리: 노트가 있으면 남기고(노트 id 는 entries 에 없음), 노트가 없으면 지운다."""
    n = new(db, eng)
    attach(db, eng, n["id"])
    db.commit()
    database._prune_entry_files()
    db.expire_all()
    assert db.query(EntryFile).count() == 1 and len(os.listdir(uploads / eng.id / "entries")) == 1
    db.query(TechNote).filter(TechNote.id == n["id"]).delete()
    db.commit()
    database._prune_entry_files()
    db.expire_all()
    assert db.query(EntryFile).count() == 0 and not os.listdir(uploads / eng.id / "entries")
