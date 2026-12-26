"""이슈 문서 — 점검·기술지원·장애처리 입력 1건에 붙이는 '작업 중 이슈 정리' 파일 (워드·PDF·캡처·텍스트).

정리는 포털 밖에서 하고(포털에 AI 기능 없음 — 사용자 결정), 포털은 보관·보기·검색·후속 조치 표시만 한다.
 - 올리기: POST /entries/{entry_id}/files (entry_id 는 입력 id 또는 장애 id)
 - 보기:   GET /issue-docs/{id}/view → 워드(.docx/.doc)는 PDF 사본(docpdf, LibreOffice — 올릴 때 만들고, 예전 파일은 처음 볼 때),
           사본을 못 만들면 .docx 는 mammoth HTML(허용한 태그만 남김). 텍스트는 글자, PDF·그림은 inline 내려받기
 - 파일 바꾸기: PUT /issue-docs/{id}/file → 같은 줄(종류·후속 조치 유지)의 파일만 새것으로, PDF 사본도 다시
 - 모아 보기·검색: GET /issue-docs?q=&follow=1 (본문은 워드·텍스트만 검색)
 - 목록 배지:  GET /issue-docs/links → {입력 id 또는 장애 id: {n, follow}}
 - 후속 조치:  PATCH /issue-docs/{id} {follow_up, follow_note} → 대시보드 '확인할 것'(follow_count)
 - 종류(kind): issue = 이슈 문서, mop = 세부 작업계획을 정리한 문서(입력 창 '세부 작업계획' 탭의 '문서 첨부', 2026-12-15).
   올리기·목록은 ?kind= 로 나누고, 모아 보기·검색·배지·후속 조치는 이슈 문서만 센다. 보기·받기·삭제는 같은 API.
 - 기술 노트 첨부(kind=note): POST|GET /technotes/{note_id}/files — entry_id 칸에 노트 id 를 넣는다. 보기·받기·바꾸기·삭제는 같은 API,
   모아 보기·배지·후속 조치에는 안 들어감. 스크립트·설정 파일·압축(NOTE_TEXTS·NOTE_ETC)도 받는다.
파일: uploads/<eng_id>/entries/<uuid+확장자> (database.entry_file_path). 표: entry_files (마이그레이션 0013).
"""
import os
import re
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from lxml import html as LH
from pydantic import BaseModel
from sqlalchemy.orm import Session, defer

import database
import docpdf
from database import Entry, EntryFile, Site, TechNote, entry_of, get_db

router = APIRouter(prefix="/api/engineers/{eng_id}", tags=["issuedocs"])

MAX_BYTES = 50 * 1024 * 1024
MAX_TEXT = 200_000
DOCX, TEXTS = {".docx"}, {".txt", ".log", ".md", ".csv"}
INLINE = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
          ".gif": "image/gif", ".webp": "image/webp"}
ALLOWED = DOCX | TEXTS | set(INLINE) | {".doc", ".hwp", ".hwpx", ".xlsx", ".xls", ".pptx", ".zip"}
# 기술 노트에는 스크립트·설정 파일도 붙인다 (보기 창은 글자로만 보여 줌)
NOTE_TEXTS = {".sh", ".ps1", ".bat", ".cmd", ".py", ".sql", ".conf", ".cfg", ".ini", ".yaml", ".yml", ".json", ".xml"}
NOTE_ETC = {".tar", ".gz", ".tgz", ".7z"}
KINDS = ("issue", "mop")
ISSUE, NOTE = "issue", "note"


def _ext(name: str) -> str:
    return os.path.splitext(name)[1].lower()


# ── 워드 → HTML (보기 창) ─────────────────────────────
_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "strong", "b", "em", "i", "u", "s", "sub", "sup", "br",
         "ul", "ol", "li", "table", "thead", "tbody", "tr", "td", "th", "a", "img", "blockquote", "pre", "code", "div", "span"}
_DROP = {"script", "style", "iframe", "object", "embed", "form", "input", "button", "textarea", "select",
         "link", "meta", "base", "svg", "math", "frame", "frameset", "template"}
_IMG_SRC = re.compile(r"^data:image/(png|jpe?g|gif|webp|bmp);base64,", re.I)
_HREF = re.compile(r"^(https?:|mailto:|#)", re.I)


def safe_html(raw: str) -> str:
    """mammoth 결과에서 허용한 태그·속성만 남긴다 (스크립트·이벤트 속성·javascript: 주소·svg 그림 제거)."""
    if not raw.strip():
        return ""
    root = LH.fragment_fromstring(raw, create_parent="div")
    for el in list(root.iter()):
        if el is root or el.getparent() is None:
            continue
        tag = el.tag if isinstance(el.tag, str) else None
        if tag is None or tag.lower() in _DROP:
            el.drop_tree()
            continue
        tag = tag.lower()
        if tag not in _TAGS:
            el.drop_tag()
            continue
        keep = {}
        if tag == "a" and _HREF.match((el.get("href") or "").strip()):
            keep["href"] = el.get("href").strip()
            if not keep["href"].startswith("#"):
                keep["target"], keep["rel"] = "_blank", "noopener noreferrer"
        if tag == "img":
            src = (el.get("src") or "").strip()
            if not _IMG_SRC.match(src):
                el.drop_tree()
                continue
            keep["src"] = src
            if el.get("alt"):
                keep["alt"] = el.get("alt")
        if tag in ("td", "th"):
            for k in ("colspan", "rowspan"):
                if (el.get(k) or "").isdigit():
                    keep[k] = el.get(k)
        if tag == "p" and el.get("class") in ("idoc-title", "idoc-center"):
            keep["class"] = el.get("class")
        el.attrib.clear()
        el.attrib.update(keep)
    out = LH.tostring(root, encoding="unicode")          # <div>…</div> — 바깥 div 만 벗긴다
    return out[len("<div>"):-len("</div>")] if out.startswith("<div>") else out


# 워드의 명령어 스타일 → <pre>(문단)·<code>(글 안). 이어진 명령어 문단은 한 상자로 합친다.
_STYLE_MAP = "\n".join(
    [f"p[style-name='{n}'] => pre:separator('\\n')" for n in ("Code", "Source Code", "HTML Preformatted", "코드")]
    + [f"r[style-name='{n}'] => code" for n in ("Code Char", "Verbatim Char", "HTML Code", "Source Code Char")])


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MONO = ("consolas", "courier", "d2coding", "mono", "lucida console", "menlo", "monaco", "source code")


def _docx_layout(path: str):
    """원본 워드에서 mammoth 가 버리는 모양을 읽는다.
    (표마다 열 너비 비율 목록 — 문서 순서, 고정폭 글꼴 문단 스타일 이름, 가운데 정렬 문단 스타일 이름, 제목 스타일 이름)"""
    import zipfile
    from lxml import etree
    tables, mono, center, title = [], [], [], []
    try:
        with zipfile.ZipFile(path) as z:
            doc = etree.fromstring(z.read("word/document.xml"))
            styles = etree.fromstring(z.read("word/styles.xml")) if "word/styles.xml" in z.namelist() else None
    except Exception:
        return tables, mono, center, title
    for tbl in doc.iter(_W + "tbl"):
        ws = [int(g.get(_W + "w") or 0) for g in tbl.findall(f"{_W}tblGrid/{_W}gridCol")]
        tables.append([round(w * 100 / sum(ws), 2) for w in ws] if ws and sum(ws) > 0 and all(ws) else [])
    for st in (styles.iter(_W + "style") if styles is not None else []):
        if st.get(_W + "type") != "paragraph":
            continue
        nm = st.find(_W + "name")
        name = nm.get(_W + "val") if nm is not None else ""
        if not name or "'" in name:
            continue
        fonts = " ".join(v for f in st.iter(_W + "rFonts") for k, v in f.attrib.items() if k != _W + "hint").lower()
        jc = st.find(f"{_W}pPr/{_W}jc")
        if any(m in fonts for m in _MONO):
            mono.append(name)
        elif name.lower() == "title":
            title.append(name)
        elif jc is not None and jc.get(_W + "val") == "center":
            center.append(name)
    return tables, mono, center, title


def docx_html(path: str) -> str:
    import mammoth
    tables, mono, center, title = _docx_layout(path)
    style_map = "\n".join([_STYLE_MAP]
                          + [f"p[style-name='{n}'] => pre:separator('\\n')" for n in mono]
                          + [f"p[style-name='{n}'] => p.idoc-title:fresh" for n in title]
                          + [f"p[style-name='{n}'] => p.idoc-center:fresh" for n in center])
    with open(path, "rb") as f:
        html = safe_html(mammoth.convert_to_html(f, style_map=style_map).value)
    return _apply_widths(html, tables)


def _apply_widths(html: str, tables: list) -> str:
    """표에 원본 열 너비를 붙인다(<colgroup>, 고정 배치) — 브라우저가 글자 양으로 열을 다시 잡아 줄이 달리 넘어가지 않게.
    표 개수·열 개수가 원본과 다르면 그 표는 그대로 둔다."""
    if not html or not tables:
        return html
    root = LH.fragment_fromstring(html, create_parent="div")
    tbls = list(root.iter("table"))
    if len(tbls) != len(tables):
        return html
    for t, ws in zip(tbls, tables):
        first = next(t.iter("tr"), None)
        span = sum(int(c.get("colspan") or 1) for c in first if c.tag in ("td", "th")) if first is not None else 0
        if not ws or span != len(ws):
            continue
        cg = LH.Element("colgroup")
        for w in ws:
            cg.append(LH.Element("col", style=f"width:{w}%"))
        t.insert(0, cg)
        t.set("class", "idoc-fixed")
    out = LH.tostring(root, encoding="unicode")
    return out[len("<div>"):-len("</div>")] if out.startswith("<div>") else out


def extract_text(path: str, ext: str) -> str:
    """검색용 본문 (워드·텍스트만)."""
    try:
        if ext in DOCX:
            import mammoth
            with open(path, "rb") as f:
                return mammoth.extract_raw_text(f).value[:MAX_TEXT]
        if ext in TEXTS:
            return _read_text(path)[:MAX_TEXT]
    except Exception:
        return ""
    return ""


def _read_text(path: str) -> str:
    raw = open(path, "rb").read(5 * 1024 * 1024)
    for enc in ("utf-8-sig", "cp949"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", "replace")


# ── 공통 ─────────────────────────────────────────────
def entry_types(e: Entry) -> list:
    out = ["점검"] if e.is_check else []
    out += [t for t in (e.support or "").split(",") if t]
    if e.inc_id:
        out.append("장애처리")
    return out


def _site_names(db, eng_id) -> dict:
    return {s.id: s.name for s in db.query(Site).filter(Site.engineer_id == eng_id).all()}


def _kind(kind: str) -> str:
    if kind not in KINDS:
        raise HTTPException(400, detail="문서 종류가 올바르지 않습니다 (issue / mop)")
    return kind


def _dict(f: EntryFile, e: Optional[Entry] = None, sites: Optional[dict] = None) -> dict:
    # doc_kind = 문서 종류(issue/mop). 보기 응답의 kind(html/text/pdf…)와 이름이 겹치지 않게 따로 둔다
    d = {"id": f.id, "entry_id": f.entry_id, "doc_kind": f.kind or ISSUE, "filename": f.filename, "size": f.size or 0, "ext": _ext(f.filename),
         "uploaded_at": f.uploaded_at or "", "follow_up": bool(f.follow_up), "follow_note": f.follow_note or "",
         "viewable": _ext(f.filename) in DOCX | TEXTS | NOTE_TEXTS | set(INLINE)}
    if e is not None:
        d.update({"day": e.day or "", "title": e.title or "", "types": entry_types(e), "inc_id": e.inc_id or "",
                  "site_name": (sites or {}).get(e.site_id) or e.customer or "", "site_id": e.site_id or ""})
    return d


def _get(db, eng_id, fid) -> EntryFile:
    f = db.query(EntryFile).filter(EntryFile.id == fid, EntryFile.engineer_id == eng_id).first()
    if not f:
        raise HTTPException(404, detail="문서를 찾을 수 없습니다")
    return f


def _path(f: EntryFile) -> str:
    path = database.entry_file_path(f.engineer_id, f.stored_name)
    if not os.path.isfile(path):
        raise HTTPException(404, detail="파일이 서버에 없습니다")
    return path


def follow_count(db, eng_id) -> tuple:
    """후속 조치가 남은 이슈 문서 (건수, 가장 이른 작업 날짜) — 입력이 있는 것만."""
    rows = db.query(EntryFile, Entry).join(Entry, Entry.id == EntryFile.entry_id) \
             .filter(EntryFile.engineer_id == eng_id, EntryFile.kind == ISSUE, EntryFile.follow_up == True).all()   # noqa: E712
    return len(rows), min((e.day or "" for _, e in rows), default="")


# ── 입력 1건의 이슈 문서 ─────────────────────────────
def _entry(db, eng_id, entry_id) -> Entry:
    e = entry_of(db, eng_id, entry_id)
    if e is None:
        raise HTTPException(404, detail="일정을 찾을 수 없습니다 — 먼저 저장하세요")
    return e


def mop_doc_names(db, eng_id, entry_id) -> list:
    """세부 작업계획(MOP) 문서 파일 이름 — 작업계획서 엑셀·To Do 가 씀."""
    return [n for (n,) in db.query(EntryFile.filename).filter(EntryFile.engineer_id == eng_id, EntryFile.entry_id == entry_id,
                                                             EntryFile.kind == "mop").order_by(EntryFile.uploaded_at, EntryFile.filename)]


def _receive(eng_id: str, file: UploadFile, kind: str = ISSUE):
    """올린 파일을 uploads 에 저장 → (원래 이름, 저장 이름, 경로, 크기). 형식·크기 검사."""
    name = os.path.basename((file.filename or "").replace("\\", "/")).strip()
    if not name:
        raise HTTPException(400, detail="파일 이름이 없습니다")
    ext = _ext(name)
    if ext not in (ALLOWED | NOTE_TEXTS | NOTE_ETC if kind == NOTE else ALLOWED):
        raise HTTPException(400, detail="올릴 수 있는 파일: 워드(.docx/.doc)·한글·PDF·그림·텍스트·엑셀·파워포인트·zip"
                            + ("·스크립트(.sh/.ps1 등)·설정 파일·tar/gz/7z" if kind == NOTE else ""))
    stored = f"{uuid.uuid4()}{ext}"
    path = database.entry_file_path(eng_id, stored)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    size = 0
    try:
        with open(path, "wb") as out:
            while True:
                chunk = file.file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_BYTES:
                    raise HTTPException(413, detail="파일이 너무 큽니다 (최대 50MB)")
                out.write(chunk)
    except Exception:
        if os.path.exists(path):
            os.remove(path)
        raise
    if size == 0:
        os.remove(path)
        raise HTTPException(400, detail="빈 파일은 올릴 수 없습니다")
    return name, stored, path, size


def _ensure_pdf(f: EntryFile) -> Optional[str]:
    """워드 문서의 보기용 PDF 사본 경로. 없으면 만든다(실패하면 .view.fail 을 남겨 다시 시도하지 않음)."""
    if _ext(f.filename) not in docpdf.SOURCES:
        return None
    src = database.entry_file_path(f.engineer_id, f.stored_name)
    pdf, fail = database.entry_file_extras(f.engineer_id, f.stored_name)
    if os.path.isfile(pdf):
        return pdf
    if os.path.isfile(fail) or not os.path.isfile(src):
        return None
    if docpdf.to_pdf(src, pdf):
        return pdf
    try:
        open(fail, "w").close()
    except OSError:
        pass
    return None


def _remove_files(eng_id: str, stored: str):
    for p in (database.entry_file_path(eng_id, stored), *database.entry_file_extras(eng_id, stored)):
        if stored and os.path.isfile(p):
            os.remove(p)


@router.get("/entries/{entry_id}/files")
def list_entry_files(eng_id: str, entry_id: str, db: Session = Depends(get_db), kind: str = ISSUE):
    e = _entry(db, eng_id, entry_id)
    rows = db.query(EntryFile).filter(EntryFile.engineer_id == eng_id, EntryFile.entry_id == e.id, EntryFile.kind == _kind(kind)) \
             .order_by(EntryFile.uploaded_at, EntryFile.filename).all()
    return [_dict(f) for f in rows]


@router.post("/entries/{entry_id}/files")
def upload_entry_file(eng_id: str, entry_id: str, file: UploadFile = File(...), db: Session = Depends(get_db), kind: str = ISSUE):
    kind = _kind(kind)
    return _add_file(db, eng_id, _entry(db, eng_id, entry_id).id, file, kind)


def _add_file(db, eng_id, owner_id, file: UploadFile, kind: str) -> dict:
    name, stored, path, size = _receive(eng_id, file, kind)
    ext = _ext(name)
    f = EntryFile(id=str(uuid.uuid4()), engineer_id=eng_id, entry_id=owner_id, filename=name, stored_name=stored,
                  size=size, text=extract_text(path, ext), follow_up=False, follow_note="", kind=kind,
                  uploaded_at=datetime.now().strftime("%Y-%m-%d %H:%M"))
    db.add(f)
    db.commit()
    _ensure_pdf(f)                                       # 워드면 보기용 PDF 사본 (몇 초)
    return _dict(f)


# ── 기술 노트 첨부 ───────────────────────────────────
def note_files(db, eng_id, note_ids=None) -> dict:
    """노트 id → 첨부 목록 (올린 순). 목록 응답에 실으므로 검색용 본문(text)은 읽지 않는다."""
    q = db.query(EntryFile).options(defer(EntryFile.text)).filter(EntryFile.engineer_id == eng_id, EntryFile.kind == NOTE)
    if note_ids is not None:
        q = q.filter(EntryFile.entry_id.in_(note_ids))
    out = {}
    for f in q.order_by(EntryFile.uploaded_at, EntryFile.filename):
        out.setdefault(f.entry_id, []).append(_dict(f))
    return out


def delete_note_files(db, eng_id, note_id) -> list:
    """노트를 지울 때: 첨부 줄을 지우고(commit 은 부른 쪽) 저장 이름을 돌려준다 — commit 뒤 _remove_files 로 파일을 지운다."""
    rows = db.query(EntryFile).filter(EntryFile.engineer_id == eng_id, EntryFile.entry_id == note_id, EntryFile.kind == NOTE).all()
    stored = [f.stored_name for f in rows]
    for f in rows:
        db.delete(f)
    return stored


def _note(db, eng_id, note_id) -> TechNote:
    n = db.query(TechNote).filter(TechNote.id == note_id, TechNote.engineer_id == eng_id).first()
    if not n:
        raise HTTPException(404, detail="기술 노트를 찾을 수 없습니다")
    return n


@router.get("/technotes/{note_id}/files")
def list_note_files(eng_id: str, note_id: str, db: Session = Depends(get_db)):
    _note(db, eng_id, note_id)
    return note_files(db, eng_id, [note_id]).get(note_id, [])


@router.post("/technotes/{note_id}/files")
def upload_note_file(eng_id: str, note_id: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    return _add_file(db, eng_id, _note(db, eng_id, note_id).id, file, NOTE)


# ── 모아 보기·검색 ───────────────────────────────────
@router.get("/issue-docs")
def list_issue_docs(eng_id: str, q: str = "", follow: bool = False, db: Session = Depends(get_db)):
    """모든 이슈 문서 (최근 작업부터). q = 파일 이름·본문·사이트·제목, follow = 후속 조치 남은 것만."""
    rows = db.query(EntryFile, Entry).join(Entry, Entry.id == EntryFile.entry_id) \
             .filter(EntryFile.engineer_id == eng_id, EntryFile.kind == ISSUE).all()
    sites = _site_names(db, eng_id)
    words = [w.lower() for w in q.split() if w]
    out = []
    for f, e in rows:
        if follow and not f.follow_up:
            continue
        if words:
            hay = " ".join([f.filename, f.text or "", f.follow_note or "", e.title or "",
                            sites.get(e.site_id) or e.customer or ""]).lower()
            if not all(w in hay for w in words):
                continue
        d = _dict(f, e, sites)
        if words and f.text:
            d["hit"] = _snippet(f.text, words)
        out.append(d)
    out.sort(key=lambda d: (d["day"], d["uploaded_at"]), reverse=True)
    return out


def _snippet(text: str, words: list, width: int = 60) -> str:
    low = text.lower()
    for w in words:
        i = low.find(w)
        if i >= 0:
            a, b = max(0, i - width), min(len(text), i + len(w) + width)
            return ("…" if a else "") + " ".join(text[a:b].split()) + ("…" if b < len(text) else "")
    return ""


@router.get("/issue-docs/links")
def issue_doc_links(eng_id: str, db: Session = Depends(get_db)):
    """목록 배지용: 입력 id·장애 id → {n: 문서 수, follow: 후속 조치 남은 수}."""
    rows = db.query(EntryFile.follow_up, Entry.id, Entry.inc_id).join(Entry, Entry.id == EntryFile.entry_id) \
             .filter(EntryFile.engineer_id == eng_id, EntryFile.kind == ISSUE).all()
    out = {}
    for fu, eid, inc in rows:
        for k in {eid, inc} - {"", None}:
            d = out.setdefault(k, {"n": 0, "follow": 0})
            d["n"] += 1
            d["follow"] += 1 if fu else 0
    return {"ids": out}


# ── 문서 하나 ─────────────────────────────────────────
@router.get("/issue-docs/{fid}/view")
def view_issue_doc(eng_id: str, fid: str, db: Session = Depends(get_db)):
    """보기 창 내용. kind = html(워드) / text / pdf / image / none(원본 받기만)."""
    f = _get(db, eng_id, fid)
    e = entry_of(db, eng_id, f.entry_id)
    d = _dict(f, e, _site_names(db, eng_id)) if e else _dict(f)
    ext = _ext(f.filename)
    path = _path(f)
    if ext in docpdf.SOURCES and _ensure_pdf(f):
        d.update(kind="pdf", pdf_view=True)             # 화면은 /pdf (A4 쪽·열 너비가 원본 그대로)
    elif ext in DOCX:
        try:
            d.update(kind="html", html=docx_html(path))
        except Exception:
            d.update(kind="none", reason="워드 파일을 읽지 못했습니다 — 원본을 받아 확인하세요")
    elif ext in TEXTS | NOTE_TEXTS:
        d.update(kind="text", text=_read_text(path))
    elif ext == ".pdf":
        d.update(kind="pdf")
    elif ext in INLINE:
        d.update(kind="image")
    elif ext == ".doc":
        d.update(kind="none", reason="이 워드 파일은 PDF 로 바꾸지 못했습니다 — 원본을 받아 확인하세요")
    else:
        d.update(kind="none", reason=("한글 파일은 화면에서 볼 수 없습니다 — PDF 로 저장해 올리면 바로 볼 수 있습니다"
                                      if ext in (".hwp", ".hwpx") else "이 형식은 화면에서 볼 수 없습니다 — 원본을 받아 확인하세요"))
    return d


@router.get("/issue-docs/{fid}/download")
def download_issue_doc(eng_id: str, fid: str, inline: bool = False, db: Session = Depends(get_db)):
    f = _get(db, eng_id, fid)
    path = _path(f)
    mt = INLINE.get(_ext(f.filename))
    if inline and mt:
        return FileResponse(path, media_type=mt, filename=f.filename, content_disposition_type="inline")
    return FileResponse(path, filename=f.filename)


@router.get("/issue-docs/{fid}/pdf")
def issue_doc_pdf(eng_id: str, fid: str, db: Session = Depends(get_db)):
    """워드 문서의 보기용 PDF 사본 (inline — 보기 창·인쇄)."""
    f = _get(db, eng_id, fid)
    pdf = _ensure_pdf(f)
    if not pdf:
        raise HTTPException(404, detail="PDF 로 바꾸지 못한 문서입니다 — 원본을 받아 확인하세요")
    return FileResponse(pdf, media_type="application/pdf", filename=os.path.splitext(f.filename)[0] + ".pdf",
                        content_disposition_type="inline")


@router.put("/issue-docs/{fid}/file")
def replace_issue_doc(eng_id: str, fid: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    """파일 바꾸기: 같은 줄(입력·종류·후속 조치는 그대로)의 파일을 새것으로. 예전 파일·PDF 사본은 지운다."""
    f = _get(db, eng_id, fid)
    name, stored, path, size = _receive(eng_id, file, f.kind or ISSUE)
    old = f.stored_name
    f.filename, f.stored_name, f.size = name, stored, size
    f.text = extract_text(path, _ext(name))
    f.uploaded_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    db.commit()
    _remove_files(eng_id, old)
    _ensure_pdf(f)
    return _dict(f)


class DocUpdate(BaseModel):
    follow_up: Optional[bool] = None
    follow_note: Optional[str] = None


@router.patch("/issue-docs/{fid}")
def update_issue_doc(eng_id: str, fid: str, data: DocUpdate, db: Session = Depends(get_db)):
    f = _get(db, eng_id, fid)
    if data.follow_up is not None:
        f.follow_up = data.follow_up
    if data.follow_note is not None:
        f.follow_note = data.follow_note.strip()[:200]
    db.commit()
    return _dict(f)


@router.delete("/issue-docs/{fid}")
def delete_issue_doc(eng_id: str, fid: str, db: Session = Depends(get_db)):
    f = _get(db, eng_id, fid)
    eng, stored = f.engineer_id, f.stored_name
    db.delete(f)
    db.commit()
    _remove_files(eng, stored)                           # 원본 + PDF 사본
    return {"ok": True}
