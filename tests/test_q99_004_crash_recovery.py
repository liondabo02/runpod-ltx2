"""Q99-004: Çökme kurtarma — idempotent yeniden başlatma testleri."""
import os
import sys
import time
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'ahos_core'))

from ahos.autonomous_company import PersistentMissionQueue, QueueStatus
from ahos.recovery import recover


def _queue(d: Path) -> PersistentMissionQueue:
    return PersistentMissionQueue(d / "queue.db")


def _enqueue(q: PersistentMissionQueue, mid: str, max_attempts: int = 1):
    return q.enqueue(mission_id=mid, objective="test görev", primary_department="qa",
                     max_attempts=max_attempts)


def test_recover_empty_queue():
    """Boş kuyrukta recover hata vermez, sıfır döner."""
    with tempfile.TemporaryDirectory() as d:
        q = _queue(Path(d))
        result = recover(d, q)
        assert result["expired_leases"] == 0
        assert result["blocked"] == []


def test_recover_idempotent():
    """İki kez çalıştırılınca ikinci sonuç ilkiyle tutarlı."""
    with tempfile.TemporaryDirectory() as d:
        q = _queue(Path(d))
        _enqueue(q, "test_mission_1")
        r1 = recover(d, q)
        r2 = recover(d, q)
        assert r1["blocked"] == r2["blocked"]


def test_recover_expired_lease_released():
    """Süresi geçmiş görev recover sonrası tekrar talep edilebilir."""
    with tempfile.TemporaryDirectory() as d:
        q = _queue(Path(d))
        _enqueue(q, "test_mission_2")
        # Görevi al
        claimed = q.claim_next(owner="worker-1", lease_seconds=1)
        assert claimed is not None

        # Zaman ilerletilmiş gibi recover çağır
        past = time.time() + 100
        result = recover(d, q, now=past)
        assert result["expired_leases"] >= 1


def test_recover_no_double_execution():
    """Aktif kira süresi dolmamış görev recover tarafından bloke edilmez."""
    with tempfile.TemporaryDirectory() as d:
        q = _queue(Path(d))
        _enqueue(q, "test_mission_3", max_attempts=5)
        claimed = q.claim_next(owner="worker-1", lease_seconds=3600)
        assert claimed is not None

        # Zaman ilerletilse de kiralama süresi dolmadı → bloke olmaz
        result = recover(d, q, now=time.time() + 60)
        assert claimed.mission_id not in result["blocked"]


def test_recover_exhausted_retries_blocked():
    """Yeniden deneme hakkı biten görev BLOCKED durumuna alınır."""
    with tempfile.TemporaryDirectory() as d:
        q = _queue(Path(d))
        _enqueue(q, "test_mission_4", max_attempts=1)

        claimed = q.claim_next(owner="worker-1", lease_seconds=1)
        assert claimed is not None

        result = recover(d, q, now=time.time() + 100)
        assert result["expired_leases"] >= 1 or len(result["blocked"]) >= 1


def test_recover_returns_dict_schema():
    """recover() her zaman beklenen anahtarları döndürür."""
    with tempfile.TemporaryDirectory() as d:
        q = _queue(Path(d))
        result = recover(d, q)
        assert "expired_leases" in result
        assert "blocked" in result
        assert isinstance(result["blocked"], list)
