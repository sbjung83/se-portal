from sqlalchemy import create_engine, Column, String, Integer, Float, Boolean, Text, DateTime, ForeignKey, Index
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship, Session as _OrmSession
from sqlalchemy import event, delete as _sa_delete
from datetime import datetime
import os, hashlib, hmac, secrets

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH  = os.path.join(BASE_DIR, "data", "portal.db")
DATABASE_URL = f"sqlite:///{DB_PATH}"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# 비밀번호 저장: 솔트 + 반복 해시(PBKDF2-SHA256). 형식 "pbkdf2_sha256$반복수$솔트$해시"
PW_ITERATIONS = 310000

def hash_pw(pw: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), PW_ITERATIONS)
    return f"pbkdf2_sha256${PW_ITERATIONS}${salt}${dk.hex()}"

def verify_pw(pw: str, stored: str):
    """(일치 여부, 새 방식으로 다시 저장해야 하는지) 반환. 예전 SHA-256 저장분도 확인한다."""
    stored = stored or ""
    if stored.startswith("pbkdf2_sha256$"):
        try:
            _, it, salt, hx = stored.split("$")
            dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), int(it))
        except ValueError:
            return False, False
        return hmac.compare_digest(dk.hex(), hx), int(it) != PW_ITERATIONS
    legacy = hashlib.sha256(pw.encode()).hexdigest()
    return hmac.compare_digest(legacy, stored), True

# ── 사용자 ────────────────────────────────────
class User(Base):
    __tablename__ = "users"
    id          = Column(String, primary_key=True)
    username    = Column(String, nullable=False, unique=True)
    password    = Column(String, nullable=False)
    engineer_id = Column(String, ForeignKey("engineers.id"), nullable=True)  # 1:1 매핑
    created_at  = Column(DateTime, default=datetime.utcnow)
    is_admin    = Column(Boolean, default=False)   # 관리자: 개발 체크리스트 등 관리 메뉴 사용
    is_lead     = Column(Boolean, default=False)   # 팀장: 팀 주간보고서(엔지니어들이 제출한 주간보고서 취합) 열람
    dept        = Column(String, default="")       # 부서 (회원 가입 때 입력)
    position    = Column(String, default="")       # 직급
    email       = Column(String, default="")
    approved    = Column(Boolean, default=True)    # 관리자 승인 여부. 가입 직후는 False(승인 대기) → 로그인 불가
    slack_id    = Column(String, default="")       # 슬랙 멤버 ID(U…) — 테스트 VM 슬랙 봇이 포털 계정을 찾음(슬랙 이메일 = 포털 이메일이면 자동으로 채움)
    approved_at = Column(String, default="")       # 승인한 때 "YYYY-MM-DD HH:MM". 비어 있고 approved=False 면 승인 대기, 값이 있으면 사용 중지
    is_inv      = Column(Boolean, default=False)   # 재고 담당: 재고 관리의 품목·입고·수량 조정·보관 위치를 고침 (관리자가 계정 관리에서 지정)
    engineer    = relationship("Engineer")

# ── 엔지니어 ──────────────────────────────────
class Engineer(Base):
    __tablename__ = "engineers"
    id         = Column(String, primary_key=True)
    name       = Column(String, nullable=False, unique=True)
    memo       = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    sites = relationship("Site",    back_populates="engineer", cascade="all, delete")
    logs  = relationship("WorkLog", back_populates="engineer", cascade="all, delete")

# ── 사이트 ────────────────────────────────────
class Site(Base):
    __tablename__ = "sites"
    id          = Column(String, primary_key=True)
    engineer_id = Column(String, ForeignKey("engineers.id"), nullable=False)
    name        = Column(String, nullable=False)
    location    = Column(String, default="")
    manager     = Column(String, default="")
    contact     = Column(String, default="")
    memo        = Column(Text, default="")
    created_at  = Column(DateTime, default=datetime.utcnow)
    contract_start = Column(String, default="")    # 유지보수 계약 시작일 YYYY-MM-DD
    contract_end   = Column(String, default="")    # 유지보수 계약 종료일
    check_cycle    = Column(String, default="")    # 옛 칸(안 씀): 점검 주기는 지원 계약으로 옮김 (마이그레이션 0024, inspection.py)
    archived       = Column(Boolean, default=False)  # 보관(계약 종료 등): 목록·선택 칸·알림에서 빠지고 데이터는 남는다

    engineer   = relationship("Engineer",      back_populates="sites")
    devices    = relationship("Device",        back_populates="site", cascade="all, delete")
    accesses   = relationship("Access",        back_populates="site", cascade="all, delete")
    reports    = relationship("Report",        back_populates="site", cascade="all, delete")
    notes      = relationship("Note",          back_populates="site", cascade="all, delete")
    entries    = relationship("Entry",         back_populates="site")      # 점검·기술지원·장애 (사이트 삭제는 sites.delete_site 가 정리)
    issues     = relationship("Issue",         back_populates="site", cascade="all, delete")
    checklists = relationship("SiteChecklist", back_populates="site", cascade="all, delete")
    racks      = relationship("Rack", cascade="all, delete")
    rack_rooms = relationship("RackRoom", cascade="all, delete")
    support_contracts = relationship("SupportContract", cascade="all, delete")

    @property
    def schedules(self):
        """이 사이트의 점검 일정 (Schedule 보기)."""
        return [Schedule(e) for e in self.entries if e.is_check]

class Device(Base):
    __tablename__ = "devices"
    id        = Column(String, primary_key=True)
    site_id   = Column(String, ForeignKey("sites.id"), nullable=False)
    name      = Column(String, nullable=False)
    model     = Column(String, default="")
    serial_no = Column(String, default="")
    dev_type  = Column(String, default="서버")
    os        = Column(String, default="")
    firmware  = Column(String, default="")       # 펌웨어 버전 (BIOS/iDRAC/XCC, 스토리지 코드, FOS 등 자유 입력)
    purchase  = Column(String, default="")
    warranty  = Column(String, default="")
    status    = Column(String, default="운영중")
    memo      = Column(Text, default="")
    site      = relationship("Site", back_populates="devices")
    configs   = relationship("DeviceConfig", cascade="all, delete")
    rack_items = relationship("RackItem", cascade="all, delete")    # 장비를 지우면 랙 실장도에서도 빠진다
    support_links = relationship("SupportContractDevice", cascade="all, delete")   # 지원 계약 연결 (support.py)
    entry_links = relationship("EntryDevice", cascade="all, delete")   # 점검·기술지원·장애의 대상 장비 연결

class EntryDevice(Base):
    """점검·기술지원·장애처리 입력(entries) ↔ 대상 장비 (장비별 이력, 공통 입력 창 '대상 장비').
    pos = 고른 순서. 읽고 쓰기는 get_device_ids / set_device_ids. 입력을 지우면 after_flush 가 연결도 지운다.
    (마이그레이션 0003 전에는 각 표의 device_ids 쉼표 열, 0004 전에는 kind(schedule/workplan/incident) 칸이 있었다.)"""
    __tablename__ = "entry_devices"
    entry_id  = Column(String, primary_key=True)
    device_id = Column(String, ForeignKey("devices.id"), primary_key=True, index=True)
    pos       = Column(Integer, default=0)

class EntryFile(Base):
    """점검·기술지원·장애처리 입력(entries)에 붙인 '이슈 문서' (작업 중 생긴 이슈를 정리한 워드·PDF·캡처 등, routers/issuedocs.py).
    entry_id 는 FK 가 아니다 — 입력 id 가 바뀌면(rekey) 따라가고, 입력이 없어진 줄은 시작할 때 _prune_entry_files 가 파일과 함께 지운다.
    파일은 uploads/<engineer_id>/entries/<stored_name>. text = 검색용 본문(워드·텍스트만), follow_up = 후속 조치 남음."""
    __tablename__ = "entry_files"
    id          = Column(String, primary_key=True)
    engineer_id = Column(String, ForeignKey("engineers.id"), nullable=False, index=True)
    entry_id    = Column(String, nullable=False, index=True)
    filename    = Column(String, nullable=False)   # 올린 파일의 원래 이름
    stored_name = Column(String, nullable=False)   # 서버에 저장된 이름 (uuid + 확장자)
    size        = Column(Integer, default=0)
    text        = Column(Text, default="")         # 검색용 본문
    follow_up   = Column(Boolean, default=False)   # 후속 조치 남음 → 대시보드 '확인할 것'
    follow_note = Column(String, default="")       # 후속 조치 한 줄 메모
    uploaded_at = Column(String, default="")       # "YYYY-MM-DD HH:MM"
    kind        = Column(String, default="issue", server_default="issue")   # issue = 이슈 문서, mop = 세부 작업계획(MOP) 문서, note = 기술 노트 첨부(entry_id = technotes.id)

class SupportContract(Base):
    """장비 지원 계약 (사이트별). kind = 워런티(신규 납품) / 백계약(파트만 벤더 계약) / 자체 유지보수(자체 부품).
    장비는 support_contract_devices 로 여러 대 연결. 장비의 지금 지원 = support.device_support()."""
    __tablename__ = "support_contracts"
    id          = Column(String, primary_key=True)
    site_id     = Column(String, ForeignKey("sites.id"), nullable=False, index=True)
    kind        = Column(String, default="워런티")
    title       = Column(String, default="")      # 계약명 (예: 2026 서버 증설 납품, 스토리지 백계약)
    vendor      = Column(String, default="")      # 계약처 (벤더·총판·고객사)
    contract_no = Column(String, default="")
    sla         = Column(String, default="")      # 지원 수준 (24x7x4, NBD 등)
    start_date  = Column(String, default="")
    end_date    = Column(String, default="")
    memo        = Column(Text, default="")
    created_at  = Column(String, default="")
    check_cycle = Column(String, default="", server_default="")   # 점검 주기 "" 없음 / 월간 / 분기 → 점검 이행 판정 (inspection.py)
    links       = relationship("SupportContractDevice", cascade="all, delete", back_populates="contract")


class SupportContractDevice(Base):
    __tablename__ = "support_contract_devices"
    id          = Column(String, primary_key=True)
    contract_id = Column(String, ForeignKey("support_contracts.id"), nullable=False, index=True)
    device_id   = Column(String, ForeignKey("devices.id"), nullable=False, index=True)
    contract    = relationship("SupportContract", back_populates="links")


class RackRoom(Base):
    """전산실 배치도 (사이트당 여러 곳). cols×rows 격자(1칸 ≈ 600mm), bg_image = 배경 그림(uploads/rack_rooms/),
    objects = 기둥·출입문·항온항습기 등 JSON 목록 [{id, kind, label, x, y, w, h}]."""
    __tablename__ = "rack_rooms"
    id        = Column(String, primary_key=True)
    site_id   = Column(String, ForeignKey("sites.id"), nullable=False, index=True)
    name      = Column(String, default="")
    cols      = Column(Integer, default=30)
    rows      = Column(Integer, default=16)
    bg_image  = Column(String, default="")
    objects   = Column(Text, default="[]")
    memo      = Column(Text, default="")
    order_idx = Column(Integer, default=0)


class Rack(Base):
    """사이트의 랙 (랙 실장도). size = 42 / 36 U, 앞면만.
    배치도: room_id(전산실) + floor_x/floor_y(격자 칸, 비면 배치도에 아직 안 놓음) + facing(앞면 방향 위/아래/왼쪽/오른쪽)."""
    __tablename__ = "racks"
    id        = Column(String, primary_key=True)
    site_id   = Column(String, ForeignKey("sites.id"), nullable=False, index=True)
    name      = Column(String, default="")
    size      = Column(Integer, default=42)
    location  = Column(String, default="")        # 전산실·열 위치 등
    memo      = Column(Text, default="")
    order_idx = Column(Integer, default=0)
    room_id   = Column(String, nullable=True, index=True)
    floor_x   = Column(Integer, nullable=True)
    floor_y   = Column(Integer, nullable=True)
    facing    = Column(String, default="아래")
    items     = relationship("RackItem", cascade="all, delete", order_by="RackItem.u_pos.desc()")


class RackItem(Base):
    """랙에 놓인 것: 사이트 장비(device_id) 또는 패치 패널·블랭크·선반·PDU·기타(kind, label). u_pos = 맨 아래 U 번호.
    kind '확장 장치' = 본체(parent_device_id, 이 사이트 장비)에 딸린 I/O 드로어·디스크 인클로저·확장 셸프 등
    (label = 장치 종류, model = 모델). 장비 리스트에 따로 등록하지 않는다. 본체를 지우면 함께 지운다(sites.delete_device)."""
    __tablename__ = "rack_items"
    id        = Column(String, primary_key=True)
    rack_id   = Column(String, ForeignKey("racks.id"), nullable=False, index=True)
    device_id = Column(String, ForeignKey("devices.id"), nullable=True, index=True)
    kind      = Column(String, default="장비")     # 장비 / 확장 장치 / 패치 패널 / 블랭크 / 선반 / PDU / 기타
    label     = Column(String, default="")
    u_pos     = Column(Integer, default=1)
    u_size    = Column(Integer, default=1)
    memo      = Column(String, default="")
    parent_device_id = Column(String, nullable=True, index=True)   # 확장 장치의 본체 (FK 없이: Device.rack_items 와 겹치지 않게)
    model     = Column(String, default="")


class DeviceConfig(Base):
    """장비 설정 백업 (SAN Switch: Brocade configupload / Cisco MDS running-config). 버전마다 1건, 내용은 암호화."""
    __tablename__ = "device_configs"
    id         = Column(String, primary_key=True)
    device_id  = Column(String, ForeignKey("devices.id"), nullable=False, index=True)
    taken_date = Column(String, default="")        # 설정을 받은 날 YYYY-MM-DD
    memo       = Column(String, default="")
    filename   = Column(String, default="")
    vendor     = Column(String, default="")        # brocade / cisco / "" (모름)
    size       = Column(Integer, default=0)
    sha256     = Column(String, default="")
    content    = Column(Text, default="")          # secure_store.encrypt(원문)
    summary    = Column(Text, default="")          # JSON {zones, aliases, active} — 목록용
    created_at = Column(String, default="")

class Access(Base):
    __tablename__ = "accesses"
    id       = Column(String, primary_key=True)
    site_id  = Column(String, ForeignKey("sites.id"), nullable=False)
    name     = Column(String, nullable=False)
    ip       = Column(String, default="")
    port     = Column(String, default="")
    protocol = Column(String, default="SSH")
    username = Column(String, default="")
    password = Column(String, default="")
    memo     = Column(Text, default="")
    site     = relationship("Site", back_populates="accesses")

class Report(Base):
    __tablename__ = "reports"
    id          = Column(String, primary_key=True)
    site_id     = Column(String, ForeignKey("sites.id"), nullable=False)
    filename    = Column(String, nullable=False)
    stored_name = Column(String, nullable=False)
    size        = Column(String, default="")
    uploaded_at = Column(String, default="")
    category    = Column(String, default="점검표")   # 점검표 / 구성도 / 기타
    # 마이그레이션 0019 (점검표를 포털에 보관하던 처음 설계) — 2026-12-14 부터 점검표는 NAS 에만 두므로 쓰지 않음(빈 값)
    kind        = Column(String, default="")
    period      = Column(String, default="")         # 점검 월 "YYYY-MM" (kind 가 있을 때)
    nas_path    = Column(String, default="")         # NAS 에 올린 경로 (비면 아직 안 올림)
    site        = relationship("Site", back_populates="reports")

class Note(Base):
    __tablename__ = "notes"
    id      = Column(String, primary_key=True)
    site_id = Column(String, ForeignKey("sites.id"), nullable=False)
    date    = Column(String, default="")
    title   = Column(String, default="")
    body    = Column(Text, default="")
    site    = relationship("Site", back_populates="notes")

# ── 점검 일정 ─────────────────────────────────
class Entry(Base):
    """점검 일정·기술지원·장애처리 입력 1건 = 1줄 (공통 입력 창 1건, 서비스 지원 이력 1줄).
    2026-12-06 마이그레이션 0004 전에는 schedules / workplans(작업자·MOP 연동 레코드 포함) / incidents 세 표였고,
    지금도 코드는 아래 Schedule / WorkPlan / Incident '보기'로 그때와 같은 모양으로 읽고 쓴다.
     - 점검: is_check. 함께 고른 지원 구분은 support. 작업자·세부 작업계획(연동 레코드)이 있으면 has_plan.
     - 기술지원(점검 아님): support(기술지원/납품/…, 쉼표), has_plan 항상 True, id 는 'wp-…' (화면이 이것으로 구분).
     - 장애처리: inc_id 가 있으면 장애 보고서가 붙어 있다(inc_* 칸). 장애처리만 한 건은 id == inc_id.
    날짜·상태·제목·사이트는 한 곳에만 있어 서로 맞출 일이 없다."""
    __tablename__ = "entries"
    id            = Column(String, primary_key=True)
    engineer_id   = Column(String, ForeignKey("engineers.id"), nullable=False, index=True)
    day           = Column(String, default="", index=True)   # "YYYY-MM-DD" (장애처리만 한 건은 발생일)
    time          = Column(String, default="")               # "HH:MM" (선택)
    end_date      = Column(String, default="")               # 여러 날 일정의 마지막 날 (하루면 빈 값)
    site_id       = Column(String, ForeignKey("sites.id"), nullable=True, index=True)
    customer      = Column(String, default="")               # 사이트로 등록되지 않은 고객사 이름 (site_id 가 없을 때)
    percall       = Column(Boolean, default=False)            # 퍼콜(건당 유상 지원) — 구분과 상관없이, 점검도 사이트 없이 고객사 이름으로 저장 가능
    lead          = Column(String, default="")               # 동행 점검: 주 담당 엔지니어 이름 (사이트는 그 사람 것이라 site_id 없이 customer 로)
    title         = Column(String, nullable=False, default="")
    status        = Column(String, default="예정")            # 예정 / 완료
    is_check      = Column(Boolean, default=False)            # 구분 '점검'
    sched_type    = Column(String, default="월간")            # 월간 / 분기 / 특별 (점검)
    support       = Column(String, default="")               # 기술지원/납품/유선원격/이전/실사/기타 (쉼표)
    has_plan      = Column(Boolean, default=False)            # 작업자·세부 작업계획(예전 WorkPlan 레코드)이 있음
    memo          = Column(Text, default="")                 # 점검 메모 / 기술지원 작업 목적
    worker        = Column(String, default="")
    reviewer      = Column(String, default="")
    impact        = Column(Text, default="")
    prerequisites = Column(Text, default="")
    mop_content   = Column(Text, default="")
    verification  = Column(Text, default="")
    rollback_plan = Column(Text, default="")
    plan_mode     = Column(String, default="", server_default="")   # 세부 작업계획 작성 방식: "" = 칸에 직접 입력, "doc" = 정리한 문서 첨부(entry_files kind=mop)
    inc_id        = Column(String, default="", index=True)   # 장애 보고서 id (없으면 빈 값) — 장애 API·캘린더가 쓰는 id
    inc_title     = Column(String, default="")
    inc_device    = Column(String, default="")
    inc_severity  = Column(String, default="보통")            # 긴급/높음/보통/낮음
    inc_status    = Column(String, default="접수")            # 접수/처리중/완료
    occurred_at   = Column(String, default="")               # "YYYY-MM-DDTHH:MM"
    recovered_at  = Column(String, default="")
    inc_worker    = Column(String, default="")
    symptom       = Column(Text, default="")
    cause         = Column(Text, default="")
    action        = Column(Text, default="")
    prevention    = Column(Text, default="")
    parts         = Column(Text, default="")                 # 사용(교체) 파트 JSON [{name, part_no, qty, old_sn, new_sn, note}]
    inc_created   = Column(String, default="")
    # 야간·휴일 지원 (결재 문서 '야간·휴일 지원 보고서', routers/nightwork.py) — 입력 창에서 체크, 지원 시간은 시작~끝 "HH:MM"
    night         = Column(Boolean, default=False, server_default="0")
    night_from    = Column(String, default="", server_default="")
    night_to      = Column(String, default="", server_default="")   # 시작보다 이르면 다음 날(자정 넘김)
    night_content = Column(Text, default="", server_default="")     # 보고서 '지원 내용' (비면 제목)
    night_sales   = Column(String, default="", server_default="")   # 보고서 '담당영업'
    site          = relationship("Site", back_populates="entries")

# ── 사이트 이슈 ───────────────────────────────
class Issue(Base):
    __tablename__ = "issues"
    id          = Column(String, primary_key=True)
    site_id     = Column(String, ForeignKey("sites.id"), nullable=False)
    engineer_id = Column(String, ForeignKey("engineers.id"), nullable=False)
    title       = Column(String, nullable=False)
    body        = Column(Text, default="")
    severity    = Column(String, default="보통")   # 긴급 / 높음 / 보통 / 낮음
    status      = Column(String, default="오픈")   # 오픈 / 처리중 / 완료
    created_at  = Column(String, default="")
    site        = relationship("Site", back_populates="issues")

# ── 사이트별 체크리스트 ───────────────────────
class SiteChecklist(Base):
    __tablename__ = "site_checklists"
    id          = Column(String, primary_key=True)
    site_id     = Column(String, ForeignKey("sites.id"), nullable=False)
    engineer_id = Column(String, ForeignKey("engineers.id"), nullable=False)
    category    = Column(String, default="일반")   # 일반 / 월간 / 분기
    text        = Column(String, nullable=False)
    done        = Column(Boolean, default=False)
    done_period = Column(String, default="")      # 완료한 주기: 월간 "YYYY-MM", 분기 "YYYY-Qn" (주기가 바뀌면 미완료로 간주)
    site        = relationship("Site", back_populates="checklists")

# ── 작업 이력 ─────────────────────────────────
class WorkLog(Base):
    __tablename__ = "worklogs"
    id          = Column(String, primary_key=True)
    engineer_id = Column(String, ForeignKey("engineers.id"), nullable=True)
    date        = Column(String, default="")
    site        = Column(String, default="")
    log_type    = Column(String, default="기타")
    title       = Column(String, nullable=False)
    body        = Column(Text, default="")
    engineer    = relationship("Engineer", back_populates="logs")

class LabServer(Base):
    """사내 테스트 서버 접속 정보 (routers/lab.py)."""
    __tablename__ = "lab_servers"
    id          = Column(String, primary_key=True)
    engineer_id = Column(String, ForeignKey("engineers.id"), nullable=False, index=True)
    group_name  = Column(String, default="")       # 분류 (VMware, Proxmox ...)
    name        = Column(String, nullable=False)
    os          = Column(String, default="")       # OS / 버전
    address     = Column(Text, default="")         # IP·포트·주소 (여러 줄 가능)
    memo        = Column(Text, default="")
    order_idx   = Column(Integer, default=0)
    accounts    = relationship("LabAccount", back_populates="server", cascade="all, delete-orphan",
                               order_by="LabAccount.order_idx")
    conns       = relationship("LabConn", back_populates="server", cascade="all, delete-orphan",
                               order_by="LabConn.order_idx")

class LabAccount(Base):
    __tablename__ = "lab_accounts"
    id        = Column(String, primary_key=True)
    server_id = Column(String, ForeignKey("lab_servers.id"), nullable=False, index=True)
    label     = Column(String, default="")         # 용도 (OS, 웹 콘솔 ...)
    username  = Column(String, default="")
    password  = Column(String, default="")         # secure_store 로 암호화 (enc:v1:)
    order_idx = Column(Integer, default=0)
    server    = relationship("LabServer", back_populates="accounts")

class LabConn(Base):
    """테스트 서버 원격 접속 대상 (routers/lab.py 가 관리, routers/remote.py 가 접속)."""
    __tablename__ = "lab_conns"
    id         = Column(String, primary_key=True)
    server_id  = Column(String, ForeignKey("lab_servers.id"), nullable=False, index=True)
    kind       = Column(String, default="SSH")     # 웹 / SSH / RDP
    label      = Column(String, default="")        # 여러 대를 묶은 항목에서 구분용 (ESXi 1 ...)
    host       = Column(String, default="")        # 웹은 전체 주소(https://...), SSH·RDP 는 IP/호스트
    port       = Column(Integer, nullable=True)    # 비우면 기본 포트 (SSH 22, RDP 3389)
    account_id = Column(String, default="")        # 접속에 쓸 LabAccount.id (웹은 사용 안 함)
    order_idx  = Column(Integer, default=0)
    server     = relationship("LabServer", back_populates="conns")

class SshHostKey(Base):
    """포털이 SSH 로 붙는 서버의 호스트 키 (sshtrust.py — 처음 접속 때 저장, 다음부터 같은 키만 믿음)."""
    __tablename__ = "ssh_host_keys"
    addr       = Column(String, primary_key=True)  # "IP:포트"
    key        = Column(Text, default="")          # OpenSSH 공개 키 한 줄 (ssh-ed25519 AAAA…)
    saved_at   = Column(String, default="")        # "YYYY-MM-DD HH:MM:SS"

class LabAccessLog(Base):
    """원격 접속 기록 (SSH·RDP)."""
    __tablename__ = "lab_access_logs"
    id          = Column(String, primary_key=True)
    engineer_id = Column(String, nullable=False, index=True)
    server_name = Column(String, default="")
    kind        = Column(String, default="")
    target      = Column(String, default="")       # host:port
    username    = Column(String, default="")
    client_ip   = Column(String, default="")
    started_at  = Column(String, default="")       # "YYYY-MM-DD HH:MM:SS" (서버 시각)
    ended_at    = Column(String, default="")
    result      = Column(String, default="")       # 접속 중 / 정상 종료 / 실패: 사유

class SshRecord(Base):
    """테스트 VM SSH 작업 기록 (sshrec.py — 파일은 data/ssh-records/, 여기는 목록·상태). 접속 기록 하나에 하나."""
    __tablename__ = "ssh_records"
    log_id      = Column(String, primary_key=True)  # lab_access_logs.id
    engineer_id = Column(String, nullable=False, index=True)
    vm_id       = Column(String, default="")        # test_vms.id (VM 이 지워져도 기록은 남음)
    path        = Column(String, default="")        # sshrec.REC_DIR 기준 'YYYY-MM/<log_id>.cast'
    size        = Column(Integer, default=0)        # 바이트 (접속이 끝날 때 적음)
    truncated   = Column(Boolean, default=False)    # 한도(sshrec.MAX_BYTES)를 넘어 뒤를 못 남김
    started_at  = Column(String, default="")        # "YYYY-MM-DD HH:MM:SS"
    ask         = Column(String, default="")        # '' / '요청' — SSH 창 [개선·매뉴얼 요청] (작업 분석 2단계가 처리)
    asked_at    = Column(String, default="")

class TestVM(Base):
    """포털이 만든 테스트 VM 1대 (routers/testvm.py, 플랫폼 호출은 vmplat/). 삭제해도 줄은 남긴다(status '삭제됨')."""
    __tablename__ = "test_vms"
    __test__ = False                                       # pytest 가 테스트 클래스로 착각하지 않게
    id           = Column(String, primary_key=True)
    engineer_id  = Column(String, nullable=False, index=True)
    name         = Column(String, nullable=False)          # 't-' 붙은 전체 이름 (Proxmox VM 이름 = 호스트 이름)
    os_key       = Column(String, default="")             # 설정의 OS 키 (rocky9 ...)
    os_name      = Column(String, default="")
    size         = Column(String, default="")
    platform     = Column(String, default="proxmox")      # proxmox / powervc
    ext_id       = Column(String, default="")             # 플랫폼의 VM 번호 (Proxmox VMID)
    node         = Column(String, default="")
    ip           = Column(String, default="")
    username     = Column(String, default="")
    password     = Column(String, default="")             # secure_store 암호화
    conn         = Column(String, default="SSH")          # 접속 방식 SSH / RDP
    status       = Column(String, default="만드는 중")     # 만드는 중 / 사용 중 / 실패 / 삭제 중 / 삭제됨
    step         = Column(String, default="")             # 만드는 중·삭제 중의 세부 단계 (testvm.STEPS)
    task         = Column(String, default="")             # 진행 중인 플랫폼 작업 (Proxmox UPID)
    error        = Column(Text, default="")
    via          = Column(String, default="포털")          # 포털 / 슬랙
    memo         = Column(Text, default="")
    created_at   = Column(String, default="")             # "YYYY-MM-DD HH:MM:SS"
    step_at      = Column(String, default="")             # 지금 단계를 시작한 때 (시간 초과 판단)
    ready_at     = Column(String, default="")
    expires_at   = Column(String, default="")             # "YYYY-MM-DD" (이날까지 사용)
    extend_count = Column(Integer, default=0)
    deleted_at   = Column(String, default="")
    lab_server_id = Column(String, default="")            # 자동 등록한 사내 테스트서버 줄 (삭제 때 함께 정리)
    slack_channel = Column(String, default="")            # 슬랙에서 만든 VM: 진행 메시지 위치(DM 채널·ts)와 마지막으로 그린 상태
    slack_ts      = Column(String, default="")
    slack_state   = Column(String, default="")
    # 디스크·클러스터 세트 (마이그레이션 0011) — 디스크 목록은 GB 숫자 JSON, 공유 디스크는 세트의 1번 VM 이 갖고 나머지가 붙여 씀
    os_disk_gb    = Column(Integer, default=0)             # 0 = 예전 VM (크기의 disk_gb)
    data_disks    = Column(String, default="")            # 이 VM 만의 데이터 디스크 "[50, 100]"
    shared_disks  = Column(String, default="")            # 세트 공유 디스크 "[1, 50, 50]" (세트의 모든 VM 에 같은 값)
    shared_vols   = Column(String, default="")            # 1번 VM: 만든 공유 디스크의 Proxmox 볼륨 이름 JSON (나머지 VM 이 이걸 붙임)
    group_id      = Column(String, default="", index=True)  # 클러스터 세트 (없으면 단독 VM)
    group_name    = Column(String, default="")            # 세트 이름 't-pcs' (VM 이름은 t-pcs-1, t-pcs-2 …)
    group_idx     = Column(Integer, default=0)            # 세트 안 순번 1~ (1번 = 공유 디스크 주인, 지울 때 마지막)
    vip           = Column(String, default="")            # 1번 VM: 클러스터 가상 IP 로 잡아 둔 IP
    # AIX(PowerVC) 테스트 VM (마이그레이션 0014) — 공유 볼륨 id 는 shared_vols(1번 VM), ext_id = PowerVC 서버 id
    pool          = Column(String, default="")            # 스토리지 풀 키 (SourcePool / DestPool)
    software      = Column(String, default="")            # NIM 으로 설치할 소프트웨어 키 JSON ["powerha"]
    data_vols     = Column(String, default="")            # 이 VM 만의 데이터 볼륨 id JSON
    disk_map      = Column(String, default="")            # VM 안 디스크 이름표 "hdisk1=shared1 hdisk2=data1"
    # 기한 처리 (마이그레이션 0015, testvm.expire_check): 기한 다음 날 끄고(stopped_at) 그다음 날 삭제, 연장하면 다시 켬
    stopped_at    = Column(String, default="")            # 기한이 지나 꺼 둔 때 "YYYY-MM-DD HH:MM:SS" (비면 켜져 있음)
    expire_note   = Column(String, default="")            # 보낸 기한 알림 '' / 'd3'(3일 전) / 'd0'(당일) / 'stopped'

class TestVMSettings(Base):
    """테스트 VM 설정 1건 (id='main', data = JSON — routers/testvm.py DEFAULTS). 관리자만 고친다."""
    __tablename__ = "testvm_settings"
    id   = Column(String, primary_key=True)
    data = Column(Text, default="{}")

class LeaveRecord(Base):
    """휴가 사용 기록 = 휴가원 1장. 연차·월차만 연차에서 뺀다."""
    __tablename__ = "leave_records"
    id          = Column(String, primary_key=True)
    engineer_id = Column(String, nullable=False, index=True)
    leave_type  = Column(String, default="연차")    # 휴가원 양식의 종류 10가지 (routers/leaves.py LEAVE_TYPES)
    start_date  = Column(String, default="")       # "YYYY-MM-DD" (연도 집계 기준)
    end_date    = Column(String, default="")
    days        = Column(Float, default=1)         # 사용 일수 (반일 0.5)
    reason      = Column(String, default="")
    memo        = Column(Text, default="")
    apply_date  = Column(String, default="")       # 신청일 "YYYY-MM-DD" (휴가원 아래쪽 날짜)
    created_at  = Column(String, default="")       # "YYYY-MM-DD HH:MM"

class LicItem(Base):
    """라이선스 정책 설명 1건 (정책 및 보안 권고 > 라이선스 정책, routers/licenses.py). 엔지니어 공용 데이터.
    기본 내용은 license_guide.py — 관리자가 화면에서 고치면 edited=True 가 되어 기본 내용으로 덮어쓰지 않는다."""
    __tablename__ = "lic_items"
    key        = Column(String, primary_key=True)
    category   = Column(String, default="")
    sort       = Column(Integer, default=0)
    name       = Column(String, default="")
    vendor     = Column(String, default="")
    summary    = Column(Text, default="")
    body       = Column(Text, default="")          # 마크다운
    sources    = Column(Text, default="[]")        # [{"label","url","watch"}]
    edited     = Column(Boolean, default=False)
    updated_at = Column(String, default="")
    updated_by = Column(String, default="")

class LicWatch(Base):
    """라이선스 근거 페이지 1개 — 하루 한 번 읽어 글자가 바뀌면 변경 감지 (내용을 고치지는 않음)."""
    __tablename__ = "lic_watch"
    id         = Column(String, primary_key=True)
    item_key   = Column(String, index=True)
    url        = Column(String, default="")
    label      = Column(String, default="")
    digest     = Column(String, default="")        # 정리한 글자(또는 PDF 파일)의 sha256
    text       = Column(Text, default="")          # 마지막으로 읽은 정리된 글자 (PDF 는 빈 값)
    prev_text  = Column(Text, default="")          # 바뀌기 전 글자 (바뀐 부분 보기용)
    checked_at = Column(String, default="")        # 마지막 시도 "YYYY-MM-DD HH:MM:SS"
    ok_at      = Column(String, default="")        # 마지막 성공
    changed_at = Column(String, default="")        # 마지막으로 바뀐 것을 감지한 때
    acked      = Column(Boolean, default=True)     # False = 변경 감지 후 아직 아무도 확인 안 함
    acked_by   = Column(String, default="")
    error      = Column(String, default="")        # 마지막 시도 실패 사유

class VulnAdvisory(Base):
    """보안 권고 1건 (정책 및 보안 권고 > 보안 권고, routers/vulns.py) — 하루 한 번 출처에서 가져온다. 엔지니어 공용.
    id = '출처:원래 번호'. products = 관심 제품 키 쉼표(vulns.PRODUCTS), 비면 관심 제품과 관계없는 글."""
    __tablename__ = "vuln_advisories"
    id         = Column(String, primary_key=True)
    source     = Column(String, index=True)          # vmware / kisa / kev
    ext_id     = Column(String, default="")          # VMSA-2026-0011 · 보호나라 글 번호 · CVE
    title      = Column(String, default="")
    url        = Column(String, default="")
    published  = Column(String, default="", index=True)   # YYYY-MM-DD
    updated    = Column(String, default="")          # 출처가 알려 준 마지막 수정 (VMware)
    severity   = Column(String, default="")          # critical / high / medium / low / "" (모름)
    exploited  = Column(Boolean, default=False)      # CISA KEV 에 든 CVE 가 있음 = 실제 공격에 쓰이는 중
    cves       = Column(Text, default="")            # 쉼표
    products   = Column(String, default="")          # 관심 제품 키 쉼표
    summary    = Column(Text, default="")            # 조치 안내 등 짧은 설명 (KEV requiredAction 등)
    first_seen = Column(String, default="")          # 포털이 처음 가져온 때
    revised_at = Column(String, default="")          # 처음 가져온 뒤 출처에서 내용이 바뀐 때

class Todo(Base):
    """대시보드 To Do 목록에서 사용자가 직접 남기는 줄 (routers/todos.py).
    kind = memo(개인 할 일, done/done_at) / log(자동 항목을 To Do 에서 체크한 기록 — '오늘 완료'에 흐리게) /
           skip(자동 항목을 '해당 없음'으로 넘김, ref = 항목 키 — 예: mop:<entry id>)."""
    __tablename__ = "todos"
    id          = Column(String, primary_key=True)
    engineer_id = Column(String, ForeignKey("engineers.id"), index=True)
    kind        = Column(String, default="memo")
    text        = Column(String, default="")
    ref         = Column(String, default="")
    done        = Column(Boolean, default=False)
    done_at     = Column(String, default="")         # "YYYY-MM-DD HH:MM"
    created_at  = Column(String, default="")

class ScanSetting(Base):
    """점검표 스캔 수집 설정 (routers/checkscan.py) — 엔지니어 1명당 1줄. 비밀번호는 secure_store 로 암호화."""
    __tablename__ = "scan_settings"
    engineer_id  = Column(String, ForeignKey("engineers.id"), primary_key=True)
    smb_path     = Column(String, default="")       # 복합기 공유 폴더 \\host\share[\하위]
    smb_user     = Column(String, default="")
    smb_password = Column(String, default="")
    done_dir     = Column(String, default="처리됨")  # (안 씀 — NAS 에 올라가면 복합기에서 지움)
    nas_url      = Column(String, default="")       # Nextcloud 주소 (WebDAV)
    nas_user     = Column(String, default="")
    nas_password = Column(String, default="")       # Nextcloud 앱 비밀번호
    nas_dir      = Column(String, default="점검표")  # NAS 안 저장 폴더 → <폴더>/<사이트>/<연도>/
    auto         = Column(Boolean, default=True)    # (안 씀 — 자동 수집 없앰, 수동 '지금 가져오기'만)
    run_time     = Column(String, default="18:00")  # (안 씀)
    last_run     = Column(String, default="")       # "YYYY-MM-DD HH:MM"
    last_result  = Column(Text, default="")         # 마지막 수집 결과 JSON

class PersonalEvent(Base):
    """대시보드 주간 시간표의 빈 곳을 눌러 넣는 개인 일정 — 개인 테스트·사내 업무 (routers/personal.py).
    점검·기술지원(entries)과 따로라 주간보고서·서비스 지원 이력·알림에 들어가지 않는다. record = 한 일·결과 기록."""
    __tablename__ = "personal_events"
    id          = Column(String, primary_key=True)
    engineer_id = Column(String, ForeignKey("engineers.id"), index=True)
    day         = Column(String, default="", index=True)   # YYYY-MM-DD (시작일)
    end_day     = Column(String, default="", server_default="")  # 여러 날 일정의 종료일 (비우면 하루, 마이그레이션 0020)
    time        = Column(String, default="")               # HH:MM 첫날 시작 (없으면 종일)
    end_time    = Column(String, default="")
    category    = Column(String, default="개인 테스트")      # 개인 테스트 / 사내 업무 / 기타
    title       = Column(String, default="")
    memo        = Column(Text, default="")                 # 할 내용
    record      = Column(Text, default="")                 # 기록(한 일·결과)
    done        = Column(Boolean, default=False)
    created_at  = Column(String, default="")
    updated_at  = Column(String, default="")

class VulnCheck(Base):
    """엔지니어별 보안 권고 확인 상태: 해당 없음 / 조치 필요 / 조치 완료 (줄이 없으면 미확인)."""
    __tablename__ = "vuln_checks"
    engineer_id = Column(String, ForeignKey("engineers.id"), primary_key=True)
    advisory_id = Column(String, primary_key=True)
    status      = Column(String, default="")
    memo        = Column(Text, default="")
    checked_at  = Column(String, default="")         # "YYYY-MM-DD HH:MM:SS"

class VulnIssue(Base):
    """보안 권고 → 사이트 이슈 자동 등록 기록 (엔지니어·권고·사이트당 1줄). 이슈를 지워도 줄은 남아 다시 만들지 않는다."""
    __tablename__ = "vuln_issues"
    engineer_id = Column(String, primary_key=True)
    advisory_id = Column(String, primary_key=True)
    site_id     = Column(String, primary_key=True)
    issue_id    = Column(String, default="")
    created_at  = Column(String, default="")

class VulnSource(Base):
    """보안 권고 출처별 마지막 가져오기 결과."""
    __tablename__ = "vuln_sources"
    key      = Column(String, primary_key=True)
    tried_at = Column(String, default="")
    ok_at    = Column(String, default="")
    error    = Column(String, default="")
    count    = Column(Integer, default=0)            # 마지막으로 받은 건수

class NotifySetting(Base):
    """아침 알림 (엔지니어당 1건): 메신저 웹훅으로 그날 확인할 것을 보낸다 (routers/notify.py)."""
    __tablename__ = "notify_settings"
    engineer_id   = Column(String, primary_key=True)
    enabled       = Column(Boolean, default=False)
    webhook       = Column(Text, default="")          # 웹훅 주소 (secure_store 로 암호화)
    send_time     = Column(String, default="08:00")   # 보낼 시각 HH:MM
    weekdays_only = Column(Boolean, default=True)     # 평일(월~금)만
    last_sent     = Column(String, default="")        # 마지막으로 보낸 날 YYYY-MM-DD (하루 한 번)
    last_result   = Column(String, default="")        # 마지막 결과 ("YYYY-MM-DD HH:MM 성공" / 오류 내용)
    mention       = Column(String, default="")        # 메시지 맨 앞 멘션 (핸드폰 알림용): Slack 멤버 ID U… / @channel / @here

class LeaveProfile(Base):
    """휴가원에 들어가는 내 정보 (엔지니어당 1건). 비어 있는 값은 양식에 적힌 그대로 둔다."""
    __tablename__ = "leave_profiles"
    engineer_id = Column(String, primary_key=True)
    dept        = Column(String, default="")
    position    = Column(String, default="")
    name        = Column(String, default="")

class CarProfile(Base):
    """차량 운행 일지 기본값 (엔지니어당 1건): 한 번 넣으면 다음부터 그대로 쓴다."""
    __tablename__ = "car_profiles"
    engineer_id = Column(String, primary_key=True)
    car_model   = Column(String, default="")
    car_no      = Column(String, default="")
    start_place = Column(String, default="회사")
    driver_name = Column(String, default="")       # 성명 기본값 (비면 로그인 이름)
    biz_no      = Column(String, default="")       # 사업자등록번호 (양식 E3)

class ExpenseProfile(Base):
    """개인 경비 기본값 (엔지니어당 1건): 마지막으로 저장한 신청자·법인카드 번호 (routers/expenses.py)."""
    __tablename__ = "expense_profiles"
    engineer_id = Column(String, primary_key=True)
    applicant   = Column(String, default="")
    card_no     = Column(String, default="")       # secure_store 로 암호화 (enc:v1:)

class ExpenseReport(Base):
    """개인 경비 정산 내역서 1장 = 엔지니어별 한 달."""
    __tablename__ = "expense_reports"
    id          = Column(String, primary_key=True)
    engineer_id = Column(String, ForeignKey("engineers.id"), nullable=False, index=True)
    month       = Column(String, nullable=False)   # "YYYY-MM"
    title       = Column(String, default="")
    applicant   = Column(String, default="")
    card_no     = Column(String, default="")       # secure_store 로 암호화

class EosProduct(Base):
    """OS EOS 현황 — 제품 1개 (routers/eos.py 의 PRODUCTS 목록을 갱신 때마다 맞춘다). 엔지니어 공용 데이터."""
    __tablename__ = "eos_products"
    key         = Column(String, primary_key=True)   # endoflife.date 제품 이름 또는 hyperv / hp-ux
    label       = Column(String, default="")
    category    = Column(String, default="")         # Windows / Linux / Unix / 가상화
    source      = Column(String, default="")         # endoflife / microsoft / manual
    policy_link = Column(String, default="")         # 제조사 공식 수명 주기 페이지
    terms       = Column(Text, default="{}")         # 제품별 용어 {"eoas": "Full Support", ...}
    note        = Column(String, default="")
    order_idx   = Column(Integer, default=0)
    checked_at  = Column(String, default="")         # 마지막으로 갱신을 시도한 때 "YYYY-MM-DD HH:MM:SS"
    fetched_at  = Column(String, default="")         # 마지막으로 성공한 때
    error       = Column(String, default="")         # 마지막 시도가 실패했으면 사유

class EosRelease(Base):
    """OS EOS 현황 — 버전 1개. 날짜 칸: "YYYY-MM-DD" / "Y"(종료, 날짜 모름) / "N"(미발표) / ""(해당 없음)."""
    __tablename__ = "eos_releases"
    id           = Column(String, primary_key=True)  # "<제품>:<버전>"
    product      = Column(String, nullable=False, index=True)
    cycle        = Column(String, default="")
    label        = Column(String, default="")
    lts          = Column(Boolean, default=False)
    release_date = Column(String, default="")
    eoas         = Column(String, default="")        # 일반(Active/Full) 지원 종료
    eol          = Column(String, default="")        # 지원 종료 (보안 업데이트 끝)
    eoes         = Column(String, default="")        # 연장 지원 종료 (유료)
    latest       = Column(String, default="")
    link         = Column(String, default="")
    note         = Column(String, default="")
    order_idx    = Column(Integer, default=0)
    changes      = Column(Text, default="{}")        # {"eol": {"old": ..., "new": ..., "at": "YYYY-MM-DD"}}
    added_at     = Column(String, default="")        # 처음 받은 뒤 새로 생긴 버전이면 그 날짜

class ExpenseItem(Base):
    __tablename__ = "expense_items"
    id          = Column(String, primary_key=True)
    report_id   = Column(String, ForeignKey("expense_reports.id"), nullable=False, index=True)
    engineer_id = Column(String, ForeignKey("engineers.id"), nullable=False, index=True)
    spend_date  = Column(String, default="")       # "YYYY-MM-DD"
    vendor      = Column(String, default="")       # 거래처
    content     = Column(String, default="")       # 지출내용
    card_amount = Column(Integer, default=0)       # 법인카드
    cash_amount = Column(Integer, default=0)       # 현금(개인카드)
    note        = Column(String, default="")       # 비고
    order_idx   = Column(Integer, default=0)

class CarRepair(Base):
    """법인차량 점검 품의서 = 정비 이력 1건 (routers/carrepair.py)."""
    __tablename__ = "car_repairs"
    id          = Column(String, primary_key=True)
    engineer_id = Column(String, ForeignKey("engineers.id"), nullable=False, index=True)
    doc_date    = Column(String, default="")       # 작성일 "YYYY-MM-DD"
    car_no      = Column(String, default="")
    title       = Column(String, default="")       # 거래내역
    vendor      = Column(String, default="")       # 정비처
    pay_terms   = Column(String, default="")       # (쓰지 않음) 대금지급조건 — 품의서에 기입하지 않는다
    due_date    = Column(String, default="")       # (쓰지 않음) 입고(예정)일
    odometer    = Column(Integer, nullable=True)   # 정비 때 주행거리 km
    note        = Column(Text, default="")         # 특기사항
    items       = Column(Text, default="[]")       # 품목 JSON [{name, price(부가세 별도 단가), qty}]
    created_at  = Column(String, default="")

class CarMonth(Base):
    """운행 일지 한 달: 그 달 첫 출발 때의 계기판 km. 각 운행의 출발·도착 km 는 여기서부터 거리를 이어 붙여 계산한다."""
    __tablename__ = "car_months"
    id          = Column(String, primary_key=True)
    engineer_id = Column(String, nullable=False, index=True)
    ym          = Column(String, nullable=False)   # "YYYY-MM"
    start_km    = Column(Integer, nullable=True)
    imported    = Column(Boolean, default=False)   # 일정을 한 번 자동으로 가져왔는지

class CarTrip(Base):
    """운행 1건 (운행 일지의 한 줄)."""
    __tablename__ = "car_trips"
    id          = Column(String, primary_key=True)
    engineer_id = Column(String, nullable=False, index=True)
    trip_date   = Column(String, nullable=False)   # "YYYY-MM-DD"
    start_place = Column(String, default="회사")
    purpose     = Column(String, default="")       # 운행목적(거래처명)
    km          = Column(Integer, default=0)       # 이 운행의 주행 거리
    note        = Column(String, default="")
    driver      = Column(String, default="")       # 이 줄만 다른 성명 (비면 기본 성명)
    src         = Column(String, default="")       # 일정에서 가져온 건: "sched:<id>" / "wp:<id>"
    created_at  = Column(String, default="")       # "YYYY-MM-DD HH:MM:SS" (같은 날 안에서의 순서)

class LeaveQuota(Base):
    """연도별 총 연차 일수 (없으면 15일로 본다)."""
    __tablename__ = "leave_quotas"
    id          = Column(String, primary_key=True)
    engineer_id = Column(String, nullable=False, index=True)
    year        = Column(String, nullable=False)   # "YYYY"
    total_days  = Column(Float, default=15)

class CalendarLink(Base):
    """엔지니어별 구글 캘린더 주소 (routers/gcal.py)"""
    __tablename__ = "calendar_links"
    engineer_id = Column(String, ForeignKey("engineers.id"), primary_key=True)
    url         = Column(Text, default="")          # iCal 비공개 주소 — secure_store 로 암호화 저장
    last_sync   = Column(String, default="")        # 마지막으로 읽은 시각 "YYYY-MM-DD HH:MM"
    last_result = Column(Text, default="")
    last_ok     = Column(String, default="")        # 마지막으로 성공한 시각 — 실패가 하루 넘게 이어지면 대시보드·아침 알림에 표시
    start_date  = Column(String, default="")        # 이 날짜 이후 일정만 가져온다 "YYYY-MM-DD"

class CalendarEvent(Base):
    """캘린더에서 가져온 일정과 포털 레코드의 연결 (중복 등록 방지, 변경·삭제 반영)"""
    __tablename__ = "calendar_events"
    id          = Column(String, primary_key=True)
    engineer_id = Column(String, ForeignKey("engineers.id"), nullable=False)
    event_key   = Column(String, nullable=False)    # 구글 일정 번호(반복 일정은 번호|날짜)
    summary     = Column(String, default="")        # 캘린더 제목 원문
    description = Column(Text, default="")          # 캘린더 일정의 설명 → 기술지원 '작업 목적' / 점검 일정 메모
    event_date  = Column(String, default="")        # "YYYY-MM-DD"
    customer    = Column(String, default="")
    workers     = Column(String, default="")
    kind        = Column(String, default="")        # 점검 / 기술지원
    sub_type    = Column(String, default="")        # 월간/분기/특별 또는 기술지원/납품/유선원격/이전/기타
    state       = Column(String, default="확인 대기")  # 등록 / 확인 대기 / 무시 / 포털에서 삭제
    reason      = Column(String, default="")
    site_id     = Column(String, default="")
    target_type = Column(String, default="")        # schedule / workplan
    target_id   = Column(String, default="")
    adopted     = Column(Boolean, default=False)    # 포털에 이미 있던 일정에 연결한 경우(구글에서 지워도 포털 건은 지우지 않음)
    end_date    = Column(String, default="")        # 여러 날 일정의 마지막 날 (구글 종일 일정의 DTEND - 1일, 하루면 빈 값)
    need_review = Column(Boolean, nullable=True)    # 기술지원·장애처리: 가져온 뒤 사용자가 공통 입력 창에서 확인·저장하기 전(True). NULL = 예전 건(동기화 때 판정)

class SessionToken(Base):
    __tablename__ = "sessions"
    id          = Column(String, primary_key=True)
    user_id     = Column(String, ForeignKey("users.id"), nullable=False)
    engineer_id = Column(String, ForeignKey("engineers.id"), nullable=False)
    created_at  = Column(DateTime, default=datetime.utcnow)
    expires_at  = Column(DateTime, nullable=True)   # 만료 시각(UTC). 비어 있으면 created_at 기준으로 계산

# ── 프로젝트 관리 ───────────────────────────────
from sqlalchemy import Integer

class Project(Base):
    __tablename__ = "projects"
    id          = Column(String, primary_key=True)
    engineer_id = Column(String, ForeignKey("engineers.id"), nullable=False)
    name        = Column(String, nullable=False)
    customer    = Column(String, default="")
    start_date  = Column(String, default="")
    end_date    = Column(String, default="")
    status      = Column(String, default="진행 대기") # 진행 대기, 진행 중, 보류, 완료
    description = Column(Text, default="")         # 개요·범위 (마크다운)
    created_at  = Column(DateTime, default=datetime.utcnow)
    site_id       = Column(String, default="")      # 사이트 관리와 연결 (비면 customer 만 자유 입력)
    kind          = Column(String, default="구축")  # 구축 / 증설 / 이전 / 교체 / 구매 / 기타
    delivery_date = Column(String, default="")      # 납품일
    accept_date   = Column(String, default="")      # 검수(완료) 예정일
    pm            = Column(String, default="")      # PM·작업자
    sales         = Column(String, default="")      # 영업 담당
    cust_contact  = Column(String, default="")      # 고객 담당자
    cust_phone    = Column(String, default="")      # 고객 담당자 연락처
    req_docs      = Column(String, default="완료보고서,검수확인서")   # 내야 하는 산출물(제출자료 구분, 쉼표)

    tasks       = relationship("ProjectTask", back_populates="project", cascade="all, delete")
    files       = relationship("ProjectFile", back_populates="project", cascade="all, delete")
    devices     = relationship("ProjectDevice", back_populates="project", cascade="all, delete")
    logs        = relationship("ProjectLog", back_populates="project", cascade="all, delete")

# 프로젝트로 납품·구축하는 장비. device_id = 사이트 장비 리스트(devices)에 등록·연결한 장비 (비면 미등록)
class ProjectDevice(Base):
    __tablename__ = "project_devices"
    id          = Column(String, primary_key=True)
    project_id  = Column(String, ForeignKey("projects.id"), nullable=False)
    name        = Column(String, nullable=False)
    dev_type    = Column(String, default="서버")
    model       = Column(String, default="")
    serial_no   = Column(String, default="")
    os          = Column(String, default="")
    warranty    = Column(String, default="")
    memo        = Column(Text, default="")
    device_id   = Column(String, default="")
    order_idx   = Column(Integer, default=0)
    project     = relationship("Project", back_populates="devices")

# 프로젝트 작업 기록: 회의·협의·이슈·결정·작업 메모
class ProjectLog(Base):
    __tablename__ = "project_logs"
    id          = Column(String, primary_key=True)
    project_id  = Column(String, ForeignKey("projects.id"), nullable=False)
    log_date    = Column(String, default="")        # "YYYY-MM-DD"
    kind        = Column(String, default="메모")    # 회의 / 협의 / 이슈 / 결정 / 작업 / 메모
    content     = Column(Text, default="")
    created_at  = Column(String, default="")        # "YYYY-MM-DD HH:MM"
    project     = relationship("Project", back_populates="logs")

# 프로젝트 제출자료(완료보고서 등) 첨부 파일. 실제 파일은 uploads/<eng_id>/projects/<project_id>/<stored_name>
class ProjectFile(Base):
    __tablename__ = "project_files"
    id          = Column(String, primary_key=True)
    project_id  = Column(String, ForeignKey("projects.id"), nullable=False)
    category    = Column(String, default="기타")   # 완료보고서 / 검수확인서 / 구성도 / 회의록 / 기타
    filename    = Column(String, nullable=False)   # 올린 파일의 원래 이름
    stored_name = Column(String, nullable=False)   # 서버에 저장된 이름 (uuid + 확장자)
    size        = Column(Integer, default=0)       # 바이트
    note        = Column(String, default="")
    uploaded_at = Column(String, default="")       # "YYYY-MM-DD HH:MM"
    project     = relationship("Project", back_populates="files")

class ProjectTask(Base):
    __tablename__ = "project_tasks"
    id          = Column(String, primary_key=True)
    project_id  = Column(String, ForeignKey("projects.id"), nullable=False)
    name        = Column(String, nullable=False)
    status      = Column(String, default="대기") # 대기, 진행중, 완료
    start_date  = Column(String, default="")
    end_date    = Column(String, default="")
    order_idx   = Column(Integer, default=0)
    
    project     = relationship("Project", back_populates="tasks")

# ── 기술 노트 ─────────────────────────────────
class TechNote(Base):
    __tablename__ = "technotes"

    id          = Column(String, primary_key=True)
    engineer_id = Column(String, ForeignKey("engineers.id"), nullable=False)
    title       = Column(String, nullable=False)
    category    = Column(String, default="기타")
    tags        = Column(String, default="")
    body        = Column(Text, default="")
    created_at  = Column(String, default="")
    updated_at  = Column(String, default="")      # 제목·분류·태그·본문을 고친 때 (UTC ISO, 고정만 바꾸면 그대로)
    pinned      = Column(Boolean, default=False)  # 목록 맨 위에 고정
    entry_id    = Column(String, default="")      # 이 노트를 만든 작업(점검·기술지원·장애 Entry id, 없으면 빈 값)

# ── 주간보고서 제출 (팀장 취합용) ─────────────────
class WeeklySubmission(Base):
    """엔지니어가 [제출]한 그 주 주간보고서의 사본. 다시 제출하면 덮어쓴다 (엔지니어·주당 1건)."""
    __tablename__ = "weekly_submissions"
    id           = Column(String, primary_key=True)
    engineer_id  = Column(String, ForeignKey("engineers.id"), nullable=False, index=True)
    week_start   = Column(String, nullable=False, index=True)   # 그 주 월요일 YYYY-MM-DD
    data         = Column(Text, default="")                     # JSON: build_weekly 의 rows(비고 반영)·totals·total
    notes        = Column(Text, default="")                     # 특이사항
    confirmed    = Column(Text, default="")                     # 확정사항
    submitted_at = Column(String, default="")                   # "YYYY-MM-DD HH:MM" (한국 시간)

class TeamWeeklyNote(Base):
    """팀 주간보고서 특이사항 — 팀장이 직접 쓰는 주(월요일)별 1건 (엔지니어 특이사항은 제출 현황 표에 따로 나온다)."""
    __tablename__ = "team_weekly_notes"
    week_start = Column(String, primary_key=True)    # 그 주 월요일
    text       = Column(Text, default="")
    updated_by = Column(String, default="")          # 마지막으로 고친 사람 이름
    updated_at = Column(String, default="")         # "YYYY-MM-DD HH:MM"

class WeeklyRemark(Base):
    """주간보고서 비고(직접 입력) — 엔지니어·주·줄(날짜|고객사)마다 1건. 비우면 지운다."""
    __tablename__ = "weekly_remarks"
    id          = Column(String, primary_key=True)
    engineer_id = Column(String, ForeignKey("engineers.id"), nullable=False, index=True)
    week_start  = Column(String, nullable=False, index=True)   # 그 주 월요일
    row_key     = Column(String, nullable=False)               # "YYYY-MM-DD|고객사"
    text        = Column(Text, default="")

class NightReport(Base):
    """야간·휴일 지원 보고서 — 엔지니어·달마다 1건: 작성일·비고 (줄은 entries.night 인 입력)."""
    __tablename__ = "night_reports"
    id          = Column(String, primary_key=True)
    engineer_id = Column(String, ForeignKey("engineers.id"), nullable=False, index=True)
    month       = Column(String, nullable=False, index=True)   # "YYYY-MM"
    written     = Column(String, default="")                   # 작성일 "YYYY-MM-DD" (비면 내려받는 날)
    remark      = Column(Text, default="")

class NightSubmission(Base):
    """팀장에게 [제출]한 그 달 야간·휴일 지원 보고서의 사본 (엔지니어·달마다 1건, 다시 제출하면 덮어씀).
    말일까지 제출하지 않으면 다음 달 1일 00시에 자동 제출(auto=True)."""
    __tablename__ = "night_submissions"
    # 엔지니어·달마다 1건 — 직접 제출과 자동 제출이 동시에 들어와도 2건이 되지 않게 (마이그레이션 0026)
    __table_args__ = (Index("uq_night_submissions_eng_month", "engineer_id", "month", unique=True),)
    id           = Column(String, primary_key=True)
    engineer_id  = Column(String, ForeignKey("engineers.id"), nullable=False, index=True)
    month        = Column(String, nullable=False, index=True)   # "YYYY-MM"
    data         = Column(Text, default="")                     # JSON: rows·total_hours·no_time·written·remark·name
    submitted_at = Column(String, default="")                   # "YYYY-MM-DD HH:MM" (한국 시간)
    auto         = Column(Boolean, default=False)               # 자동 제출

class WeeklyRowEdit(Base):
    """주간보고서 지원 내역을 직접 고친 칸 — 엔지니어·주·줄(날짜|고객사)·칸(summary/parts/workers)마다 1건.
    자동 내용으로 되돌리면 지운다. summary·parts 는 줄바꿈으로 나눈 여러 줄."""
    __tablename__ = "weekly_row_edits"
    id          = Column(String, primary_key=True)
    engineer_id = Column(String, ForeignKey("engineers.id"), nullable=False, index=True)
    week_start  = Column(String, nullable=False, index=True)   # 그 주 월요일
    row_key     = Column(String, nullable=False)               # "YYYY-MM-DD|고객사"
    field       = Column(String, nullable=False)               # summary | parts | workers
    text        = Column(Text, default="")

# ── 재고 관리 (팀 공용 — routers/inventory.py) ─────────────────
class InvLocation(Base):
    """보관 위치 (창고·랙·선반 등)."""
    __tablename__ = "inv_locations"
    id        = Column(String, primary_key=True)
    name      = Column(String, nullable=False)
    memo      = Column(String, default="")
    order_idx = Column(Integer, default=0)

class InvItem(Base):
    """품목 1개 (모델·파트 번호 단위). track='수량' 이면 qty·location_id 로 세고, '시리얼'이면 inv_units 한 대씩."""
    __tablename__ = "inv_items"
    id          = Column(String, primary_key=True)
    kind        = Column(String, default="부품")     # 장비 / 부품
    category    = Column(String, default="")         # 서버·스토리지·디스크·메모리 … (inventory.CATEGORIES)
    vendor      = Column(String, default="")
    model       = Column(String, nullable=False)     # 모델·품명
    part_no     = Column(String, default="")         # 파트 번호(FRU·P/N)
    spec        = Column(String, default="")         # 사양 (용량·속도 등)
    track       = Column(String, default="수량")     # 수량 / 시리얼
    qty         = Column(Integer, default=0)         # 수량 품목의 지금 재고
    min_qty     = Column(Integer, default=0)         # 최소 수량 (0 = 알림 안 함)
    location_id = Column(String, default="")         # 수량 품목의 보관 위치
    memo        = Column(Text, default="")
    created_at  = Column(String, default="")
    updated_at  = Column(String, default="")
    archived    = Column(Boolean, default=False)    # 보관(숨김) — 이력이 있는 품목은 지우지 않고 숨김 (마이그레이션 0030)
    units       = relationship("InvUnit", cascade="all, delete")
    moves       = relationship("InvMove", cascade="all, delete")

class InvUnit(Base):
    """시리얼 품목의 한 대(한 개). status 재고/출고/불량/폐기."""
    __tablename__ = "inv_units"
    id          = Column(String, primary_key=True)
    item_id     = Column(String, ForeignKey("inv_items.id"), nullable=False, index=True)
    serial_no   = Column(String, nullable=False)
    status      = Column(String, default="재고")
    location_id = Column(String, default="")
    site_name   = Column(String, default="")         # 출고했으면 나간 곳 (사이트는 엔지니어별이라 이름을 같이 남김)
    device_name = Column(String, default="")
    out_at      = Column(String, default="")
    in_at       = Column(String, default="")
    memo        = Column(String, default="")

class InvMove(Base):
    """입출고 이력 1건 (입고·출고·반납·조정·상태 변경). 이름은 그때 값을 같이 남긴다(나중에 바뀌거나 지워져도 읽힘)."""
    __tablename__ = "inv_moves"
    id            = Column(String, primary_key=True)
    item_id       = Column(String, ForeignKey("inv_items.id"), nullable=False, index=True)
    unit_id       = Column(String, default="")
    serial_no     = Column(String, default="")
    kind          = Column(String, nullable=False)    # 입고 / 출고 / 반납 / 조정 / 상태 변경
    qty           = Column(Integer, default=0)        # 늘면 +, 줄면 −
    stock_after   = Column(Integer, default=0)        # 이 일 뒤 재고
    location_name = Column(String, default="")
    site_id       = Column(String, default="", index=True)   # 출고·반납을 한 엔지니어의 사이트
    site_name     = Column(String, default="")
    device_id     = Column(String, default="", index=True)
    device_name   = Column(String, default="")
    entry_id      = Column(String, default="")        # 점검·기술지원·장애 입력
    entry_label   = Column(String, default="")
    to_text       = Column(String, default="")        # 출고처·사유 (자유 입력)
    engineer_id   = Column(String, default="")
    engineer_name = Column(String, default="")
    at            = Column(String, default="", index=True)   # "YYYY-MM-DD HH:MM:SS"
    memo          = Column(String, default="")

def _ensure_column(table: str, column: str, ddl: str):
    """기존 테이블에 열이 없으면 추가 (create_all은 열 추가를 하지 않음). 없어진 표(0004 의 schedules 등)는 건너뜀."""
    with engine.begin() as conn:
        cols = [r[1] for r in conn.exec_driver_sql(f"PRAGMA table_info({table})")]
        if cols and column not in cols:
            conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")

BASELINE_REV = "0001"      # Alembic 기준점 (migrations/versions/0001_baseline.py)


def _migrate(eng, was_empty: bool):
    """Alembic 마이그레이션을 최신(head)까지. 처음 만든 DB 는 create_all 이 최신 모델로 만들었으므로 head 로 표시만,
    버전 표시가 없는 기존 DB 는 기준점(0001)으로 표시한 뒤 그 뒤의 마이그레이션을 적용한다."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect
    cfg = Config(os.path.join(BASE_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BASE_DIR, "migrations"))
    with eng.begin() as conn:
        cfg.attributes["connection"] = conn
        if not inspect(conn).has_table("alembic_version"):
            command.stamp(cfg, "head" if was_empty else BASELINE_REV)
        command.upgrade(cfg, "head")


def init_db():
    from sqlalchemy import inspect
    was_empty = not inspect(engine).get_table_names()
    Base.metadata.create_all(bind=engine)
    _ensure_column("sessions", "expires_at", "DATETIME")
    _ensure_column("calendar_links", "start_date", "VARCHAR DEFAULT ''")
    _ensure_column("calendar_events", "adopted", "BOOLEAN DEFAULT 0")
    _ensure_column("calendar_events", "description", "TEXT DEFAULT ''")
    _ensure_column("calendar_events", "need_review", "BOOLEAN")
    _ensure_column("schedules", "extra_types", "VARCHAR DEFAULT ''")
    _ensure_column("leave_records", "apply_date", "VARCHAR DEFAULT ''")
    _ensure_column("users", "is_admin", "BOOLEAN DEFAULT 0")
    _ensure_column("incidents", "entry_id", "VARCHAR DEFAULT ''")
    _ensure_column("incidents", "parts", "TEXT DEFAULT ''")
    _ensure_column("notify_settings", "mention", "VARCHAR DEFAULT ''")
    for col, typ in (("site_id", "VARCHAR DEFAULT ''"), ("kind", "VARCHAR DEFAULT '구축'"), ("delivery_date", "VARCHAR DEFAULT ''"),
                     ("accept_date", "VARCHAR DEFAULT ''"), ("pm", "VARCHAR DEFAULT ''"), ("sales", "VARCHAR DEFAULT ''"),
                     ("cust_contact", "VARCHAR DEFAULT ''"), ("cust_phone", "VARCHAR DEFAULT ''"),
                     ("req_docs", "VARCHAR DEFAULT '완료보고서,검수확인서'")):
        _ensure_column("projects", col, typ)
    _ensure_column("devices", "firmware", "VARCHAR DEFAULT ''")
    for col, typ in (("contract_start", "VARCHAR DEFAULT ''"), ("contract_end", "VARCHAR DEFAULT ''"),
                     ("check_cycle", "VARCHAR DEFAULT ''"), ("archived", "BOOLEAN DEFAULT 0")):
        _ensure_column("sites", col, typ)
    _ensure_column("reports", "category", "VARCHAR DEFAULT '점검표'")
    _ensure_column("users", "is_lead", "BOOLEAN DEFAULT 0")
    # (schedules·workplans·incidents 의 device_ids 열은 마이그레이션 0003 에서 entry_devices 로 옮기고 없앴다)
    _ensure_column("car_profiles", "driver_name", "VARCHAR DEFAULT ''")
    _ensure_column("car_profiles", "biz_no", "VARCHAR DEFAULT ''")
    _ensure_column("car_trips", "driver", "VARCHAR DEFAULT ''")
    for col, ddl in (("room_id", "VARCHAR"), ("floor_x", "INTEGER"), ("floor_y", "INTEGER"), ("facing", "VARCHAR DEFAULT '아래'")):
        _ensure_column("racks", col, ddl)      # 전산실 배치도 (나중에 붙인 열)
    for t in ("schedules", "workplans", "calendar_events"):
        _ensure_column(t, "end_date", "VARCHAR DEFAULT ''")         # 여러 날 일정의 마지막 날
    _ensure_column("rack_items", "parent_device_id", "VARCHAR")      # 확장 장치(I/O 드로어 등)의 본체
    _ensure_column("rack_items", "model", "VARCHAR DEFAULT ''")
    for col in ("dept", "position", "email", "approved_at"):
        _ensure_column("users", col, "VARCHAR DEFAULT ''")
    _ensure_column("users", "approved", "BOOLEAN DEFAULT 1")     # 기존 계정은 승인된 것으로 둔다
    # ↑ 여기까지 예전 방식(_ensure_column)의 열 추가 — 새로 붙이지 말 것. 이후 스키마 변경은 migrations/ 에
    _migrate(engine, was_empty)
    _prune_entry_devices()
    _prune_entry_files()
    _ensure_admin()
    _encrypt_access_passwords()

def _ensure_admin():
    """관리자가 한 명도 없으면 가장 먼저 가입한 계정을 관리자로 둔다 (여러 번 실행해도 같음)."""
    with engine.begin() as conn:
        if conn.exec_driver_sql("SELECT COUNT(*) FROM users WHERE is_admin = 1").scalar():
            return
        first = conn.exec_driver_sql("SELECT id FROM users ORDER BY created_at LIMIT 1").scalar()
        if first:
            conn.exec_driver_sql("UPDATE users SET is_admin = 1 WHERE id = ?", (first,))

def _encrypt_access_passwords():
    """평문으로 남아 있는 사이트 접속 비밀번호를 암호화해 다시 저장 (이미 암호화된 행은 건너뜀)."""
    import secure_store
    db = SessionLocal()
    try:
        rows = [a for a in db.query(Access).filter(Access.password != "", Access.password.isnot(None)).all()
                if not secure_store.is_encrypted(a.password)]
        for a in rows:
            a.password = secure_store.encrypt(a.password)
        if rows:
            db.commit()
    finally:
        db.close()




# ── 점검 일정 / 기술지원 / 장애처리 '보기' ─────────────────────
# 저장은 entries 한 표(Entry)지만, 코드는 예전 세 표와 같은 이름·모양으로 읽고 쓴다.
#   Schedule.query(db).filter(Schedule.sched_date.startswith("2026-12"))  ← 클래스 속성 = SQL 식, 객체 속성 = 값
#   만들기 new_schedule / new_workplan / new_incident, 지우기 remove(db, 보기) — db.add / db.delete 대신.
from sqlalchemy import case as _case, select as _select, func as _func, or_ as _or, and_ as _and
from sqlalchemy.orm import object_session as _osess


class _F:
    """보기 속성: 클래스에서 읽으면 Entry 의 SQL 식, 객체에서 읽으면 값."""
    def __init__(self, col, get=None, put=None):
        self.col, self.get, self.put = col, get, put

    def __get__(self, obj, cls):
        if obj is None:
            return self.col() if callable(self.col) else getattr(Entry, self.col)
        return self.get(obj.e) if self.get else getattr(obj.e, self.col)

    def __set__(self, obj, v):
        if self.put:
            self.put(obj.e, v)
        elif callable(self.col):
            raise AttributeError("읽기 전용 속성")
        else:
            setattr(obj.e, self.col, v)


def _site_name_sql():
    return _func.coalesce(_select(Site.name).where(Site.id == Entry.site_id).correlate(Entry).scalar_subquery(),
                          Entry.customer)


def site_label(e) -> str:
    """입력의 사이트(고객사) 이름."""
    if e.site_id:
        site = e.site if e.site is not None else (_osess(e).get(Site, e.site_id) if _osess(e) else None)
        if site is not None:
            return site.name or ""
    return e.customer or ""


def _nm(x) -> str:
    import re as _re
    return _re.sub(r"\s+", "", x or "").lower()


def lead_kind(e) -> str:
    """동행/대신 점검: 주 담당(lead)이 작업자에 있으면 '동행'(함께 감), 없으면 '대신'(못 가서 대신 감). lead 가 없으면 ''."""
    if not e.lead:
        return ""
    import re as _re
    return "동행" if _nm(e.lead) in {_nm(w) for w in _re.split(r"[,/·、&]", e.worker or "")} else "대신"


def covered_checks(db, site, owner_name: str) -> list:
    """다른 엔지니어가 이 사이트를 동행·대신 점검한 입력(Entry, 그 사람 것): 사이트 없음 + 고객사 = 사이트 이름 + 주 담당 = 담당자.
    사이트 점검 현황·누락 판단에만 쓴다 (내용은 담당자 화면에 보여 주지 않음)."""
    if not owner_name:
        return []
    rows = db.query(Entry).filter(Entry.is_check == True, Entry.engineer_id != site.engineer_id,  # noqa: E712
                                  Entry.site_id.is_(None), Entry.lead != "").all()
    return [e for e in rows if _nm(e.lead) == _nm(owner_name) and _nm(e.customer) == _nm(site.name)]


def set_site_name(e, name):
    """이름으로 사이트를 찾아 연결하고, 없으면 고객사 이름으로 둔다 (예전 기술지원·장애의 사이트 칸)."""
    name = name or ""
    db = _osess(e)
    site = db.query(Site).filter(Site.engineer_id == e.engineer_id, Site.name == name).first() if (db and name) else None
    if site is not None:
        e.site_id, e.customer = site.id, ""
    else:
        e.site_id, e.customer = None, name


def _split_when(e, v):
    v = v or ""
    e.day, e.time = v[:10], (v[11:16] if v[10:11] == "T" else "")


def _when(e) -> str:
    return (e.day or "") + (f"T{e.time}" if e.time else "")


class _View:
    __slots__ = ("e",)

    def __init__(self, e):
        object.__setattr__(self, "e", e)

    def __setattr__(self, k, v):
        if not hasattr(type(self), k):
            raise AttributeError(f"{type(self).__name__} 에 {k} 칸이 없습니다")
        object.__setattr__(self, k, v)

    def __eq__(self, other):
        return type(other) is type(self) and other.e is self.e

    def __hash__(self):
        return hash((type(self).__name__, id(self.e)))

    def __repr__(self):
        return f"<{type(self).__name__} {self.id}>"

    @classmethod
    def query(cls, db):
        return _VQ(cls, db.query(Entry).filter(cls._scope()))


class _VQ:
    """Entry 쿼리를 보기로 감싸 돌려준다 (filter·order_by·limit 은 그대로 넘긴다)."""
    def __init__(self, view, q):
        self.view, self.q = view, q

    def filter(self, *a):
        return _VQ(self.view, self.q.filter(*a))

    def order_by(self, *a):
        return _VQ(self.view, self.q.order_by(*a))

    def limit(self, n):
        return _VQ(self.view, self.q.limit(n))

    def all(self):
        return [self.view(e) for e in self.q.all()]

    def first(self):
        e = self.q.first()
        return self.view(e) if e is not None else None

    def count(self):
        return self.q.count()

    def one(self):
        return self.view(self.q.one())

    def __iter__(self):
        return iter(self.all())


class Schedule(_View):
    """점검 일정 보기 (예전 schedules 표)."""
    __slots__ = ()
    id          = _F("id")
    engineer_id = _F("engineer_id")
    site_id     = _F("site_id", put=lambda e, v: (setattr(e, "site_id", v), setattr(e, "customer", "")))
    title       = _F("title")
    sched_date  = _F("day")
    sched_type  = _F("sched_type")
    status      = _F("status")
    memo        = _F("memo")
    extra_types = _F("support")
    end_date    = _F("end_date")
    lead        = _F("lead")             # 동행·대신 점검이면 주 담당(그 사이트 담당) 엔지니어 이름 (site_id 없음, 고객사 = customer)
    lead_kind   = property(lambda self: lead_kind(self.e))           # '동행' / '대신' / ''
    night       = _F("night")            # 야간·휴일 지원 (routers/nightwork.py)
    percall     = _F("percall")          # 퍼콜(건당 유상) — 사이트 없이 고객사 이름만으로도 저장
    customer    = _F("customer")
    site        = property(lambda self: self.e.site)
    place       = property(lambda self: site_label(self.e))   # 사이트 이름, 동행 점검은 고객사 이름

    @staticmethod
    def _scope():
        return Entry.is_check == True  # noqa: E712


class WorkPlan(_View):
    """기술지원 / 점검 일정의 작업자·세부 작업계획 보기 (예전 workplans 표 — 연동 레코드는 id = 일정 id)."""
    __slots__ = ()
    id            = _F("id")
    engineer_id   = _F("engineer_id")
    title         = _F("title")
    status        = _F("status")
    end_date      = _F("end_date")
    work_date     = _F(lambda: _case((Entry.time != "", Entry.day + "T" + Entry.time), else_=Entry.day), _when, _split_when)
    site          = _F(_site_name_sql, site_label, set_site_name)
    purpose       = _F("memo", lambda e: "" if e.is_check else (e.memo or ""),
                       lambda e, v: None if e.is_check else setattr(e, "memo", v))
    support_type  = _F("support", lambda e: "기술지원" if e.is_check else (e.support or "기술지원"),
                       lambda e, v: None if e.is_check else setattr(e, "support", v))
    worker        = _F("worker")
    reviewer      = _F("reviewer")
    impact        = _F("impact")
    prerequisites = _F("prerequisites")
    mop_content   = _F("mop_content")
    verification  = _F("verification")
    percall       = _F("percall")
    night         = _F("night")
    rollback_plan = _F("rollback_plan")
    plan_mode     = _F("plan_mode")

    @staticmethod
    def _scope():
        return Entry.has_plan == True  # noqa: E712


def _set_occurred(e, v):
    e.occurred_at = v or ""
    if not (e.is_check or e.has_plan):                  # 장애처리만 한 건은 발생 일시가 곧 입력의 날짜·시간
        _split_when(e, (v or "")[:16])


class Incident(_View):
    """장애처리 보고서 보기 (예전 incidents 표). id = inc_id, entry_id = 함께 등록한 점검·기술지원의 id."""
    __slots__ = ()
    id           = _F("inc_id")
    engineer_id  = _F("engineer_id")
    title        = _F("inc_title")
    site         = _F(_site_name_sql, site_label, set_site_name)
    device       = _F("inc_device")
    severity     = _F("inc_severity")
    status       = _F("inc_status")
    occurred_at  = _F("occurred_at", put=_set_occurred)
    recovered_at = _F("recovered_at")
    worker       = _F("inc_worker")
    percall      = _F("percall")
    night        = _F("night")
    symptom      = _F("symptom")
    cause        = _F("cause")
    action       = _F("action")
    prevention   = _F("prevention")
    parts        = _F("parts")
    created_at   = _F("inc_created")
    entry_id     = _F(lambda: _case((_or(Entry.is_check == True, Entry.has_plan == True), Entry.id), else_=""),  # noqa: E712
                      lambda e: e.id if (e.is_check or e.has_plan) else "")

    @staticmethod
    def _scope():
        return Entry.inc_id != ""


PLAN_COLS = ("worker", "reviewer", "impact", "prerequisites", "mop_content", "verification", "rollback_plan", "plan_mode")
INC_COLS = ("inc_id", "inc_title", "inc_device", "occurred_at", "recovered_at", "inc_worker",
            "symptom", "cause", "action", "prevention", "parts", "inc_created")


def past_due(today: str):
    """'지연' 조건 (점검·기술지원 공통 SQL): 날짜가 있고, 마지막 날(여러 날 일정이면 end_date, 아니면 날짜)이 오늘보다 앞.
    여러 날 일정이 진행 중인 동안은 지연이 아니다 (대시보드 시간표·목록·To Do·아침 알림이 같은 기준)."""
    return _and(Entry.day != "", Entry.day < today,
                _or(Entry.end_date == "", Entry.end_date.is_(None), Entry.end_date < today))


def last_day(v) -> str:
    """입력(보기)의 마지막 날 'YYYY-MM-DD' — 여러 날 일정이면 end_date, 아니면 날짜."""
    e = v.e if isinstance(v, _View) else v
    return e.end_date or (e.day or "")[:10]


def entry_of(db, eng_id, any_id):
    """입력 id 또는 장애 id 로 Entry 를 찾는다."""
    if not any_id:
        return None
    return db.query(Entry).filter(Entry.engineer_id == eng_id, _or(Entry.id == any_id, Entry.inc_id == any_id)) \
             .order_by(_case((Entry.id == any_id, 0), else_=1)).first()


def new_schedule(db, engineer_id, site_id, title, sched_date, sched_type="월간", status="예정", memo="",
                 extra_types="", end_date="", id=None) -> Schedule:
    import uuid as _uuid
    e = Entry(id=id or str(_uuid.uuid4()), engineer_id=engineer_id, site_id=site_id, customer="", title=title,
              day=(sched_date or "")[:10], time="", sched_type=sched_type or "월간", status=status or "예정",
              memo=memo or "", support=extra_types or "", end_date=end_date or "", is_check=True, has_plan=False)
    db.add(e)
    return Schedule(e)


def add_plan(sch: Schedule, **vals) -> WorkPlan:
    """점검 일정에 작업자·세부 작업계획(연동 레코드)을 붙인다. work_date 를 주면 시간만 쓴다."""
    e = sch.e
    e.has_plan = True
    wd = vals.pop("work_date", None)
    if wd and wd[:10] == e.day and wd[10:11] == "T":
        e.time = wd[11:16]
    for k in PLAN_COLS:
        if k in vals:
            setattr(e, k, vals[k] or "")
    return WorkPlan(e)


def new_workplan(db, engineer_id, title, work_date="", site="", status="예정", support_type="기술지원", purpose="",
                 end_date="", id=None, **plan) -> WorkPlan:
    import uuid as _uuid
    e = Entry(id=id or f"wp-{_uuid.uuid4().hex[:8]}", engineer_id=engineer_id, title=title, status=status or "예정",
              support=support_type or "기술지원", memo=purpose or "", end_date=end_date or "", is_check=False, has_plan=True)
    db.add(e)
    _split_when(e, work_date)
    set_site_name(e, site)
    for k in PLAN_COLS:
        setattr(e, k, plan.get(k) or "")
    return WorkPlan(e)


def new_incident(db, engineer_id, title, entry: "Entry" = None, site="", occurred_at="", worker="", device="",
                 severity="보통", status="접수", recovered_at="", symptom="", cause="", action="", prevention="",
                 parts="", created_at="", id=None) -> Incident:
    """장애 보고서를 만든다. entry 를 주면 그 입력(점검·기술지원)에 붙이고, 없으면 장애처리만 한 입력을 새로 만든다."""
    import uuid as _uuid
    iid = id or str(_uuid.uuid4())
    if entry is None:
        entry = Entry(id=iid, engineer_id=engineer_id, title=title, status="완료" if status == "완료" else "예정",
                      is_check=False, has_plan=False, support="")
        db.add(entry)
        set_site_name(entry, site)
    vals = dict(inc_id=iid, inc_title=title, inc_device=device or "", inc_severity=severity or "보통",
                inc_status=status or "접수", recovered_at=recovered_at or "", inc_worker=worker or "",
                symptom=symptom or "", cause=cause or "", action=action or "", prevention=prevention or "",
                parts=parts or "", inc_created=created_at or "")
    for k, v in vals.items():
        setattr(entry, k, v)
    inc = Incident(entry)
    inc.occurred_at = occurred_at or ""
    return inc


def _clear_incident(e):
    for k in INC_COLS:
        setattr(e, k, "")
    e.inc_severity, e.inc_status = "보통", "접수"


def rekey(db, e, new_id):
    """입력의 id 를 바꾼다 (점검 ↔ 기술지원 ↔ 장애처리만 으로 구분이 바뀔 때 — 예전에는 다른 표로 옮기며 새 id 가 생겼다).
    대상 장비 연결은 따라가고, 구글 캘린더 연결은 부르는 쪽이 정한다."""
    old = e.id
    if not new_id or new_id == old:
        return
    db.flush()
    db.query(EntryDevice).filter(EntryDevice.entry_id == old).update({"entry_id": new_id}, synchronize_session=False)
    db.query(EntryFile).filter(EntryFile.entry_id == old).update({"entry_id": new_id}, synchronize_session=False)
    _move_notes(db, old, new_id)
    e.id = new_id
    db.flush()


def _move_notes(db, old, new_id):
    """기술 노트의 '만든 작업'(technotes.entry_id)도 따라가게 — 안 옮기면 작업이 지워진 것처럼 연결이 끊긴다."""
    db.query(TechNote).filter(TechNote.entry_id == old).update({"entry_id": new_id}, synchronize_session=False)


def detach_incident(db, inc: Incident) -> Incident:
    """점검·기술지원에 붙은 장애를 떼어 '장애처리만 한 건'으로 남긴다 (예전 inc.entry_id = '')."""
    e = inc.e
    if not (e.is_check or e.has_plan):
        return inc
    n = Entry(id=e.inc_id, engineer_id=e.engineer_id, title=e.inc_title or e.title,
              status="완료" if e.inc_status == "완료" else "예정", is_check=False, has_plan=False, support="",
              site_id=e.site_id, customer=e.customer, inc_severity=e.inc_severity, inc_status=e.inc_status)
    for k in INC_COLS:
        setattr(n, k, getattr(e, k))
    for k in ("percall", "night", "night_from", "night_to", "night_content", "night_sales"):
        # 퍼콜·야간·휴일 표시도 따라감 (부르는 쪽이 원래 입력을 곧 지우므로 두 번 세지 않음) — 퍼콜이 빠지면 지원 이력 '퍼콜'·집계에서 빠졌음
        setattr(n, k, getattr(e, k))
    db.add(n)
    _split_when(n, (e.occurred_at or "")[:16])
    db.flush()
    for r in db.query(EntryDevice).filter(EntryDevice.entry_id == e.id).all():
        db.add(EntryDevice(entry_id=n.id, device_id=r.device_id, pos=r.pos))
    # 올린 문서(이슈 문서·MOP)도 남는 장애 기록으로 옮긴다 — 부르는 쪽(gcal 일정 삭제)이 곧 일정을 지우므로
    # 그대로 두면 _prune_entry_files 가 파일까지 지운다
    db.query(EntryFile).filter(EntryFile.entry_id == e.id).update({"entry_id": n.id}, synchronize_session=False)
    _move_notes(db, e.id, n.id)                         # 기술 노트 연결도 문서처럼 남는 장애 기록으로
    _clear_incident(e)
    return Incident(n)


def attach_incident(db, inc: Incident, target) -> Incident:
    """장애처리만 한 건을 점검·기술지원 입력(target: Entry 또는 보기)에 붙인다 (예전 inc.entry_id = 일정 id)."""
    src, dst = inc.e, (target.e if isinstance(target, _View) else target)
    if src is dst:
        return inc
    for k in INC_COLS:
        setattr(dst, k, getattr(src, k))
    dst.inc_severity, dst.inc_status = src.inc_severity, src.inc_status
    # src 를 곧 지우므로 퍼콜·야간·휴일 표시를 합친다 (장애만 야간으로 체크해 둔 건이 일정에 붙으면 야간 보고서에서 빠졌음)
    if src.percall:
        dst.percall = True
    if src.night and not dst.night:
        for k in ("night", "night_from", "night_to", "night_content", "night_sales"):
            setattr(dst, k, getattr(src, k))
    db.flush()
    if not db.query(EntryDevice).filter(EntryDevice.entry_id == dst.id).first():
        for r in db.query(EntryDevice).filter(EntryDevice.entry_id == src.id).all():
            db.add(EntryDevice(entry_id=dst.id, device_id=r.device_id, pos=r.pos))
    db.query(EntryFile).filter(EntryFile.entry_id == src.id).update({"entry_id": dst.id}, synchronize_session=False)
    _move_notes(db, src.id, dst.id)
    db.delete(src)
    return Incident(dst)


def remove(db, v):
    """보기 하나를 지운다 — 예전에 그 표의 레코드 하나를 지운 것과 같은 결과.
    점검 일정·기술지원을 지우면 함께 등록된 장애는 '장애처리만 한 건'으로 남고, 장애를 지우면 일정은 남는다."""
    e = v.e
    if isinstance(v, Incident):
        if e.is_check or e.has_plan:
            _clear_incident(e)
        else:
            db.delete(e)
        return
    if isinstance(v, WorkPlan) and e.is_check:            # 점검 일정의 연동 레코드만 지움
        e.has_plan = False
        for k in PLAN_COLS:
            setattr(e, k, "")
        e.time = ""
        return
    if e.inc_id:                                          # 장애 기록은 단독으로 남긴다
        e.is_check, e.has_plan, e.support = False, False, ""
        for k in PLAN_COLS:
            setattr(e, k, "")
        e.memo, e.end_date, e.title = "", "", e.inc_title or e.title
        e.status = "완료" if e.inc_status == "완료" else "예정"
        _split_when(e, (e.occurred_at or "")[:16])
        rekey(db, e, e.inc_id)
        return
    db.delete(e)


# ── 대상 장비 연결 (entry_devices) ─────────────────────────────
def _eid(obj):
    return obj.e.id if isinstance(obj, _View) else obj.id


def get_device_ids(db, obj) -> list:
    """입력(Entry 또는 보기)에 연결된 장비 id 목록 (고른 순서)."""
    if obj is None:
        return []
    rows = db.query(EntryDevice).filter(EntryDevice.entry_id == _eid(obj)).order_by(EntryDevice.pos).all()
    return [r.device_id for r in rows]


def set_device_ids(db, obj, ids):
    """입력의 대상 장비를 ids 로 통째로 바꾼다 (중복 제거, 순서 유지). 장비가 있는지는 부르는 쪽에서 확인."""
    eid = _eid(obj)
    db.query(EntryDevice).filter(EntryDevice.entry_id == eid).delete(synchronize_session=False)
    for pos, dev_id in enumerate(dict.fromkeys(x for x in ids if x)):
        db.add(EntryDevice(entry_id=eid, device_id=dev_id, pos=pos))


@event.listens_for(_OrmSession, "after_flush")
def _drop_entry_links(session, ctx):
    """입력을 지우면 대상 장비 연결도 지운다 (사이트 삭제 등 cascade 포함)."""
    gone = [o.id for o in session.deleted if isinstance(o, Entry)]
    if gone:
        session.connection().execute(_sa_delete(EntryDevice).where(EntryDevice.entry_id.in_(gone)))


UPLOAD_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "uploads")

def entry_file_path(engineer_id: str, stored_name: str) -> str:
    return os.path.join(UPLOAD_ROOT, engineer_id, "entries", stored_name)


def entry_file_extras(engineer_id: str, stored_name: str) -> tuple:
    """원본 옆에 두는 보기용 파일: (PDF 사본, 변환 실패 표시) — routers/issuedocs.py _ensure_pdf."""
    stem = os.path.splitext(entry_file_path(engineer_id, stored_name))[0]
    return stem + ".view.pdf", stem + ".view.fail"


def _prune_entry_files():
    """입력이 없어진 이슈 문서(입력 삭제·사이트 삭제 등)와 노트가 없어진 첨부(kind=note)를 파일과 함께 지운다."""
    with engine.begin() as conn:
        rows = conn.exec_driver_sql("SELECT id, engineer_id, stored_name FROM entry_files "
                                    "WHERE (COALESCE(kind, '') != 'note' AND entry_id NOT IN (SELECT id FROM entries)) "
                                    "OR (kind = 'note' AND entry_id NOT IN (SELECT id FROM technotes))").fetchall()
        for fid, eng, stored in rows:
            for path in (entry_file_path(eng, stored), *entry_file_extras(eng, stored)):
                if stored and os.path.isfile(path):
                    os.remove(path)
            conn.exec_driver_sql("DELETE FROM entry_files WHERE id = ?", (fid,))


def _prune_entry_devices():
    """입력이나 장비가 없어진 연결 정리 (query().delete() 처럼 위 이벤트를 거치지 않고 지운 경우)."""
    with engine.begin() as conn:
        conn.exec_driver_sql("DELETE FROM entry_devices WHERE device_id NOT IN (SELECT id FROM devices) "
                             "OR entry_id NOT IN (SELECT id FROM entries)")
