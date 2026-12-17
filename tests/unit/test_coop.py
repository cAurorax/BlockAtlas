"""Virtual LAN lifecycle. All OS operations are simulated."""

import socket
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from atlas.coop import server as coop


@pytest.fixture
def lobby(monkeypatch):
    app = FastAPI()
    coop.install(app, lambda: {"id": 1})
    service = Mock()
    service.status.return_value = "stopped"
    monkeypatch.setattr(coop, "_service", lambda: service)
    monkeypatch.setattr(coop, "_gui", lambda service: None)
    monkeypatch.setattr(coop, "_addresses", lambda: (["26.10.1.2"], ["192.168.0.5"]))
    calls = []

    def transition(action):
        calls.append(action)
        service.status.return_value = {"start": "running", "stop": "stopped"}[action]

    monkeypatch.setattr(coop, "_change_service", transition)
    with TestClient(app, client=("127.0.0.1", 55000)) as client:
        yield client, service, calls


def test_network_only(lobby):
    c, service, calls = lobby
    assert c.get("/api/coop/status").json()["radmin"]["address"] == ""
    for _ in range(2):
        assert c.post("/api/coop/radmin/start").json()["radmin"]["address"] == "26.10.1.2"
    for _ in range(2):
        assert c.post("/api/coop/radmin/stop").json()["radmin"]["state"] == "stopped"
    assert calls == ["start", "stop"]
    service.status.return_value = "running"
    assert c.get("/api/coop/status").json()["radmin"]["state"] == "running"


def test_offline_and_permissions(lobby, monkeypatch):
    c, _, calls = lobby
    monkeypatch.setattr(coop, "_service", lambda: None)
    assert not c.get("/api/coop/status").json()["radmin"]["installed"]
    assert c.post("/api/coop/radmin/start").status_code == 409
    assert c.post("/api/coop/radmin/stop").status_code == 409
    assert not calls


def test_local_only(lobby):
    c, _, calls = lobby
    assert c.post("/api/coop/radmin/start", headers={"Origin": "https://elsewhere.test"}).status_code == 403
    remote = TestClient(c.app, client=("192.168.0.3", 5000))
    assert remote.post("/api/coop/radmin/stop").status_code == 403
    assert remote.get("/api/coop/status").status_code == 403
    assert c.post("/api/coop/radmin/restart").status_code == 422
    assert not calls


def test_timeout_and_concurrency(lobby, monkeypatch):
    c, _, _ = lobby
    monkeypatch.setattr(coop, "_change_service", lambda action: None)
    monkeypatch.setattr(coop.time, "sleep", lambda n: None)
    assert c.post("/api/coop/radmin/start").status_code == 409
    with coop._control:
        assert c.post("/api/coop/radmin/start").status_code == 409
    assert c.post("/api/coop/radmin/stop").is_success


def test_service_permissions(monkeypatch, tmp_path):
    monkeypatch.setenv("SystemRoot", str(tmp_path))
    monkeypatch.setattr(coop.subprocess, "CREATE_NO_WINDOW", 0, raising=False)
    run = Mock(return_value=SimpleNamespace(returncode=5))
    monkeypatch.setattr(coop.subprocess, "run", run)
    with pytest.raises(HTTPException) as exc:
        coop._change_service("start")
    assert exc.value.status_code == 403 and "电源" in exc.value.detail
    assert run.call_args.args[0] == [str(tmp_path / "System32" / "sc.exe"), "start", "RvControlSvc"]


def test_network_adapters(monkeypatch):
    def addr(ip):
        return [SimpleNamespace(family=socket.AF_INET, address=ip)]

    addresses = {
        "Local": addr("127.0.0.1"),
        "Proxy": addr("198.18.0.1"),
        "vEthernet (WSL)": addr("172.20.0.1"),
        "Other": addr("169.254.32.4"),
        "VPN": addr("10.1.1.2"),
        "Radmin VPN": addr("26.10.1.2"),
        "Wi-Fi": addr("192.168.1.17"),
    }
    monkeypatch.setattr(coop.psutil, "net_if_addrs", lambda: addresses)
    monkeypatch.setattr(
        coop.psutil, "net_if_stats", lambda: {k: SimpleNamespace(isup=k != "VPN") for k in addresses}
    )
    assert coop._addresses() == (["26.10.1.2"], ["192.168.1.17", "172.20.0.1"])


def test_open_only_registered_gui(lobby, monkeypatch, tmp_path):
    c, service, calls = lobby
    service.binpath.return_value = f'"{tmp_path / "RvControlSvc.exe"}" /service'
    assert c.post("/api/coop/radmin/open").status_code == 409
    gui = tmp_path / "RvRvpnGui.exe"
    gui.touch()
    monkeypatch.setattr(coop, "_gui", lambda service: gui)
    opened = Mock()
    monkeypatch.setattr(coop.os, "startfile", opened, raising=False)
    assert c.post("/api/coop/radmin/open").is_success
    opened.assert_called_once_with(str(gui))
    assert not calls
