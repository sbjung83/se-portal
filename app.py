from fastapi import FastAPI, Depends
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from fastapi.requests import Request
from fastapi.responses import HTMLResponse
from contextlib import asynccontextmanager
from database import init_db
from routers import auth, sites, logs, dashboard, schedules, issues, site_checklist, projects, technotes, development, incidents, reports, gcal, entries, lab, remote, leaves, carlog, carrepair, expenses, eos, notify, licenses, vulns, sanconfig, team, racks, contracts, testvm, issuedocs, todos, personal, checkscan, nightwork, inventory
from routers.auth import require_login, require_admin, require_lead
import os, asyncio, logging
import holidays_kr
import slackbot
import sshrec

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

os.makedirs(os.path.join(BASE_DIR, "data"),    exist_ok=True)
os.makedirs(os.path.join(BASE_DIR, "uploads"), exist_ok=True)

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    remote.close_stale_logs()
    # SE_PORTAL_NO_BG=1: 캘린더·EOS·알림·라이선스·보안 권고·테스트 VM 주기 작업을 켜지 않는다 (화면 자동 점검 tests_ui/ 가 씀 — 바깥으로 나가지 않게)
    loops = [] if os.environ.get("SE_PORTAL_NO_BG") == "1" else [
        _calendar_loop(), _eos_loop(), _notify_loop(), _license_loop(), _vuln_loop(), _testvm_loop(), _holiday_loop(), _night_loop(), _sshrec_loop(), _sshverify_loop()]
    tasks = [asyncio.create_task(c) for c in loops]
    yield
    for t in tasks:
        t.cancel()

# 주기 작업 실패 기록: journalctl -u se-portal 에 남긴다. 같은 오류가 이어지면 처음 한 번만, 다시 되면 한 줄.
_bg_log = logging.getLogger("uvicorn.error")
_bg_err: dict = {}

async def _bg(name: str, fn, *args):
    """fn 을 스레드에서 돌린다. 실패하면 None 을 돌려주고 로그를 남긴다 (루프는 멈추지 않음)."""
    try:
        r = await asyncio.to_thread(fn, *args)
    except Exception as e:
        key = f"{type(e).__name__}: {e}"
        if _bg_err.get(name) != key:
            _bg_err[name] = key
            _bg_log.exception("주기 작업 실패 [%s]", name)
        return None
    if _bg_err.pop(name, None):
        _bg_log.info("주기 작업 회복 [%s]", name)
    return r

async def _calendar_loop():
    """구글 캘린더를 주기적으로 읽어 온다 (routers/gcal.py)."""
    await asyncio.sleep(60)
    while True:
        await _bg("캘린더", gcal.sync_all)
        await asyncio.sleep(gcal.SYNC_MINUTES * 60)

async def _eos_loop():
    """OS EOS 현황을 하루 한 번 갱신한다 (routers/eos.py). 1시간마다 갱신할 때인지 확인."""
    await asyncio.sleep(30)
    while True:
        if await _bg("EOS 확인", eos.refresh_due):
            await _bg("EOS 갱신", eos.refresh_all)
        await asyncio.sleep(3600)

async def _holiday_loop():
    """공휴일 목록(holidays_kr)을 주 1회 구글 '대한민국의 휴일' 캘린더에서 받아 합친다. 1시간마다 때가 됐는지 확인."""
    await asyncio.sleep(150)
    while True:
        if await _bg("공휴일 확인", holidays_kr.refresh_due):
            res = await _bg("공휴일 갱신", holidays_kr.refresh)
            if res and (res["added"] or res["removed"]):
                _bg_log.info("공휴일 목록 바뀜 — 추가 %s / 빠짐 %s", ", ".join(res["added"]) or "-", ", ".join(res["removed"]) or "-")
        await asyncio.sleep(3600)

async def _night_loop():
    """야간·휴일 지원 보고서 자동 제출: 말일까지 제출하지 않은 엔지니어를 다음 달 1일 00시에 제출 (routers/nightwork.py).
    1분마다 지난달 미제출이 있는지 본다 — 서버가 꺼져 있던 동안의 것은 켜진 뒤 처음에 처리."""
    await asyncio.sleep(30)
    while True:
        done = await _bg("야간·휴일 자동 제출", nightwork.auto_submit_due)
        if done:
            _bg_log.info("야간·휴일 지원 보고서 자동 제출 — %s", ", ".join(done))
        await asyncio.sleep(60)

async def _license_loop():
    """라이선스 정책 근거 페이지를 하루 한 번 읽어 바뀐 것을 표시한다 (routers/licenses.py). 1시간마다 때가 됐는지 확인."""
    await asyncio.sleep(90)
    while True:
        if await _bg("라이선스 확인", licenses.check_due):
            await _bg("라이선스 갱신", licenses.check_all)
        await asyncio.sleep(3600)

async def _vuln_loop():
    """보안 권고(VMware·보호나라·CISA KEV)를 하루 한 번 가져온다 (routers/vulns.py). 1시간마다 때가 됐는지 확인."""
    await asyncio.sleep(120)
    while True:
        if await _bg("보안 권고 확인", vulns.refresh_due):
            await _bg("보안 권고 갱신", vulns.refresh_all)
        # 확인할 권고 → 해당 사이트에 이슈 자동 등록 (새 권고·새 장비 모두 1시간 안에 반영)
        await _bg("보안 권고 이슈", vulns.sync_issues_all)
        await asyncio.sleep(3600)

async def _testvm_loop():
    """테스트 VM 만들기·지우기를 한 단계씩 진행한다 (routers/testvm.py). 진행 중인 것이 있으면 5초, 없으면 30초마다."""
    await asyncio.sleep(15)
    while True:
        await _bg("테스트 VM 진행", testvm.tick)
        busy = bool(await _bg("테스트 VM 확인", _testvm_busy))
        await _bg("슬랙 봇 연결", slackbot.ensure_running)     # 설정·토큰이 바뀌면 다시 연결
        events = await _bg("테스트 VM 기한", testvm.expire_check)      # 기한 알림·끄기·삭제 (10분에 한 번, 9시 이후)
        if events:
            await _bg("테스트 VM 기한 알림", slackbot.notify_expire, events)   # 주인에게 슬랙 DM
        await _bg("슬랙 진행 메시지", slackbot.sync_now)           # 슬랙에서 만든 VM 의 진행 메시지 고치기
        await asyncio.sleep(5 if busy else 30)

def _testvm_busy():
    from database import SessionLocal
    db = SessionLocal()
    try:
        return testvm.has_work(db)
    finally:
        db.close()

async def _sshrec_loop():
    """테스트 VM SSH 작업 기록 중 1년(sshrec.KEEP_DAYS) 지난 것 정리 — 하루에 한 번."""
    await asyncio.sleep(120)
    while True:
        await _bg("SSH 작업 기록 정리", _sshrec_prune)
        await asyncio.sleep(86400)

def _sshrec_prune():
    from database import SessionLocal
    db = SessionLocal()
    try:
        return sshrec.prune(db)
    finally:
        db.close()

async def _sshverify_loop():
    """테스트 VM SSH 작업 분석 4단계 — 확인용 VM 이 준비되면 확인 계획의 명령을 실행 (sshverify.py). 15초마다."""
    import sshverify
    while True:
        await _bg("SSH 작업 확인 실행", sshverify.tick)
        await _bg("SSH 작업 분석 알림", sshverify.notify_tick)    # 분석·확인·매뉴얼이 끝나면 슬랙 DM
        await asyncio.sleep(15)

async def _notify_loop():
    """아침 알림: 1분마다 보낼 시각이 된 엔지니어에게 웹훅으로 보낸다 (routers/notify.py)."""
    await asyncio.sleep(20)
    while True:
        await _bg("아침 알림", notify.send_due)
        await asyncio.sleep(60)

# API 문서(/docs, /redoc, /openapi.json)는 외부에 노출하지 않는다
app = FastAPI(title="SE Portal", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
templates  = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))
static_dir = os.path.join(BASE_DIR, "static")
os.makedirs(static_dir, exist_ok=True)
app.mount("/static", StaticFiles(directory=static_dir), name="static")

app.include_router(auth.router)
# 인증(auth) 외 모든 API: 로그인 필수 + 주소의 eng_id 가 본인인지 확인
_LOGIN = [Depends(require_login)]
app.include_router(dashboard.router, dependencies=_LOGIN)
app.include_router(todos.router, dependencies=_LOGIN)       # 대시보드 To Do (자동 항목 계산 + 개인 할 일)
app.include_router(personal.router, dependencies=_LOGIN)    # 대시보드 개인 일정 (개인 테스트·사내 업무, 주간보고서 제외)
app.include_router(checkscan.router, dependencies=_LOGIN)   # 점검표 보관 (복합기 공유 폴더 → NAS 사이트·월 폴더, 수동 가져오기)
app.include_router(sites.router, dependencies=_LOGIN)
app.include_router(sanconfig.router, dependencies=_LOGIN)   # SAN Switch 설정 백업 (장비별)
app.include_router(racks.router, dependencies=_LOGIN)       # 랙 실장도 (사이트별)
app.include_router(contracts.router, dependencies=_LOGIN)   # 장비 지원 계약 (워런티·백계약·자체 유지보수)
app.include_router(racks.search_router, dependencies=_LOGIN)   # 모든 사이트에서 장비 위치 찾기
app.include_router(projects.router, dependencies=_LOGIN)
app.include_router(logs.router, dependencies=_LOGIN)
app.include_router(schedules.router, dependencies=_LOGIN)
app.include_router(issues.router, dependencies=_LOGIN)
app.include_router(site_checklist.router, dependencies=_LOGIN)
app.include_router(technotes.router, dependencies=_LOGIN)
app.include_router(incidents.router, dependencies=_LOGIN)
app.include_router(development.router, dependencies=[Depends(require_admin)])   # 개발 체크리스트는 관리자만
app.include_router(reports.router, dependencies=_LOGIN)
app.include_router(gcal.router, dependencies=_LOGIN)
app.include_router(entries.router, dependencies=_LOGIN)
app.include_router(lab.router, dependencies=_LOGIN)
app.include_router(testvm.router, dependencies=_LOGIN)   # 테스트 VM 자동 생성 (사내 테스트서버 탭, 설정은 관리자)
app.include_router(leaves.router, dependencies=_LOGIN)
app.include_router(carlog.router, dependencies=_LOGIN)
app.include_router(eos.router, dependencies=_LOGIN)        # 엔지니어 공용 데이터 (/api/eos)
app.include_router(licenses.router, dependencies=_LOGIN)   # 엔지니어 공용 데이터 (/api/licenses)
app.include_router(inventory.router, dependencies=_LOGIN)  # 재고 관리 — 팀 공용 (/api/inventory, 고치기는 재고 담당·관리자)
app.include_router(vulns.router, dependencies=_LOGIN)      # 보안 권고 (공용 목록 + 엔지니어별 확인 상태)
app.include_router(issuedocs.router, dependencies=_LOGIN)  # 이슈 문서 (점검·기술지원·장애 입력에 붙인 작업 이슈 정리 파일)
app.include_router(carrepair.router, dependencies=_LOGIN)
app.include_router(nightwork.router, dependencies=_LOGIN)   # 야간·휴일 지원 보고서 (결재 문서 탭, entries.night)
app.include_router(expenses.router, dependencies=_LOGIN)
app.include_router(notify.router, dependencies=_LOGIN)
app.include_router(team.router, dependencies=[Depends(require_lead)])   # 팀 주간보고서 (/api/team, 팀장만)
# 원격 접속(WebSocket)은 require_login 을 쓸 수 없어 라우터 안에서 세션 쿠키를 직접 확인한다
app.include_router(remote.router)

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=False)
