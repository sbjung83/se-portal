"""IBM PowerVC (OpenStack) API 호출만 (포털 규칙 없음 — 규칙은 testvm_aix.py).

인증: 관리자가 설정에서 고른 사내 테스트서버 계정(사용자·비밀번호)으로 Keystone 토큰을 받는다(만료 전 다시 받음).
인증서: Proxmox 와 같은 방식 — '연결 시험' 때 받은 인증서(PEM)만 믿는다(pin). PowerVC 는 모든 포트가 같은 인증서.
서비스 주소: 카탈로그의 주소는 PowerVC 의 다른 IP(내부 이름)일 수 있어 호스트를 설정의 주소로 바꿔 쓴다.
"""
import base64
import json
import time
import urllib.parse

import httpx

from vmplat.proxmox import _ctx, cert_fingerprint, fetch_cert  # noqa: F401 — 인증서 도구는 같은 것을 씀


class PvcError(Exception):
    pass


class PowerVC:
    def __init__(self, url: str, user: str, password: str, pem: str, project: str = "ibm-default", timeout: float = 60):
        if not pem:
            raise PvcError("PowerVC 인증서가 저장되지 않았습니다 — 설정에서 '연결 시험'을 먼저 하세요")
        u = urllib.parse.urlparse(url)
        self.host = u.hostname
        self.c = httpx.Client(verify=_ctx(pem), timeout=timeout)
        self._auth = (user, password, project)
        self._token, self._until, self.ep = "", 0.0, {}

    def close(self):
        self.c.close()

    # ── 인증 ─────────────────────────────────────
    def _login(self):
        user, pw, project = self._auth
        body = {"auth": {"identity": {"methods": ["password"], "password": {"user": {
            "name": user, "domain": {"name": "Default"}, "password": pw}}},
            "scope": {"project": {"name": project, "domain": {"name": "Default"}}}}}
        try:
            r = self.c.post(f"https://{self.host}:5000/v3/auth/tokens", json=body)
        except httpx.HTTPError as e:
            raise PvcError(f"PowerVC 연결 실패: {type(e).__name__} {e}") from None
        if r.status_code != 201:
            raise PvcError(f"PowerVC 로그인 실패 ({r.status_code}) — 설정의 계정·비밀번호 확인")
        tok = r.json()["token"]
        self._token = r.headers["X-Subject-Token"]
        self._until = time.time() + 1800              # 토큰은 보통 몇 시간 — 30분마다 새로
        ep = {}
        for s in tok.get("catalog", []):
            e = next((x["url"] for x in s["endpoints"] if x["interface"] == "public"), "")
            if e:
                p = urllib.parse.urlparse(e)
                ep[s["type"]] = p._replace(netloc=f"{self.host}:{p.port}" if p.port else self.host).geturl().rstrip("/")
        self.ep = {"compute": ep.get("compute", ""), "image": ep.get("image", ""),
                   "network": ep.get("network", "") + "/v2.0",
                   "volume": ep.get("volumev3") or ep.get("volumev2") or ep.get("volume", "")}

    def _call(self, method: str, svc: str, path: str, ok=(200, 201, 202, 204), **kw):
        if not self._token or time.time() > self._until:
            self._login()
        try:
            r = self.c.request(method, self.ep[svc] + path, headers={"X-Auth-Token": self._token, **kw.pop("headers", {})}, **kw)
        except httpx.HTTPError as e:
            raise PvcError(f"PowerVC 연결 실패: {type(e).__name__} {e}") from None
        if r.status_code == 404 and 404 in ok:
            return None
        if r.status_code not in ok:
            msg = r.text[:300]
            try:
                j = r.json()
                inner = next(iter(j.values())) if isinstance(j, dict) and len(j) == 1 else j
                msg = (inner.get("message") if isinstance(inner, dict) else None) or msg
            except Exception:
                pass
            raise PvcError(f"PowerVC {r.status_code}: {str(msg).strip()[:300]}")
        if r.status_code == 204 or not r.content:
            return {}
        try:
            return r.json()
        except ValueError:
            return {}

    # ── 조회 ─────────────────────────────────────
    def version(self) -> str:
        self._login()
        return "PowerVC"

    def images(self) -> list:
        return (self._call("GET", "image", "/v2/images?limit=200") or {}).get("images", [])

    def image(self, iid: str):
        return self._call("GET", "image", f"/v2/images/{iid}", ok=(200, 404))

    def flavors(self) -> list:
        return (self._call("GET", "compute", "/flavors/detail") or {}).get("flavors", [])

    def networks(self) -> list:
        return (self._call("GET", "network", "/networks") or {}).get("networks", [])

    def volume_types(self) -> list:
        return (self._call("GET", "volume", "/types") or {}).get("volume_types", [])

    def server(self, sid: str):
        """서버 dict, 없으면 None."""
        r = self._call("GET", "compute", f"/servers/{sid}", ok=(200, 404))
        return r.get("server") if r else None

    def volume(self, vid: str):
        r = self._call("GET", "volume", f"/volumes/{vid}", ok=(200, 404))
        return r.get("volume") if r else None

    # ── 바꾸기 ───────────────────────────────────
    def create_server(self, name: str, image: str, flavor: str, network: str, user_data: str, metadata: dict,
                      fixed_ip: str = "") -> str:
        net = {"uuid": network}
        if fixed_ip:
            net["fixed_ip"] = fixed_ip
        body = {"server": {"name": name, "imageRef": image, "flavorRef": flavor, "networks": [net], "metadata": metadata,
                           "user_data": base64.b64encode(user_data.encode()).decode()}}
        return self._call("POST", "compute", "/servers", json=body)["server"]["id"]

    def stop(self, sid: str):
        """끄기 (기한 지난 테스트 VM — routers/testvm.py expire_check). 이미 꺼져 있으면(409) 그대로."""
        self._call("POST", "compute", f"/servers/{sid}/action", ok=(202, 409), json={"os-stop": None})

    def start(self, sid: str):
        """켜기 (꺼 둔 VM 을 연장할 때). 이미 켜져 있으면(409) 그대로."""
        self._call("POST", "compute", f"/servers/{sid}/action", ok=(202, 409), json={"os-start": None})

    def delete_server(self, sid: str):
        self._call("DELETE", "compute", f"/servers/{sid}", ok=(204, 404))

    def create_volume(self, name: str, gb: int, vtype: str, metadata: dict, multiattach: bool = False) -> str:
        body = {"volume": {"name": name, "size": int(gb), "volume_type": vtype, "metadata": metadata, "multiattach": multiattach}}
        return self._call("POST", "volume", "/volumes", json=body)["volume"]["id"]

    def attach(self, sid: str, vid: str):
        self._call("POST", "compute", f"/servers/{sid}/os-volume_attachments", json={"volumeAttachment": {"volumeId": vid}})

    def detach(self, sid: str, vid: str):
        self._call("DELETE", "compute", f"/servers/{sid}/os-volume_attachments/{vid}", ok=(202, 204, 404))

    def delete_volume(self, vid: str):
        self._call("DELETE", "volume", f"/volumes/{vid}", ok=(202, 204, 404))

    def volume_meta(self, vid: str, meta: dict):
        self._call("POST", "volume", f"/volumes/{vid}/metadata", json={"metadata": meta})

    # ── IP 잡아 두기 (클러스터 서비스 IP) ─────────────
    def create_port(self, network: str, name: str) -> tuple:
        """VM 에 붙이지 않는 포트로 IP 하나를 잡아 둔다 → (포트 id, IP)."""
        p = self._call("POST", "network", "/ports", json={"port": {"network_id": network, "name": name}})["port"]
        return p["id"], next((f["ip_address"] for f in p.get("fixed_ips", [])), "")

    def ports(self, name: str) -> list:
        return (self._call("GET", "network", f"/ports?name={urllib.parse.quote(name)}") or {}).get("ports", [])

    def delete_port(self, pid: str):
        self._call("DELETE", "network", f"/ports/{pid}", ok=(204, 404))


def server_ip(srv: dict, network_name: str = "") -> str:
    """서버 주소 중 첫 IPv4 (네트워크 이름을 주면 그 네트워크에서)."""
    for name, addrs in (srv.get("addresses") or {}).items():
        if network_name and name != network_name:
            continue
        for a in addrs:
            if a.get("version", 4) == 4 and a.get("addr"):
                return a["addr"]
    return ""


def user_data(hostname: str, password: str, extra_cmds=()) -> str:
    """AIX 이미지의 cloud-init(22.1, AIX Toolbox) 용 cloud-config — 호스트 이름·root 비밀번호·SSH 비밀번호 로그인."""
    lines = ["#cloud-config", f"hostname: {hostname}", "chpasswd:", "  list: |", f"    root:{password}", "  expire: false",
             "ssh_pwauth: true"]
    if extra_cmds:
        lines.append("runcmd:")
        lines += [f"  - {json.dumps(c)}" for c in extra_cmds]
    return "\n".join(lines) + "\n"
