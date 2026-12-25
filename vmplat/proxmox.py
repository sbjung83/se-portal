"""Proxmox VE API 호출만 (포털 규칙 없음 — 규칙은 routers/testvm.py).

전용 API 토큰(풀 testvm·저장소·브리지에만 권한)으로만 부른다. root 를 쓰지 않는다 — 포털 VM 도 같은 클러스터에 있어서
토큰 권한 자체가 '풀 밖 VM 은 보이지도 지워지지도 않게' 하는 첫 번째 안전장치다.

인증서: Proxmox 는 자체 서명이라, 관리자가 '연결 시험'을 누를 때 받은 노드 인증서(PEM)를 설정에 저장해 두고
그 인증서와 같은 인증서일 때만 연결한다(pin). 인증서가 바뀌면 다시 '연결 시험'.
"""
import ssl
import time
import urllib.parse

import httpx


class PveError(Exception):
    pass


def fetch_cert(url: str) -> str:
    """처음 연결 시험 때 노드 인증서(PEM)를 받아 온다 (검증 없이 — 관리자가 화면에서 지문을 보고 저장)."""
    u = urllib.parse.urlparse(url)
    return ssl.get_server_certificate((u.hostname, u.port or 8006), timeout=10)


def cert_fingerprint(pem: str) -> str:
    import hashlib
    der = ssl.PEM_cert_to_DER_cert(pem)
    h = hashlib.sha256(der).hexdigest().upper()
    return ":".join(h[i:i + 2] for i in range(0, len(h), 2))


def _ctx(pem: str) -> ssl.SSLContext:
    ctx = ssl.create_default_context(cadata=pem)
    ctx.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN   # 저장한 노드 인증서 자체를 믿음(자체 서명 CA 없이)
    ctx.check_hostname = False                          # IP 로 붙으므로 이름 대신 인증서 자체를 고정
    return ctx


class Proxmox:
    def __init__(self, url: str, token_id: str, secret: str, pem: str, timeout: float = 30):
        if not pem:
            raise PveError("Proxmox 인증서가 저장되지 않았습니다 — 설정에서 '연결 시험'을 먼저 하세요")
        self.base = url.rstrip("/") + "/api2/json"
        self.c = httpx.Client(verify=_ctx(pem), timeout=timeout,
                              headers={"Authorization": f"PVEAPIToken={token_id}={secret}"})

    def close(self):
        self.c.close()

    def _call(self, method: str, path: str, **data):
        try:
            r = self.c.request(method, self.base + path, data=data or None)
        except httpx.HTTPError as e:
            raise PveError(f"Proxmox 연결 실패: {type(e).__name__} {e}") from None
        if r.status_code != 200:
            msg = r.reason_phrase
            try:
                j = r.json()
                msg = j.get("message") or (j.get("errors") and str(j["errors"])) or msg
            except Exception:
                pass
            raise PveError(f"Proxmox {r.status_code}: {str(msg).strip()[:300]}")
        return r.json().get("data")

    # ── 조회 ─────────────────────────────────────
    def version(self):
        return self._call("GET", "/version")

    def vms(self):
        """토큰이 볼 수 있는 VM·템플릿 (= 풀 testvm 안 + 복제 권한을 준 템플릿)."""
        return self._call("GET", "/cluster/resources?type=vm")

    def id_free(self, vmid: int) -> bool:
        """클러스터 전체에서 그 VM 번호가 비었는지 — 토큰에 안 보이는 VM(풀 밖)이 쓰는 번호도 알 수 있다."""
        try:
            return str(self._call("GET", f"/cluster/nextid?vmid={int(vmid)}")) == str(int(vmid))
        except PveError as e:
            # 400 = 그 번호를 이미 씀. 권한(403)·연결 오류는 알 수 없음 → 예전처럼 막지 않음(모든 번호가 막혀 만들기가 멈추지 않게)
            return not str(e).startswith("Proxmox 400")

    def vm(self, vmid: int):
        return next((v for v in self.vms() if int(v["vmid"]) == int(vmid)), None)

    def task(self, upid: str):
        """→ (끝났나, 성공했나, 상태 글)."""
        node = upid.split(":")[1]
        st = self._call("GET", f"/nodes/{node}/tasks/{urllib.parse.quote(upid, safe='')}/status")
        if st.get("status") != "stopped":
            return False, False, "running"
        ok = st.get("exitstatus") == "OK"
        return True, ok, st.get("exitstatus") or ""

    def nodes_free(self):
        """노드별 남은 메모리(바이트) — 토큰 권한으로 안 보이면 빈 dict."""
        try:
            return {n["node"]: n.get("maxmem", 0) - n.get("mem", 0) for n in self._call("GET", "/nodes") if n.get("status") == "online"}
        except PveError:
            return {}

    def storage_free(self, node: str, storage: str):
        """저장소 (남은 바이트, 전체 바이트) — Ceph 는 복제본을 뺀 실제로 쓸 수 있는 양. 못 보면 None."""
        try:
            st = self._call("GET", f"/nodes/{node}/storage/{urllib.parse.quote(storage)}/status")
        except PveError:
            return None
        return (int(st.get("avail") or 0), int(st["total"])) if st and st.get("total") else None

    def nodes_online(self) -> list:
        """켜진 노드 이름 (클러스터 전체, 이름 순) — 못 읽으면 빈 목록."""
        try:
            return sorted(n["node"] for n in self._call("GET", "/nodes") if n.get("status") == "online")
        except PveError:
            return []

    # ── 바꾸기 ───────────────────────────────────
    def clone(self, node: str, template: int, vmid: int, name: str, pool: str, target: str = "") -> str:
        data = {"newid": vmid, "name": name, "pool": pool, "full": 0}
        if target and target != node:
            data["target"] = target
        return self._call("POST", f"/nodes/{node}/qemu/{template}/clone", **data)

    def configure(self, node: str, vmid: int, **cfg):
        return self._call("PUT", f"/nodes/{node}/qemu/{vmid}/config", **cfg)

    def config(self, node: str, vmid: int) -> dict:
        return self._call("GET", f"/nodes/{node}/qemu/{vmid}/config") or {}

    def pending(self, node: str, vmid: int) -> list:
        """적용 대기 중인 설정(핫플러그가 안 돼 재시작해야 적용되는 것)."""
        return [p for p in (self._call("GET", f"/nodes/{node}/qemu/{vmid}/pending") or []) if "pending" in p or p.get("delete")]

    def resize(self, node: str, vmid: int, disk: str, size: str):
        return self._call("PUT", f"/nodes/{node}/qemu/{vmid}/resize", disk=disk, size=size)

    def start(self, node: str, vmid: int) -> str:
        return self._call("POST", f"/nodes/{node}/qemu/{vmid}/status/start")

    def stop(self, node: str, vmid: int) -> str:
        return self._call("POST", f"/nodes/{node}/qemu/{vmid}/status/stop")

    def status(self, node: str, vmid: int) -> str:
        return (self._call("GET", f"/nodes/{node}/qemu/{vmid}/status/current") or {}).get("status", "")

    def destroy(self, node: str, vmid: int) -> str:
        return self._call("DELETE", f"/nodes/{node}/qemu/{vmid}?purge=1&destroy-unreferenced-disks=1")

    def wait(self, upid: str, limit: float = 120):
        s = time.time()
        while time.time() - s < limit:
            done, ok, msg = self.task(upid)
            if done:
                if not ok:
                    raise PveError(f"Proxmox 작업 실패: {msg}")
                return
            time.sleep(1.5)
        raise PveError("Proxmox 작업이 끝나지 않습니다")


def sshkey_param(keys: str) -> str:
    """Proxmox sshkeys 칸은 URL 인코딩한 값을 받는다."""
    return urllib.parse.quote(keys.strip(), safe="")
