"""보안 권고 (정책 및 보안 권고 > 보안 권고) — VMware 긴급 패치 같은 보안 취약점 공지를 하루 한 번 모아 엔지니어마다 확인 상태를 남긴다.

출처 (모두 로그인·키 없이 읽는 공개 자료):
- vmware: Broadcom 보안 권고 목록 API (VMSA, 분류 VC) — 심각도(CRITICAL/IMPORTANT/…)와 CVE 가 있다.
- kisa:   KISA 보호나라 보안공지 RSS(최근 10여 건) + 새 글은 본문을 한 번 읽어 제품 이름·CVE·설명을 뽑는다.
- kev:    CISA KEV(실제 공격에 쓰이는 취약점 목록) — 관심 제품에 맞는 것만 최근 1년치. 다른 출처 권고의 CVE 가
          KEV 에 있으면 그 권고에 exploited(악용 중) 표시.
관심 제품(PRODUCTS)은 제목·본문 글자로 붙이고, 장비 규칙이 있는 제품은 엔지니어의 장비(OS·모델·이름)와 맞춰
'내 장비 n대'를 보여 준다. 확인 상태(vuln_checks)는 엔지니어마다: 해당 없음 / 조치 필요 / 조치 완료 (없으면 미확인).
app.py _vuln_loop 가 1시간마다 refresh_due()(마지막 시도 24시간 지남)를 보고 refresh_all().
"""
import re
import threading
import time
import uuid
from datetime import datetime, timedelta
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

import database
import vuln_ko
from database import Device, Issue, Site, VulnAdvisory, VulnCheck, VulnIssue, VulnSource, get_db

router = APIRouter(prefix="/api/engineers/{eng_id}/vulns", tags=["vulns"])

REFRESH_HOURS = 24
MANUAL_MIN_GAP = 5 * 60
KEV_DAYS = 365             # KEV 는 목록에 들어온 지 1년 안의 것만
TODO_DAYS = 30             # 대시보드 '확인할 것': 최근 30일 안 · 내 장비에 해당 · 미확인
STATUSES = ("해당 없음", "조치 필요", "조치 완료")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) SE-Portal-Vulns/1.0"}

SOURCES = [
    ("vmware", "Broadcom VMware Security Advisories", "https://support.broadcom.com/web/ecx/security-advisory?segment=VC"),
    ("kisa", "KISA 보호나라 보안공지", "https://www.boho.or.kr/kr/bbs/list.do?menuNo=205020&bbsId=B0000133"),
    ("kev", "CISA Known Exploited Vulnerabilities Catalog", "https://www.cisa.gov/known-exploited-vulnerabilities-catalog"),
]
VMW_API = "https://support.broadcom.com/web/ecx/security-advisory/-/securityadvisory/getSecurityAdvisoryList"
KISA_RSS = "https://www.boho.or.kr/kr/rss.do?bbsId=B0000133"
KEV_JSON = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"

# 관심 제품: (키, 이름, 권고 글자 정규식, 장비 규칙 (장비 칸들, 정규식) 또는 None)
# 장비 칸: os / model / name. 장비 규칙이 없는 것은 회사 단위 표시만(글이 너무 넓어 장비 수가 의미 없음).
PRODUCTS = [
    ("esxi", "VMware ESXi", r"\bESXi?\b", (("os",), r"esxi?")),
    ("vcenter", "VMware vCenter", r"vCenter", (("os", "model", "name"), r"vcenter|vcsa")),
    ("vmware", "VMware", r"VMware|VMSA", None),
    ("windows", "Windows", r"Windows", (("os",), r"windows")),
    ("hyperv", "Hyper-V", r"Hyper-?V", (("os",), r"hyper\s*-?\s*v")),
    ("microsoft", "Microsoft", r"Microsoft|MS社", None),
    ("rhel", "Red Hat", r"Red\s?Hat|\bRHEL\b", (("os",), r"red\s?hat|\brhel")),
    ("linux", "Linux", r"\bLinux\b|리눅스|Rocky|Ubuntu|CentOS", (("os",), r"linux|\brhel|red\s?hat|rocky|centos|ubuntu|suse|debian")),
    ("aix", "IBM AIX", r"\bAIX\b", (("os",), r"\baix\b|^\d{4}-\d{2}-\d{2}")),
    ("vios", "IBM VIOS", r"\bVIOS\b|PowerVM|Virtual I/O Server", (("os", "name"), r"\bvios\b")),
    ("hmc", "IBM HMC", r"\bHMC\b|Hardware Management Console", (("os", "model", "name"), r"\bhmc\b|^v\d+\s*r\d+")),
    ("powervc", "IBM PowerVC", r"PowerVC", (("os", "name"), r"powervc")),
    ("ibm_storage", "IBM 스토리지", r"Storage Virtualize|Spectrum Virtualize|FlashSystem|SAN Volume Controller|Storwize|\bV[57]000\b",
     (("model", "name"), r"v[579]000|flashsystem|storwize|\bsvc\b|\b2072-|\b2076-|\b4664-|\b4680-")),
    ("ibm_tape", "IBM 테이프", r"TS4[35]00|TS7700|Tape Library|테이프 라이브러리", (("model", "name"), r"ts4[35]00|ts7700|\b3584-|\b3573-")),
    ("ibm", "IBM", r"\bIBM\b", None),
    ("brocade", "Brocade", r"Brocade|Fabric OS", (("model", "name"), r"brocade|\b2498-|ds-?\d{3}b|\bg[67]\d0\b")),
    ("cisco_mds", "Cisco MDS", r"\bMDS\b|NX-OS", (("model", "name"), r"\bmds\b|nexus")),
    ("cisco", "Cisco", r"Cisco", None),
    ("dell_server", "Dell 서버·스토리지", r"PowerEdge|iDRAC|OpenManage|PowerVault|PowerStore|\bUnity\b",
     (("model", "name"), r"\bdell\b|poweredge|powervault|powerstore|\bunity\b|\br[67]\d{2}\b")),
    ("dell", "Dell", r"\bDell\b", None),
    ("lenovo_server", "Lenovo 서버", r"XClarity|\bXCC\b|ThinkSystem|ThinkAgile|\bIMM2?\b",
     (("model", "name"), r"lenovo|thinksystem|\bsr\d{3}\b|\bx3\d{3}\b")),
    ("lenovo", "Lenovo", r"Lenovo", None),
    ("hpe_server", "HPE 서버·스토리지", r"\biLO\b|ProLiant|HP-UX|StoreEasy|3PAR|Primera|Alletra|StoreOnce",
     (("model", "name", "os"), r"\bhpe?\b|proliant|storeeasy|storeonce|3par|hp-ux")),
    ("hpe", "HPE", r"\bHPE\b|Hewlett Packard", None),
    ("hitachi", "Hitachi 스토리지", r"Hitachi", (("model", "name"), r"hitachi|\bvsp\b")),
    ("veeam", "Veeam", r"Veeam", None),
    ("commvault", "Commvault", r"Commvault", None),
    ("storage_protect", "IBM Storage Protect", r"Storage Protect|Spectrum Protect|\bTSM\b", None),
    ("oracle", "Oracle", r"Oracle", None),
    ("fortinet", "Fortinet", r"Fortinet|FortiOS|FortiGate", None),
]
# re.A: \b 를 영문·숫자 기준으로 ('VIOS에서'·'ESXi의' 처럼 한글이 바로 붙어도 단어 끝으로 봄)
_PROD_RE = [(k, re.compile(rx, re.I | re.A)) for k, _, rx, _ in PRODUCTS]
_DEV_RE = {k: (fields, re.compile(rx, re.I | re.A)) for k, _, _, d in PRODUCTS if d for fields, rx in [d]}
_CVE = re.compile(r"CVE-\d{4}-\d{4,}", re.I)
_SEV = {"CRITICAL": "critical", "IMPORTANT": "high", "HIGH": "high", "MODERATE": "medium", "MEDIUM": "medium", "LOW": "low"}

_lock = threading.Lock()
_last_manual = 0.0


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def tag_products(text: str) -> list:
    """글자에서 관심 제품 키 목록 (PRODUCTS 순서)."""
    return [k for k, rx in _PROD_RE if rx.search(text or "")]


def product_tags(head: str, body: str = "") -> list:
    """제목(회사·제품 이름)에서 먼저 찾고, 관심 회사·제품 글일 때만 본문으로 제품을 더 좁힌다.
    (본문만 보면 'TeamViewer … Windows·Linux 용' 처럼 관계없는 글이 관심 제품으로 잡힌다)"""
    tags = tag_products(head)
    if tags and body:
        extra = tag_products(body)
        tags = [k for k, _ in _PROD_RE if k in tags or k in extra]
    return tags


def _cves(text: str) -> list:
    out = []
    for c in _CVE.findall(text or ""):
        c = c.upper()
        if c not in out:
            out.append(c)
    return out


# ── 출처별 읽기: 각자 [dict(ext_id, title, url, published, updated, severity, cves, text, summary)] ──
def parse_vmware(data: dict) -> list:
    out = []
    for x in (data.get("data") or {}).get("list") or []:
        title = (x.get("title") or "").strip()
        m = re.match(r"(VMSA-\d{4}-\d+(?:\.\d+)?)", title)
        try:
            pub = datetime.strptime((x.get("published") or "").strip(), "%d %B %Y").strftime("%Y-%m-%d")
        except ValueError:
            pub = ""
        cves = _cves(x.get("affectedCve") or title)
        out.append({"ext_id": m.group(1) if m else (x.get("documentId") or str(x.get("notificationId") or "")),
                    "title": vuln_ko.vmware_title(title), "url": x.get("notificationUrl") or "", "published": pub,
                    "updated": (x.get("updated") or "")[:16].replace("T", " "),
                    "severity": _SEV.get((x.get("severity") or "").upper(), ""), "cves": cves,
                    "text": f"VMware {title} {x.get('supportProducts') or ''}",
                    "summary": vuln_ko.vmware_summary(title, (x.get("supportProducts") or "").rstrip(". "), cves,
                                                      x.get("severity") or "", x.get("workAround") or "")})
    return out


def parse_kisa_rss(content: bytes) -> list:
    from lxml import etree
    root = etree.fromstring(content, etree.XMLParser(recover=True, resolve_entities=False, no_network=True))
    out = []
    for it in root.iter("item"):
        g = lambda t: (it.findtext(t) or "").strip()
        link = g("link")
        m = re.search(r"nttId=(\d+)", link)
        if not m:
            continue
        pub = re.sub(r"[^0-9-]", "", g("pubDate"))[:10]
        out.append({"ext_id": m.group(1), "title": g("title"),
                    "url": f"https://www.boho.or.kr/kr/bbs/view.do?bbsId=B0000133&menuNo=205020&nttId={m.group(1)}",
                    "published": pub if re.match(r"\d{4}-\d{2}-\d{2}$", pub) else "", "updated": "",
                    "severity": "", "cves": [], "text": g("title"), "summary": ""})
    return out


def parse_kisa_detail(content: bytes) -> str:
    """보호나라 글 본문 → 줄 단위 글자 ('□ 개요', 'o …' 항목마다 한 줄, 참고 사이트 앞까지)."""
    from lxml import html as LH
    try:
        doc = LH.fromstring(content.decode("utf-8"))      # 보호나라는 UTF-8 (charset 표시가 없어도 깨지지 않게)
    except UnicodeDecodeError:
        doc = LH.fromstring(content)
    box = doc.xpath('//div[contains(@class,"content_html")]')
    if not box:
        return ""
    text = re.sub(r"[ \t\xa0]+", " ", box[0].text_content())
    text = re.sub(r"\s*(□|○|o )\s*", lambda m: "\n" + m.group(1).strip() + " ", text)
    text = text.split("□ 참고사이트")[0].split("□ 참고 사이트")[0]
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    return "\n".join(lines)[:4000]


def parse_kev(data: dict, today: Optional[str] = None) -> tuple:
    """(관심 제품에 맞는 최근 KEV_DAYS 일 항목, 모든 KEV CVE 집합)."""
    today = today or datetime.now().strftime("%Y-%m-%d")
    since = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=KEV_DAYS)).strftime("%Y-%m-%d")
    out, allc = [], set()
    for v in data.get("vulnerabilities") or []:
        cve = (v.get("cveID") or "").upper()
        allc.add(cve)
        added = v.get("dateAdded") or ""
        vendor, prod = v.get("vendorProject") or "", v.get("product") or ""
        text = f"{vendor} {prod} {v.get('vulnerabilityName') or ''}"
        if added < since or not cve or not tag_products(text):
            continue
        summary = vuln_ko.kev_summary(v)
        out.append({"ext_id": cve, "title": vuln_ko.kev_title(vendor, prod, v.get("vulnerabilityName") or "", v.get("shortDescription") or ""),
                    "url": f"https://nvd.nist.gov/vuln/detail/{cve}", "published": added, "updated": "",
                    "severity": "", "cves": [cve], "text": text, "summary": summary.strip()})
    return out, allc


# ── 저장 ─────────────────────────────────────────
def _save(db: Session, source: str, rows: list, now: str) -> int:
    new = 0
    for r in rows:
        aid = f"{source}:{r['ext_id']}"
        a = db.get(VulnAdvisory, aid)
        if not a:
            a = VulnAdvisory(id=aid, source=source, ext_id=r["ext_id"], first_seen=now, revised_at="", exploited=False)
            db.add(a)
            new += 1
        elif r.get("updated") and a.updated and r["updated"] != a.updated:
            a.revised_at = now
        a.title, a.url, a.published = r["title"][:500], r["url"], r["published"] or a.published or now[:10]
        a.updated, a.severity = r.get("updated") or a.updated or "", r.get("severity") or a.severity or ""
        cves = r["cves"] or (a.cves.split(",") if a.cves else [])
        a.cves = ",".join(cves)
        a.products = ",".join(product_tags(r["text"], r.get("summary") or ""))
        if r.get("summary") or not a.summary:
            a.summary = r.get("summary") or ""
        if source == "kev":
            a.exploited = True
    return new


def _source_row(db, key) -> VulnSource:
    s = db.get(VulnSource, key)
    if not s:
        s = VulnSource(key=key, tried_at="", ok_at="", error="", count=0)
        db.add(s)
    return s


def refresh_all() -> dict:
    """세 출처를 모두 읽는다. 한 출처가 실패해도 나머지는 계속, 실패한 출처는 이전 값 유지."""
    with _lock:
        db = database.SessionLocal()
        res = {"new": 0, "failed": []}
        try:
            now = _now()
            kev_all = None
            with httpx.Client(timeout=60, headers=UA, follow_redirects=True) as client:
                for key, label, _ in SOURCES:
                    src = _source_row(db, key)
                    src.tried_at = now
                    try:
                        if key == "vmware":
                            r = client.post(VMW_API, json={"pageNumber": 0, "pageSize": 50, "searchVal": "", "segment": "VC",
                                                           "sortInfo": {"column": "", "order": ""}})
                            r.raise_for_status()
                            rows = parse_vmware(r.json())
                        elif key == "kisa":
                            r = client.get(KISA_RSS)
                            r.raise_for_status()
                            rows = parse_kisa_rss(r.content)
                            for row in rows:          # 본문은 처음 볼 때 한 번만 읽는다
                                old = db.get(VulnAdvisory, f"kisa:{row['ext_id']}")
                                if old and old.summary:
                                    row["summary"], row["cves"] = old.summary, (old.cves.split(",") if old.cves else [])
                                    continue
                                try:
                                    d = client.get(row["url"])
                                    body = parse_kisa_detail(d.content) if d.status_code == 200 else ""
                                except httpx.HTTPError:
                                    body = ""
                                row["summary"], row["cves"] = body, _cves(body)
                        else:
                            r = client.get(KEV_JSON)
                            r.raise_for_status()
                            rows, kev_all = parse_kev(r.json(), now[:10])
                        if not rows and key != "kev":
                            raise ValueError("받은 글이 없습니다 (출처 형식이 바뀌었을 수 있음)")
                        res["new"] += _save(db, key, rows, now)
                        src.ok_at, src.error, src.count = now, "", len(rows)
                    except Exception as e:
                        db.rollback()
                        src = _source_row(db, key)
                        src.tried_at = now
                        src.error = (str(e) if isinstance(e, ValueError) else f"{type(e).__name__}: {e}")[:200]
                        res["failed"].append(label)
                    db.commit()
            if kev_all:      # 다른 출처 권고에 든 CVE 가 KEV 에 있으면 '악용 중'
                for a in db.query(VulnAdvisory).filter(VulnAdvisory.source != "kev").all():
                    a.exploited = bool(a.cves) and any(c in kev_all for c in a.cves.split(","))
                db.commit()
        finally:
            db.close()
        return res


def refresh_due() -> bool:
    db = database.SessionLocal()
    try:
        tried = [s.tried_at for s in db.query(VulnSource).all() if s.tried_at]
        if len(tried) < len(SOURCES):
            return True
        oldest = min(tried)
        return datetime.now() - datetime.strptime(oldest, "%Y-%m-%d %H:%M:%S") >= timedelta(hours=REFRESH_HOURS)
    finally:
        db.close()


# ── 내 장비 맞추기 ────────────────────────────────
def device_matches(db: Session, eng_id: str) -> dict:
    """{제품 키: [{id, name, site_id, site_name, os, model}]} — 철수 장비·보관 사이트 제외."""
    out = {k: [] for k in _DEV_RE}
    q = (db.query(Device, Site).join(Site, Device.site_id == Site.id)
         .filter(Site.engineer_id == eng_id, Site.archived != True, Device.status != "철수"))   # noqa: E712
    for d, s in q.all():
        vals = {"os": (d.os or "").strip(), "model": (d.model or "").strip(), "name": (d.name or "").strip()}
        for k, (fields, rx) in _DEV_RE.items():
            if any(rx.search(vals[f]) for f in fields if vals[f]):
                out[k].append({"id": d.id, "name": d.name, "site_id": s.id, "site_name": s.name,
                               "os": d.os or "", "model": d.model or ""})
    return out


def _dev_count(a: VulnAdvisory, matches: dict) -> int:
    ids = set()
    for k in (a.products or "").split(","):
        ids.update(x["id"] for x in matches.get(k, []))
    return len(ids)


def pending(db: Session, eng_id: str, today: Optional[str] = None) -> list:
    """확인할 권고 = 최근 TODO_DAYS 일 · 내 장비에 해당 · 미확인 → [(권고, {site_id: (사이트 이름, [장비])})] (최근 것 먼저).
    대시보드 '확인할 것'·아침 팝업·사이트 이슈 자동 등록이 모두 이 기준을 쓴다."""
    today = today or datetime.now().strftime("%Y-%m-%d")
    since = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=TODO_DAYS)).strftime("%Y-%m-%d")
    checked = {c.advisory_id for c in db.query(VulnCheck).filter(VulnCheck.engineer_id == eng_id).all()}
    matches = device_matches(db, eng_id)
    out = []
    for a in (db.query(VulnAdvisory).filter(VulnAdvisory.published >= since, VulnAdvisory.products != "")
              .order_by(VulnAdvisory.published.desc(), VulnAdvisory.id.desc()).all()):
        if a.id in checked:
            continue
        sites, seen = {}, set()
        for k in a.products.split(","):
            for d in matches.get(k, []):
                if d["id"] in seen:
                    continue
                seen.add(d["id"])
                sites.setdefault(d["site_id"], (d["site_name"], []))[1].append(d)
        if sites:
            out.append((a, sites))
    return out


# ── 사이트 이슈 자동 등록 ─────────────────────────
# 권고 심각도 → 이슈 심각도 (악용 중이면 긴급), 확인 상태 → 이슈 상태
ISSUE_SEV = {"critical": "긴급", "high": "높음", "medium": "보통", "low": "낮음"}
ISSUE_ST = {"": "오픈", "조치 필요": "처리중", "조치 완료": "완료", "해당 없음": "완료"}
ISSUE_MARK = "[보안 권고]"


def _issue_title(a: VulnAdvisory) -> str:
    t = a.title if a.source == "kisa" or not a.ext_id or a.ext_id in a.title else f"{a.ext_id} {a.title}"
    t = f"{ISSUE_MARK} {t}"
    return t if len(t) <= 120 else t[:119] + "…"


def _issue_body(a: VulnAdvisory, devs: list) -> str:
    src = next((l for k, l, _ in SOURCES if k == a.source), a.source)
    sev = ISSUE_SEV.get(a.severity, "표시 없음") + (" · 악용 중 (CISA KEV)" if a.exploited else "")
    lines = [f"보안 권고에서 자동으로 등록한 이슈입니다 ({src} · 게시 {a.published}).",
             f"제목: {a.title}", f"심각도: {sev}"]
    if a.cves:
        cves = a.cves.split(",")
        lines.append("CVE: " + ", ".join(cves[:12]) + (f" 외 {len(cves) - 12}건" if len(cves) > 12 else ""))
    lines.append("")
    lines.append(f"이 사이트의 해당 장비 {len(devs)}대 (OS·모델·이름이 제품과 맞는 것 — 버전은 원문과 비교):")
    lines += [f"- {d['name']}" + (f" ({' · '.join(x for x in (d['model'], d['os']) if x)})" if d["model"] or d["os"] else "") for d in devs]
    summ = (a.summary or "").split("\n원문")[0].strip()
    if summ:
        lines += ["", "내용:", summ if len(summ) <= 800 else summ[:800] + "…"]
    if a.url:
        lines += ["", f"원문: {a.url}"]
    lines += ["", "※ 보안 권고 화면에서 확인 상태를 저장하면 이 이슈 상태도 바뀝니다 (조치 필요 → 처리중, 조치 완료·해당 없음 → 완료)."]
    return "\n".join(lines)


def sync_issues(db: Session, eng_id: str, today: Optional[str] = None) -> int:
    """확인할 권고마다, 해당 장비가 있는 사이트에 이슈를 한 번 만든다 (새 사이트·장비가 생기면 그 사이트도). 만든 건수."""
    have = {(r.advisory_id, r.site_id) for r in db.query(VulnIssue).filter(VulnIssue.engineer_id == eng_id).all()}
    now, n = _now(), 0
    for a, sites in pending(db, eng_id, today):
        sev = "긴급" if a.exploited else ISSUE_SEV.get(a.severity, "보통")
        for site_id, (_, devs) in sites.items():
            if (a.id, site_id) in have:
                continue
            iss = Issue(id=str(uuid.uuid4()), engineer_id=eng_id, site_id=site_id, title=_issue_title(a),
                        body=_issue_body(a, devs), severity=sev, status="오픈", created_at=now[:10])
            db.add(iss)
            db.add(VulnIssue(engineer_id=eng_id, advisory_id=a.id, site_id=site_id, issue_id=iss.id, created_at=now))
            n += 1
    if n:
        db.commit()
    return n


def sync_issues_all() -> int:
    db = database.SessionLocal()
    try:
        return sum(sync_issues(db, e.id) for e in db.query(database.Engineer).all())
    finally:
        db.close()


def _issue_status(db: Session, eng_id: str, adv_id: str, check_status: str):
    """확인 상태를 저장하면 자동 등록한 이슈 상태도 맞춘다 (사용자가 지운 이슈는 건너뜀)."""
    st = ISSUE_ST.get(check_status, "오픈")
    for r in db.query(VulnIssue).filter(VulnIssue.engineer_id == eng_id, VulnIssue.advisory_id == adv_id).all():
        iss = db.get(Issue, r.issue_id) if r.issue_id else None
        if iss and iss.engineer_id == eng_id:
            iss.status = st


def todo_counts(db: Session, eng_id: str, today: Optional[str] = None) -> dict:
    """대시보드·아침 알림용: unchecked = 확인할 권고(pending), action = '조치 필요'."""
    unchecked = [a.ext_id if a.source != "kisa" else a.title for a, _ in pending(db, eng_id, today)]
    action = db.query(VulnCheck).filter(VulnCheck.engineer_id == eng_id, VulnCheck.status == "조치 필요").count()
    return {"unchecked": unchecked, "action": action}


# ── API ───────────────────────────────────────────
def _adv_dict(a: VulnAdvisory, chk: Optional[VulnCheck]):
    return {"id": a.id, "source": a.source, "ext_id": a.ext_id, "title": a.title, "url": a.url,
            "published": a.published, "updated": a.updated, "severity": a.severity, "exploited": bool(a.exploited),
            "cves": [c for c in (a.cves or "").split(",") if c], "products": [p for p in (a.products or "").split(",") if p],
            "summary": a.summary or "", "first_seen": a.first_seen, "revised_at": a.revised_at or "",
            "check": {"status": chk.status, "memo": chk.memo or "", "checked_at": chk.checked_at} if chk else None}


@router.get("")
def list_vulns(eng_id: str, days: int = 365, db: Session = Depends(get_db)):
    days = max(7, min(days, 3650))
    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    checks = {c.advisory_id: c for c in db.query(VulnCheck).filter(VulnCheck.engineer_id == eng_id).all()}
    rows = (db.query(VulnAdvisory).filter(VulnAdvisory.published >= since)
            .order_by(VulnAdvisory.published.desc(), VulnAdvisory.id.desc()).all())
    srcs = {s.key: s for s in db.query(VulnSource).all()}
    return {
        "sources": [{"key": k, "label": l, "link": u, "tried_at": srcs[k].tried_at if k in srcs else "",
                     "ok_at": srcs[k].ok_at if k in srcs else "", "error": srcs[k].error if k in srcs else ""}
                    for k, l, u in SOURCES],
        "products": [{"key": k, "label": l, "device_rule": d is not None} for k, l, _, d in PRODUCTS],
        "devices": device_matches(db, eng_id), "statuses": list(STATUSES), "refreshing": _lock.locked(),
        "items": [_adv_dict(a, checks.get(a.id)) for a in rows],
        # 처음 가져온 날 — '신규' 배지 기준. 고른 기간 안 글의 가장 이른 first_seen 으로 하면 짧은 기간을 고를 때
        # 그날 들어온 글이 '처음 가져온 날'로 잡혀 신규 배지가 빠졌음
        "first_day": ((db.query(func.min(VulnAdvisory.first_seen)).scalar() or "")[:10]),
    }


class CheckIn(BaseModel):
    status: str = ""          # "" = 미확인으로 되돌림
    memo: str = ""


@router.put("/{adv_id}/check")
def set_check(eng_id: str, adv_id: str, data: CheckIn, db: Session = Depends(get_db)):
    if not db.get(VulnAdvisory, adv_id):
        raise HTTPException(404, detail="보안 권고를 찾을 수 없습니다")
    if data.status and data.status not in STATUSES:
        raise HTTPException(400, detail="상태 값이 올바르지 않습니다")
    c = db.get(VulnCheck, (eng_id, adv_id))
    _issue_status(db, eng_id, adv_id, data.status)
    if not data.status:
        if c:
            db.delete(c)
        db.commit()
        return {"ok": True}
    if not c:
        c = VulnCheck(engineer_id=eng_id, advisory_id=adv_id)
        db.add(c)
    c.status, c.memo, c.checked_at = data.status, data.memo.strip()[:2000], _now()
    db.commit()
    return {"ok": True}


@router.get("/pending")
def list_pending(eng_id: str, db: Session = Depends(get_db)):
    """아침 팝업: 확인할 권고(최근 30일·내 장비 해당·미확인)와 사이트별 장비. 그사이 생긴 사이트 이슈도 맞춰 만든다."""
    sync_issues(db, eng_id)
    rows = pending(db, eng_id)
    return {"days": TODO_DAYS, "items": [
        {**_adv_dict(a, None), "sites": [{"id": sid, "name": nm, "devices": [d["name"] for d in devs]}
                                         for sid, (nm, devs) in sites.items()]} for a, sites in rows]}


@router.post("/refresh")
async def refresh_now(eng_id: str):
    """'지금 가져오기' — 5분 간격 제한."""
    import asyncio
    global _last_manual
    if _lock.locked():
        raise HTTPException(409, detail="지금 가져오는 중입니다. 잠시 뒤 다시 보세요")
    if time.monotonic() - _last_manual < MANUAL_MIN_GAP:
        raise HTTPException(429, detail="방금 가져왔습니다. 5분 뒤에 다시 시도해주세요")
    _last_manual = time.monotonic()
    return {"ok": True, **(await asyncio.to_thread(refresh_all))}
