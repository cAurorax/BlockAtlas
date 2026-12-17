"""Machine-local Radmin controls and LAN address discovery. No Minecraft processes."""

from __future__ import annotations

import ipaddress
import os
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Literal

import psutil
from fastapi import Depends, HTTPException, Request

SERVICE = "RvControlSvc"
RADMIN_DOWNLOAD = "https://www.radmin-vpn.com/"
_control = threading.Lock()
LAN_RANGES = tuple(ipaddress.IPv4Network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def _require_local(request: Request):
    host = request.client.host if request.client else ""
    origin = request.headers.get("origin")
    if host not in ("127.0.0.1", "::1", "localhost") or (
        origin and origin != str(request.base_url).rstrip("/")
    ):
        raise HTTPException(403, "仅允许在本机联机大厅操作虚拟局域网")


def _service():
    if os.name != "nt":
        return None
    try:
        return psutil.win_service_get(SERVICE)
    except psutil.NoSuchProcess:
        return None
    except (psutil.Error, OSError) as exc:
        raise HTTPException(503, "无法读取 Radmin VPN 服务状态，请检查系统权限") from exc


def _gui(service):
    try:
        command = service.binpath().strip()
        executable = command.split('"')[1] if command.startswith('"') else command.split(" /")[0]
        path = Path(executable)
        if path.is_absolute() and path.name.lower() == "rvcontrolsvc.exe":
            gui = path.with_name("RvRvpnGui.exe")
            if gui.is_file():
                return gui
    except (psutil.Error, OSError):
        pass
    return None


def _addresses():
    virtual, lan, secondary = [], [], []
    statuses = psutil.net_if_stats()
    for name, addresses in psutil.net_if_addrs().items():
        if name not in statuses or not statuses[name].isup:
            continue
        for address in addresses:
            if address.family != socket.AF_INET:
                continue
            ip = ipaddress.IPv4Address(address.address)
            if ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast:
                continue
            if "radmin" in name.lower():
                virtual.append(str(ip))
            elif any(ip in network for network in LAN_RANGES):
                # Prefer physical NICs to VM switches when both have private addresses.
                group = secondary if name.lower().startswith(("vethernet", "vmware", "virtualbox")) else lan
                group.append(str(ip))
    return virtual, lan + secondary


def status():
    service = _service()
    try:
        state = service.status() if service else "missing"
        virtual, lan = _addresses()
    except (psutil.Error, OSError) as exc:
        raise HTTPException(503, "读取网络状态失败，请重新检测") from exc
    return {
        "radmin": {
            "supported": os.name == "nt",
            "installed": service is not None,
            "state": state,
            "can_open": bool(service and _gui(service)),
            "address": virtual[0] if virtual and state == "running" else "",
            "download_url": RADMIN_DOWNLOAD,
        },
        "lan_addresses": lan,
    }


def _change_service(action):
    # Use the caller's existing permissions only, with fixed service commands.
    tool = str(Path(os.environ["SystemRoot"]) / "System32" / "sc.exe")
    verb = {"start": "start", "stop": "stop"}[action]
    result = subprocess.run(
        [tool, verb, SERVICE], timeout=8, creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True
    )
    if result.returncode == 5:
        raise HTTPException(403, "当前权限无法切换系统服务，请打开 Radmin VPN，点击电源按钮后刷新状态")
    if result.returncode not in (0, 1056, 1062):
        raise HTTPException(409, f"Radmin VPN 控制失败（Windows {result.returncode}），请打开 Radmin 检查")


def control(action):
    if not _control.acquire(blocking=False):
        raise HTTPException(409, "正在切换网络，请稍候")
    try:
        service = _service()
        if not service:
            raise HTTPException(409, "未检测到 Radmin VPN，请先安装或使用本地局域网")
        if action == "open":
            gui = _gui(service)
            if not gui:
                raise HTTPException(409, "找不到 Radmin VPN 窗口，请从开始菜单打开")
            os.startfile(str(gui))
        else:
            wanted = "running" if action == "start" else "stopped"
            if service.status() != wanted:
                _change_service(action)
                for _ in range(40):
                    if service.status() == wanted:
                        break
                    time.sleep(0.25)
                else:
                    raise HTTPException(409, "Radmin VPN 尚未完成切换，请检查软件并刷新状态")
        return status()
    except (psutil.Error, OSError, subprocess.TimeoutExpired) as exc:
        raise HTTPException(503, "无法控制 Radmin VPN，请打开软件手动操作并刷新状态") from exc
    finally:
        _control.release()


def install(app, current):
    @app.get("/api/coop/status")
    def network_status(request: Request, user=Depends(current)):
        _require_local(request)
        return status()

    @app.post("/api/coop/radmin/{action}")
    def network_action(action: Literal["start", "stop", "open"], request: Request, user=Depends(current)):
        _require_local(request)
        return control(action)
