"""Focused smoke coverage for the remaining standalone portfolio projects."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]


def load_module(project: str, filename: str, module_name: str):
    path = ROOT / project / filename
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def test_cybersecurity_center_ingest_is_idempotent_and_notes_close_alerts(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SECURITY_CENTER_DB", str(tmp_path / "security.db"))
    module = load_module("personal-cybersecurity-center", "app.py", "audit_security_center")
    sample = ROOT / "security-log-analyzer" / "sample-auth.log"

    module.ingest(sample)
    assert "Imported" in capsys.readouterr().out
    module.ingest(sample)
    assert "Already imported" in capsys.readouterr().out

    with sqlite3.connect(tmp_path / "security.db") as db:
        assert db.execute("SELECT count(*) FROM alerts WHERE status='open'").fetchone()[0] == 2

    monkeypatch.setattr(sys, "argv", ["app.py", "note", "1", "Reviewed synthetic alert"])
    module.main()
    with sqlite3.connect(tmp_path / "security.db") as db:
        assert db.execute("SELECT status,note FROM alerts WHERE id=1").fetchone() == (
            "reviewed", "Reviewed synthetic alert"
        )


def test_network_diagnostics_resolve_localhost_without_network_scanning():
    module = load_module("network-diagnostics", "diagnose.py", "audit_network_diagnostics")
    result = module.run("localhost")
    assert result["host"] == "localhost"
    assert result["checks"][0]["name"] == "dns"
    assert result["checks"][0]["ok"]
    assert result["checks"][0]["addresses"]


def test_helpdesk_returns_cited_answers_and_persists_tickets(tmp_path):
    module = load_module("ai-it-helpdesk", "app.py", "audit_helpdesk")
    module.DB = str(tmp_path / "helpdesk.db")
    with TestClient(module.app) as client:
        answer = client.post("/ask", json={"question": "Wi-Fi has no internet"})
        assert answer.status_code == 200
        assert answer.json()["sources"][0]["id"] == "net-001"
        ticket = client.post("/tickets", json={
            "title": "Wi-Fi issue", "description": "Cannot connect to office Wi-Fi"
        })
        assert ticket.status_code == 200
        assert client.get("/tickets").json()[0]["id"] == ticket.json()["id"]


def test_pc_health_monitor_saves_a_snapshot_and_history(tmp_path, monkeypatch):
    module = load_module("pc-health-monitor", "monitor.py", "audit_pc_health")
    monkeypatch.setenv("PC_HEALTH_DB", str(tmp_path / "health.db"))
    snapshot = module.snapshot()
    assert snapshot["hostname"]
    assert snapshot["captured_at"]
    module.save(snapshot)
    with sqlite3.connect(tmp_path / "health.db") as db:
        stored = json.loads(db.execute("SELECT data FROM snapshots").fetchone()[0])
    assert stored["captured_at"] == snapshot["captured_at"]


def test_vulnerability_dashboard_imports_and_triages_sample_records(tmp_path, monkeypatch, capsys):
    module = load_module("vulnerability-dashboard", "cve.py", "audit_vulnerability_dashboard")
    module.DB = str(tmp_path / "cves.db")
    sample = ROOT / "vulnerability-dashboard" / "sample-cves.json"
    monkeypatch.setattr(sys, "argv", ["cve.py", "import", str(sample)])
    module.main()
    assert "Imported 2" in capsys.readouterr().out

    monkeypatch.setattr(sys, "argv", ["cve.py", "triage", "CVE-2024-0001", "investigating", "Check vendor advisory"])
    module.main()
    assert "Updated" in capsys.readouterr().out
    with sqlite3.connect(tmp_path / "cves.db") as db:
        assert db.execute("SELECT status,note FROM cves WHERE id='CVE-2024-0001'").fetchone() == (
            "investigating", "Check vendor advisory"
        )


def test_asset_management_crud_search_audit_and_duplicate_guard(tmp_path):
    module = load_module("it-asset-management", "app.py", "audit_asset_management")
    module.DB = str(tmp_path / "assets.db")
    asset = {"tag": "LAP-TEST", "name": "Training Laptop", "category": "laptop", "serial": "SYNTHETIC-001"}
    with TestClient(module.app) as client:
        created = client.post("/assets", json=asset)
        assert created.status_code == 201
        assert client.get("/assets?q=Training").json()[0]["tag"] == "LAP-TEST"
        updated = client.patch("/assets/LAP-TEST", json={"status": "assigned", "assigned_to": "demo-user"})
        assert updated.json()["status"] == "assigned"
        assert client.get("/audit?tag=LAP-TEST").json()
        assert client.post("/assets", json=asset).status_code == 409


def test_sysadmin_backup_and_android_passwd_fallback(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "sample.txt").write_text("synthetic backup fixture\n", encoding="utf-8")
    result = subprocess.run(
        ["bash", str(ROOT / "sys-admin-scripts/scripts/backup.sh"), str(source), str(tmp_path / "backups")],
        check=True, capture_output=True, text=True,
    )
    archive_path = Path(result.stdout.strip().split(": ", 1)[1])
    with tarfile.open(archive_path, "r:gz") as archive:
        assert archive.extractfile("source/sample.txt").read() == b"synthetic backup fixture\n"

    report = load_module("sys-admin-scripts", "scripts/user-report.py", "audit_user_report")
    passwd = tmp_path / "passwd"
    passwd.write_text("demo:x:1234:1234:Demo User:/home/demo:/bin/sh\nmalformed\n", encoding="utf-8")
    monkeypatch.setattr(report.pwd, "getpwall", None, raising=False)
    monkeypatch.setattr(report, "PASSWD_FILE", str(passwd))
    assert report.get_users() == [{"name": "demo", "uid": 1234, "home": "/home/demo", "shell": "/bin/sh"}]


def test_vulnerable_web_lab_binds_only_to_loopback():
    compose = (ROOT / "vuln-web-lab/docker-compose.yml").read_text(encoding="utf-8")
    assert '"127.0.0.1:3000:3000"' in compose
    assert '"3000:3000"' not in compose


def test_linear_regression_fits_a_simple_line():
    pytest.importorskip("numpy", reason="Install ml-from-scratch/requirements.txt to run this project")
    module = load_module("ml-from-scratch", "ml/linear_regression.py", "audit_linear_regression")
    model = module.LinearRegressionGD(lr=0.1, epochs=1000)
    model.fit([[0], [1], [2], [3]], [1, 3, 5, 7])
    assert abs(model.predict([[4]])[0] - 9) < 0.01
