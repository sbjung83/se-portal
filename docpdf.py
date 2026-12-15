"""워드 문서 → PDF 변환 (LibreOffice, 보기 창용 사본 — routers/issuedocs.py 가 씀).

서버에 libreoffice-writer 가 있어야 한다(2026-12-15 설치, 한글 글꼴은 Noto Sans CJK KR — 맑은 고딕이 없어 글자 폭이 조금 다를 수 있음).
변환마다 임시 프로필 폴더를 따로 써서 동시에 여러 건을 바꿔도 서로 잠그지 않는다. 실패하면 None (부르는 쪽이 HTML 보기로 대신).
"""
import os
import shutil
import subprocess
import tempfile

SOURCES = {".docx", ".doc", ".odt", ".rtf"}
TIMEOUT = 120


def soffice() -> str:
    if os.environ.get("SE_PORTAL_NO_PDF") == "1":        # 화면 점검(tests_ui)은 변환을 끈다 — CI(LibreOffice 없음)와 같게
        return ""
    return shutil.which("soffice") or shutil.which("libreoffice") or ""


def to_pdf(src: str, dst: str) -> bool:
    """src(워드)를 PDF 로 바꿔 dst 에 둔다. 성공하면 True."""
    exe = soffice()
    if not exe or not os.path.isfile(src):
        return False
    work = tempfile.mkdtemp(prefix="docpdf-")
    try:
        ext = os.path.splitext(src)[1].lower()
        tmp_src = os.path.join(work, "doc" + ext)          # 이름에 한글·공백이 없게 복사해서 바꾼다
        shutil.copyfile(src, tmp_src)
        env = dict(os.environ, HOME=work)
        subprocess.run([exe, "--headless", "--norestore", "--nolockcheck",
                        f"-env:UserInstallation=file://{work}/profile",
                        "--convert-to", "pdf", "--outdir", work, tmp_src],
                       env=env, cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=TIMEOUT)
        out = os.path.join(work, "doc.pdf")
        if not os.path.isfile(out) or os.path.getsize(out) == 0:
            return False
        shutil.move(out, dst)
        return True
    except (subprocess.SubprocessError, OSError):
        return False
    finally:
        shutil.rmtree(work, ignore_errors=True)
