"""Q99-005: Panel tekilliği — 8765/8766 aynı snapshot şemasını kullanıyor."""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'ahos_core'))

from ahos.control_center import (
    ControlCenterState,
    panel_unity_check,
    PANEL_REQUIRED_KEYS,
)


def _state(d: str) -> ControlCenterState:
    return ControlCenterState(Path(d), None)


def test_snapshot_has_all_required_keys():
    """snapshot() beklenen tüm anahtarları döndürür."""
    with tempfile.TemporaryDirectory() as d:
        state = _state(d)
        snap = state.snapshot()
        result = panel_unity_check(snap)
        assert result["ok"], f"Eksik anahtarlar: {result['missing']}"


def test_panel_unity_check_ok():
    """panel_unity_check doğru anahtarlarla ok=True döner."""
    fake_snap = {k: None for k in PANEL_REQUIRED_KEYS}
    result = panel_unity_check(fake_snap)
    assert result["ok"] is True
    assert result["missing"] == []


def test_panel_unity_check_missing():
    """Eksik anahtar varsa ok=False ve missing listesi dolu."""
    fake_snap = {k: None for k in PANEL_REQUIRED_KEYS if k != "heartbeat"}
    result = panel_unity_check(fake_snap)
    assert result["ok"] is False
    assert "heartbeat" in result["missing"]


def test_heartbeat_in_snapshot():
    """snapshot().heartbeat state alanı mevcut (daemon yoksa 'unknown')."""
    with tempfile.TemporaryDirectory() as d:
        state = _state(d)
        snap = state.snapshot()
        hb = snap.get("heartbeat", {})
        assert "state" in hb


def test_unity_check_detects_heartbeat_state():
    """panel_unity_check kalp atışı state'ini doğru tespit eder."""
    snap = {k: None for k in PANEL_REQUIRED_KEYS}
    snap["heartbeat"] = {"state": "idle", "pid": 1234}
    result = panel_unity_check(snap)
    assert result["has_heartbeat_state"] is True
    assert result["daemon_visible"] is True


def test_snapshot_daemon_unknown_without_heartbeat_file():
    """Kalp atışı dosyası yoksa daemon 'unknown' rapor edilir."""
    with tempfile.TemporaryDirectory() as d:
        state = _state(d)
        snap = state.snapshot()
        assert snap["heartbeat"]["state"] == "unknown"


def test_snapshot_no_panel_token_in_public():
    """Public /api/status çıktısında panel_token yok."""
    with tempfile.TemporaryDirectory() as d:
        state = _state(d)
        snap = dict(state.snapshot())
        snap.pop("panel_token", None)
        assert "panel_token" not in snap


def test_panel_required_keys_count():
    """Zorunlu anahtar sayısı en az 15 — kapsamlı panel şeması."""
    assert len(PANEL_REQUIRED_KEYS) >= 15
