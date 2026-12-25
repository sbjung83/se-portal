"""점검표 스캔 보관 — 복합기 공유 폴더의 `사이트이름_월_점검표.pdf` 를 가져와 NAS(Nextcloud) 에 사이트·월별로 저장.

흐름 (.claude/rules/features/sites.md '점검표 보관'):
  1. 사용자가 복합기로 스캔 → 공유 폴더(내 이름 폴더)에서 이름을 `사이트이름_월_점검표.pdf` 로 바꿈
     (같은 달 여러 장이면 `_점검표_2`, `점검표 (2)` 처럼 뒤에 번호. 연도는 `_2026-12_` 처럼 넣어도 됨)
  2. 사용자가 '지금 가져오기' 를 누름 → `run()` (자동 수집은 없앰 — 2026-12-14 사용자 결정, 수동으로만)
     - 이름이 맞는 PDF 를 NAS `<nas_dir>/<사이트>/<연도>/<MM>월/` 에 올리고, 올라가면 복합기에서 지움
     - 맞지 않는 파일·NAS 저장 실패는 복합기에 그대로 두고 결과(skipped)에 사유
     - 한 달 = 파일 하나: 그 달 파일이 2개 이상이면 번호 순(번호 없는 것 먼저, _1 _2 _3 …)으로 합쳐
       번호를 뗀 `…_12월_점검표.pdf` 하나로 만들고 조각은 지움 (`merge_month`, pypdf — 2026-12-15 사용자 결정,
       따로 '월간점검표' 파일은 만들지 않음). 번호 붙은 파일 하나뿐이어도 번호를 뗀다
  **NAS 가 유일한 저장소**(2026-12-14 사용자 결정) — 포털 DB·서버에는 파일도 목록도 남기지 않고,
  사이트 점검표 탭은 NAS 폴더를 그때그때 읽어 보여 주고 받기도 NAS 에서 가져온다.
"""
import inspection
import hashlib, io, json, re, threading
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Optional
from urllib.parse import quote, unquote, urlsplit
from xml.etree import ElementTree as ET

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

import secure_store
from database import get_db, SessionLocal, Site, ScanSetting, Engineer

from routers.auth import get_current_user

def _owner(eng_id: str, user: dict = Depends(get_current_user)):
    """공유 폴더·NAS 계정이 들어 있으므로 로그인한 본인만 (사이트 접속 정보와 같은 규칙)."""
    if user["engineer_id"] != eng_id:
        raise HTTPException(status_code=403, detail="접근 권한이 없습니다")

router = APIRouter(prefix="/api/engineers/{eng_id}", tags=["checkscan"], dependencies=[Depends(_owner)])

MAX_BYTES = 50 * 1024 * 1024
# 같은 달 조각 번호: …점검표_2.pdf / …점검표 (2).pdf / …점검표-2.pdf
PIECE_RE = re.compile(r"^(?P<base>.*?점검표)\s*[_\-]?\s*\(?\s*(?P<n>\d+)\s*\)?\s*\.pdf$", re.I)

# 사이트이름_월_점검표[번호].pdf — 월: 12 / 12월 / 2026-12 / 202612 / 2026.12
NAME_RE = re.compile(r"^(?P<site>.+?)\s*_\s*(?:(?P<y>20\d{2})[-.]?)?(?P<m>\d{1,2})\s*월?\s*_\s*점검표"
                     r"(?:\s*[_\-]?\s*\(?\s*\d+\s*\)?)?\s*(?:\.pdf)+$", re.I)   # .pdf.pdf = 탐색기에서 확장자가 숨겨진 채 이름을 바꾼 것


# ── 이름 해석 ────────────────────────────────────────────
def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "").lower()

def parse_name(name: str, now: datetime):
    """파일 이름 → (사이트 이름, 'YYYY-MM') 또는 None. 연도가 없으면 지금 기준으로 지나간 그 달(이번 달 포함)."""
    m = NAME_RE.match((name or "").strip())
    if not m: return None
    mon = int(m.group("m"))
    if not 1 <= mon <= 12: return None
    year = int(m.group("y")) if m.group("y") else (now.year if mon <= now.month else now.year - 1)
    return m.group("site").strip(), f"{year}-{mon:02d}"

def clean_name(name: str) -> str:
    """NAS 에 저장할 이름 — .pdf.pdf → .pdf, 경로 문자 제거."""
    name = re.sub(r"(\.pdf)+$", ".pdf", (name or "").strip(), flags=re.I)
    return re.sub(r'[\\/:*?"<>|]', "_", name)

def match_site(sites, name: str):
    """사이트 이름 맞추기 (띄어쓰기·대소문자 무시, 보관 사이트 제외). 둘 이상 맞으면 None."""
    key = _norm(name)
    hit = [s for s in sites if not s.archived and _norm(s.name) == key]
    return hit[0] if len(hit) == 1 else None

def classify(names, sites, now: datetime):
    """[(파일 이름, site 또는 None, period 또는 '', 사유)] — 접속 시험 미리 보기·수집 공용."""
    out = []
    for n in names:
        p = parse_name(n, now)
        if not p:
            out.append((n, None, "", "이름 규칙(사이트이름_월_점검표.pdf)에 맞지 않음")); continue
        s = match_site(sites, p[0])
        out.append((n, s, p[1], "" if s else f"사이트 '{p[0]}' 를 찾을 수 없음"))
    return out

def site_dir(name: str) -> str:
    """NAS 사이트 폴더 이름 (경로 문자 제거)."""
    return re.sub(r'[\\/:*?"<>|]', "_", (name or "").strip()) or "_"

def month_dir(period: str):
    return [period[:4], f"{period[5:7]}월"]

def piece_key(name: str):
    """합치는 순서 — 번호 없는 것(이미 합친 것) 먼저, 그다음 번호 순, 나머지는 이름 순."""
    m = PIECE_RE.match(name)
    return (1, int(m.group("n")), name) if m else (0, 0, name)

def merged_name(names, site_name: str, period: str) -> str:
    """합친 파일 이름 = 번호를 뗀 이름 (…_12월_점검표.pdf). 점검표 이름이 아니면 '<사이트>_MM월_점검표.pdf'."""
    for n in sorted(names, key=piece_key):
        m = PIECE_RE.match(n)
        if m: return m.group("base").rstrip(" _-") + ".pdf"
        if re.search(r"점검표\s*\.pdf$", n, re.I): return n
    return f"{site_name}_{period[5:7]}월_점검표.pdf"

def free_name(name: str, taken) -> str:
    """같은 달에 같은 이름이 이미 있으면(이미 합친 파일 등) 빈 번호를 붙인다 — 덮어쓰지 않게."""
    if name not in taken: return name
    m = PIECE_RE.match(name)
    base = m.group("base") if m else name[:-4]
    nums = [int(x.group("n")) for x in map(PIECE_RE.match, taken) if x and x.group("base") == base]
    return f"{base}_{max(nums + [0]) + 1}.pdf"


# ── 복합기 공유 폴더 (SMB) ───────────────────────────────
# smbclient 는 주소마다 연결 하나를 프로세스 전체가 같이 쓴다 — 같은 복합기를 두 사람이 동시에 수집할 때 먼저 끝난 쪽이
# delete_session 으로 연결을 닫으면 다른 쪽 수집이 중간에 끊겼음. 주소별로 쓰는 수를 세어 마지막 사용자만 닫는다.
_smb_lock = threading.Lock()
_smb_users: dict = {}

def _smb_parts(path: str):
    p = (path or "").strip().replace("/", "\\").strip("\\")
    parts = [x for x in p.split("\\") if x]
    if len(parts) < 2: raise ValueError("공유 폴더는 \\\\주소\\공유이름 형식으로 적어 주세요")
    return parts[0], "\\\\" + "\\".join(parts)

class SmbShare:
    """복합기 공유 폴더의 한 폴더(맨 위 파일만, 하위 폴더는 보지 않음).
    주소가 공유 이름까지만(\\\\주소\\share)이면 그 안의 '엔지니어 이름' 폴더를 쓴다 — 복합기가 사람별 폴더에 저장하므로."""
    def __init__(self, path: str, user: str, password: str, person: str = ""):
        import smbclient
        self.c = smbclient
        self.host, self.root = _smb_parts(path)
        # 복합기(캐논 어드밴스드 박스 등)는 로그인해도 게스트 세션으로 받아 서명 키가 없다 → 서명 요구와
        # 협상 정보 검사(secure negotiate)를 끈다. Windows 탐색기도 이런 공유는 같은 방식으로 붙는다 (사내망 전용)
        self.c.ClientConfig(require_secure_negotiate=False)
        self.c.register_session(self.host, username=user or None, password=password or None,
                                require_signing=False, connection_timeout=15)
        with _smb_lock: _smb_users[self.host] = _smb_users.get(self.host, 0) + 1
        self._open = True
        if self.root.count("\\") == 3 and person:            # \\주소\공유 → \\주소\공유\이름
            names = {e.name for e in self.c.scandir(self.root) if e.is_dir()}
            if person not in names:
                self.close()                                    # 만들다 실패하면 호출한 쪽이 close 를 못 부름 — 센 수를 되돌림
                raise RuntimeError(f"공유 폴더에 '{person}' 폴더가 없습니다 (있는 폴더: {', '.join(sorted(names)[:10]) or '없음'}) — 주소에 폴더까지 적어 주세요")
            self.root += "\\" + person

    def list(self):
        out = []
        for e in self.c.scandir(self.root):
            if e.is_dir(): continue
            st = e.stat()
            out.append({"name": e.name, "size": st.st_size, "mtime": datetime.fromtimestamp(st.st_mtime)})
        return out

    def read(self, name: str) -> bytes:
        with self.c.open_file(self.root + "\\" + name, mode="rb") as f:
            return f.read(MAX_BYTES + 1)

    def delete(self, name: str):
        self.c.remove(self.root + "\\" + name)

    def close(self):
        if not getattr(self, "_open", False): return
        self._open = False
        with _smb_lock:
            left = _smb_users.get(self.host, 1) - 1
            if left > 0: _smb_users[self.host] = left; return
            _smb_users.pop(self.host, None)
        try: self.c.delete_session(self.host)
        except Exception: pass


# ── NAS (Nextcloud WebDAV) ──────────────────────────────
_DAV = "{DAV:}"

class NasDav:
    """<nas_dir> 아래를 다룬다. 경로는 nas_dir 기준 부분 목록(['사이트', '2026', '12월', '파일.pdf'])."""
    def __init__(self, url: str, user: str, password: str, base_dir: str = "점검표"):
        self.base = url.rstrip("/") + f"/remote.php/dav/files/{quote(user)}"
        # NAS 가 하위 경로(https://nas/nextcloud)에 있으면 응답 href 도 '/nextcloud/remote.php/…' — 그 경로까지 붙여 비교
        # (빼면 목록이 늘 비고, 빈 이름으로 알아 새 스캔이 기존 파일을 덮어썼음)
        self.root_path = urlsplit(url).path.rstrip("/") + "/remote.php/dav/files/" + quote(user)
        self.dir = [x for x in (base_dir or "").replace("\\", "/").split("/") if x]
        self.cl = httpx.Client(auth=(user, password), timeout=60, verify=False)

    def _url(self, parts):
        return self.base + "/" + "/".join(quote(p) for p in self.dir + list(parts))

    def _req(self, method, url, **kw):
        """NAS 에 닿지 못한 오류(httpx — 연결 거부·시간 초과·DNS)도 RuntimeError 로 — 예전에는 처리되지 않아 '서버 오류' 500."""
        try: return self.cl.request(method, url, **kw)
        except httpx.HTTPError as e: raise RuntimeError(f"NAS 에 접속하지 못했습니다 ({type(e).__name__}) — NAS 주소·전원 확인")

    def _ok(self, r, what):
        if r.status_code == 401: raise RuntimeError("NAS 로그인 실패 (아이디·앱 비밀번호 확인)")
        if r.status_code >= 400: raise RuntimeError(f"NAS {what} 실패 ({r.status_code})")
        return r

    def check(self):
        self._ok(self._req("PROPFIND", self.base + "/", headers={"Depth": "0"}), "접속")

    def tree(self, parts):
        """parts 폴더 아래 모든 파일 [{parts(그 폴더 기준), size, modified}] — 폴더가 없으면 빈 목록."""
        r = self._req("PROPFIND", self._url(parts) + "/", headers={"Depth": "infinity"})
        if r.status_code == 404: return []
        self._ok(r, "목록 읽기")
        pre = unquote(self.root_path) + "/" + "/".join(self.dir + list(parts)) + "/"   # Nextcloud 는 %ec 처럼 소문자로 줌 → 풀어서 비교
        out = []
        for resp in ET.fromstring(r.content).iter(_DAV + "response"):
            href = resp.findtext(_DAV + "href") or ""
            prop = resp.find(f"{_DAV}propstat/{_DAV}prop")
            if prop is None or prop.find(f"{_DAV}resourcetype/{_DAV}collection") is not None: continue
            href = unquote(urlsplit(href).path if "://" in href else href)     # 주소 전체로 주는 서버도 있음
            if not href.startswith(pre): continue
            rel = href[len(pre):].strip("/")
            mod = prop.findtext(_DAV + "getlastmodified") or ""
            try: mod = parsedate_to_datetime(mod).astimezone().strftime("%Y-%m-%d %H:%M")
            except (TypeError, ValueError): mod = ""
            out.append({"parts": rel.split("/"), "size": int(prop.findtext(_DAV + "getcontentlength") or 0), "modified": mod})
        return out

    def get(self, parts) -> bytes:
        return self._ok(self._req("GET", self._url(parts)), "파일 읽기").content

    def put(self, parts, data: bytes) -> str:
        for i in range(1, len(self.dir) + len(parts)):            # 폴더를 차례로 만든다 (있으면 405)
            full = (self.dir + list(parts))[:i]
            r = self._req("MKCOL", self.base + "/" + "/".join(quote(p) for p in full))
            if r.status_code not in (201, 405): self._ok(r, "폴더 만들기"); raise RuntimeError(f"NAS 폴더 만들기 실패 ({r.status_code})")
        self._ok(self._req("PUT", self._url(parts), content=data), "저장")
        return "/".join(self.dir + list(parts))

    def delete(self, parts):
        r = self._req("DELETE", self._url(parts))
        if r.status_code != 404: self._ok(r, "삭제")

    def move(self, src, dst) -> bool:
        """폴더·파일 옮기기(WebDAV MOVE, 덮어쓰지 않음). 원래 것이 없으면 False."""
        r = self._req("MOVE", self._url(src), headers={"Destination": self._url(dst), "Overwrite": "F"})
        if r.status_code == 404: return False
        if r.status_code == 412: raise RuntimeError("NAS 에 새 이름의 폴더가 이미 있습니다")
        self._ok(r, "폴더 이름 바꾸기")
        return True

    def close(self): self.cl.close()


# ── 설정 ────────────────────────────────────────────────
def _setting(db: Session, eng_id: str, create: bool = False) -> Optional[ScanSetting]:
    st = db.get(ScanSetting, eng_id)
    if not st and create:
        st = ScanSetting(engineer_id=eng_id, nas_dir="점검표", auto=False)
        db.add(st)
    return st

def open_share(st: ScanSetting, db: Session = None):
    if not st or not st.smb_path: raise RuntimeError("복합기 공유 폴더가 설정되지 않았습니다")
    eng = db.get(Engineer, st.engineer_id) if db is not None else None
    return SmbShare(st.smb_path, st.smb_user, secure_store.decrypt(st.smb_password),
                    person=(eng.name or "").strip() if eng else "")

def open_nas(st: ScanSetting):
    if not st or not (st.nas_url and st.nas_user and st.nas_password): return None
    return NasDav(st.nas_url, st.nas_user, secure_store.decrypt(st.nas_password), st.nas_dir)


def rename_site_dir(db, eng_id: str, old: str, new: str) -> str:
    """사이트 이름이 바뀌면 NAS 의 사이트 폴더도 옮긴다(폴더 이름 = site_dir(사이트 이름) — 안 옮기면 점검표 탭이
    새 이름 폴더를 읽어 그동안 모은 점검표가 사라진 것처럼 보였음). 못 옮기면 안내 글(이름 바꾸기는 그대로)."""
    a, b = site_dir(old), site_dir(new)
    if a == b: return ""
    nas = open_nas(_setting(db, eng_id))
    if not nas: return ""
    try:
        nas.move([a], [b]); return ""
    except RuntimeError as e:
        return f"NAS 점검표 폴더 '{a}' 를 '{b}' 로 옮기지 못했습니다 ({e}) — NAS 에서 폴더 이름을 직접 바꿔 주세요"
    finally: nas.close()


# ── NAS 점검표 다루기 ───────────────────────────────────
def _pdf_check(data: bytes):
    from pypdf import PdfReader
    if not len(PdfReader(io.BytesIO(data)).pages): raise ValueError("빈 PDF")   # PDF 가 아니면 예외

def site_files(nas, site_name: str):
    """사이트 폴더의 점검표 [{path, period, filename, size, modified}] — <연도>/<MM>월/<파일> 만."""
    out = []
    for f in nas.tree([site_name]):
        p = f["parts"]
        if len(p) != 3 or not re.fullmatch(r"20\d{2}", p[0]) or not re.fullmatch(r"(0[1-9]|1[0-2])월", p[1]): continue
        out.append({"path": "/".join(p), "period": f"{p[0]}-{p[1][:2]}", "filename": p[2], "size": f["size"],
                    "modified": f["modified"]})
    out.sort(key=lambda x: (x["period"], piece_key(x["filename"])))
    return out

def month_names(nas, folder):
    return [f["parts"][-1] for f in nas.tree(folder) if len(f["parts"]) == 1 and f["parts"][-1].lower().endswith(".pdf")]

def merge_month(nas, site_name: str, period: str) -> Optional[str]:
    """그 달 PDF 가 2개 이상이면 piece_key 순으로 합쳐 번호 없는 이름 하나로 저장하고 나머지를 지운다.
    번호 붙은 파일 하나뿐이면 이름만 번호 없는 것으로. 합친 쪽수가 맞을 때만 조각을 지운다."""
    from pypdf import PdfReader, PdfWriter
    folder = [site_name] + month_dir(period)
    names = sorted(month_names(nas, folder), key=piece_key)
    if not names: return None
    target = merged_name(names, site_name, period)
    if len(names) == 1 and names[0] == target: return target
    # 합친 파일 메타데이터(/SEPortalPieces)에 이미 넣은 조각의 내용 해시를 적어 둔다 — 합친 뒤 조각 삭제가 중간에 실패하거나
    # 복합기에서 못 지워 같은 스캔을 다시 가져오면(이름은 _2 처럼 바뀜) 같은 쪽이 두 번 들어갔음. 적힌 조각은 넣지 않고 지우기만.
    w, pages, done, got = PdfWriter(), 0, set(), []
    for n in names:
        data = nas.get(folder + [n])
        r = PdfReader(io.BytesIO(data))
        if n == target:
            try: done = set(json.loads(str((r.metadata or {}).get("/SEPortalPieces") or "[]")))
            except (ValueError, TypeError): done = set()
        elif hashlib.sha256(data).hexdigest()[:32] in done:
            continue                                          # 이미 합친 파일에 들어 있음
        pages += len(r.pages)
        w.append(io.BytesIO(data))
        if n != target: got.append(hashlib.sha256(data).hexdigest()[:32])
    w.add_metadata({"/SEPortalPieces": json.dumps(sorted(done | set(got)))})
    buf = io.BytesIO(); w.write(buf); out = buf.getvalue()
    if len(PdfReader(io.BytesIO(out)).pages) != pages:
        raise RuntimeError(f"합친 쪽수가 맞지 않아 조각을 남겼습니다 ({pages}쪽 예상)")
    nas.put(folder + [target], out)
    for n in names:
        if n != target: nas.delete(folder + [n])
    return target


# ── 수집 ────────────────────────────────────────────────
def run(db: Session, eng_id: str, share, nas, now: Optional[datetime] = None, manual: bool = False) -> dict:
    """공유 폴더 → NAS. share/nas 는 SmbShare/NasDav 같은 모양(테스트는 가짜를 넣음)."""
    now = now or datetime.now()
    res = {"at": now.strftime("%Y-%m-%d %H:%M"), "manual": manual, "imported": [], "skipped": [], "errors": [], "deleted": 0}
    if not nas:
        res["errors"].append("NAS 가 설정되지 않아 가져오지 않았습니다 (점검표는 NAS 에만 저장)"); return res
    sites = db.query(Site).filter(Site.engineer_id == eng_id).all()
    files = [f for f in share.list() if f["name"].lower().endswith(".pdf")]
    info = {f["name"]: f for f in files}
    touched = set()
    for name, site, period, why in classify([f["name"] for f in files], sites, now):
        if not site:
            res["skipped"].append({"name": name, "reason": why}); continue
        try:
            data = share.read(name)
            if len(data) > MAX_BYTES: raise ValueError("50MB 보다 큼")
            _pdf_check(data)
        except Exception as e:
            res["skipped"].append({"name": name, "reason": f"PDF 를 읽지 못함: {str(e)[:120] or type(e).__name__}"}); continue
        try:
            folder = [site_dir(site.name)] + month_dir(period)
            nas.put(folder + [free_name(clean_name(name), month_names(nas, folder))], data)
        except Exception as e:
            res["skipped"].append({"name": name, "reason": f"NAS 저장 실패 — 복합기에 그대로 둠: {str(e)[:120]}"}); continue
        res["imported"].append({"name": name, "site": site.name, "period": period})
        touched.add((site_dir(site.name), period))
        try:
            share.delete(name); res["deleted"] += 1                # NAS 에 올라갔으니 복합기에서 지움
        except Exception as e:
            res["errors"].append(f"{name}: 복합기에서 지우지 못함 ({str(e)[:100]})")
    for site_name, period in sorted(touched):
        try: merge_month(nas, site_name, period)
        except Exception as e: res["errors"].append(f"{site_name} {period} 합치기 실패: {str(e)[:120]}")
    return res

def _finish(db, st: ScanSetting, res: dict):
    st.last_run = res["at"]; st.last_result = json.dumps(res, ensure_ascii=False); db.commit()

def run_for(db: Session, eng_id: str, manual: bool, now: Optional[datetime] = None) -> dict:
    st = _setting(db, eng_id)
    if not st or not st.smb_path: raise RuntimeError("복합기 공유 폴더가 설정되지 않았습니다")
    now = now or datetime.now()
    share = nas = None
    try:
        nas = open_nas(st)
        share = open_share(st, db)
        res = run(db, eng_id, share, nas, now, manual)
    except Exception as e:
        res = {"at": now.strftime("%Y-%m-%d %H:%M"), "manual": manual, "imported": [], "skipped": [], "deleted": 0,
               "errors": [f"수집 실패: {str(e)[:200] or type(e).__name__}"]}
    finally:
        if share: share.close()
        if nas: nas.close()
    _finish(db, st, res)
    return res

# ── API: 설정·시험·수집 ─────────────────────────────────
def _setting_dict(st: Optional[ScanSetting]):
    st = st or ScanSetting(nas_dir="점검표")
    try: last = json.loads(st.last_result) if st.last_result else None
    except ValueError: last = None
    return {"smb_path": st.smb_path or "", "smb_user": st.smb_user or "", "smb_has_pw": bool(st.smb_password),
            "nas_url": st.nas_url or "", "nas_user": st.nas_user or "",
            "nas_has_pw": bool(st.nas_password), "nas_dir": st.nas_dir or "",
            "last_run": st.last_run or "", "last_result": last}

class SettingIn(BaseModel):
    smb_path: str = ""
    smb_user: str = ""
    smb_password: Optional[str] = None     # None·"" = 그대로, clear_* 로 지움
    nas_url: str = ""
    nas_user: str = ""
    nas_password: Optional[str] = None
    nas_dir: str = "점검표"
    clear_smb_pw: bool = False
    clear_nas_pw: bool = False

@router.get("/checkscan/settings")
def get_settings(eng_id: str, db: Session = Depends(get_db)):
    return _setting_dict(_setting(db, eng_id))

@router.put("/checkscan/settings")
def put_settings(eng_id: str, data: SettingIn, db: Session = Depends(get_db)):
    if data.smb_path.strip():
        try: _smb_parts(data.smb_path)
        except ValueError as e: raise HTTPException(400, detail=str(e))
    if data.nas_url.strip() and not re.match(r"^https?://", data.nas_url.strip()):
        raise HTTPException(400, detail="NAS 주소는 http:// 또는 https:// 로 시작해야 합니다")
    nas_dir = (data.nas_dir or "").strip().strip("/")
    if not nas_dir or ".." in nas_dir.split("/"):
        raise HTTPException(400, detail="NAS 저장 폴더를 적어 주세요")
    st = _setting(db, eng_id, create=True)
    st.smb_path, st.smb_user = data.smb_path.strip(), data.smb_user.strip()
    st.nas_url, st.nas_user, st.nas_dir = data.nas_url.strip().rstrip("/"), data.nas_user.strip(), nas_dir
    if data.clear_smb_pw: st.smb_password = ""
    elif data.smb_password: st.smb_password = secure_store.encrypt(data.smb_password)
    if data.clear_nas_pw: st.nas_password = ""
    elif data.nas_password: st.nas_password = secure_store.encrypt(data.nas_password)
    db.commit()
    return _setting_dict(st)

@router.post("/checkscan/test")
def test_settings(eng_id: str, db: Session = Depends(get_db)):
    """접속 시험 + 미리 보기 (읽기만 — 파일을 옮기거나 지우지 않음)."""
    st = _setting(db, eng_id)
    out = {"smb": None, "nas": None}
    if st and st.smb_path:
        share = None
        try:
            share = open_share(st, db)
            files = share.list()
            pdfs = sorted(f["name"] for f in files if f["name"].lower().endswith(".pdf"))
            sites = db.query(Site).filter(Site.engineer_id == eng_id).all()
            out["smb"] = {"ok": True, "folder": share.root, "total": len(files), "files": [
                {"name": n, "site": s.name if s else "", "period": p, "reason": why}
                for n, s, p, why in classify(pdfs, sites, datetime.now())]}
        except Exception as e:
            out["smb"] = {"ok": False, "msg": str(e)[:300] or type(e).__name__}
        finally:
            if share: share.close()
    if st and st.nas_url:
        nas = None
        try:
            nas = open_nas(st)
            if not nas: raise RuntimeError("NAS 아이디·앱 비밀번호를 넣어 주세요")
            nas.check(); out["nas"] = {"ok": True}
        except Exception as e:
            out["nas"] = {"ok": False, "msg": str(e)[:300] or type(e).__name__}
        finally:
            if nas: nas.close()
    return out

@router.post("/checkscan/run")
def run_now(eng_id: str, db: Session = Depends(get_db)):
    try: return run_for(db, eng_id, manual=True)
    except RuntimeError as e: raise HTTPException(400, detail=str(e))


# ── API: 사이트 점검표 (NAS 를 그때그때 읽음) ──────────────
def _site(eng_id, site_id, db) -> Site:
    s = db.query(Site).filter(Site.id == site_id, Site.engineer_id == eng_id).first()
    if not s: raise HTTPException(404, detail="등록된 사이트가 없습니다")
    return s

def _nas_or_400(db, eng_id):
    nas = open_nas(_setting(db, eng_id))
    if not nas: raise HTTPException(400, detail="NAS 가 설정되지 않았습니다 (사이트 › 점검표 수집)")
    return nas

def _rel(path: str):
    """'2026/12월/파일.pdf' 만 받는다 (사이트 폴더 밖으로 못 나가게)."""
    p = (path or "").split("/")
    if len(p) != 3 or not re.fullmatch(r"20\d{2}", p[0]) or not re.fullmatch(r"(0[1-9]|1[0-2])월", p[1]) \
       or not p[2] or p[2] in (".", "..") or "\\" in p[2]:
        raise HTTPException(400, detail="잘못된 경로입니다")
    return p


def _cycle(s) -> str:
    """점검표 띠 칸: 월간 점검 계약이 있으면 12개월, 분기만 있으면 4분기, 없으면 '' (inspection.py)."""
    cy = inspection.contracts_by_cycle(s)
    return "월간" if "월간" in cy else "분기" if cy else ""

def _spans(s) -> list:
    """띠 주기 계약들의 기간 [[시작 YYYY-MM, 끝 YYYY-MM]] — 화면이 '계약 안인데 없음'을 판단(예전에는 사이트의 옛 계약 칸을 봐서
    점검 계약 시작 전 달까지 '없음'으로 보였음)."""
    cy = _cycle(s)
    return [list(inspection._span(c)) for c in inspection.contracts_by_cycle(s).get(cy, [])] if cy else []

@router.get("/sites/{site_id}/checks")
def list_checks(eng_id: str, site_id: str, db: Session = Depends(get_db)):
    s = _site(eng_id, site_id, db)
    nas = open_nas(_setting(db, eng_id))
    if not nas: return {"cycle": _cycle(s), "spans": _spans(s), "nas": False, "items": [], "error": ""}
    try: return {"cycle": _cycle(s), "spans": _spans(s), "nas": True, "items": site_files(nas, site_dir(s.name)), "error": ""}
    except Exception as e: return {"cycle": _cycle(s), "spans": _spans(s), "nas": True, "items": [], "error": str(e)[:200] or type(e).__name__}
    finally: nas.close()

@router.get("/sites/{site_id}/checks/file")
def get_check(eng_id: str, site_id: str, path: str, inline: bool = False, db: Session = Depends(get_db)):
    s = _site(eng_id, site_id, db); p = _rel(path); nas = _nas_or_400(db, eng_id)
    try: data = nas.get([site_dir(s.name)] + p)
    except RuntimeError as e: raise HTTPException(404 if "404" in str(e) else 502, detail=str(e))
    finally: nas.close()
    disp = f"{'inline' if inline else 'attachment'}; filename*=UTF-8''{quote(p[2])}"
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": disp})

@router.post("/sites/{site_id}/checks")
def upload_check(eng_id: str, site_id: str, period: str = Form(...), file: UploadFile = File(...),
                 db: Session = Depends(get_db)):
    s = _site(eng_id, site_id, db)
    if not re.match(r"^20\d{2}-(0[1-9]|1[0-2])$", period or ""):
        raise HTTPException(400, detail="점검 월을 골라 주세요")
    name = clean_name(file.filename or "")
    if not name.lower().endswith(".pdf"): raise HTTPException(400, detail="PDF 파일만 올릴 수 있습니다")
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES: raise HTTPException(400, detail="50MB 보다 큰 파일은 올릴 수 없습니다")
    try: _pdf_check(data)
    except Exception: raise HTTPException(400, detail="PDF 파일을 열 수 없습니다")
    nas = _nas_or_400(db, eng_id)
    try:
        folder = [site_dir(s.name)] + month_dir(period)
        nas.put(folder + [free_name(name, month_names(nas, folder))], data)
    except RuntimeError as e: nas.close(); raise HTTPException(502, detail=str(e))
    # 저장은 됐으니 합치기가 실패해도 ok — 예전에는 502 를 돌려 '올리기 실패'로 알고 다시 올려 같은 쪽이 두 번 들어갔음
    warn = ""
    try: merge_month(nas, site_dir(s.name), period)
    except Exception as e: warn = f"NAS 에 저장했지만 같은 달 파일과 합치지 못했습니다 — {str(e)[:120] or type(e).__name__}"
    finally: nas.close()
    return {"ok": True, "warning": warn}

@router.delete("/sites/{site_id}/checks/file")
def delete_check(eng_id: str, site_id: str, path: str, db: Session = Depends(get_db)):
    """NAS 에서 지운다 (한 달 = 파일 하나라 다시 합칠 것은 없음)."""
    s = _site(eng_id, site_id, db); p = _rel(path)
    nas = _nas_or_400(db, eng_id)
    try:
        nas.delete([site_dir(s.name)] + p)
    except RuntimeError as e: raise HTTPException(502, detail=str(e))
    finally: nas.close()
    return {"ok": True}
