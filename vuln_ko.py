"""보안 권고 영어 글 → 한국어 (routers/vulns.py 가 씀). AI 번역 없이 정해진 규칙만 쓴다.

- 취약점 유형: TYPES 사전(긴 말부터)으로 찾아 한국어 이름으로.
- VMware(VMSA) 제목: 'VMSA-…: <제품> updates address <유형> (CVE…)' → 'VMSA-…: <제품> 업데이트 — <유형> 취약점'.
- CISA KEV: 제목 = '<회사> <제품> — <유형> 취약점', 설명 = 유형·공격 조건·공격 결과·필요한 조치를 줄마다 한국어로.
- 원문(영어)은 설명 맨 아래에 남긴다(검색·확인용).
"""
import re

# (영어, 한국어) — 길고 구체적인 것부터. 찾은 자리는 지워서 짧은 말이 다시 걸리지 않게 한다.
TYPES = [
    ("authentication bypass using an alternate path or channel", "다른 경로를 이용한 인증 우회"),
    ("improper restriction of xml external entity reference", "XML 외부 엔티티(XXE)"),
    ("missing user interaction for potentially unsafe action", "위험한 동작의 사용자 확인 누락"),
    ("missing authentication for critical function", "중요 기능 인증 누락"),
    ("deserialization of untrusted data", "신뢰할 수 없는 데이터 역직렬화"),
    ("authentication for critical function", "중요 기능 인증 누락"),
    ("authentication bypass by spoofing", "위장을 이용한 인증 우회"),
    ("improper certificate validation", "인증서 검증 미흡"),
    ("improper privilege management", "부적절한 권한 관리"),
    ("incorrect default permissions", "잘못된 기본 권한"),
    ("alternate path or channel", "다른 경로를 이용한 인증 우회"),
    ("out-of-bounds read and write", "범위 밖 읽기·쓰기"),
    ("code without integrity check", "무결성 검사 없는 코드 실행"),
    ("server-side request forgery", "서버 측 요청 위조(SSRF)"),
    ("server side request forgery", "서버 측 요청 위조(SSRF)"),
    ("cross-site request forgery", "사이트 간 요청 위조(CSRF)"),
    ("improper input validation", "부적절한 입력 검증"),
    ("local privilege escalation", "로컬 권한 상승"),
    ("heap-based buffer overflow", "힙 버퍼 오버플로"),
    ("stack-based buffer overflow", "스택 버퍼 오버플로"),
    ("absolute path traversal", "경로 조작"),
    ("unrestricted file upload", "제한 없는 파일 업로드"),
    ("unrestricted upload", "제한 없는 파일 업로드"),
    ("file with dangerous type", "위험한 형식의 파일 업로드"),
    ("improper authentication", "부적절한 인증"),
    ("improper access control", "부적절한 접근 제어"),
    ("security feature bypass", "보안 기능 우회"),
    ("arbitrary code execution", "임의 코드 실행"),
    ("embedded malicious code", "내장된 악성 코드"),
    ("hard-coded credentials", "하드코딩된 인증 정보"),
    ("insecure file handling", "안전하지 않은 파일 처리"),
    ("information disclosure", "정보 노출"),
    ("incorrect authorization", "잘못된 권한 확인"),
    ("missing authorization", "권한 확인 누락"),
    ("missing authentication", "인증 누락"),
    ("remote code execution", "원격 코드 실행"),
    ("elevation of privilege", "권한 상승"),
    ("heap buffer overflow", "힙 버퍼 오버플로"),
    ("authentication bypass", "인증 우회"),
    ("os command injection", "OS 명령어 삽입"),
    ("privilege escalation", "권한 상승"),
    ("cross-site scripting", "크로스 사이트 스크립팅(XSS)"),
    ("cross site scripting", "크로스 사이트 스크립팅(XSS)"),
    ("directory traversal", "경로 조작"),
    ("out-of-bounds write", "범위 밖 쓰기"),
    ("out-of-bounds read", "범위 밖 읽기"),
    ("xml external entity", "XML 외부 엔티티(XXE)"),
    ("denial-of-service", "서비스 거부"),
    ("denial of service", "서비스 거부"),
    ("command injection", "명령어 삽입"),
    ("memory corruption", "메모리 손상"),
    ("command execution", "명령 실행"),
    ("integer-overflow", "정수 오버플로"),
    ("integer overflow", "정수 오버플로"),
    ("path traversal", "경로 조작"),
    ("heap corruption", "힙 메모리 손상"),
    ("buffer overflow", "버퍼 오버플로"),
    ("deserialization", "역직렬화"),
    ("code execution", "코드 실행"),
    ("code injection", "코드 삽입"),
    ("link following", "링크 따라가기"),
    ("sandbox bypass", "샌드박스 우회"),
    ("race condition", "경쟁 조건"),
    ("type confusion", "타입 혼동"),
    ("use-after-free", "해제된 메모리 사용(Use-After-Free)"),
    ("use after free", "해제된 메모리 사용(Use-After-Free)"),
    ("sql injection", "SQL 삽입"),
    ("exposure of sensitive information to an unauthorized actor", "민감한 정보 노출"),
    ("unchecked return value to null pointer dereference", "NULL 포인터 역참조"),
    ("improper check for unusual or exceptional conditions", "예외 상황 처리 미흡"),
    ("incorrect permission assignment for critical resource", "중요 자원 권한 설정 오류"),
    ("insufficient granularity of access control", "세분화되지 않은 접근 제어"),
    ("improper verification of cryptographic signature", "전자 서명 검증 미흡"),
    ("reliance on untrusted inputs in a security decision", "신뢰할 수 없는 입력에 의존한 보안 판단"),
    ("incorrect resource transfer between spheres", "권한 영역 간 잘못된 자원 전달"),
    ("storing passwords in a recoverable format", "복구 가능한 형태의 비밀번호 저장"),
    ("improper encoding or escaping of output", "출력 인코딩·이스케이프 미흡"),
    ("improper preservation of permissions", "권한 유지 미흡"),
    ("missing initialization of a variable", "변수 초기화 누락"),
    ("incorrect use of privileged apis", "권한 API 잘못 사용"),
    ("use of hard-coded password", "하드코딩된 비밀번호"),
    ("protection mechanism failure", "보호 기능 실패"),
    ("insecure library loading", "안전하지 않은 라이브러리 로딩"),
    ("null pointer dereference", "NULL 포인터 역참조"),
    ("null byte overwrite", "NULL 바이트 덮어쓰기"),
    ("insufficient logging", "로그 기록 부족"),
    ("weak authentication", "취약한 인증"),
    ("unchecked return value", "반환값 확인 누락"),
    ("heap inspection", "힙 메모리 정보 노출"),
    ("hex encoding", "16진수 인코딩 처리 오류"),
    ("xml injection", "XML 삽입"),
    ("unsafe reflection", "안전하지 않은 리플렉션"),
    ("double free", "메모리 이중 해제"),
    ("spoofing", "위장(스푸핑)"),
    ("unspecified", "세부 내용 미공개"),
]

ACTIONS = [   # CISA KEV requiredAction
    (r"end-of-life and should be disconnected", "지원이 끝난 제품입니다. 아직 쓰고 있다면 네트워크에서 분리하세요."),
    (r"discontinue use", "제조사 안내에 따라 패치·완화 조치를 적용하고, 조치 방법이 없으면 제품 사용을 중지하세요."),
    (r"apply mitigations", "제조사 안내에 따라 패치·완화 조치를 적용하세요."),
    (r"apply updates", "제조사 안내에 따라 업데이트(패치)를 적용하세요."),
]

_COND = [   # 공격 조건
    (r"\bunauthenticated\b|without authentication|unauthorized attacker", "인증 없이"),
    (r"\b(?<!un)authenticated\b|with (valid )?credentials|privileged (user|attacker)|administrative privileges to", "로그인(인증)한 사용자"),
    (r"\bremote\b|over a network|network access|via the network|remotely", "원격(네트워크)"),
    (r"\blocal\b|locally", "로컬(서버 안)"),
    (r"user interaction|convinc|open(s|ing)? a (specially )?crafted|visit(s|ing)? a|click", "사용자가 조작된 파일·링크를 열어야 함"),
]
_EFFECT = [   # 공격 결과
    (r"execut\w* (arbitrary |remote |malicious )?(code|commands?)|code execution|command execution", "임의 코드·명령 실행"),
    (r"(escalat|elevat)\w* (their )?privileges|privilege escalation|gain (elevated|administrative|admin|root|system) privileges", "권한 상승"),
    (r"bypass\w* authentication|authentication bypass|unauthorized access|gain access", "인증 우회·무단 접근"),
    (r"(read|obtain|access|disclos|expos|leak)\w* (sensitive|confidential|arbitrary file|credential|information|data)", "민감한 정보 노출"),
    (r"(write|upload|delete|overwrite)\w* (arbitrary )?files?", "임의 파일 쓰기·삭제"),
    (r"denial[- ]of[- ]service|\bcrash", "서비스 중단"),
    (r"\bspoof", "위장(스푸핑)"),
    (r"administrative operations|take over|full control", "관리 기능 무단 사용"),
]
_ROOT = r"\bas root\b|root privileges|\bSYSTEM privileges|\bas SYSTEM\b|highest privileges"


def kinds(text: str) -> list:
    """영어 글에서 취약점 유형(한국어) — 나온 순서, 중복 없이."""
    low = " " + (text or "").lower() + " "
    found = []
    for en, ko in sorted(TYPES, key=lambda t: -len(t[0])):
        i = low.find(en)
        while i >= 0:
            found.append((i, ko))
            low = low[:i] + " " * len(en) + low[i + len(en):]
            i = low.find(en)
    out = []
    for _, ko in sorted(found):
        if ko not in out:
            out.append(ko)
    return out


def kind_phrase(text: str) -> str:
    """'원격 코드 실행·메모리 손상 취약점' / '여러 취약점' / '취약점'."""
    ks = kinds(text)
    multi = re.search(r"multiple vulnerabilities", text or "", re.I)
    if multi:
        return "여러 취약점" + (f" ({'·'.join(ks)})" if ks else "")
    return ("·".join(ks) + " 취약점") if ks else "취약점"


def _clean_products(p: str) -> str:
    p = re.sub(r",?\s*\band\b,?\s*", ", ", p.strip())
    return re.sub(r"\s*,\s*", ", ", p).strip(" ,")


def vmware_title(title: str) -> str:
    """VMSA 제목 → 한국어."""
    t = re.sub(r"\s*\(?\s*CVE-[\dA-Z ,\-and]+\)?\s*$", "", (title or "").strip(), flags=re.I)
    m = re.match(r"^(VMSA-\d{4}-\d+(?:\.\d+)?)\s*:\s*(.*)$", t)
    vid, rest = (m.group(1), m.group(2)) if m else ("", t)
    m = re.match(r"^(.*?)\s+updates?\s+address(?:es)?\s+(.*)$", rest, re.I)
    if m:
        body = f"{_clean_products(m.group(1))} 업데이트 — {kind_phrase(m.group(2))}"
    else:   # 다른 회사 부품 취약점(Apache·Node.js 등): 유형 앞까지를 제품 이름으로
        low, cut = rest.lower(), len(rest)
        for en, _ in TYPES:
            i = low.find(en)
            if 0 < i < cut:
                cut = i
        prod = rest[:cut].strip() or rest
        body = f"{prod} — {kind_phrase(rest)}"
    return f"{vid}: {body}" if vid else body


def vmware_summary(title: str, products: str, cves: list, severity_raw: str, workaround: str) -> str:
    sev = {"CRITICAL": "긴급", "IMPORTANT": "높음", "MODERATE": "보통", "LOW": "낮음"}.get((severity_raw or "").upper(), "")
    lines = []
    if products:
        lines.append(f"대상 제품: {products}")
    lines.append(f"유형: {kind_phrase(title)}" + (f" · CVE {len(cves)}건" if cves else ""))
    if sev:
        lines.append(f"심각도: {sev} (Broadcom 기준 {severity_raw.upper()})")
    wa = (workaround or "").strip()
    lines.append("우회 방법: 없음 — 패치(업데이트)를 적용해야 합니다" if wa in ("", "None", "N/A")
                 else f"우회 방법: 있음 — 원문의 Workaround 항목을 보세요 ({wa[:200]})")
    lines.append("")
    lines.append(f"원문 제목: {title}")
    return "\n".join(lines)


def kev_title(vendor: str, product: str, name: str, desc: str = "") -> str:
    prod = product if product.lower().startswith(vendor.lower()) else f"{vendor} {product}"
    return f"{prod.strip()} — {kind_phrase(name if kinds(name) or not desc else desc)}"


def kev_summary(v: dict) -> str:
    desc = (v.get("shortDescription") or "").strip()
    name = v.get("vulnerabilityName") or ""
    lines = [f"실제 공격에 쓰이고 있는 취약점입니다 (CISA KEV 등록 {v.get('dateAdded') or ''}).",
             f"유형: {kind_phrase(name + ' ' + desc) if not kinds(name) else kind_phrase(name)}"]
    conds = [ko for rx, ko in _COND if re.search(rx, desc, re.I)]
    if "인증 없이" in conds and "로그인(인증)한 사용자" in conds:
        conds.remove("로그인(인증)한 사용자")
    if conds:
        lines.append("공격 조건: " + " · ".join(conds))
    effects = [ko for rx, ko in _EFFECT if re.search(rx, desc, re.I)]
    if effects:
        lines.append("공격 결과: " + " · ".join(effects) + (" (root·SYSTEM 권한)" if re.search(_ROOT, desc, re.I) else ""))
    act = v.get("requiredAction") or ""
    ko_act = next((ko for rx, ko in ACTIONS if re.search(rx, act, re.I)), "")
    if act:
        lines.append(f"필요한 조치: {ko_act or '제조사 안내에 따라 조치하세요.'}")
    if v.get("dueDate"):
        lines.append(f"조치 기한: {v['dueDate']} (CISA 가 미국 정부 기관에 정한 기한 — 참고용)")
    if (v.get("knownRansomwareCampaignUse") or "").lower() == "known":
        lines.append("랜섬웨어 공격에 쓰인 것으로 알려져 있습니다.")
    lines += ["", f"원문 (영어): {name}", desc]
    if act and not ko_act:
        lines.append(f"Required action: {act}")
    return "\n".join(ln for ln in lines if ln is not None).strip()
