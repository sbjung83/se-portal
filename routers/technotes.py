from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from database import get_db, TechNote, WorkPlan, Engineer, Schedule, Site, new_workplan, remove
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
import uuid
import io
import re
import json
from openpyxl import Workbook
from openpyxl.styles import Font, Border, Side, Alignment, PatternFill
from urllib.parse import quote

router = APIRouter()

class TechNoteIn(BaseModel):
    title: str
    category: Optional[str] = "기타"
    tags: Optional[str] = ""
    body: str

class TechNoteUpdate(BaseModel):
    title: Optional[str] = None
    category: Optional[str] = None
    tags: Optional[str] = None
    body: Optional[str] = None

TN_CATEGORIES = ("OS/서버구축", "HW장애/교체", "펌웨어/패치", "Storage/SAN", "네트워크/케이블", "기타")

def _check_note(title=None, category=None):
    if title is not None and not title.strip():
        raise HTTPException(status_code=400, detail="제목을 입력해주세요")
    if category is not None and category not in TN_CATEGORIES:
        raise HTTPException(status_code=400, detail="분류 값이 올바르지 않습니다")

@router.get("/api/engineers/{eng_id}/technotes")
def get_tech_notes(eng_id: str, db: Session = Depends(get_db)):
    notes = db.query(TechNote).filter(TechNote.engineer_id == eng_id).order_by(TechNote.created_at.desc()).all()
    return [_note_dict(n) for n in notes]

@router.post("/api/engineers/{eng_id}/technotes")
def create_tech_note(eng_id: str, note: TechNoteIn, db: Session = Depends(get_db)):
    _check_note(note.title, note.category)
    new_note = TechNote(
        id=f"tn-{uuid.uuid4().hex[:8]}",
        engineer_id=eng_id,
        title=note.title.strip(),
        category=note.category,
        tags=note.tags,
        body=note.body,
        created_at=datetime.utcnow().isoformat()
    )
    db.add(new_note)
    db.commit()
    db.refresh(new_note)
    return _note_dict(new_note)

@router.patch("/api/engineers/{eng_id}/technotes/{note_id}")
def update_tech_note(eng_id: str, note_id: str, note_update: TechNoteUpdate, db: Session = Depends(get_db)):
    note = db.query(TechNote).filter(TechNote.id == note_id, TechNote.engineer_id == eng_id).first()
    if not note:
        raise HTTPException(status_code=404, detail="기술 노트를 찾을 수 없습니다")
    _check_note(note_update.title, note_update.category)

    for k, v in note_update.dict(exclude_none=True).items():
        setattr(note, k, v.strip() if k == "title" else v)
    db.commit()
    return _note_dict(note)

@router.delete("/api/engineers/{eng_id}/technotes/{note_id}")
def delete_tech_note(eng_id: str, note_id: str, db: Session = Depends(get_db)):
    note = db.query(TechNote).filter(TechNote.id == note_id, TechNote.engineer_id == eng_id).first()
    if not note:
        raise HTTPException(status_code=404, detail="기술 노트를 찾을 수 없습니다")

    db.delete(note)
    db.commit()
    return {"ok": True}

def _note_dict(n):
    return {
        "id": n.id,
        "engineer_id": n.engineer_id,
        "title": n.title,
        "category": n.category,
        "tags": n.tags,
        "body": n.body,
        "created_at": n.created_at
    }

class WorkPlanIn(BaseModel):
    id: Optional[str] = None
    title: str
    work_date: Optional[str] = ""
    site: Optional[str] = ""
    worker: Optional[str] = ""
    reviewer: Optional[str] = ""
    status: Optional[str] = "예정"
    purpose: Optional[str] = ""
    impact: Optional[str] = ""
    prerequisites: Optional[str] = ""
    mop_content: Optional[str] = ""
    verification: Optional[str] = ""
    rollback_plan: Optional[str] = ""
    support_type: Optional[str] = "기술지원"

class WorkPlanUpdate(BaseModel):
    title: Optional[str] = None
    work_date: Optional[str] = None
    site: Optional[str] = None
    worker: Optional[str] = None
    reviewer: Optional[str] = None
    status: Optional[str] = None
    purpose: Optional[str] = None
    impact: Optional[str] = None
    prerequisites: Optional[str] = None
    mop_content: Optional[str] = None
    verification: Optional[str] = None
    rollback_plan: Optional[str] = None
    support_type: Optional[str] = None

WP_STATUSES = ("예정", "완료")
SUPPORT_TYPES = ("기술지원", "납품", "유선원격", "이전", "실사", "기타")

# 기술지원 화면에서 등록한 건은 id가 "wp-" 로 시작한다.
# 그 외(id = Schedule.id)는 점검일정 모달에서 작업자/결재자/MOP 보관용으로 만든 레코드 → 기술지원 실적에서 제외.
SUPPORT_ID_PREFIX = "wp-"

def support_only(query):
    """기술지원(점검일정 연동분 제외)만 남기는 필터"""
    return query.filter(WorkPlan.id.startswith(SUPPORT_ID_PREFIX))

def _support_types(value) -> str:
    """지원 구분(쉼표로 여러 개 가능)을 정해진 값만 남겨 정리. 하나도 없으면 '기술지원'."""
    got = {t.strip() for t in str(value or "").split(",")}
    return ",".join(t for t in SUPPORT_TYPES if t in got) or "기술지원"


def _sched_as_plans(db: Session, eng_id: str):
    """점검 일정 중 지원 구분을 함께 체크한 건을 기술지원 목록에 같이 보여 주기 위한 형태로 바꾼다."""
    scheds = Schedule.query(db).filter(Schedule.engineer_id == eng_id, Schedule.extra_types != "",
                                       Schedule.extra_types.isnot(None)).all()
    if not scheds:
        return []
    names = {s.id: s.name for s in db.query(Site).filter(Site.engineer_id == eng_id).all()}
    linked = {p.id: p for p in WorkPlan.query(db).filter(WorkPlan.engineer_id == eng_id,
                                                          WorkPlan.id.in_([s.id for s in scheds]))}
    out = []
    for s in scheds:
        lp = linked.get(s.id)
        g = lambda f: (getattr(lp, f) if lp else "") or ""
        out.append({"id": s.id, "title": s.title, "work_date": (lp.work_date if lp and (lp.work_date or "")[:10] == s.sched_date[:10] else s.sched_date),
                    "site": s.place, "worker": g("worker"), "reviewer": g("reviewer"), "status": s.status,
                    "purpose": s.memo or "", "impact": g("impact"), "prerequisites": g("prerequisites"),
                    "mop_content": g("mop_content"), "verification": g("verification"), "rollback_plan": g("rollback_plan"),
                    "support_type": _support_types(s.extra_types), "percall": bool(s.percall), "from_schedule": True, "has_plan": bool(lp)})
    return out


def _wp_dict(p):
    return {
        "id": p.id,
        "title": p.title,
        "work_date": p.work_date,
        "site": p.site,
        "percall": bool(p.percall),
        "worker": p.worker,
        "reviewer": p.reviewer,
        "status": p.status,
        "purpose": p.purpose,
        "impact": p.impact,
        "prerequisites": p.prerequisites,
        "mop_content": p.mop_content,
        "verification": p.verification,
        "rollback_plan": p.rollback_plan,
        "support_type": _support_types(p.support_type),
        "from_schedule": False, "has_plan": True,
    }

@router.get("/api/engineers/{eng_id}/workplans")
def get_work_plans(eng_id: str, scope: str = "support", db: Session = Depends(get_db)):
    """scope: support(기본, 기술지원만) / schedule(점검일정 연동분만) / all"""
    q = WorkPlan.query(db).filter(WorkPlan.engineer_id == eng_id)
    if scope == "support":
        q = support_only(q)
    elif scope == "schedule":
        q = q.filter(~WorkPlan.id.startswith(SUPPORT_ID_PREFIX))
    plans = [_wp_dict(p) for p in q.order_by(WorkPlan.work_date.desc()).all()]
    if scope == "support":      # 점검과 함께 한 지원(점검 일정에 체크된 건)도 같이 보여 준다
        plans = sorted(plans + _sched_as_plans(db, eng_id), key=lambda x: x["work_date"] or "", reverse=True)
    return plans

@router.post("/api/engineers/{eng_id}/workplans")
def create_work_plan(eng_id: str, plan: WorkPlanIn, db: Session = Depends(get_db)):
    plan_id = plan.id if plan.id else f"wp-{uuid.uuid4().hex[:8]}"
    if plan.status not in WP_STATUSES:
        plan.status = "예정"
    existing = WorkPlan.query(db).filter(WorkPlan.id == plan_id, WorkPlan.engineer_id == eng_id).first()

    if existing:
        for k, v in plan.dict(exclude={"id"}, exclude_none=True).items():
            setattr(existing, k, v)
        db.commit()
        return _wp_dict(existing)

    new_plan = new_workplan(
        db,
        id=plan_id,
        engineer_id=eng_id,
        title=plan.title,
        work_date=plan.work_date,
        site=plan.site,
        worker=plan.worker,
        reviewer=plan.reviewer,
        status=plan.status,
        purpose=plan.purpose,
        impact=plan.impact,
        prerequisites=plan.prerequisites,
        mop_content=plan.mop_content,
        verification=plan.verification,
        rollback_plan=plan.rollback_plan,
        support_type=_support_types(plan.support_type)
    )
    db.commit()
    return _wp_dict(new_plan)

@router.patch("/api/engineers/{eng_id}/workplans/{plan_id}")
def update_work_plan(eng_id: str, plan_id: str, plan_update: WorkPlanUpdate, db: Session = Depends(get_db)):
    plan = WorkPlan.query(db).filter(WorkPlan.id == plan_id, WorkPlan.engineer_id == eng_id).first()
    if not plan:
        raise HTTPException(status_code=404, detail="작업 계획을 찾을 수 없습니다")
    if plan_update.status is not None and plan_update.status not in WP_STATUSES:
        raise HTTPException(status_code=400, detail="올바르지 않은 상태 값입니다")
    if plan_update.support_type is not None:
        plan_update.support_type = _support_types(plan_update.support_type)
    if plan_update.title is not None and not plan_update.title.strip():
        raise HTTPException(status_code=400, detail="제목을 입력해주세요")
    
    for k, v in plan_update.dict(exclude_none=True).items():
        setattr(plan, k, v)
    if plan_update.status is not None:
        from routers.incidents import sync_entry_status
        sync_entry_status(db, eng_id, plan.id, plan_update.status)
    db.commit()
    return _wp_dict(plan)

@router.delete("/api/engineers/{eng_id}/workplans/{plan_id}")
def delete_work_plan(eng_id: str, plan_id: str, db: Session = Depends(get_db)):
    plan = WorkPlan.query(db).filter(WorkPlan.id == plan_id, WorkPlan.engineer_id == eng_id).first()
    if not plan:
        raise HTTPException(status_code=404, detail="작업 계획을 찾을 수 없습니다")

    remove(db, plan)         # 함께 등록한 장애는 단독으로 남는다
    db.commit()
    return {"detail": "삭제되었습니다"}

# ── 작업계획서 엑셀 생성 ─────────────────────────
# 레이아웃은 작업 계획 작성/수정 모달과 동일한 구성(1.기본 정보 / 2.작업 개요 / 3.MOP / 4.추가 계획)을 따른다.
_XL_COLS = ['A', 'B', 'C', 'D', 'E', 'F']
# A4 가로(인쇄 폭 277mm, 가로 1페이지 맞춤): 작업 상세(C)를 넓게 — CLI 한 줄(약 90자)이 줄바꿈 없이 들어가게
_XL_WIDTHS = {'A': 5, 'B': 38, 'C': 78, 'D': 12, 'E': 14, 'F': 20}
_LINE_HEIGHT = 15  # 10pt 맑은 고딕 한 줄 높이(pt) — 엑셀 기본 행 높이와 같은 값
_PAD = 6           # 칸 위아래 여백(pt)


def _text_px(t: str, mono: bool = False) -> float:
    """10pt 글자 폭(px). 맑은 고딕은 주간보고서와 같은 글자별 폭(reports._ch_em),
    Consolas(작업 상세)는 영문 0.55em·한글(대체 글꼴) 1em."""
    from routers.reports import _ch_em
    em = 10 * 96 / 72
    return sum((0.55 if ord(c) < 0x2E80 else 1.0) if mono else _ch_em(c) for c in t) * em


def _avail(cols: str, widths: dict = None) -> float:
    """칸(병합이면 여러 열)의 글자 폭(px): 열 너비 1 = 7px(기본 글꼴 Calibri 11) + 열마다 5px, 안 여백 6px, 8% 여유."""
    return (sum((widths or _XL_WIDTHS)[c] * 7 + 5 for c in cols) - 6) * 0.92


def _fit(text, cols: str, widths: dict = None) -> str:
    """맑은 고딕 글을 칸 폭에 맞게 직접 줄 나눔(주간보고서 _hang_text 와 같음, '- '·'1. ' 줄은 둘째 줄을 그 뒤에 맞춤).
    엑셀이 줄을 다시 바꾸지 않으므로 줄 수 = 행 높이 계산과 같다."""
    from routers.reports import _hang_text
    return _hang_text(str(text), _avail(cols, widths), 10) if text not in (None, "") else text


def _line_count(text, width_units: float, mono: bool = False) -> int:
    """주어진 너비(열 너비 합)에서 엑셀이 몇 줄로 나눌지 (띄어쓰기 단위 줄바꿈, 긴 단어는 글자 단위).
    열 너비 1 = 7px(통합 문서 기본 글꼴 Calibri 11) + 칸마다 5px, 칸 안 여백·엑셀의 올림을 감안해 8% 여유."""
    if text is None or text == "":
        return 1
    avail = (width_units * 7 + 5 - 6) * 0.92
    total = 0
    for line in str(text).split('\n'):
        n, cur = 1, ""
        for tok in re.findall(r"\S+\s*", line):
            if _text_px(cur + tok.rstrip(), mono) <= avail:
                cur += tok
                continue
            if cur:
                n += 1
            cur = ""
            for ch in tok:                      # 칸보다 긴 단어는 글자 단위로
                if cur and _text_px(cur + ch, mono) > avail:
                    n += 1
                    cur = ""
                cur += ch
        total += n
    return total


def _span_width(c1: str, c2: str) -> float:
    i1, i2 = _XL_COLS.index(c1), _XL_COLS.index(c2)
    return sum(_XL_WIDTHS[c] for c in _XL_COLS[i1:i2 + 1])


_MOP_KEYS = ('task', 'detail', 'time', 'worker', 'note')


def _parse_mop_line(line: str):
    """(구형식) '작업 내용 # 작업 상세 # 소요시간 # 작업자 # 비고' → 5개 컬럼.
    '#'이 더 들어있으면 남는 부분은 비고에 그대로 붙여 내용이 유실되지 않게 한다."""
    line = re.sub(r'^\s*#', '', line)  # 줄 맨 앞의 '#'은 구분자가 아닌 머리표로 간주
    parts = [p.strip() for p in line.split('#', 4)]
    parts += [''] * (5 - len(parts))
    return parts


def _mop_rows(content) -> list:
    """MOP 내용을 [[작업내용, 상세, 소요시간, 작업자, 비고], ...] 로 변환.
    신형식: 화면 표 입력기가 저장하는 JSON 배열 [{task, detail, time, worker, note}]
    구형식: '#' 구분 줄 텍스트"""
    s = (content or '').strip()
    if not s:
        return []
    if s.startswith('['):
        try:
            data = json.loads(s)
            if isinstance(data, list):
                rows = [[str((r or {}).get(k) or '').strip() for k in _MOP_KEYS] for r in data if isinstance(r, dict)]
                return [r for r in rows if any(r)]
        except ValueError:
            pass
    return [_parse_mop_line(l) for l in s.splitlines() if l.strip()]


def _build_work_plan_workbook(plan, engineer_name: str) -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "작업계획서"

    thin = Side(style='thin', color="808080")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal='center', vertical='center', wrap_text=True)
    left = Alignment(horizontal='left', vertical='center', wrap_text=True)

    f_title = Font(name='맑은 고딕', size=18, bold=True)
    f_section = Font(name='맑은 고딕', size=11, bold=True, color="FFFFFF")
    f_header = Font(name='맑은 고딕', size=10, bold=True)
    f_label = Font(name='맑은 고딕', size=10, bold=True)
    f_body = Font(name='맑은 고딕', size=10)
    f_cli = Font(name='Consolas', size=10)      # 작업 상세(CLI): 고정폭 — 한글은 엑셀이 대체 글꼴로 표시

    fill_section = PatternFill("solid", start_color="2F5597", end_color="2F5597")
    fill_header = PatternFill("solid", start_color="D9E1F2", end_color="D9E1F2")
    fill_label = PatternFill("solid", start_color="F2F2F2", end_color="F2F2F2")

    for col, w in _XL_WIDTHS.items():
        ws.column_dimensions[col].width = w

    def put(rng: str, value=None, font=f_body, align=left, fill=None):
        """범위에 테두리/스타일을 먼저 입힌 뒤 병합하고 값을 기록."""
        for row in ws[rng] if ':' in rng else [[ws[rng]]]:
            for c in row:
                c.border = border
                if fill:
                    c.fill = fill
        if ':' in rng:
            ws.merge_cells(rng)
        tl = ws[rng.split(':')[0]]
        tl.value = value
        tl.font = font
        tl.alignment = align
        return tl

    def set_height(r: int, lines: int, min_h: float = 22):
        h = max(min_h, lines * _LINE_HEIGHT + _PAD)
        cur = ws.row_dimensions[r].height or 0
        ws.row_dimensions[r].height = min(max(cur, h), 409)

    # --- 제목 + 결재란 (1~4행) ---
    put('A1:D4', "작 업 계 획 서", font=f_title, align=center)
    put('E1:F1', "결   재", font=f_label, align=center, fill=fill_label)
    put('E2', "담당", font=f_label, align=center, fill=fill_label)
    put('F2', "팀장", font=f_label, align=center, fill=fill_label)
    put('E3:E4', None, align=center)
    put('F3:F4', None, align=center)
    for r, h in ((1, 20), (2, 20), (3, 24), (4, 24)):
        ws.row_dimensions[r].height = h

    row = 6

    def section(title: str):
        nonlocal row
        put(f'A{row}:F{row}', title, font=f_section, align=left, fill=fill_section)
        ws.row_dimensions[row].height = 22
        row += 1

    def full_row(label: str, value, empty_text="-", min_lines=1):
        """라벨(A:B) + 값(C:F) 한 줄. 값 길이에 맞춰 행 높이 자동 계산."""
        nonlocal row
        value = _fit((value or "").strip() or empty_text, 'CDEF')
        put(f'A{row}:B{row}', label, font=f_label, align=center, fill=fill_label)
        put(f'C{row}:F{row}', value, align=left)          # 세로 가운데 — 라벨과 같은 높이에 (높이는 내용에 맞춤)
        lines = max(min_lines, value.count('\n') + 1)
        set_height(row, lines)
        row += 1

    def pair_row(l1: str, v1, l2: str, v2):
        """라벨(A:B) + 값(C:D) + 라벨(E) + 값(F)."""
        nonlocal row
        v1 = _fit((v1 or "").strip() or "-", 'CD')
        v2 = _fit((v2 or "").strip() or "-", 'F')
        put(f'A{row}:B{row}', l1, font=f_label, align=center, fill=fill_label)
        put(f'C{row}:D{row}', v1)
        put(f'E{row}', l2, font=f_label, align=center, fill=fill_label)
        put(f'F{row}', v2)
        lines = max(v1.count('\n'), v2.count('\n')) + 1
        set_height(row, lines)
        row += 1

    work_date = (plan.work_date or "").replace('T', ' ')

    # --- 1. 기본 정보 ---
    section("1. 기본 정보")
    full_row("작업명", plan.title)
    pair_row("작업 일시", work_date, "상태", plan.status)
    pair_row("사이트", plan.site, "작성자", engineer_name)
    pair_row("작업자", plan.worker, "결재/공유", plan.reviewer)
    pair_row("문서번호", plan.id, "작성일", datetime.now().strftime("%Y-%m-%d"))
    row += 1

    # --- 2. 작업 개요 ---
    section("2. 작업 개요")
    full_row("작업 목적", plan.purpose, min_lines=2)
    full_row("작업 영향도", plan.impact)
    full_row("사전 준비사항", plan.prerequisites, empty_text="해당 없음", min_lines=2 if '\n' in (plan.prerequisites or '') else 1)
    row += 1

    # --- 3. 상세 작업 절차 (MOP) ---
    section("3. 상세 작업 절차 (Method of Procedure)")
    headers = ['No.', '작업 내용', '작업 상세 (CLI 및 상세 내용)', '소요시간', '작업자', '비고']
    for i, h in enumerate(headers):
        put(f'{_XL_COLS[i]}{row}', h, font=f_header, align=center, fill=fill_header)
    ws.row_dimensions[row].height = 22
    mop_header_row = row
    row += 1

    mop_rows = _mop_rows(plan.mop_content)
    if not mop_rows:
        put(f'A{row}:F{row + 2}', "작성된 작업 절차가 없습니다.", align=center)
        row += 3
    else:
        for idx, cols in enumerate(mop_rows, 1):
            values = [idx] + [v if i == 1 else _fit(v, _XL_COLS[i + 1]) for i, v in enumerate(cols)]   # 작업 상세(CLI)는 그대로
            lines = 1
            for i, v in enumerate(values):
                col = _XL_COLS[i]
                put(f'{col}{row}', v, font=f_cli if col == 'C' else f_body,
                    align=center if col in ('A', 'D', 'E') else left)     # 한 줄의 칸은 모두 세로 가운데
                lines = max(lines, _line_count(v, _XL_WIDTHS[col], mono=col == 'C'))
            set_height(row, lines)
            row += 1
    row += 1

    # --- 4. 추가 계획 ---
    section("4. 추가 계획")
    full_row("작업 후 확인사항", plan.verification, empty_text="해당 없음", min_lines=2)
    full_row("비상 계획\n(Rollback)", plan.rollback_plan, empty_text="해당 없음", min_lines=2)

    # --- 인쇄/보기 설정: A4 가로, 가로 1페이지 맞춤 ---
    ws.sheet_view.showGridLines = False
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins.left = ws.page_margins.right = 0.4
    ws.page_margins.top = ws.page_margins.bottom = 0.5
    ws.print_options.horizontalCentered = True
    ws.print_area = f'A1:F{row - 1}'
    ws.print_title_rows = f'{mop_header_row}:{mop_header_row}' if len(mop_rows) > 20 else None
    return wb


@router.get("/api/engineers/{eng_id}/workplans/{plan_id}/download")
def download_work_plan_excel_template(eng_id: str, plan_id: str, db: Session = Depends(get_db)):
    plan = WorkPlan.query(db).filter(WorkPlan.id == plan_id, WorkPlan.engineer_id == eng_id).first()
    if not plan:
        raise HTTPException(status_code=404, detail="작업 계획을 찾을 수 없습니다")

    engineer = db.query(Engineer).filter(Engineer.id == eng_id).first()
    wb = _build_work_plan_workbook(plan, engineer.name if engineer else "")

    stream = io.BytesIO()
    wb.save(stream)
    stream.seek(0)

    safe_title = re.sub(r'[\\/*?:"<>|]', "_", plan.title or "")
    m = re.match(r'(\d{4})-(\d{2})-(\d{2})', plan.work_date or "")
    work_date_str = "".join(m.groups()) if m else "N_A"
    filename = f"작업계획서_{work_date_str}_{safe_title}.xlsx"
    filename_encoded = quote(filename)

    return StreamingResponse(stream,
                             media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={'Content-Disposition': f"attachment; filename*=UTF-8''{filename_encoded}"})
