"""보안 권고 (routers/vulns.py): 출처 읽기, 관심 제품 붙이기, 내 장비 맞추기, 확인 상태, 대시보드 할 일."""
import uuid
from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException

import database
from routers import vulns


def test_parse_vmware():
    rows = vulns.parse_vmware({"data": {"list": [{
        "title": "VMSA-2026-0011: VMware ESX, vCenter updates address multiple vulnerabilities (CVE-2026-1, CVE-2026-12345)",
        "affectedCve": "CVE-2026-12345, cve-2026-23456", "published": "24 November 2026", "severity": "CRITICAL",
        "updated": "2026-12-02T08:01:22.97", "notificationUrl": "https://x/1", "workAround": "None", "supportProducts": "VMware Cloud Foundation"}]}})
    r = rows[0]
    assert (r["ext_id"], r["published"], r["severity"], r["updated"]) == ("VMSA-2026-0011", "2026-11-24", "critical", "2026-12-02 08:01")
    assert r["cves"] == ["CVE-2026-12345", "CVE-2026-23456"]
    assert r["title"] == "VMSA-2026-0011: VMware ESX, vCenter 업데이트 — 여러 취약점"
    assert "우회 방법: 없음" in r["summary"] and "원문 제목: VMSA-2026-0011: VMware ESX" in r["summary"]
    assert vulns.product_tags(r["text"]) == ["esxi", "vcenter", "vmware"]


def test_parse_kisa_rss_and_detail():
    rss = b"""<?xml version="1.0"?><rss><channel><title>t</title>
      <item><title><![CDATA[ IBM \xec\xa0\x9c\xed\x92\x88 ]]></title>
        <link><![CDATA[ https://www.boho.or.kr/kr/bbs/view.do?bbsId=B0000133&nttId=73300 ]]></link><pubDate><![CDATA[ 2026-12-04 ]]></pubDate></item>
      <item><title>no link</title><link>https://example.com</link></item></channel></rss>"""
    rows = vulns.parse_kisa_rss(rss)
    assert len(rows) == 1 and rows[0]["ext_id"] == "73300" and rows[0]["published"] == "2026-12-04"
    html = """<html><body><div class="content_html">\xa0□ 개요 o IBM社는 보안 업데이트 발표 □ 설명
      o IBM AIX, VIOS에서 발생하는 취약점(CVE-2026-118955) [1] □ 참고사이트 [1] https://ibm.com</div></body></html>""".encode()
    body = vulns.parse_kisa_detail(html)
    assert body.split("\n")[0] == "□ 개요" and "참고" not in body and "o IBM AIX, VIOS에서 발생하는 취약점(CVE-2026-118955) [1]" in body
    assert vulns._cves(body) == ["CVE-2026-118955"]


def test_product_tags_body_only_narrows():
    # 관심 회사가 아닌 글은 본문에 Windows·Linux 가 나와도 붙이지 않는다
    assert vulns.product_tags("TeamViewer 제품 보안 업데이트 권고", "Windows, Linux 용 TeamViewer") == []
    assert vulns.product_tags("Spring 제품 보안 업데이트 권고", "VMware Tanzu Spring") == []
    # 관심 회사 글이면 본문으로 제품을 좁힌다
    assert vulns.product_tags("IBM 제품 보안 업데이트 권고", "IBM AIX, VIOS에서 발생") == ["aix", "vios", "ibm"]
    assert vulns.product_tags("Microsoft 12월 보안 업데이트", "Windows Server 2022") == ["windows", "microsoft"]


def test_parse_kev_filters_interest_and_age():
    today = "2026-12-06"
    old = (datetime(2026, 12, 6) - timedelta(days=vulns.KEV_DAYS + 1)).strftime("%Y-%m-%d")
    data = {"vulnerabilities": [
        {"cveID": "CVE-2026-1", "vendorProject": "VMware", "product": "ESXi", "vulnerabilityName": "x", "dateAdded": "2026-12-01",
         "requiredAction": "Apply updates", "dueDate": "2026-12-22", "knownRansomwareCampaignUse": "Known"},
        {"cveID": "CVE-2026-2", "vendorProject": "Acme", "product": "Widget", "vulnerabilityName": "y", "dateAdded": "2026-12-01"},
        {"cveID": "CVE-2020-3", "vendorProject": "VMware", "product": "vCenter", "vulnerabilityName": "z", "dateAdded": old},
    ]}
    rows, allc = vulns.parse_kev(data, today)
    assert [r["ext_id"] for r in rows] == ["CVE-2026-1"]
    assert allc == {"CVE-2026-1", "CVE-2026-2", "CVE-2020-3"}
    assert "필요한 조치: 제조사 안내에 따라 업데이트(패치)를 적용하세요." in rows[0]["summary"] and "랜섬웨어" in rows[0]["summary"]


def _dev(db, site, name, os="", model="", status="운영중"):
    d = database.Device(id=str(uuid.uuid4()), site_id=site.id, name=name, os=os, model=model, status=status)
    db.add(d)
    db.commit()
    return d


def test_device_matches(db, eng, make_site):
    s = make_site()
    arch = make_site("보관병원", archived=True)
    _dev(db, s, "esx01", os="ESXi 8.0")
    _dev(db, s, "aix01", os="7200-05-06-2220")
    _dev(db, s, "hmc", os="V10R2M1030")
    _dev(db, s, "sw1", model="Brocade G620")
    _dev(db, s, "old-esx", os="ESXi 6.7", status="철수")
    _dev(db, arch, "esx-arch", os="ESXi 7.0")
    m = vulns.device_matches(db, eng.id)
    assert [d["name"] for d in m["esxi"]] == ["esx01"]          # 철수·보관 사이트 제외
    assert [d["name"] for d in m["aix"]] == ["aix01"]           # oslevel 모양도 AIX
    assert [d["name"] for d in m["hmc"]] == ["hmc"]
    assert [d["name"] for d in m["brocade"]] == ["sw1"]
    assert m["windows"] == []


def test_save_revised_and_exploited(db):
    now = "2026-12-06 10:00:00"
    row = {"ext_id": "VMSA-1", "title": "VMSA-1: VMware ESXi", "url": "u", "published": "2026-12-01", "updated": "2026-12-01 10:00",
           "severity": "critical", "cves": ["CVE-1"], "text": "VMware ESXi", "summary": ""}
    assert vulns._save(db, "vmware", [row], now) == 1
    db.commit()
    assert vulns._save(db, "vmware", [dict(row, updated="2026-12-03 09:00")], "2026-12-07 10:00:00") == 0
    a = db.get(database.VulnAdvisory, "vmware:VMSA-1")
    assert a.revised_at == "2026-12-07 10:00:00" and a.first_seen == now and a.products == "esxi,vmware"


def test_check_status_and_todo(db, eng, make_site):
    s = make_site()
    _dev(db, s, "esx01", os="ESXi 8.0")
    today = datetime.now().strftime("%Y-%m-%d")
    for i, (title, pub) in enumerate([("VMware ESXi", today), ("VMware Workstation", today), ("VMware ESXi old", "2020-01-01")]):
        vulns._save(db, "vmware", [{"ext_id": f"V{i}", "title": title, "url": "", "published": pub, "updated": "",
                                    "severity": "", "cves": [], "text": title, "summary": ""}], today + " 00:00:00")
    db.commit()
    # 내 장비(ESXi)에 해당 + 최근 30일 + 미확인 → 할 일. Workstation 은 장비 없음, 2020년 글은 기간 밖
    assert vulns.todo_counts(db, eng.id) == {"unchecked": ["V0"], "action": 0}
    with pytest.raises(HTTPException):
        vulns.set_check(eng.id, "vmware:V0", vulns.CheckIn(status="모름"), db)
    with pytest.raises(HTTPException):
        vulns.set_check(eng.id, "vmware:없음", vulns.CheckIn(status="조치 필요"), db)
    vulns.set_check(eng.id, "vmware:V0", vulns.CheckIn(status="조치 필요", memo=" 다음 주 패치 "), db)
    c = db.get(database.VulnCheck, (eng.id, "vmware:V0"))
    assert (c.status, c.memo) == ("조치 필요", "다음 주 패치")
    assert vulns.todo_counts(db, eng.id) == {"unchecked": [], "action": 1}
    vulns.set_check(eng.id, "vmware:V0", vulns.CheckIn(status=""), db)          # 미확인으로 되돌림
    assert db.get(database.VulnCheck, (eng.id, "vmware:V0")) is None
    d = vulns.list_vulns(eng.id, 365, db)
    assert [x["ext_id"] for x in d["items"]] == ["V1", "V0"] and d["items"][1]["check"] is None


def test_korean_titles_and_summary():
    import vuln_ko as K
    assert K.vmware_title("VMSA-2026-0010: Apache HTTP Server mod_http2 heap corruption remote code execution vulnerability (CVE-2026-1)") \
        == "VMSA-2026-0010: Apache HTTP Server mod_http2 — 힙 메모리 손상·원격 코드 실행 취약점"
    assert K.vmware_title("VMSA-2026-0007: VMware Workstation and Fusion updates address integer-overflow and buffer overflow vulnerabilities (CVE-1, CVE-2)") \
        == "VMSA-2026-0007: VMware Workstation, Fusion 업데이트 — 정수 오버플로·버퍼 오버플로 취약점"
    # 긴 이름이 먼저 걸려 짧은 이름(인증 우회)이 겹쳐 나오지 않음
    assert K.kev_title("Broadcom", "VMware vCenter", "VMWare vCenter Authentication Bypass Using an Alternate Path or Channel Vulnerability") \
        == "Broadcom VMware vCenter — 다른 경로를 이용한 인증 우회 취약점"
    assert K.kev_title("Microsoft", "Windows", "Microsoft Windows Unknown Thing Vulnerability", "allows remote code execution") \
        == "Microsoft Windows — 원격 코드 실행 취약점"          # 이름에 없으면 설명에서
    s = K.kev_summary({"vulnerabilityName": "X OS Command Injection Vulnerability", "dateAdded": "2026-11-25",
                       "shortDescription": "X contains a flaw that allows an unauthenticated remote attacker to execute arbitrary commands as root.",
                       "requiredAction": "The impacted product is end-of-life and should be disconnected if still in use."})
    lines = s.split("\n")
    assert "유형: OS 명령어 삽입 취약점" in lines and "공격 조건: 인증 없이 · 원격(네트워크)" in lines
    assert "공격 결과: 임의 코드·명령 실행 (root·SYSTEM 권한)" in lines
    assert "필요한 조치: 지원이 끝난 제품입니다. 아직 쓰고 있다면 네트워크에서 분리하세요." in lines
    assert lines[-2] == "원문 (영어): X OS Command Injection Vulnerability"


def _vmsa(db, ext_id, title, pub, severity="critical"):
    vulns._save(db, "vmware", [{"ext_id": ext_id, "title": title, "url": "https://example.com/" + ext_id, "published": pub,
                                "updated": "", "severity": severity, "cves": ["CVE-2026-1"], "text": title, "summary": ""}],
                pub + " 00:00:00")
    db.commit()


def test_site_issues_auto_and_status_follow_check(db, eng, make_site):
    """확인할 권고 → 해당 장비가 있는 사이트마다 이슈 1건, 확인 상태 저장 → 이슈 상태, 지운 이슈는 다시 안 만듦."""
    a, b, c = make_site("가나병원"), make_site("다라은행"), make_site("마바전자")
    _dev(db, a, "esx01", os="ESXi 8.0"); _dev(db, a, "esx02", os="ESXi 8.0")
    _dev(db, b, "esx11", os="ESXi 7.0"); _dev(db, c, "db01", os="Rocky Linux 9")
    today = datetime.now().strftime("%Y-%m-%d")
    _vmsa(db, "VMSA-1", "VMware ESXi 업데이트", today)
    _vmsa(db, "VMSA-0", "VMware ESXi old", "2020-01-01")          # 30일 밖 → 이슈 없음
    assert vulns.sync_issues(db, eng.id) == 2
    iss = db.query(database.Issue).filter(database.Issue.engineer_id == eng.id).all()
    by = {i.site_id: i for i in iss}
    assert set(by) == {a.id, b.id}
    ia = by[a.id]
    assert ia.severity == "긴급" and ia.status == "오픈" and ia.title.startswith("[보안 권고]")
    assert "esx01" in ia.body and "esx02" in ia.body and "esx11" not in ia.body and "example.com/VMSA-1" in ia.body
    assert vulns.sync_issues(db, eng.id) == 0                       # 두 번 만들지 않음
    # 팝업 목록 = 같은 기준, 사이트별 장비
    p = vulns.list_pending(eng.id, db)
    assert [x["ext_id"] for x in p["items"]] == ["VMSA-1"]
    assert sorted((s["name"], len(s["devices"])) for s in p["items"][0]["sites"]) == [("가나병원", 2), ("다라은행", 1)]
    # 확인 상태 → 이슈 상태
    adv = "vmware:VMSA-1"
    vulns.set_check(eng.id, adv, vulns.CheckIn(status="조치 필요"), db)
    assert {i.status for i in iss} == {"처리중"}
    vulns.set_check(eng.id, adv, vulns.CheckIn(status="조치 완료"), db)
    assert {i.status for i in iss} == {"완료"}
    assert vulns.list_pending(eng.id, db)["items"] == []          # 확인하면 팝업에서 빠짐
    vulns.set_check(eng.id, adv, vulns.CheckIn(status=""), db)    # 미확인으로 되돌리면 다시 오픈
    assert {i.status for i in iss} == {"오픈"}
    # 사용자가 지운 이슈는 다시 만들지 않음, 새로 해당 장비가 생긴 사이트는 새로 만듦
    db.delete(by[b.id]); db.commit()
    _dev(db, c, "esx21", os="VMware ESXi 8.0U2")
    assert vulns.sync_issues(db, eng.id) == 1
    assert db.query(database.Issue).filter(database.Issue.site_id == c.id).count() == 1
    vulns.set_check(eng.id, adv, vulns.CheckIn(status="해당 없음"), db)   # 지운 이슈가 있어도 오류 없음
    assert db.get(database.Issue, ia.id).status == "완료"


def test_site_issues_not_for_checked_or_other_engineer(db, eng, make_site):
    s = make_site()
    _dev(db, s, "esx01", os="ESXi 8.0")
    today = datetime.now().strftime("%Y-%m-%d")
    _vmsa(db, "VMSA-2", "VMware ESXi 업데이트", today, severity="medium")
    vulns.set_check(eng.id, "vmware:VMSA-2", vulns.CheckIn(status="해당 없음"), db)   # 이미 확인 → 이슈 없음
    assert vulns.sync_issues(db, eng.id) == 0
    _vmsa(db, "VMSA-3", "VMware ESXi 다른 업데이트", today, severity="medium")
    other = database.Engineer(id=str(uuid.uuid4()), name="다른사람")
    db.add(other); db.commit()
    assert vulns.sync_issues(db, other.id) == 0                     # 장비가 없는 엔지니어
    assert vulns.sync_issues(db, eng.id) == 1
    assert db.query(database.Issue).one().severity == "보통"


def test_site_list_counts_vuln_issues_apart(db, eng, make_site):
    """사이트 목록·개요: 보안 권고가 만든 이슈는 '이슈'(open_issues)에 세지 않고 vuln_issues 로 따로, 개요에서는 직접 이슈 뒤로."""
    from routers import sites
    a = make_site("가나병원")
    _dev(db, a, "esx01", os="ESXi 8.0")
    _vmsa(db, "VMSA-1", "VMware ESXi 업데이트", datetime.now().strftime("%Y-%m-%d"))
    assert vulns.sync_issues(db, eng.id) == 1
    db.add(database.Issue(id=str(uuid.uuid4()), engineer_id=eng.id, site_id=a.id, title="디스크 교체",
                          severity="보통", status="오픈", created_at="2099-01-01"))
    db.add(database.Issue(id=str(uuid.uuid4()), engineer_id=eng.id, site_id=a.id, title="끝난 일",
                          severity="보통", status="완료"))
    db.commit(); db.expire_all()
    row = sites.list_sites(eng.id, db)[0]
    assert (row["open_issues"], row["vuln_issues"]) == (1, 1)
    ov = sites.site_overview(eng.id, a.id, db)
    assert [(i["title"][:6], i["vuln"]) for i in ov["issues"]] == [("디스크 교체", False), ("[보안 권고", True)]


def test_dashboard_marks_vuln_issues_auto(db, eng, make_site):
    """대시보드: 보안 권고가 만든 이슈는 auto=True (화면은 직접 등록한 이슈만 목록, 자동 이슈는 건수 한 줄)."""
    from routers import dashboard
    a = make_site("가나병원")
    _dev(db, a, "esx01", os="ESXi 8.0")
    _vmsa(db, "VMSA-1", "VMware ESXi 업데이트", datetime.now().strftime("%Y-%m-%d"))
    assert vulns.sync_issues(db, eng.id) == 1
    db.add(database.Issue(id=str(uuid.uuid4()), engineer_id=eng.id, site_id=a.id, title="디스크 교체",
                          severity="보통", status="오픈", created_at="2099-01-01"))
    db.commit(); db.expire_all()
    d = dashboard.get_dashboard(eng.id, db)
    assert sorted((i["title"][:6], i["auto"]) for i in d["issues_all"]) == [("[보안 권고", True), ("디스크 교체", False)]
