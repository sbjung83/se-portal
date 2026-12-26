"""화면 자동 점검 — 모든 메뉴 화면과 주요 창을 실제 브라우저(Chromium)로 열어 오류가 없는지 본다.

잡는 것: 화면 스크립트 오류(pageerror), 브라우저 콘솔 오류, 서버 5xx·예상 밖 4xx 응답,
         화면이 비어 있음(메뉴를 눌렀는데 그 화면이 안 켜짐).
운영 데이터를 건드리지 않도록 git 이 아는 파일만 임시 폴더로 복사해 그 안에서 서버를 띄운다
(빈 DB·새 키, 주기 작업 끔 SE_PORTAL_NO_BG=1). 샘플 데이터는 API 로 넣는다.

실행 (pytest 기본 검사와 따로 — 커밋 전 hook 에는 들어가지 않음):
    pip install -r requirements-ui.txt && python -m playwright install chromium
    python -m pytest -q tests_ui
"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import date, timedelta

import pytest

pw = pytest.importorskip("playwright.sync_api")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TODAY = date.today()


# ── 서버 (임시 폴더 사본) ───────────────────────────────
def _copy_repo(dst):
    out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=ROOT,
                         capture_output=True, check=True).stdout.decode()
    for rel in filter(None, out.split("\0")):
        if rel.startswith(("data/", "uploads/")) and rel != "data/portal-development.json":
            continue
        src = os.path.join(ROOT, rel)
        if not os.path.isfile(src):
            continue
        os.makedirs(os.path.dirname(os.path.join(dst, rel)), exist_ok=True)
        shutil.copy2(src, os.path.join(dst, rel))
    assert not os.path.exists(os.path.join(dst, "data", "portal.db"))      # 안전장치: 운영 DB 가 따라오면 안 됨


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Api:
    def __init__(self, base):
        self.base, self.cookie = base, ""

    def call(self, method, path, body=None):
        req = urllib.request.Request(self.base + path, method=method,
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Cookie": self.cookie})
        try:
            r = urllib.request.urlopen(req, timeout=20)
        except urllib.error.HTTPError as e:
            raise AssertionError(f"샘플 데이터 {method} {path} → {e.code}: {e.read().decode()[:500]}") from None
        with r:
            ck = r.headers.get("set-cookie") or ""
            if ck.startswith("session_id="):
                self.cookie = ck.split(";")[0]
            txt = r.read().decode()
            return json.loads(txt) if txt.strip().startswith(("{", "[")) else txt


@pytest.fixture(scope="module")
def server():
    tmp = tempfile.mkdtemp(prefix="se-portal-ui-")
    _copy_repo(tmp)
    port = _free_port()
    env = dict(os.environ, SE_PORTAL_NO_BG="1", SE_PORTAL_NO_PDF="1", PYTHONDONTWRITEBYTECODE="1")   # NO_PDF: 워드 → PDF 변환 끔(CI 와 같게)
    log = open(os.path.join(tmp, "server.log"), "w")
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(port)],
                            cwd=tmp, env=env, stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            urllib.request.urlopen(base + "/", timeout=2)
            break
        except Exception:
            if proc.poll() is not None:
                break
            time.sleep(0.5)
    else:
        pass
    if proc.poll() is not None:
        log.close()
        pytest.fail("서버가 뜨지 않았습니다:\n" + open(os.path.join(tmp, "server.log")).read()[-3000:])
    try:
        yield base, _seed(base)
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
        if os.environ.get("UI_FAIL_DIR"):                      # CI: 실패했을 때 올릴 결과물에 서버 로그도 (tests_ui/conftest.py)
            os.makedirs(os.environ["UI_FAIL_DIR"], exist_ok=True)
            shutil.copy(os.path.join(tmp, "server.log"), os.path.join(os.environ["UI_FAIL_DIR"], "server.log"))
        if os.environ.get("UI_KEEP_LOG"):
            print(open(os.path.join(tmp, "server.log")).read()[-5000:])
        shutil.rmtree(tmp, ignore_errors=True)


def _seed(base):
    """첫 가입자 = 관리자. 팀장으로도 지정해 숨은 메뉴까지 연다. 화면마다 줄이 나오게 샘플을 조금 넣는다."""
    a = Api(base)
    a.call("POST", "/api/auth/register", {"username": "uitest", "password": "uitest-pass-1", "engineer_name": "테스터",
                                         "dept": "기술지원팀", "position": "대리", "email": "ui@example.com"})
    me = a.call("POST", "/api/auth/login", {"username": "uitest", "password": "uitest-pass-1"})
    uid = next(u["id"] for u in a.call("GET", "/api/auth/users") if u["username"] == "uitest")
    a.call("POST", f"/api/auth/users/{uid}/lead", {"on": True})
    eng = me["engineer_id"]
    E = f"/api/engineers/{eng}"
    site = a.call("POST", f"{E}/sites", {"name": "가나병원", "location": "서울", "manager": "홍길동"})
    sid = site["id"]
    dev = a.call("POST", f"{E}/sites/{sid}/devices", {"name": "DB01", "dev_type": "서버", "model": "PowerEdge R650",
                                                      "serial_no": "SN-UI-1", "os": "Rocky Linux 9.4",
                                                      "warranty": (TODAY + timedelta(days=40)).isoformat()})
    d = TODAY.isoformat()
    chk = a.call("POST", f"{E}/entries", {"types": ["점검", "장애처리"], "title": "정기점검", "day": d, "site_id": sid,
                                          "sched_type": "월간", "symptom": "디스크 경고", "inc_severity": "보통",
                                          "inc_parts": [{"name": "HDD", "part_no": "PN-1", "qty": 1}],
                                          "device_ids": [dev["id"]]})
    a.call("POST", f"{E}/entries", {"types": ["기술지원"], "title": "펌웨어 업데이트",
                                    "day": (TODAY + timedelta(days=1)).isoformat(), "site_id": sid})
    a.call("POST", f"{E}/issues", {"site_id": sid, "title": "백업 실패 확인", "severity": "높음"})
    a.call("POST", f"{E}/site-checklist", {"site_id": sid, "text": "로그 확인", "category": "월간"})
    pj = a.call("POST", f"{E}/projects", {"name": "스토리지 증설", "customer": "가나병원", "start_date": d,
                                          "end_date": (TODAY + timedelta(days=30)).isoformat()})
    a.call("POST", f"{E}/technotes", {"title": "RAID 교체 절차", "body": "# 절차\n1. 확인"})
    return {"eng": eng, "site": sid, "entry": chk["id"], "project": pj["id"], "cookie": a.cookie}


# ── 브라우저 ─────────────────────────────────────────
# 무시해도 되는 소리: 바깥 CDN·favicon 처럼 포털 코드와 관계없는 것
_IGNORE = ("favicon", "net::ERR_", "Failed to load resource: net::")


@pytest.fixture(scope="module")
def page(server):
    base, info = server
    with pw.sync_playwright() as p:
        br = p.chromium.launch()
        ctx = br.new_context(viewport={"width": 1600, "height": 1000}, locale="ko-KR")
        name, val = info["cookie"].split("=", 1)
        ctx.add_cookies([{"name": name, "value": val, "url": base}])
        pg = ctx.new_page()
        pg.problems = []

        def on_console(m):
            if m.type == "error" and not any(x in m.text for x in _IGNORE):
                pg.problems.append(f"콘솔 오류: {m.text}")

        def on_response(r):
            if "/api/" in r.url and r.status >= 400:
                pg.problems.append(f"API {r.status}: {r.request.method} {r.url.replace(base, '')}")

        pg.on("pageerror", lambda e: pg.problems.append(f"스크립트 오류: {e}"))
        pg.on("console", on_console)
        pg.on("response", on_response)
        pg.goto(base + "/")
        pg.wait_for_function("typeof ENG_ID !== 'undefined' && !!ENG_ID", timeout=20000)
        pg.wait_for_load_state("networkidle")
        pg.info = info
        yield pg
        br.close()


def _settle(pg):
    pg.wait_for_load_state("networkidle")
    pg.wait_for_timeout(300)


def _check(pg, what):
    probs, pg.problems = pg.problems, []
    assert not probs, f"{what}:\n  " + "\n  ".join(probs)


def _pages(pg):
    return pg.eval_on_selector_all(".nav-item[data-page]", "els => els.map(e => e.dataset.page)")


def test_login_shows_dashboard(page):
    assert page.is_visible("#page-dashboard.active")
    _check(page, "첫 화면")


def test_every_menu(page):
    names = _pages(page)
    assert len(names) >= 15, names
    bad = []
    for name in names:
        page.evaluate("p => _navTo(p)", name)
        _settle(page)
        if not page.is_visible(f"#page-{name}.active"):
            page.problems.append(f"화면이 켜지지 않음: #page-{name}")
        probs, page.problems = page.problems, []
        bad += [f"[{name}] {x}" for x in probs]
    assert not bad, "\n".join(bad)


def test_mobile_nav_toggle(page):
    """휴대폰 폭: 사이드바는 접혀 있고 ☰ 로 열며, 메뉴를 고르면 닫힌다. 넓은 화면에선 ☰ 가 없다."""
    page.set_viewport_size({"width": 390, "height": 844})
    try:
        page.evaluate("p => _navTo(p)", "dashboard")
        _settle(page)
        assert page.is_visible(".nav-toggle")
        # 폭을 줄이면 사이드바가 0.2초 동안 접힘(transition) — 끝날 때까지 기다려서 잰다 (바로 재면 0.9px 남아 가끔 실패)
        page.wait_for_function("document.querySelector('.sidebar').getBoundingClientRect().right <= 0", timeout=3000)
        page.click(".nav-toggle")
        page.wait_for_function("document.querySelector('.sidebar').getBoundingClientRect().left === 0", timeout=3000)
        page.click(".nav-item[data-page=sites]")
        _settle(page)
        assert page.is_visible("#page-sites.active")
        assert not page.evaluate("document.body.classList.contains('nav-open')")
    finally:
        page.set_viewport_size({"width": 1600, "height": 1000})
    assert not page.is_visible(".nav-toggle")
    _check(page, "휴대폰 메뉴")


@pytest.mark.parametrize("tab", ["overview", "devices", "contracts", "racks", "access", "checks", "reports", "notes"])
def test_site_detail_tabs(page, tab):
    page.evaluate("([s, t]) => openSiteDetail(s, t)", [page.info["site"], tab])
    _settle(page)
    assert page.is_visible("#modal-site-detail")
    page.evaluate("() => closeModal('modal-site-detail')")
    _check(page, f"사이트 상세 '{tab}' 탭")


@pytest.mark.parametrize("tab", ["overview", "tasks", "devices", "logs", "files"])
def test_project_detail_tabs(page, tab):
    page.evaluate("([p, t]) => openProjectDetail(p, t)", [page.info["project"], tab])
    _settle(page)
    page.evaluate("() => document.querySelectorAll('.overlay.open').forEach(o => closeModal(o.id))")
    _check(page, f"프로젝트 상세 '{tab}' 탭")


def test_project_files_not_shown_before_loaded(page):
    """제출자료 목록을 받기 전에는 '0건 · 미제출'을 그리지 않는다 (예전에는 빈 배열로 먼저 그려 잠깐 미제출로 보였음)."""
    page.route("**/files", lambda r: (page.wait_for_timeout(1500), r.continue_())[1] if r.request.method == "GET" else r.continue_())
    try:
        page.evaluate("p => openProjectDetail(p, 'files')", page.info["project"])
        page.wait_for_timeout(300)                                          # 목록 응답은 아직 안 옴
        assert page.text_content("#pj-docbar") == ""
        assert "불러오는 중" in page.text_content("#pj-file-list")
        page.wait_for_function("() => $('pj-docbar').textContent.startsWith('제출자료')", timeout=10000)
    finally:
        page.unroute("**/files")
    page.evaluate("() => document.querySelectorAll('.overlay.open').forEach(o => closeModal(o.id))")
    _settle(page)
    _check(page, "제출자료 불러오기 전")


def test_entry_window(page):
    page.evaluate("() => openEntry()")                                    # 새로 입력
    _settle(page)
    assert page.is_visible("#modal-add-workplan")
    page.evaluate("() => closeModal('modal-add-workplan')")
    page.evaluate("id => openEntry(id, null, 'report')", page.info["entry"])  # 점검 + 장애 보고서
    _settle(page)
    assert page.is_visible("#modal-add-workplan")
    assert page.input_value("#wp-title") == "정기점검"
    page.evaluate("() => closeModal('modal-add-workplan')")
    _check(page, "공통 입력 창")


def test_technote_windows(page):
    page.evaluate("p => _navTo(p)", "technotes")
    _settle(page)
    nid = page.evaluate("() => (_allTechNotes[0] || {}).id")
    assert nid
    page.evaluate("id => openViewTechNote(id)", nid)                          # 보기 창 → 고정 → 수정 창
    _settle(page)
    assert page.is_visible("#modal-view-technote")
    page.evaluate("() => toggleTechNotePin()")
    _settle(page)
    assert page.evaluate("() => _allTechNotes[0].pinned") is True
    page.evaluate("() => editViewedTechNote()")
    _settle(page)
    assert page.is_visible("#modal-add-technote")
    page.evaluate("() => closeModal('modal-add-technote')")
    page.evaluate("id => openEntry(id)", page.info["entry"])                  # 작업 기록 → 노트 초안
    _settle(page)
    page.evaluate("() => noteFromEntry()")
    _settle(page)
    assert page.is_visible("#modal-add-technote")
    assert page.input_value("#tn-entry-id") == page.info["entry"]
    page.evaluate("() => document.querySelectorAll('.overlay.open').forEach(o => closeModal(o.id))")
    _check(page, "기술 노트 창")


def test_technote_files(page):
    """기술 노트 첨부: 새 노트는 저장하면 올림 → 목록 '첨부 n' → 보기 창에서 더 올리기·보기·바꾸기·삭제, 수정 창에서 올려도 쓰던 본문 유지."""
    f = lambda name, text: [{"name": name, "mimeType": "text/plain", "buffer": text.encode()}]
    page.evaluate("p => _navTo(p)", "technotes"); _settle(page)
    page.evaluate("() => openAddTechNote()")
    page.fill("#tn-title", "첨부 시험"); page.fill("#tn-body", "본문")
    page.set_input_files("#tn-files-file", files=f("setup.sh", "echo ok") + f("뺄것.txt", "x"))
    assert page.locator("#tn-files-list tbody tr").count() == 2 and "저장하면 올림" in page.inner_text("#tn-files-list")
    page.evaluate("() => tnFileDrop(1)")
    page.evaluate("() => saveTechNote()"); _settle(page)
    nid = page.evaluate("() => _allTechNotes.find(n => n.title === '첨부 시험').id")
    assert "첨부 1" in page.inner_text("#technote-list")
    page.evaluate("id => openViewTechNote(id)", nid)
    page.set_input_files("#view-tn-files-file", files=f("구성 메모.txt", "HV01"))
    page.wait_for_function("() => document.querySelectorAll('#view-tn-files-list tbody tr').length === 2")
    page.click("#view-tn-files-list td >> text=setup.sh"); _settle(page)
    assert "echo ok" in page.inner_text("#idoc-body") and not page.is_visible("#idoc-follow")
    page.evaluate("() => closeModal('modal-issue-doc')")
    page.evaluate("() => { window.confirm = () => true; }")
    page.evaluate("() => idocSwap(_allTechNotes.find(n => n.title === '첨부 시험').files.find(x => x.filename === 'setup.sh').id)")
    page.set_input_files("#idoc-swap-file", files=f("setup_v2.sh", "echo v2"))
    page.wait_for_selector("#view-tn-files-list td >> text=setup_v2.sh")
    page.evaluate("() => editViewedTechNote()")
    page.fill("#tn-body", "쓰던 본문")
    page.set_input_files("#tn-files-file", files=f("셋째.log", "log"))
    page.wait_for_function("() => document.querySelectorAll('#tn-files-list tbody tr').length === 3")
    assert page.input_value("#tn-body") == "쓰던 본문"
    page.click("#tn-files-list tr:has-text('셋째.log') .icon-btn.del")
    page.wait_for_function("() => document.querySelectorAll('#tn-files-list tbody tr').length === 2")
    if os.environ.get("TN_SHOT"):
        page.screenshot(path=os.environ["TN_SHOT"] + "-edit.png")
    page.evaluate("() => closeModal('modal-add-technote')")
    if os.environ.get("TN_SHOT"):
        page.screenshot(path=os.environ["TN_SHOT"] + "-list.png")
        page.evaluate("id => openViewTechNote(id)", nid); _settle(page)
        page.screenshot(path=os.environ["TN_SHOT"] + "-view.png")
        page.evaluate("() => closeModal('modal-view-technote')")
    page.evaluate("id => deleteTechNote(id)", nid); _settle(page)
    assert page.evaluate("id => !_allTechNotes.some(n => n.id === id)", nid)
    _check(page, "기술 노트 첨부")


def test_markdown_render_is_sanitized(page):
    """마크다운 본문(_tnRender — 기술 노트·프로젝트 설명·라이선스 설명·포털 기획서)은 남길 것 목록으로 거른다.
    예전 '지울 것 목록'을 빠져나가던 것: svg 링크(누르면 스크립트), <base>(이후 API 요청이 다른 서버로), 'java<탭>script:' 링크."""
    base0 = page.evaluate("() => document.baseURI")
    r = page.evaluate("""() => {
      window.__hit = 0;
      const d = document.createElement('div'); document.body.appendChild(d);
      _tnRender(d, [
        '<svg width="50" height="20"><a xlink:href="javascript:window.__hit=1"><rect width="50" height="20"/></a></svg>',
        '<base href="https://example.invalid/">', '<meta http-equiv="refresh" content="0;url=https://example.invalid/">',
        '<a id="t1" href="java&#9;script:window.__hit=2">탭</a> <a id="t2" href="https://example.com/a">정상</a>', '', '[상대](/x#y)', '',
        '<button formaction="javascript:1">b</button> <img src="data:," onerror="window.__hit=3"> <vmid>101</vmid>',
        '', '<details><summary>접기</summary>안쪽</details>', '', '- [x] 끝난 일', '', '```xml', '<base href="/">', '```',
      ].join('\\n'));
      const html = d.innerHTML; d.remove();
      return {html, hit: window.__hit};
    }""")
    html = r["html"]
    assert page.evaluate("() => document.baseURI") == base0 and r["hit"] == 0
    for bad in ("<svg", "<base", "<meta", "<button", "javascript", "onerror", "xlink"):
        assert bad not in html, bad
    assert 'href="https://example.com/a"' in html and 'href="/x#y"' in html and '<a id="t1"' not in html
    assert "101" in html and "<vmid" not in html                          # 모르는 태그는 글자만
    assert "<details><summary>접기</summary>" in html and 'type="checkbox"' in html
    code = page.evaluate("h => { const d = document.createElement('div'); d.innerHTML = h; return d.querySelector('pre').textContent; }", html)
    assert '<base href="/">' in code                                     # 코드 상자 안 글은 그대로 보임


def test_device_history(page):
    page.evaluate("s => openSiteDetail(s, 'devices')", page.info["site"])
    _settle(page)
    dev = page.evaluate("() => (_siteDevs || []).map(d => d.id)[0]")
    if dev:
        page.evaluate("([d, s]) => openDeviceHistory(d, s)", [dev, page.info["site"]])
        _settle(page)
    page.evaluate("() => document.querySelectorAll('.overlay.open').forEach(o => closeModal(o.id))")
    _check(page, "장비 이력 창")


def test_inventory_windows(page):
    """재고 관리: 위치 추가 → 품목 추가(보기 창이 열림) → 입고 → 출고(내 사이트·장비·작업) → 이력 탭·위치 탭 → 장비 이력에 출고 줄."""
    page.evaluate("p => _navTo(p)", "inventory")
    _settle(page)
    assert page.is_visible("#page-inventory.active") and "등록한 품목이 없습니다" in page.inner_text("#inv-list")
    page.evaluate("() => invTab('locs')"); _settle(page)
    page.click("#inv-head .btn-primary"); page.fill("#ivl-name", "본사 창고"); page.click("#modal-inv-loc .btn-primary"); _settle(page)
    page.evaluate("() => invTab('items')"); _settle(page)
    page.click("#inv-head .btn-primary")
    page.select_option("#ivi-kind", "부품"); page.fill("#ivi-vendor", "Dell"); page.fill("#ivi-model", "1.2TB SAS HDD")
    page.fill("#ivi-min", "2"); page.select_option("#ivi-loc", label="본사 창고")
    page.click("#modal-inv-item .btn-primary"); _settle(page)
    assert page.is_visible("#modal-inv-view") and "1.2TB SAS HDD" in page.inner_text("#ivv-title")
    # 만든 직후(재고 0): 입고가 기본 버튼, 출고는 눌리고 이유를 알려 줌 (예전에는 회색으로 꺼져 고장처럼 보였음)
    assert "btn-primary" in page.get_attribute("#ivv-acts button:has-text('입고')", "class")
    page.click("#ivv-acts button:has-text('출고')")
    page.wait_for_selector("#toast.show", timeout=3000)
    assert "먼저 [입고]" in page.inner_text("#toast")
    assert not page.is_visible("#modal-inv-move")
    page.click("#ivv-acts button:has-text('입고')"); page.fill("#ivm-qty", "3"); page.click("#ivm-save"); _settle(page)
    assert "3" in page.inner_text("#ivv-info")
    page.click("#ivv-acts button:has-text('출고')"); _settle(page)
    page.fill("#ivm-qty", "2"); page.select_option("#ivm-site", page.info["site"]); _settle(page)
    page.select_option("#ivm-dev", index=1); page.select_option("#ivm-entry", index=1)
    page.click("#ivm-save"); _settle(page)
    d = page.evaluate("() => _apiSend('GET', '/api/inventory')")
    it = d["items"][0]
    assert it["stock"] == 1 and it["low"] and d["locations"][0]["count"] == 1
    assert "출고" in page.inner_text("#ivv-body") and "가나병원" in page.inner_text("#ivv-body")
    page.evaluate("() => closeModal('modal-inv-view')")
    assert "부족" in page.inner_text("#inv-list")
    page.evaluate("() => invTab('moves')"); _settle(page)
    assert "가나병원" in page.inner_text("#inv-list") and "입고" in page.inner_text("#inv-list")
    page.evaluate("() => invTab('locs')"); _settle(page)
    assert "본사 창고" in page.inner_text("#inv-list")
    _check(page, "재고 관리")
    # 장비 이력: 출고한 부품이 보이고 누르면 재고 품목 보기
    page.evaluate("s => openSiteDetail(s, 'devices')", page.info["site"]); _settle(page)
    dev = page.evaluate("() => (_siteDevs || []).map(d => d.id)[0]")
    page.evaluate("([d, s]) => openDeviceHistory(d, s)", [dev, page.info["site"]]); _settle(page)
    assert "재고 출고" in page.inner_text("#dh-list")
    page.click("#dh-list tr:has-text('재고 출고')"); _settle(page)
    assert page.is_visible("#modal-inv-view")
    page.evaluate("() => document.querySelectorAll('.overlay.open').forEach(o => closeModal(o.id))")
    _check(page, "장비 이력 → 재고")


def test_device_save_failure_keeps_window(page):
    """장비 수정이 서버에서 거절되면(예: 다른 탭에서 지운 장비) 창을 닫지 않고 서버 안내를 띄운다 — '장비 수정됨'이 뜨면 안 됨."""
    page.evaluate("s => openSiteDetail(s, 'devices')", page.info["site"])
    _settle(page)
    dev = page.evaluate("() => _siteDevs[0].id")
    page.evaluate("d => openEditDevice(d)", dev)
    page.fill("#ed-memo", "바꾼 메모")
    page.route("**/devices/" + dev, lambda r: r.fulfill(status=404, content_type="application/json",
                                                        body='{"detail":"장비를 찾을 수 없습니다"}')
               if r.request.method == "PATCH" else r.continue_())
    try:
        page.click("#modal-edit-device .btn-primary")
        page.wait_for_function("() => $('toast').classList.contains('show')")
        assert page.evaluate("() => $('modal-edit-device').classList.contains('open')")   # 창이 남고 입력한 내용도 그대로
        assert page.input_value("#ed-memo") == "바꾼 메모"
        assert page.text_content("#toast") == "장비를 찾을 수 없습니다"
    finally:
        page.unroute("**/devices/" + dev)
    page.problems = [p for p in page.problems if not ((p.startswith("API 404: PATCH") and p.endswith(dev))   # 일부러 만든 404
                                                      or p.endswith("status of 404 (Not Found)"))]
    page.evaluate("() => { closeModal('modal-edit-device'); closeModal('modal-site-detail'); }")
    _settle(page)
    _check(page, "장비 수정 실패")


def test_api_write_throws_on_error(page):
    """api.post/patch/del 은 서버가 거절하면 detail 로 오류를 던진다 (01-core _apiWrite) — 이슈 저장 등 모든 쓰기의 바탕."""
    got = page.evaluate("""async () => {
      const out = [];
      for(const f of [() => api.post(`/api/engineers/${ENG_ID}/issues`, {}),          // 필수 칸 없음 → 422
                      () => api.patch(`/api/engineers/${ENG_ID}/issues/없는-이슈`, {status: '완료'}),
                      () => api.del(`/api/engineers/${ENG_ID}/issues/없는-이슈`)]){
        try { await f(); out.push('통과'); } catch(e){ out.push('오류: ' + e.message); }
      }
      return out; }""")
    # 일부러 낸 4xx 기록은 결과와 관계없이 먼저 치운다 (다음 시험으로 넘어가지 않게)
    page.problems = [p for p in page.problems if "/issues" not in p and "status of 4" not in p]
    assert got[0] == "오류: 서버 오류 (HTTP 422)" and got[1:] == ["오류: Not Found"] * 2, got
    _check(page, "api 쓰기 오류")


def test_service_history_year_tab(page):
    """서비스 지원 이력: 연간 탭 = 그 해 전체 목록·검색, 투입 횟수 표 달 이름 = 월간 탭으로."""
    page.evaluate("p => _navTo(p)", "service-history")
    _settle(page)
    assert "월 사이트별 투입 횟수" in page.inner_text("#svh-site-stats")      # 월간 = 그 달 표
    page.click("#svh-period [data-svp=year]")
    _settle(page)
    assert page.locator("#svh-site-stats th.sv-m").count() == 12            # 연간 = 12달 표
    assert page.inner_text("#svh-list-title").endswith("전체 이력") and "월" not in page.inner_text("#svh-label")
    page.fill("#svh-q", "점검")
    _settle(page)
    assert "검색 결과" in page.inner_text("#svh-list-title")
    page.fill("#svh-q", "")
    page.evaluate("() => svhGoMonth(new Date().getFullYear(), new Date().getMonth() + 1)")
    _settle(page)
    assert page.evaluate("() => _svhPer") == "month"
    _check(page, "서비스 지원 이력 연간 탭")


def test_team_history(page):
    """팀 관리 > 팀 지원이력: 엔지니어 체크·팀 전체 체크, 줄을 누르면 내용 보기, 연간 표에서 달로."""
    page.evaluate("p => _navTo(p)", "team-history")
    _settle(page)
    assert page.is_visible(".nav-group[data-lead]") and page.is_checked("#th-all")
    assert "팀 전체" in page.inner_text("#th-list-title") and "정기점검" in page.inner_text("#th-list")
    page.uncheck("#th-all")
    assert "체크한 엔지니어가 없습니다" in page.inner_text("#th-list")
    page.check("#th-engs tbody input >> nth=0")
    page.click("#th-tabs [data-tht=incident]")
    page.click("#th-list tbody tr >> nth=0")
    assert page.is_visible("#modal-team-entry") and "디스크 경고" in page.inner_text("#th-view-body")
    page.evaluate("() => closeModal('modal-team-entry')")
    page.click("#th-tabs [data-tht=all]")
    page.click("#th-period [data-thp=year]")
    assert page.locator("#th-site-stats th.sv-m").count() == 12
    page.click("#th-site-stats th.sv-m >> nth=0")
    _settle(page)
    assert page.evaluate("() => _thPer + _thYM.slice(4)") == "month-01"
    page.click("#th-today")
    _settle(page)
    _check(page, "팀 지원이력")


def test_team_history_companion(page, server):
    """팀 지원이력: 동행은 팀 이력에 한 줄·합계 1건, 엔지니어별로는 각자 1건 (각자 등록 / 한 사람만 등록하고 작업자에 둘 다)."""
    base, info = server
    a, b = Api(base), Api(base)
    a.cookie = info["cookie"]
    b.call("POST", "/api/auth/register", {"username": "uimate", "password": "uimate-pass-1", "engineer_name": "김동행",
                                         "dept": "기술지원팀", "position": "과장", "email": "mate@example.com"})
    a.call("POST", f"/api/auth/users/{next(u['id'] for u in a.call('GET', '/api/auth/users') if u['username'] == 'uimate')}/approve")
    mate = b.call("POST", "/api/auth/login", {"username": "uimate", "password": "uimate-pass-1"})["engineer_id"]
    def add(api, eng, title, site, day, worker, types=("기술지원",), end=""):
        api.call("POST", f"/api/engineers/{eng}/entries", {"types": list(types), "title": title, "day": f"2024-03-{day}", "site_name": site,
                                                           "worker": worker, "status": "완료", "memo": title + " 메모", "percall": "점검" in types, "end_date": end})
    add(a, info["eng"], "메모리 증설", "동행 병원", "05", "테스터")                          # 각자 등록, 제목·띄어쓰기가 다름
    add(b, mate, "메모리 증설 지원", "동행병원", "05", "테스터, 김동행")
    add(a, info["eng"], "디스크 교체", "동행 병원", "06", "테스터, 김동행")                  # 한 사람만 등록
    add(b, mate, "혼자 작업", "동행 병원", "07", "김동행")
    add(b, mate, "정기점검 동행", "동행 병원", "08", "테스터, 김동행", ("점검", "기술지원"))       # 상대만 등록 → 두 사람 모두 점검 1·기술지원 1
    add(a, info["eng"], "다른 고객사", "다른 병원", "07", "테스터")                          # 같은 날 다른 고객사 = 따로
    page.evaluate("() => { _thYM = '2024-03'; _navTo('team-history'); }")
    _settle(page)
    def counts():
        return {k: page.inner_text(f"#th-engs tbody tr:has-text('{k}') td >> nth=7") for k in ("테스터", "김동행")}
    assert page.locator("#th-list tbody tr").count() == 5
    assert "5건" in page.inner_text("#th-summary .total") and counts() == {"테스터": "4", "김동행": "4"}
    assert "테스터, 김동행" in page.inner_text("#th-list tbody tr:has-text('메모리 증설')")
    # 투입 그래프: 막대 숫자 = 표의 건수(동행은 각자 1건), 날짜 칸은 여러 날 일정이면 날마다, 달을 넘은 날은 다음 달 칸에
    page.click("#th-panes [data-thv=graph]")
    assert page.is_visible("#th-graph") and not page.is_visible("#th-list")
    bars = lambda who: page.locator(f"#th-graph .th-card:has-text('{who}') .th-donut-c b, #th-graph .th-card:has-text('{who}') .th-leg .n").all_inner_texts()
    assert bars("테스터") == bars("김동행") == ["4", "1", "4", "0", "0"]        # 작업 / 점검·기술지원·장애처리 / 미완료
    total = lambda: page.inner_text("#th-graph .th-total")
    assert "팀 전체" in total() and "5건" in total()          # 큰 원 = 위 합계와 같음(동행은 1건)
    heat = lambda who: page.locator(f"#th-when tbody tr:has-text('{who}') .th-heat span").all_inner_texts()
    assert [i + 1 for i, v in enumerate(heat("김동행")) if v] == [5, 6, 7, 8] and len(heat("김동행")) == 31
    add(b, mate, "이틀 작업", "연속 병원", "30", "김동행", end="2024-04-01")
    page.evaluate("() => renderTeamHistory()"); _settle(page)
    assert bars("김동행")[0] == "5" and [i + 1 for i, v in enumerate(heat("김동행")) if v] == [5, 6, 7, 8, 30, 31]
    page.evaluate("() => thMove(1)"); _settle(page)
    assert "투입한 기록이 없습니다" in page.inner_text("#th-graph") and heat("김동행")[0] == "1"
    page.evaluate("() => { thMove(-1); thPeriod('year'); }"); _settle(page)
    assert [i + 1 for i, v in enumerate(heat("김동행")) if v] == [3] and heat("김동행")[2] == "5"
    page.click("#th-when tbody tr:has-text('김동행') .th-heat span[title]")          # 달 칸 → 그 달 월간
    assert page.evaluate("() => _thPer + _thYM") == "month2024-03"
    page.click("#th-graph .th-card:has-text('김동행')")                          # 그림 → 그 사람만, 나머지는 흐리게
    assert page.locator("#th-graph .th-card.dim").count() == 1 and "김동행" in total() and "5건" in total()
    page.evaluate("() => thCheckAll(true)")
    page.route("**/api/team/history?year=2023", lambda r: r.fulfill(status=500, content_type="application/json", body='{"detail":"시험 오류"}'))
    page.evaluate("() => { _thYM = '2023-05'; return renderTeamHistory(); }")            # 실패하면 고른 달 제목 + 오류
    assert "2023년 5월" in page.inner_text("#th-graph-title") and "2023년 5월" in page.inner_text("#th-label") and "시험 오류" in page.inner_text("#th-graph")
    page.unroute("**/api/team/history?year=2023"); page.problems[:] = [p for p in page.problems if "500" not in p]
    page.evaluate("() => { _thYM = '2024-03'; }")
    page.click("#th-panes [data-thv=list]")
    b.call("DELETE", f"/api/engineers/{mate}/workplans/" + next(w["id"] for w in b.call("GET", f"/api/engineers/{mate}/workplans") if w["title"] == "이틀 작업"))
    page.evaluate("() => renderTeamHistory()"); _settle(page)
    page.click("#th-list tbody tr:has-text('메모리 증설')")
    view = page.inner_text("#th-view-body")
    assert "메모리 증설 메모" in view and "메모리 증설 지원 메모" in view
    page.evaluate("() => closeModal('modal-team-entry')")
    page.click("#th-engs tbody tr:has-text('김동행') .wr-site")
    assert page.locator("#th-list tbody tr").count() == 4 and "디스크 교체" in page.inner_text("#th-list")
    assert "다른 고객사" not in page.inner_text("#th-list") and "4건" in page.inner_text("#th-summary .total")
    page.evaluate("() => { thCheckAll(true); thMove(0); }")
    _settle(page)
    _check(page, "팀 지원이력 동행")
    # 본인 '전체 이력'에도 상대가 등록한 동행 건이 나오고 센다 (줄을 누르면 보기 창), 상대의 혼자 한 일은 안 나옴
    page.evaluate("() => { $('svh-month').value = '2024-03'; _navTo('service-history'); }")
    _settle(page)
    page.wait_for_selector("#svh-list tr:has-text('정기점검 동행')")          # 자료를 다 받아 그릴 때까지
    rows = page.inner_text("#svh-list")
    assert page.locator("#svh-list tbody tr").count() == 4 and "정기점검 동행" in rows and "혼자 작업" not in rows
    nums = page.locator("#svh-summary .wr-sum-i b").all_inner_texts()
    assert nums[0] == "1" and nums[1] == "4" and nums[-1] == "4건", nums
    page.click("#svh-list tbody tr:has-text('정기점검 동행')")
    assert page.is_visible("#modal-team-entry") and "정기점검 동행 메모" in page.inner_text("#th-view-body")
    page.evaluate("() => { closeModal('modal-team-entry'); svhMove(0); }")
    _settle(page)
    _check(page, "전체 이력 동행")


def test_team_print(page):
    """팀 투입 보고서 출력: 새 창 미리보기, 완료 기준 ↔ 미완료 포함, 부록 쪽 나눔, 의견 보관·넘침 경고, 인원이 많아도 잘리지 않음, 인쇄 = A4 가로."""
    page.evaluate("() => { _thYM = '2024-05'; _navTo('team-history'); }"); _settle(page)
    page.click("#th-panes [data-thv=graph]")
    # 20명 · 한 사람만 미완료 1건 · 전월 기록 있음
    page.evaluate("""() => { const E = Array.from({length: 20}, (_, i) => ({id: 'p' + i, name: '사람' + i, position: '', schedules: [], incidents: [], sched_plans: [],
        plans: ['04', '05'].flatMap(m => Array.from({length: m === '05' ? 3 : 1}, (_, k) => ({id: `wp-${i}-${m}-${k}`, work_date: `2024-${m}-0${k + 1}`, site: `<b>곳</b>${i}`, title: '작업 '.repeat(k * 25 + 1),
          support_type: '기술지원', worker: '', status: i === 0 && k === 2 ? '예정' : '완료'})))}));
      _thData = {engineers: E, groups: svcGroup(E)}; _thOff.clear(); _thDraw(); }""")
    with page.expect_popup() as pop:
        page.click("#th-print")
    p = pop.value
    bad = []
    p.on("pageerror", lambda e: bad.append(str(e)))
    p.wait_for_selector("#tp-note")
    p.wait_for_timeout(300)
    assert "59건" in p.inner_text(".kpi .main") and "전월 20건 · +39건" in p.inner_text(".kpi .main") and p.inner_text(".kpi div:last-child b") == "1건"
    assert p.locator(".card").count() == 20 and p.locator(".sheet").count() == 4 and "<b>곳</b>1" in p.inner_text(".sites")      # 1쪽 15명 + 이어서 + 언제 + 어디
    p.check("#tp-open")
    assert "60건" in p.inner_text(".kpi .main")
    p.check("#tp-list")
    assert p.locator(".sheet table.list:not(.sites) tbody tr").count() == 60
    n = p.locator(".sheet").count()
    assert p.inner_text(".sheet:last-child .pg") == f"{n} / {n}"
    cut = "() => [...document.querySelectorAll('main, .split, .cb')].filter(x => x.scrollHeight > x.clientHeight + 1 || x.scrollWidth > x.clientWidth + 1).length"
    assert p.evaluate(cut) == 0
    p.click("#tp-note"); p.keyboard.insert_text("시험 의견")
    p.uncheck("#tp-list")                                                   # 다시 그려도 의견은 남음
    assert p.inner_text("#tp-note") == "시험 의견" and p.inner_text("#tp-warn") == ""
    p.click("#tp-note"); p.keyboard.insert_text("줄\n" * 20)
    assert "넘칩니다" in p.inner_text("#tp-warn")
    pdf = p.pdf(prefer_css_page_size=True, print_background=True)
    assert len(re.findall(rb"/Type\s*/Page\b", pdf)) == p.locator(".sheet").count()        # 빈 쪽이 끼지 않음
    p.close()
    assert not bad, bad
    page.evaluate("() => { Object.keys(localStorage).filter(k => k.startsWith('thRepNote:')).forEach(k => localStorage.removeItem(k)); thPane('list'); thMove(0); }")
    _settle(page)
    _check(page, "팀 투입 보고서 출력")


def test_service_tabs(page):
    """점검·지원·장애: 사이드바는 메뉴 하나, 화면 위 탭으로 네 화면을 오가며 메뉴는 계속 켜져 있음."""
    page.evaluate("p => _navTo(p)", "dashboard")
    _settle(page)
    page.click(".nav-item[data-svc]:not([data-svc-sub])")
    _settle(page)
    assert page.is_visible("#page-schedule-mgmt.active")
    for name, label in (("work-plan", "기술지원"), ("incidents", "장애처리"), ("service-history", "전체 이력"), ("schedule-mgmt", "점검")):
        page.click(f".page.active .svc-tabs .svh-tab:text-is('{label}')")
        _settle(page)
        assert page.is_visible(f"#page-{name}.active"), name
        assert page.url.endswith("#" + name)
        assert page.locator(".nav-item.active").count() >= 1 and page.is_visible(".nav-item.active")
        assert page.inner_text(f"#page-{name} .svc-tabs .svh-tab.active") == label
    page.go_back()
    _settle(page)
    assert page.is_visible("#page-service-history.active")
    _check(page, "점검·지원·장애 탭")


def test_personal_event_windows(page):
    """대시보드 시간표 빈 곳 → 개인 일정 등록 → 시간표 카드 → 개인 일정 기록 창."""
    page.evaluate("p => _navTo(p)", "dashboard")
    _settle(page)
    page.locator("#dash-week .kb-evs").first.click(position={"x": 20, "y": 150})
    assert page.is_visible("#modal-my-event")
    page.fill("#my-ev-title", "화면 점검 개인 테스트")
    page.fill("#my-ev-record", "결과 기록")
    page.evaluate("() => saveMyEvent()")
    _settle(page)
    assert "화면 점검 개인 테스트" in page.inner_text("#dash-week")
    page.evaluate("() => openMyLog()")
    _settle(page)
    assert page.is_visible("#modal-my-log") and "결과 기록" in page.inner_text("#my-log-list")
    page.evaluate("() => closeModal('modal-my-log')")
    _check(page, "개인 일정 창")


def test_night_work_tab(page):
    """입력 창에서 '야간·휴일' 체크 + 지원 시간 → 저장 → 결재 문서 '야간·휴일 지원' 탭에 줄·총 시간 → 빼기."""
    page.evaluate("id => openEntry(id)", page.info["entry"])
    _settle(page)
    assert not page.is_visible("#wp-night-row")
    page.check("#wp-night")
    assert page.is_visible("#wp-night-row")
    page.fill("#wp-night-from", "18:00")
    page.fill("#wp-night-to", "02:30")
    assert "8.5" in page.inner_text("#wp-night-h")
    page.evaluate("() => saveEntry()")
    _settle(page)
    page.evaluate("p => _navTo(p)", "docs")
    _settle(page)
    page.click("#doc-tabs [data-doc=night]")
    _settle(page)
    assert page.is_visible("#doc-pane-night")
    rows = page.inner_text("#nw-list")
    assert "가나병원" in rows and "8.5시간" in rows, rows
    # 팀장에게 제출 → 배지 '제출함' → 팀장 화면 '팀 야간·휴일 지원'에 그 줄 (샘플 계정은 팀장)
    assert "미제출" in page.inner_text("#nw-sub-st")
    page.click("#nw-submit")
    _settle(page)
    assert "제출함" in page.inner_text("#nw-sub-st") and page.inner_text("#nw-submit") == "다시 제출"
    # 비고를 쓰고 0.6초(비고 저장 지연)가 지나기 전에 바로 [다시 제출] → 그 비고까지 사본에 들어가야 함
    page.fill("#nw-remark", "제출 직전 비고")
    page.click("#nw-submit")
    _settle(page)
    assert "제출함" in page.inner_text("#nw-sub-st"), page.inner_text("#nw-sub-st")      # '제출 후 바뀜' 아님
    page.evaluate("p => _navTo(p)", "team-night")
    _settle(page)
    assert "1 / " in page.inner_text("#tnw-summary") and "8.5시간" in page.inner_text("#tnw-rows")
    assert "제출 직전 비고" in page.inner_text("#tnw-engs")
    _check(page, "팀 야간·휴일 지원")
    page.evaluate("p => _navTo(p)", "docs")
    _settle(page)
    page.click("#doc-tabs [data-doc=night]")
    _settle(page)
    page.once("dialog", lambda d: d.accept())
    page.click("#nw-list .icon-btn.del")
    _settle(page)
    assert "체크한 일정이 없습니다" in page.inner_text("#nw-list")
    _check(page, "야간·휴일 지원 탭")


def test_inspection_view(page):
    """지원 계약 창에서 점검 주기 '월간' 저장 → 사이트 관리 '점검 이행' 보기에 그 사이트 줄 → 이번 달 칸을 누르면 점검 입력 창(사이트·유형 채움)."""
    page.evaluate("s => openSiteDetail(s, 'contracts')", page.info["site"])
    _settle(page)
    page.evaluate("() => openContract()")
    page.select_option("#ct-kind", "자체 유지보수")
    page.fill("#ct-end", "2099-12-31")
    page.select_option("#ct-cycle", "월간")
    page.evaluate("() => saveContract()")
    _settle(page)
    assert "월간" in page.inner_text("#contract-table")
    page.evaluate("() => closeModal('modal-site-detail')")
    page.evaluate("p => _navTo(p)", "sites")
    _settle(page)
    page.click("#site-view-tabs [data-v=insp]")
    _settle(page)
    assert page.is_visible("#site-pane-insp") and not page.is_visible("#site-pane-list")
    tbl = page.inner_text("#ins-table")
    assert "가나병원" in tbl and "월간" in tbl, tbl
    page.click("#ins-table td.ins-cur")
    _settle(page)
    assert page.is_visible("#modal-add-workplan")
    assert page.input_value("#wp-sched-type") == "월간"
    assert page.evaluate("() => $('wp-site').value") == page.info["site"]
    page.evaluate("() => closeModal('modal-add-workplan')")
    _check(page, "점검 이행 보기")


def test_check_scan_windows(page):
    """사이트 점검표 탭(NAS 미설정 안내) + 올리기 창 + 점검표 수집 설정 창(공유 폴더 없이 저장만)."""
    page.evaluate("s => openSiteDetail(s, 'checks')", page.info["site"])
    _settle(page)
    assert "NAS" in page.inner_text("#ck-table")
    page.evaluate("() => openCheckUpload()")
    assert page.is_visible("#modal-ck-up")
    page.evaluate("() => closeModal('modal-ck-up')")
    page.evaluate("() => closeModal('modal-site-detail')")
    page.evaluate("() => openScanSettings()")
    _settle(page)
    assert page.is_visible("#modal-scan")
    page.evaluate("() => saveScanSettings(true)")
    _settle(page)
    _check(page, "점검표 탭·수집 설정 창")


def test_vuln_morning_popup(page):
    """아침 보안 권고 팝업: 빈 DB 라 API 는 빈 목록 → 그림만 가짜 자료로 확인, 보안 권고 화면으로 이동."""
    r = page.evaluate("async () => (await _apiSend('GET', `/api/engineers/${ENG_ID}/vulns/pending`)).items.length")
    assert r == 0
    page.evaluate("""() => { _vulPop = {items: [{id: 'vmware:X', source: 'vmware', ext_id: 'VMSA-X', title: '시험 권고', published: '2026-12-01',
        severity: 'critical', exploited: true, sites: [{id: 's', name: '가나병원', devices: ['esx01', 'esx02']}]}]};
        vulPopDraw(); openModal('modal-vuln-pop'); }""")
    assert "확인할 보안 권고 1건" in page.inner_text("#vp-title") and "가나병원" in page.inner_text("#vp-list")
    page.evaluate("() => vulPopGo()")
    _settle(page)
    assert page.locator("#page-vulns.active").count() == 1
    _check(page, "아침 보안 권고 팝업")


def test_testvm_tab_and_windows(page):
    """사내 테스트서버 > 테스트 VM 탭·만들기 창·관리자 설정 창 (Proxmox 연결 없이 빈 상태로)."""
    page.evaluate("p => _navTo(p)", "lab")
    _settle(page)
    page.evaluate("() => labTab('vms')")
    _settle(page)
    assert page.is_visible("#lab-pane-vms") and page.is_visible("#tv-set-btn")
    page.evaluate("() => openTvAdd()")
    _settle(page)
    assert page.is_visible("#modal-tv-add")
    page.select_option("#tv-count", "2")                   # 클러스터 세트: 공유 디스크 칸이 나오고 1줄 미리 들어감
    assert page.is_visible("#tv-shared-row") and page.locator("#tv-shared tr").count() == 1
    page.evaluate("() => tvAddDisk('data')")
    assert "data1" in page.inner_text("#tv-data")
    # [만들기] — 서버가 빈 IP·자원을 확인하는 동안(응답을 붙잡아 둠) '요청 중…' + 취소 막힘, 응답이 오면 창이 닫히고 버튼이 돌아옴
    held = []
    page.route(re.compile(r".*/testvms$"), lambda r: held.append(r) if r.request.method == "POST" else r.continue_())
    page.fill("#tv-name", "busy")
    page.click("#tv-add-save")
    for _ in range(50):
        if held:
            break
        page.wait_for_timeout(100)
    assert held and page.inner_text("#tv-add-save") == "요청 중…" and page.is_disabled("#tv-add-save")
    assert page.is_disabled("#modal-tv-add .form-actions .btn:not(.btn-primary)")
    held[0].fulfill(json={"name": "t-busy-1", "ip": "10.10.10.70", "set": [{"name": "t-busy-1", "ip": "10.10.10.70"}], "wait": ""})
    page.wait_for_selector("#modal-tv-add", state="hidden")
    page.unroute(re.compile(r".*/testvms$"))
    assert page.inner_text("#tv-add-save") == "만들기" and not page.is_disabled("#tv-add-save")
    page.evaluate("() => openTvAdd()")
    _settle(page)
    page.evaluate("() => closeModal('modal-tv-add')")
    page.evaluate("() => openTvSettings()")
    _settle(page)
    assert page.is_visible("#modal-tv-settings") and page.input_value("#tvs-ip-from") == "10.10.10.70"
    page.evaluate("() => closeModal('modal-tv-settings')")
    # 쓰던 세트에 공유 디스크 추가 창 (화면에만 넣은 가짜 세트 VM)
    page.evaluate("""() => { _tvData.vms.push({id: 'fake1', name: 't-pcs-1', group_id: 'g', group_name: 't-pcs', group_idx: 1,
        status: '사용 중', engineer_id: ENG_ID, shared_disks: [10]}); openTvDisk('fake1'); }""")
    _settle(page)
    assert page.is_visible("#modal-tv-disk") and "shared2" in page.inner_text("#tvd-name")
    page.evaluate("() => { closeModal('modal-tv-disk'); _tvData.vms.pop(); }")
    # 접속 계정 바꾸기 창 — 보내는 값(도메인\\계정)과 되돌리기 칸
    page.evaluate("""() => { _tvData.vms.push({id: 'fake2', name: 't-win', status: '사용 중', engineer_id: ENG_ID,
        username: 'Administrator', login: 'Administrator', login_changed: false}); openTvLogin('fake2'); }""")
    _settle(page)
    assert page.is_visible("#modal-tv-login") and not page.is_visible("#tvl-first")
    sent = []
    page.route(re.compile(r".*/testvms/fake2/login$"), lambda r: (sent.append(r.request.post_data_json), r.fulfill(json={})))
    page.fill("#tvl-user", "LAB\\Administrator")
    page.fill("#tvl-pw", "pw1")
    page.click("#modal-tv-login .btn-primary")
    page.wait_for_selector("#modal-tv-login", state="hidden")
    assert sent == [{"username": "LAB\\Administrator", "password": "pw1"}]
    page.unroute(re.compile(r".*/testvms/fake2/login$"))
    _settle(page)
    # AIX VM 탭 (PowerVC) — 설정 전이라 이미지가 없어 화면에만 넣은 가짜 이미지로 만들기 창
    page.evaluate("() => labTab('aix')")
    _settle(page)
    assert page.is_visible("#lab-pane-aix") and page.is_visible("#ax-set-btn") and not page.is_visible("#lab-pane-vms")
    page.evaluate("() => { _tvData.aix.options.images = [{key: 'aix72512', name: 'AIX 7.2', pools: ['DestPool']}]; openAxAdd(); }")
    _settle(page)
    assert page.is_visible("#modal-ax-add") and page.input_value("#ax-pool") == "DestPool"
    page.select_option("#ax-count", "2")                   # 세트: 공유 디스크 칸
    assert page.is_visible("#ax-shared-row") and page.locator("#ax-shared tr").count() == 1
    assert page.locator("#ax-sw input:disabled").count() == 4      # NIM 매체가 없으면 고를 수 없음
    page.evaluate("() => closeModal('modal-ax-add')")
    page.evaluate("() => openAxSettings()")
    _settle(page)
    assert page.is_visible("#modal-ax-settings") and page.locator("#axs-sw tr").count() == 4
    page.evaluate("() => closeModal('modal-ax-settings')")
    page.evaluate("() => labTab('help')")
    _settle(page)
    assert page.is_visible("#lab-pane-help") and not page.is_visible("#lab-pane-vms")
    assert "일" in page.inner_text("#tvh-rules")
    page.evaluate("() => labTab('servers')")
    _check(page, "테스트 VM 탭")


def test_lab_delete_account_row_keeps_conn_account(page):
    """서버 수정 창에서 위 계정 줄을 지워도 접속 대상은 원래 고른 계정 그대로 저장 (전에는 줄 번호로 기억해 다른 계정 — 예 root — 으로 바뀜).
    테스트 VM 설정 창은 다른 관리자가 고른 계정을 '그대로 둠' 한 줄로 보여 빈 값으로 저장되지 않게 한다."""
    s = page.evaluate("""async () => api.post(`/api/engineers/${ENG_ID}/lab`, {name: '계정 시험', accounts: [
        {label: '관리', username: 'admin', password: 'a'}, {label: '일반', username: 'user', password: 'b'},
        {label: '최고', username: 'root', password: 'c'}],
        conns: [{kind: 'SSH', host: '10.10.10.5', account_idx: 1}]})""")
    page.evaluate("p => _navTo(p)", "lab")
    _settle(page)
    page.evaluate("id => openEditLab(id)", s["id"])
    page.click("#lab-accs .lab-acc-row:first-child .icon-btn.del")       # admin 줄 삭제
    page.click("#modal-lab .btn-primary")
    page.wait_for_function("() => !$('modal-lab').classList.contains('open')")
    _settle(page)
    got = page.evaluate("""id => { const s = _labItems.find(x => x.id === id);
        return s.accounts.find(a => a.id === s.conns[0].account_id).username; }""", s["id"])
    assert got == "user", got
    opt = page.evaluate("() => [tvOtherAcc([{id: 'mine'}], 'theirs'), tvOtherAcc([{id: 'mine'}], 'mine'), tvOtherAcc([], '')]")
    assert 'value="theirs"' in opt[0] and "그대로 둠" in opt[0] and opt[1:] == ["", ""]
    page.evaluate("id => api.del(`/api/engineers/${ENG_ID}/lab/${id}`)", s["id"])
    _check(page, "사내 테스트서버 계정 줄 삭제")


def _tiny_docx() -> str:
    """제목·표가 있는 가장 작은 워드 파일 (base64) — 이슈 문서 보기 창 확인용."""
    import base64, io, zipfile
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    R = "http://schemas.openxmlformats.org/package/2006/relationships"
    body = ('<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>OS 업그레이드 이슈</w:t></w:r></w:p>'
            '<w:p><w:r><w:t>재부팅 후 multipath 경로 누락</w:t></w:r></w:p>'
            '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>조치</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>드라이버 재설치</w:t></w:r></w:p></w:tc></w:tr></w:tbl>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                   '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>')
        z.writestr("_rels/.rels", f'<?xml version="1.0"?><Relationships xmlns="{R}"><Relationship Id="rId1" '
                   'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/_rels/document.xml.rels", f'<?xml version="1.0"?><Relationships xmlns="{R}"><Relationship Id="rId1" '
                   'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
        z.writestr("word/styles.xml", f'<w:styles {W}><w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/></w:style></w:styles>')
        z.writestr("word/document.xml", f'<?xml version="1.0"?><w:document {W}><w:body>{body}</w:body></w:document>')
    return base64.b64encode(buf.getvalue()).decode()


def test_issue_docs(page):
    """입력 창 '이슈 문서' 탭 → 올리기 → 보기 창(워드 → HTML) → 작업 이슈 화면·후속 조치."""
    page.evaluate("id => openEntry(id, null, 'docs')", page.info["entry"])
    _settle(page)
    assert page.is_visible("#wp-pane-docs") and page.is_enabled("#wp-docs-up")
    page.evaluate("""b64 => { const bin = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
        return entryDocsUpload([new File([bin], '이슈정리.docx')]); }""", _tiny_docx())
    _settle(page)
    assert "이슈정리.docx" in page.inner_text("#wp-docs-list") and page.inner_text("#wp-docs-cnt").strip() == "1"
    page.click("#wp-docs-list tbody tr")
    _settle(page)
    assert page.is_visible("#modal-issue-doc")
    assert page.locator("#idoc-body h1").inner_text() == "OS 업그레이드 이슈" and "드라이버 재설치" in page.inner_text("#idoc-body table")
    page.click("#idoc-follow .idoc-fu")                     # 후속 조치 남음
    _settle(page)
    assert "후속 조치 남음" in page.inner_text("#idoc-follow")
    page.evaluate("() => document.querySelectorAll('.overlay.open').forEach(o => closeModal(o.id))")
    page.evaluate("p => _navTo(p)", "work-issues")
    _settle(page)
    assert "이슈정리.docx" in page.inner_text("#wi-list") and "후속 조치 남음 1" in page.inner_text("#wi-tabs")
    page.fill("#wi-q", "multipath")
    page.wait_for_timeout(500)
    _settle(page)
    assert "multipath" in page.inner_text("#wi-list")
    page.fill("#wi-q", "")
    page.evaluate("p => _navTo(p)", "schedule-mgmt")
    _settle(page)
    page.wait_for_selector("#page-schedule-mgmt .idoc-badge", timeout=8000)   # 배지는 목록을 그린 뒤 따로 읽어 붙음(늦을 수 있음)
    assert page.locator("#page-schedule-mgmt .idoc-badge").count() == 1
    _check(page, "이슈 문서")


def test_plan_doc_mode(page):
    """세부 작업계획 '문서 첨부' — 전환·작업계획 문서 올리기·보기 창(후속 조치 없음)·작업 이슈에는 안 나옴."""
    page.evaluate("id => openEntry(id, null, 'plan')", page.info["entry"])
    _settle(page)
    assert page.is_visible("#wp-pane-plan") and page.is_visible("#wp-mop")
    page.click("#wp-plan-mode .svh-tab[data-mode='doc']")
    assert page.is_visible("#wp-plan-doc") and not page.is_visible("#wp-mop")
    page.evaluate("() => mopDocsAdd([new File(['1. 백업\\n2. 패치\\n'], '작업계획서.txt')])")
    _settle(page)
    assert "작업계획서.txt" in page.inner_text("#wp-mopdoc-list")
    page.click("#wp-mopdoc-list tbody tr")
    _settle(page)
    assert page.is_visible("#modal-issue-doc") and not page.is_visible("#idoc-follow")
    # 파일 바꾸기 (보기 창의 버튼 → 파일 고르기 → 확인) — 같은 줄이 새 파일로
    page.once("dialog", lambda dlg: dlg.accept())
    page.evaluate("() => { _idocSwapId = _idocCur.id; }")
    page.set_input_files("#idoc-swap-file", files=[{"name": "작업계획서_v2.txt", "mimeType": "text/plain", "buffer": "1. 백업\n2. 패치\n3. 확인\n".encode()}])
    page.wait_for_function("() => _mopDocs.some(d => d.filename === '작업계획서_v2.txt')")
    _settle(page)
    assert "작업계획서_v2.txt" in page.inner_text("#wp-mopdoc-list") and "작업계획서.txt" not in page.inner_text("#wp-mopdoc-list")
    assert "3. 확인" in page.inner_text("#idoc-body")
    page.evaluate("() => document.querySelectorAll('.overlay.open').forEach(o => closeModal(o.id))")
    page.evaluate("p => _navTo(p)", "work-issues")
    _settle(page)
    assert "작업계획서" not in page.inner_text("#wi-list")
    _check(page, "세부 작업계획 문서 첨부")


def test_remote_terminal_theme(page):
    """원격 접속 SSH 화면: 터미널 색 고르기(기본 부드러운 어두운 색 → 밝은 색, 새로 고쳐도 기억). SSH 는 WebSocket 을 가로채 가짜 응답."""
    import re
    base = page.url.split("/#")[0].rstrip("/")

    def ws(route):
        route.send('{"t":"ready","os":"Linux"}')
        route.send(b"[root@test ~]# ls --color\r\n\x1b[01;34mdir\x1b[0m\r\n")
        route.on_message(lambda m: None)
    page.route_web_socket(re.compile(r".*/ssh.*"), ws)
    page.evaluate("() => localStorage.removeItem('termTheme')")
    page.goto(base + "/remote?c=x&k=ssh&n=test&t=root@test")
    page.wait_for_selector(".xterm-screen")
    bg = lambda: page.evaluate("() => getComputedStyle($('term-box')).backgroundColor")
    assert page.input_value("#b-theme") == "soft" and bg() == "rgb(40, 40, 40)"
    page.focus("#b-theme")                  # 마우스로 고를 때처럼 포커스가 고르기 칸에 (select_option 만으로는 안 옮겨짐)
    page.select_option("#b-theme", "light")
    assert bg() == "rgb(251, 241, 199)" and page.evaluate("() => term.options.theme.background") == "#fbf1c7"
    # 고른 뒤 키보드는 터미널로 (고르기 칸에 남으면 친 글자가 안 가고 방향키가 색을 바꿨음)
    assert page.evaluate("() => document.activeElement.classList.contains('xterm-helper-textarea')")
    page.keyboard.press("ArrowDown")
    assert page.input_value("#b-theme") == "light"
    page.reload()
    page.wait_for_selector(".xterm-screen")
    assert page.input_value("#b-theme") == "light"
    page.evaluate("() => localStorage.removeItem('termTheme')")
    _check(page, "원격 접속 터미널 색")


MANUAL_NOTES = [
    {"id": "m1", "title": "Rocky LVM 매뉴얼", "category": "OS/서버구축", "tags": "linux, lvm", "body":
     "# LVM\n\n머리말\n\n## 1. 확인\n\n```sh\n# 제목 아님\nlsblk\n```\n\n## 2. 용량 확장\n\n순서대로 한다. `pvs` 로 확인\n\n### 2.1 VG 확장\n\n```sh\npvcreate /dev/sdc   # 새 디스크\n"
     "vgextend vg_data \\\n  /dev/sdc\ncat > /tmp/a <<EOF\n# 안쪽\nEOF\n```\n\n```\n  Physical volume created\n```\n\n<img src='data:,' onerror=\"window.__xss=1\">\n\n## 3. 확인\n\n끝 확인"},
    {"id": "m2", "title": "AIX 파일시스템 확장", "category": "OS/서버구축", "tags": "AIX", "body": "## 확장\n\n```bash\nchfs -a size=+1G /data\n```"},
]


def test_remote_manual(page):
    """SSH 창 오른쪽 작업 매뉴얼: 1/3 로 열린 채 시작, 절차 단위 검색, 명령만 복사(터미널로 보내지 않음), 전체 문서·새로고침 기억, 파일 탭, 접기."""
    base = page.url.split("/#")[0].split("/remote")[0].rstrip("/")
    sent = []

    def ws(route):
        route.send('{"t":"ready","os":"AIX","ft":"tok"}')
        route.on_message(lambda m: sent.append(m))
    page.route_web_socket(re.compile(r".*/ssh.*"), ws)
    page.route("**/technotes", lambda r: r.fulfill(json=MANUAL_NOTES))
    page.route("**/api/remote/ft/**", lambda r: r.fulfill(json={"path": "/root", "items": [], "more": False}))
    page.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)
    clip = lambda: page.evaluate("() => navigator.clipboard.readText()")
    w = lambda s: page.evaluate("s => Math.round(document.querySelector(s).getBoundingClientRect().width)", s)
    page.goto(base + "/remote?c=x&k=ssh&n=test&t=root@test")
    page.wait_for_selector(".mn-hit")
    assert w("#side") == round(1600 / 3) and w("#bar") == 1600 - w("#side") == w("#view")
    assert page.inner_text(".mn-hit >> nth=0").find("AIX") >= 0                   # 접속한 서버 OS 문서 먼저
    cols = page.evaluate("() => term.cols")
    page.fill("#mn-q", "lvm 확장")
    page.wait_for_function("() => document.querySelector('.mn-info').textContent.startsWith('절차 2곳')")
    assert "용량 확장" in page.inner_text(".mn-hit >> nth=0") or "VG 확장" in page.inner_text(".mn-hit >> nth=0")
    page.locator(".mn-hit").filter(has=page.locator(".t", has_text=re.compile(r"^2\. 용량 확장$"))).click()
    md = page.inner_text("#mn-md")
    assert "pvcreate" in md and "끝 확인" not in md and "머리말" not in md              # 그 절차만 (하위 제목은 함께)
    assert page.locator(".mn-cmd .u").count() == 3 and page.locator(".mn-cmd .risk").count() == 1
    sent.clear()
    page.click(".mn-cmd .u >> nth=1")
    page.wait_for_selector("#mn-msg.warn")
    assert clip() == "vgextend vg_data \\\n  /dev/sdc"
    page.click(".mn-cmd .u >> nth=2")
    page.wait_for_timeout(100)
    assert clip() == "cat > /tmp/a <<EOF\n# 안쪽\nEOF"
    page.click("#mn-md code.i")
    page.wait_for_timeout(100)
    assert clip() == "pvs" and not [m for m in sent if '"t":"i"' in m]               # 복사만 — 터미널에는 아무것도 안 들어감
    assert page.evaluate("() => document.activeElement.classList.contains('xterm-helper-textarea')")
    page.click("text=전체 문서")
    assert "끝 확인" in page.inner_text("#mn-md") and page.locator("#mn-toc option").count() == 5
    page.reload()                                                                  # [다시 접속]
    page.wait_for_selector("#mn-toc")
    assert page.input_value("#mn-q") == "lvm 확장" and page.input_value("#mn-toc") == "2"
    assert not page.evaluate("() => window.__xss")
    # 파일 ↔ 매뉴얼 ↔ 접기 (접힘은 기억)
    page.click("#b-ft")
    assert page.is_visible("#ft-path") and not page.is_visible("#mn-q") and page.inner_text("#side-t") == "파일 주고받기"
    assert page.locator("button:visible", has_text=re.compile("^파일$")).count() == 1       # 여는 버튼은 막대에 하나만
    page.click("#b-mn")
    assert page.is_visible("#mn-q") and not page.is_visible("#ft-path")
    page.click("text=접기 ✕")
    page.wait_for_function("c => term.cols > c", arg=cols)
    assert w("#view") == 1600
    page.reload()
    page.wait_for_selector(".xterm-screen")
    assert not page.is_visible("#side")
    page.click("#b-mn")
    page.wait_for_selector("#mn-toc")
    page.mouse.move(1600 - w("#side"), 500); page.mouse.down(); page.mouse.move(900, 500, steps=4); page.mouse.up()
    assert abs(w("#side") - 700) <= 3
    page.evaluate("() => { ['termSide', 'termSideW'].forEach(k => localStorage.removeItem(k)); sessionStorage.removeItem('termManual'); }")
    _check(page, "SSH 창 작업 매뉴얼")


def test_remote_host_key_changed(page):
    """SSH 서버 키가 바뀌었다는 오류 → [새 키로 접속] 이 보이고, 누르면 그 지문(accept)으로 다시 붙음.
    주소에서는 바로 지워 [다시 접속]·새로고침이 같은 값을 보내지 않음."""
    import re
    base = page.url.split("/#")[0].rstrip("/")
    urls = []

    def ws(route):
        urls.append(route.url)
        if "accept=" in route.url:
            route.send('{"t":"ready","os":"Linux"}')
        else:
            route.send('{"t":"error","msg":"서버 키가 처음 저장한 것과 다릅니다","hostkey":"SHA256:new+key/="}')
        route.on_message(lambda m: None)
    page.route_web_socket(re.compile(r".*/ssh.*"), ws)
    page.goto(base + "/remote?c=x&k=ssh&n=test&t=root@test")
    page.wait_for_selector("#msg.on")
    assert page.inner_text("#msg-t") == "서버 키가 바뀌었습니다" and page.is_visible("#msg-key")
    page.click("#msg-key")
    page.wait_for_function("() => document.getElementById('state').textContent === '연결됨'")
    assert "accept=SHA256%3Anew%2Bkey%2F%3D" in urls[-1]
    assert "accept" not in page.url
    _check(page, "원격 접속 서버 키 바뀜")


def test_ssh_record_button_and_timeline(page):
    """테스트 VM SSH: '● 기록 중' + [개선·매뉴얼 요청] 누름(서버 답을 받아 표시) → 포털 접속 기록의 [작업 기록] → 명령 타임라인 창.
    화면 점검 서버에는 실제 SSH 가 없어 WebSocket·기록 API 를 가로채 가짜 응답."""
    import json, re
    base = page.url.split("/remote")[0].split("/#")[0].rstrip("/")
    got = []

    def ws(route):
        route.send('{"t":"ready","os":"Linux","rec":true,"rec_err":""}')
        route.send(b"[root@t-r ~]# ")

        def on(m):
            got.append(m)
            o = json.loads(m)
            if o.get("t") == "ask":
                route.send(json.dumps({"t": "ask", "on": True, "msg": ""}))
        route.on_message(on)
    page.route_web_socket(re.compile(r".*/ssh.*"), ws)
    page.goto(base + "/remote?c=x&k=ssh&n=t-rocky&t=root@t-rocky")
    page.wait_for_function("() => document.getElementById('state').textContent === '연결됨'")
    assert page.inner_text("#rec") == "● 기록 중" and page.is_visible("#b-ask")
    page.click("#b-ask")
    page.wait_for_function("() => document.getElementById('b-ask').classList.contains('on')")
    assert '"t":"ask"' in "".join(got) and "요청함" in page.inner_text("#b-ask") and page.is_disabled("#b-ask")   # 바로 분석 — 한 번만
    _check(page, "SSH 작업 기록 버튼")

    # 포털 접속 기록 → 작업 기록 창
    log = {"id": "L1", "server_name": "t-rocky", "kind": "SSH", "target": "10.0.0.5:22", "username": "root", "client_ip": "10.0.0.9",
           "started_at": "2026-12-23 10:00:00", "ended_at": "2026-12-23 10:20:00", "result": "정상 종료",
           "rec": {"size": 20480, "truncated": False, "ask": "요청"}}
    tl = {"log": log, "start": 1798000000, "end": 1200, "truncated": False, "items": [
        {"t": 3, "dur": 0.2, "kind": "cmd", "prompt": "[root@t-rocky ~]#", "cmd": "ls /tmp/", "out": ["a.txt  b.log"], "lines": 1, "cut": False, "full": False, "intr": False},
        {"t": 9, "dur": 2, "kind": "secret", "prompt": "[sudo] password for u:", "cmd": "(비밀번호 입력)", "out": [], "lines": 0, "cut": False, "full": False, "intr": False},
        {"t": 20, "dur": 65, "kind": "cmd", "prompt": "#", "cmd": "dnf -y update", "out": [f"줄 {i}" for i in range(12)], "lines": 140, "cut": True, "full": False, "intr": False},
        {"t": 90, "dur": 30, "kind": "cmd", "prompt": "#", "cmd": "vi /etc/hosts", "out": [], "lines": 0, "cut": False, "full": True, "intr": False},
        {"t": 130, "dur": 4, "kind": "cmd", "prompt": "#", "cmd": "sleep 60", "out": ["^C"], "lines": 1, "cut": False, "full": False, "intr": True}],
        "live": False, "ana": {"state": "완료", "limited_until": "", "result": {"ok": True, "at": "2026-12-23 10:22:00", "secs": 74, "data": {
            "title": "패키지 업데이트와 hosts 수정", "summary": "dnf 로 업데이트하고 hosts 를 고쳤다.", "result": "성공", "result_reason": "#3 Complete",
            "steps": [{"title": "업데이트", "detail": "dnf -y update", "cmds": [3], "status": "성공"}],
            "changes": [{"kind": "설정 파일", "target": "/etc/hosts", "detail": "vi 로 수정 — 내용은 기록에서 읽지 못함", "cmds": [4]}],
            "problems": [], "unclear": ["hosts 에 무엇을 넣었는지"]},
            "improve_at": "2026-12-23 10:23:00", "improve_secs": 60, "improve": {
                "verdict": "개선할 점 있음", "overview": "고치기 전에 백업을 남긴다.",
                "items": [{"title": "hosts 백업 후 수정", "category": "안전성", "now": "vi 로 바로 수정", "cmds": [4], "better": "cp 로 백업",
                           "commands": "cp -a /etc/hosts /etc/hosts.bak", "why": "되돌릴 수 있음", "risk": "", "verify": "ls /etc/hosts.bak", "confidence": "높음"}],
                "flow": [{"title": "백업", "commands": "cp -a /etc/hosts /etc/hosts.bak", "check": "ls"}]}}}}
    log["rec"]["ana"] = "완료"
    log["rec"]["prog"] = {"text": "개선안 나옴", "cls": "b-green", "busy": False}   # 진행 한 줄(sshverify.progress)
    page.route(re.compile(r".*/lab/logs$"), lambda r: r.fulfill(json=[log]))
    page.route(re.compile(r".*/lab/logs/L1/record$"), lambda r: r.fulfill(json=tl))
    page.goto(base + "/")
    page.wait_for_function("() => typeof _navTo === 'function' && typeof ENG_ID !== 'undefined' && ENG_ID")
    page.evaluate("p => _navTo(p)", "lab")
    _settle(page)
    page.evaluate("() => labTab('servers')")
    page.wait_for_selector("#lab-logs")              # 등록한 서버가 0대여도 접속 기록은 보임(테스트 VM 만 쓰는 사람)
    page.evaluate("() => { $('lab-logs').open = true; }")
    page.wait_for_selector("#lab-logs-body .lab-rec-btn")
    assert "개선안 나옴" in page.inner_text("#lab-logs-body")
    page.click("#lab-logs-body .lab-rec-btn")
    page.wait_for_selector("#rec-list .rec-tbl")
    assert page.is_visible("#modal-ssh-rec")
    txt = page.inner_text("#rec-list")
    assert "ls /tmp/" in txt and "a.txt  b.log" in txt and "전체 화면" in txt and "Ctrl+C" in txt and "1분 5초" in txt
    assert "명령4개" in page.inner_text("#rec-info").replace(" ", "").replace("\n", "")
    assert page.get_attribute("#rec-dl-text", "href").endswith("/lab/logs/L1/record/file?fmt=text")
    ana = page.inner_text("#rec-ana")                       # 작업 분석(2단계) 결과
    steps = page.inner_text("#rec-ana .rec-steps")          # 단계 줄: 끝난 것 ✓, 아직 ○
    assert "✓ 무엇을 했는지" in steps and "✓ 더 나은 방법" in steps and "○ 매뉴얼" in steps
    assert "패키지 업데이트와 hosts 수정" in ana and "/etc/hosts" in ana and "hosts 에 무엇을" in ana and "다시 분석" in ana
    assert "더 나은 방법" in ana and "hosts 백업 후 수정" in ana and "cp -a /etc/hosts /etc/hosts.bak" in ana and "테스트 VM 확인 전" in ana
    page.click("#rec-ana .rec-imp-flow summary")
    assert page.is_visible("#rec-ana .rec-imp-flow table")
    page.click("#rec-ana .rec-ref >> text=#4")              # 명령 번호 → 표의 그 줄로
    page.wait_for_function("() => $('rec-row-4').classList.contains('rec-hit')")
    page.route(re.compile(r".*/record/analyze$"), lambda r: r.fulfill(json={"ok": True, "state": "대기"}))
    page.route(re.compile(r".*/record/analysis$"), lambda r: r.fulfill(json={"state": "대기", "result": None, "limited_until": ""}))
    page.click("#rec-ana .rec-ana-head:not(.rec-imp-head) button")      # [다시 분석]
    page.wait_for_function("() => $('rec-ana').innerText.includes('기다리는 중')")
    page.unroute(re.compile(r".*/record/analyze$")); page.unroute(re.compile(r".*/record/analysis$"))
    page.evaluate("() => closeModal('modal-ssh-rec')")

    # 4단계: 확인 계획 → [테스트 VM 으로 확인](확인 창) → 실행 중 표시
    plan = {"note": "새 VM 에서 백업 확인", "steps": [{"title": "백업", "item": 1, "cmd": "cp -a /etc/hosts /etc/hosts.bak && ls /etc/hosts.bak",
                                                   "expect": "/etc/hosts.bak", "timeout": 30}]}
    tl["ana"]["result"].update(plan=plan, plan_at="2026-12-23 10:24:00")
    tl["ana"]["verify"] = {}
    running = dict(tl["ana"], verify={"state": "실행 중", "vm_name": "t-chk-abc123", "steps": [dict(plan["steps"][0], n=1, status="실행 중")]})
    posted = []
    page.route(re.compile(r".*/record/verify$"), lambda r: posted.append(r.request.method) or r.fulfill(json={"ok": True}))
    page.route(re.compile(r".*/record/analysis$"), lambda r: r.fulfill(json=running))
    page.click("#lab-logs-body .lab-rec-btn")
    page.wait_for_selector("#rec-list .rec-tbl")
    ana = page.inner_text("#rec-ana")
    assert "테스트 VM 확인" in ana and "cp -a /etc/hosts /etc/hosts.bak && ls" in ana and "확인 계획 다시 만들기" in ana
    page.once("dialog", lambda d: d.accept())
    page.click("#rec-ana button >> text=테스트 VM 으로 확인")
    page.wait_for_function("() => $('rec-ana').innerText.includes('t-chk-abc123 에서 명령을 차례로 실행하는 중')")
    assert posted == ["POST"] and "테스트 VM 으로 확인" not in page.inner_text("#rec-ana")      # 도는 중엔 버튼 없음
    failed = dict(tl["ana"], verify=dict(running["verify"], state="실패", error="판정하지 못했습니다: 한도", can_rejudge=True))
    page.evaluate("a => _recAnaDraw('L1', a, false)", failed)      # 판정만 실패 → [판정 다시] + [다시 확인]
    assert page.locator("#rec-ana button >> text=판정 다시").count() == 1 and "다시 확인" in page.inner_text("#rec-ana")
    page.unroute(re.compile(r".*/record/verify$")); page.unroute(re.compile(r".*/record/analysis$"))
    page.evaluate("() => closeModal('modal-ssh-rec')")

    # 5단계: 확인 완료 → 매뉴얼 미리 보기 → [기술 노트로 남기기] = 노트 작성 창에 초안
    tl["ana"]["verify"] = {"state": "완료", "vm_name": "t-chk-abc123", "steps": [dict(plan["steps"][0], n=1, status="성공", exit=0, out="/etc/hosts.bak")]}
    tl["ana"]["result"].update(judge_at="2026-12-23 10:43:00", judge={"summary": "백업 확인됨", "notes": [], "flow": [],
        "items": [{"item": 1, "status": "확인됨", "evidence": "S1 /etc/hosts.bak", "fix": ""}]},
        manual_at="2026-12-23 10:45:00", manual_secs=40, manual={"title": "hosts 수정 절차", "category": "OS/서버구축", "tags": ["hosts"],
        "body": "## 개요\n\n### 1. 백업\n\n```bash\ncp -a /etc/hosts /etc/hosts.bak\n```\n<b onclick=\"alert(1)\">굵게</b>", "unverified": []})
    page.click("#lab-logs-body .lab-rec-btn")
    page.wait_for_selector("#rec-ana .rec-man-body h2")
    ana = page.inner_text("#rec-ana")
    assert "hosts 수정 절차" in ana and "모두 확인됨" in ana and "매뉴얼 다시 만들기" in ana and "테스트 VM 에서 확인함" in ana
    assert page.locator("#rec-ana .rec-man-body [onclick]").count() == 0          # 기술 노트와 같은 허용 목록
    page.click("#rec-ana button >> text=기술 노트로 남기기")
    page.wait_for_selector("#modal-add-technote.open")
    assert page.input_value("#tn-title") == "hosts 수정 절차" and "작업 분석" in page.input_value("#tn-tags")
    assert "cp -a /etc/hosts" in page.input_value("#tn-body") and page.is_visible("#tn-from")
    page.evaluate("() => closeModal('modal-add-technote')")
    page.unroute(re.compile(r".*/lab/logs$")); page.unroute(re.compile(r".*/lab/logs/L1/record$"))
    page.evaluate("() => closeModal('modal-ssh-rec')")
    _check(page, "SSH 작업 기록 창")


def test_service_multi_day_and_customer_name(page):
    """① 여러 날 일정은 진행 중이면 '오늘'(지연 아님), 날짜 칸에 '~마지막 날'
    ② 점검 사이트 고르기 칸 값(고객사 이름)이 이스케이프 — 따옴표·꺾쇠가 든 이름(구글 캘린더 제목에서 올 수 있음)도 거르기가 되고 태그가 안 들어감."""
    if "/remote" in page.url:                     # 앞 시험(원격 접속)이 원격 창으로 옮겨 둔 채 끝남 → 포털로
        page.goto(page.url.split("/remote")[0] + "/")
        page.wait_for_function("() => typeof _navTo === 'function' && typeof ENG_ID !== 'undefined' && ENG_ID")
    page.evaluate("""async () => {
      const d = n => { const x = new Date(); x.setDate(x.getDate() + n); return _ymd(x); };
      const post = b => _apiSend('POST', `/api/engineers/${ENG_ID}/entries`, b);
      await post({types: ['기술지원'], title: '여러날 이전 작업', day: d(-1), end_date: d(1), site_id: '', site_name: '고객'});
      await post({types: ['점검'], title: '퍼콜 점검', day: d(0), site_id: '', site_name: 'A"B<i id=evil>x</i>', percall: true});
    }""")
    page.evaluate("p => _navTo(p)", "work-plan")
    _settle(page)
    row = page.locator("#wp-list tr", has_text="여러날 이전 작업")
    assert "오늘" in row.inner_text() and "지연" not in row.inner_text() and "~" in row.inner_text()
    page.evaluate("p => _navTo(p)", "schedule-mgmt")
    _settle(page)
    assert page.locator("#evil").count() == 0
    val = 'c:A"B<i id=evil>x</i>'
    assert val in page.evaluate("() => [...$('sm-site').options].map(o => o.value)")
    page.select_option("#sm-site", val)
    page.evaluate("() => drawSchedMgmt()")
    assert page.locator("#sm-content tbody tr", has_text="퍼콜 점검").count() == 1
    _check(page, "여러 날 일정·고객사 이름")


def test_login_and_register_show_server_reason(server, page):
    """로그인·가입이 거절되면 서버가 준 이유를 보여 줌 — 예전에는 로그인은 늘 '서버에 연결하지 못했습니다',
    가입은 아무 반응이 없었음 (api.post 가 4xx 에서 오류를 던짐)."""
    base, info = server
    ctx = page.context.browser.new_context(locale="ko-KR")       # 로그인 안 한 새 창 (같은 브라우저)
    try:
        pg = ctx.new_page()
        pg.goto(base + "/")
        pg.wait_for_selector("#login-user", state="visible")
        pg.fill("#login-user", "uitest"); pg.fill("#login-pw", "틀린-비밀번호")
        pg.evaluate("doLogin()")
        pg.wait_for_function("document.getElementById('login-err').textContent.length > 0")
        err = pg.inner_text("#login-err")
        assert err and "연결하지 못했습니다" not in err, err
        pg.evaluate("switchAuth('register')")
        for k, v in (("reg-user", "uitest"), ("reg-pw", "uitest-pass-2"), ("reg-eng", "다른이름"), ("reg-dept", "팀"),
                     ("reg-position", "대리"), ("reg-email", "x@example.com")):
            pg.fill("#" + k, v)
        pg.evaluate("doRegister()")
        pg.wait_for_function("document.getElementById('reg-err').textContent.length > 0")
        assert "아이디" in pg.inner_text("#reg-err"), pg.inner_text("#reg-err")
    finally:
        ctx.close()


def test_service_lists_newest_first(page):
    """점검·기술지원·장애처리·전체 이력 목록은 최신 일정이 맨 위 (12-25 사용자 요청 — 예전에는 날짜 오름차순)."""
    ym = page.evaluate("() => _smYM")
    base = f"/api/engineers/{page.evaluate('() => ENG_ID')}/entries"
    for d, ty in [("02", "점검"), ("27", "점검"), ("03", "기술지원"), ("28", "기술지원"), ("04", "장애처리"), ("26", "장애처리")]:
        r = page.evaluate("([u, b]) => _apiSend('POST', u, b).catch(e => ({err: e.message}))", [base, {"types": [ty], "title": f"순서{d}", "day": f"{ym}-{d}",
                                                                    "site_id": page.info["site"], "inc_title": f"순서{d}", "severity": "보통"}])
        assert "err" not in r, r
    for name, lst in [("schedule-mgmt", "#page-schedule-mgmt tbody"), ("work-plan", "#page-work-plan tbody"),
                      ("incidents", "#page-incidents tbody"), ("service-history", "#svh-list tbody")]:
        page.evaluate("p => _navTo(p)", name)
        _settle(page)
        # 같은 page 를 앞 시험과 함께 씀 — 앞 시험이 골라 둔 사이트 거르기를 풂
        page.evaluate("""() => { for(const [id, f] of [['sm-site', 'drawSchedMgmt'], ['wp-site-filter', 'drawWorkPlans'], ['inc-site-filter', 'drawIncidents']]){
            const el = document.getElementById(id); if(el && el.value){ el.value = ''; if(typeof window[f] === 'function') window[f](); } } }""")
        txt = page.inner_text(lst)
        got = [w for w in ("순서26", "순서27", "순서28", "순서02", "순서03", "순서04") if w in txt]
        assert len(got) >= 2, (name, got, txt[:300])
        dates = page.evaluate(f"() => [...document.querySelectorAll('{lst} tr')].map(t => t.innerText)")
        pos = lambda w: next(i for i, t in enumerate(dates) if w in t)
        late, early = [w for w in got if w[-2:] > "20"], [w for w in got if w[-2:] < "20"]
        assert all(pos(a) < pos(b) for a in late for b in early), (name, dates)


def test_review_5_screens(page):
    """5단계 리뷰 수정 화면: ① 주소 #% (깨진 인코딩)여도 대시보드 ② 기술 노트 Tab — 줄바꿈까지 고르면 다음 줄은 안 들여씀
    ③ To Do 를 못 불러오면 '할 일이 없습니다' 대신 오류."""
    base = page.url.split("#")[0].split("/remote")[0].rstrip("/")
    page.goto(base + "/#%")
    page.wait_for_function("() => typeof ENG_ID !== 'undefined' && ENG_ID && document.querySelector('#page-dashboard.active')", timeout=20000)
    # ② Tab
    page.evaluate("p => _navTo(p)", "technotes"); _settle(page)
    page.evaluate("() => openAddTechNote()"); _settle(page)
    page.fill("#tn-body", "a\nb\nc")
    page.evaluate("() => { const t = $('tn-body'); t.focus(); t.setSelectionRange(0, 4); }")   # 'a\nb\n'
    page.keyboard.press("Tab")
    assert page.input_value("#tn-body") == "  a\n  b\nc"
    page.evaluate("() => closeModal('modal-add-technote')")
    # ③ To Do 오류
    page.route("**/todos", lambda r: r.fulfill(status=500, content_type="application/json", body='{"detail":"시험 오류"}'))
    page.evaluate("p => _navTo(p)", "dashboard"); _settle(page)
    page.evaluate("() => loadTodos()"); _settle(page)
    assert "불러오지 못했습니다" in page.inner_text("#dash-todo") and "할 일이 없습니다" not in page.inner_text("#dash-todo")
    page.unroute("**/todos")
    page.evaluate("() => loadTodos()"); _settle(page)
    page.problems[:] = [p for p in page.problems if "/todos" not in p]     # 일부러 낸 500


def test_review_work_team_screens(page):
    """업무·팀 관리 리뷰 수정: 조회가 늦거나 실패해도 화면에 그려진 주·달과 저장·제출되는 주·달이 같다."""
    E = f"/api/engineers/{page.info['eng']}"
    fail = {"status": 500, "content_type": "application/json", "body": '{"detail":"시험 오류"}'}
    sent = []
    page.on("request", lambda r: sent.append((r.method, r.url, r.post_data)) if r.method in ("PUT", "POST") else None)

    # ① 주간보고서: 다음 주 조회 실패 → 앞 주 글이 남지 않고 저장·제출이 막힘
    page.evaluate("() => { _wrStart = '2026-11-30'; _navTo('weekly-report'); }"); _settle(page)
    page.fill("#wr-notes", "앞 주 특이사항")
    page.route("**/reports/weekly?start=2026-12-07", lambda r: r.fulfill(**fail))
    page.evaluate("() => wrMove(1)"); _settle(page)
    assert page.input_value("#wr-notes") == "" and page.is_disabled("#wr-submit") and page.is_disabled("#wr-notes")
    page.evaluate("() => submitWeeklyReport()"); _settle(page)
    assert not [s for s in sent if "weekly/submit" in s[1]]
    page.unroute("**/reports/weekly?start=2026-12-07")
    page.evaluate("() => wrMove(-1)"); _settle(page)
    assert page.input_value("#wr-notes") == "앞 주 특이사항" and page.is_enabled("#wr-submit")
    # 넘기는 중(응답 전)에 제출하면 화면에 보이는 앞 주로 간다
    page.evaluate("() => { const f = window.renderWeeklyReport; window.renderWeeklyReport = () => {}; wrMove(1); window.renderWeeklyReport = f; }")
    page.evaluate("() => { _wrData.rows.length || (window.confirm = () => true); return submitWeeklyReport(); }"); _settle(page)
    assert json.loads([s for s in sent if "weekly/submit" in s[1]][-1][2])["start"] == "2026-11-30"
    # 글은 엔지니어마다 따로
    assert page.evaluate("() => localStorage.getItem('wrTexts') === null && localStorage.getItem('wrTexts:' + ENG_ID).includes('앞 주 특이사항')")
    page.evaluate("() => { localStorage.setItem('wrTexts', '{\"2026-01-05\":{\"notes\":\"예전 글\"}}'); localStorage.removeItem('wrTexts:' + ENG_ID); }")
    assert page.evaluate("() => _wrText('notes', '2026-01-05')") == "예전 글"

    # ② 팀 주간보고서·팀 야간: 실패하면 앞 기간 내용을 지움
    page.evaluate("() => { _trStart = '2026-11-30'; _navTo('team-report'); }"); _settle(page)
    page.route("**/api/team/weekly?start=2026-12-07", lambda r: r.fulfill(**fail))
    page.evaluate("() => trMove(1)"); _settle(page)
    assert page.is_disabled("#tr-notes") and page.is_disabled("#tr-download") and page.inner_text("#tr-engs") == ""
    page.unroute("**/api/team/weekly?start=2026-12-07")
    page.evaluate("() => { _tnwYM = '2026-11'; _navTo('team-night'); }"); _settle(page)
    page.route("**/api/team/nightwork?month=2026-12", lambda r: r.fulfill(**fail))
    page.evaluate("() => tnwMove(1)"); _settle(page)
    assert "2026년 12월" in page.inner_text("#tnw-month") and page.inner_text("#tnw-rows") == ""
    page.unroute("**/api/team/nightwork?month=2026-12")

    # ③ 전체 이력: 앞 달 조회 중에 달을 넘기면 마지막 달로 그림 / 점검 조회가 실패하면 적은 건수 대신 오류
    page.evaluate("() => _navTo('service-history')"); _settle(page)
    page.evaluate("""() => { if(_svhPer !== 'month') svhPeriod('month'); _svhCache = null; $('svh-month').value = '2026-10';
        const a = renderServiceHistory(); $('svh-month').value = '2026-09'; return Promise.all([a, renderServiceHistory()]); }"""); _settle(page)
    assert page.inner_text("#svh-list-title").startswith("9월") and "9월" in page.inner_text("#svh-label")
    page.route("**/schedules/all?year=*", lambda r: r.fulfill(**fail))
    page.evaluate("() => renderServiceHistory()"); _settle(page)
    assert "불러오지 못했습니다" in page.inner_text("#svh-list")
    page.unroute("**/schedules/all?year=*")

    # ④ 개인 경비: 칸을 고치고 바로 달을 넘기면 늦게 온 앞 달 응답이 새 달 합계를 덮지 않음
    page.evaluate("() => { _exYM = '2026-10'; _navTo('docs'); docTab('expense'); }"); _settle(page)
    page.evaluate("() => exAdd()"); _settle(page)
    page.evaluate("""async () => { const id = _exData.items[0].id, real = window.fetch;
        window.fetch = async (u, o) => { const r = await real(u, o); if(o && o.method === 'PATCH') await new Promise(k => setTimeout(k, 700)); return r; };
        exEdit(id, 'card_amount', '12,000'); exMove(1); await new Promise(k => setTimeout(k, 1200)); window.fetch = real; }"""); _settle(page)
    assert page.inner_text("#ex-month") == "2026년 11월" and "12,000" not in page.inner_text("#ex-summary")
    # 운행 일지: 불러오지 못한 달에는 자동 계산을 보내지 않음
    page.evaluate("() => { _carYM = '2026-10'; docTab('car'); }"); _settle(page)
    page.route("**/carlog?month=2026-11", lambda r: r.fulfill(**fail))
    page.evaluate("() => carMove(1)"); _settle(page)
    page.evaluate("() => { $('car-start').value = 1; $('car-end').value = 100; return carDistribute(); }"); _settle(page)
    assert not [s for s in sent if "/distribute" in s[1]] and page.inner_text("#car-month") == "2026년 11월"
    page.unroute("**/carlog?month=2026-11")

    # ⑤ 삭제·구분 변경 전에 지워질 것을 알림
    api = "([m, u, b]) => _apiSend(m, u, b)"
    e = page.evaluate(api, ["POST", f"{E}/entries", {"types": ["기술지원"], "title": "문서 붙은 작업", "day": "2026-10-05", "site_name": "라라병원", "memo": "지워지면 안 되는 메모"}])
    page.evaluate("""([u]) => { const f = new FormData(); f.append('file', new File(['로그'], 'a.txt')); return fetch(u, {method: 'POST', body: f}).then(r => r.ok); }""",
                  [f"{E}/entries/{e['id']}/files"])
    page.evaluate("() => { window._cf = window.confirm; window._asked = []; window.confirm = m => { window._asked.push(m); return false; }; }")
    page.evaluate("id => deleteWorkPlan(id)", e["id"]); _settle(page)
    page.evaluate("id => openEntry(id)", e["id"]); _settle(page)
    page.evaluate("() => { document.querySelectorAll('#wp-types input').forEach(c => { c.checked = c.value === '장애처리'; }); entryTypesChanged(); }")
    page.evaluate("() => saveEntry()"); _settle(page)
    asked = page.evaluate("() => window._asked")
    page.evaluate("() => { window.confirm = window._cf; closeModal('modal-add-workplan'); }")
    assert len(asked) == 2 and "이슈 문서 1건" in asked[0] and "점검 메모·작업 내용" in asked[1], asked
    assert page.evaluate("u => _apiSend('GET', u)", f"{E}/entries/{e['id']}")["memo"] == "지워지면 안 되는 메모"

    # ⑥ 작업 이슈: 늦게 온 앞 검색 결과는 버림
    page.evaluate("() => { _wiFollow = false; _navTo('work-issues'); }"); _settle(page)
    page.evaluate("""async () => { const real = window.fetch;
        window.fetch = async (u, o) => { const r = await real(u, o); if(String(u).includes('q=a.txt')) await new Promise(k => setTimeout(k, 600)); return r; };
        $('wi-q').value = 'a.txt'; const p = renderWorkIssues(); $('wi-q').value = '없는말'; await renderWorkIssues(); await p; window.fetch = real; }""")
    assert "없습니다" in page.inner_text("#wi-list")
    page.evaluate("() => { $('wi-q').value = ''; }")
    page.problems[:] = [p for p in page.problems if "500" not in p and "시험 오류" not in p]      # 일부러 낸 500
    _check(page, "업무·팀 관리 리뷰")
