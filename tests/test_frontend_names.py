"""화면 JS(static/js/app/*.js)는 모듈이 아니라 최상위 이름을 모든 파일이 함께 쓴다 — 같은 이름을 두 번 만들면
let/const 는 페이지 전체가 멈추고(SyntaxError), function 은 뒤의 것이 앞의 것을 조용히 덮어쓴다(2026-12-09 테스트 VM 화면에서 둘 다 겪음)."""
import pathlib
import re
from collections import Counter

APP = pathlib.Path(__file__).resolve().parent.parent / "static" / "js" / "app"
TOP = re.compile(r"^(?:async\s+)?function\s+([A-Za-z0-9_$]+)|^(?:let|const|var)\s+([A-Za-z0-9_$]+)", re.M)


def test_no_duplicate_top_level_names():
    names = Counter()
    where = {}
    for f in sorted(APP.glob("*.js")):
        for m in TOP.finditer(f.read_text(encoding="utf-8")):
            n = m.group(1) or m.group(2)
            names[n] += 1
            where.setdefault(n, []).append(f.name)
    dup = {n: where[n] for n, c in names.items() if c > 1}
    assert not dup, f"최상위 이름이 겹침: {dup}"
