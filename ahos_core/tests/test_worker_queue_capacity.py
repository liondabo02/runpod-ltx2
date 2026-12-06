"""300 pending sert sınırı: enqueue + DB trigger + boşalma sonrası normale dönüş.

İzole `tmp_path` SQLite kullanılır; canlı kuyruğa yazılmaz.
"""
from __future__ import annotations

import time

import pytest

from ahos.autonomous_company import (
    MAX_PENDING_MISSIONS,
    PersistentMissionQueue,
    QueueCapacityError,
    QueueStatus,
)
from ahos.queue_recovery import recover


def test_pending_cap_blocks_then_recovers_after_drain(tmp_path):
    queue = PersistentMissionQueue(str(tmp_path / "cap.db"))
    assert MAX_PENDING_MISSIONS == 300

    for index in range(MAX_PENDING_MISSIONS):
        queue.enqueue(mission_id=f"cap:{index:03d}", objective="dolgu",
                      primary_department="studio")
    pending = queue.list(statuses=[QueueStatus.PENDING])
    assert len(pending) == MAX_PENDING_MISSIONS  # tam sınırda kabul

    with pytest.raises(QueueCapacityError):
        queue.enqueue(mission_id="cap:overflow", objective="tasma",
                      primary_department="studio")
    assert queue.get("cap:overflow") is None, "reddedilen görev kaydı oluşmamalı"
    assert queue.get("cap:000") is not None, "mevcut görevler korunmalı"

    # Bir görev alındığında (RUNNING) yer açılır.
    job = queue.claim_next(owner="w-drain", lease_seconds=30)
    assert job is not None
    assert queue.enqueue(mission_id="cap:after-claim", objective="yer açıldı",
                         primary_department="studio").status is QueueStatus.PENDING

    # Kuyruğu boşalt: kalan tüm görevler terminal FAILED'a düşer (max_attempts=1).
    drained = 0
    while True:
        claimed = queue.claim_next(owner="w-drain", lease_seconds=30)
        if claimed is None:
            break
        status = queue.fail(claimed.mission_id, owner="w-drain", error="drain",
                            retry_delay_seconds=0)
        assert status is QueueStatus.FAILED
        drained += 1
    assert drained >= MAX_PENDING_MISSIONS - 1
    assert queue.list(statuses=[QueueStatus.PENDING]) == ()

    # Boşaldıktan sonra yeni görev kabulü otomatik normale döner.
    fresh = queue.enqueue(mission_id="cap:fresh", objective="yeni", primary_department="studio")
    assert fresh.status is QueueStatus.PENDING
    assert len(queue.list(statuses=[QueueStatus.PENDING])) == 1


def _fill(queue, count: int, prefix: str, *, max_attempts: int = 1) -> None:
    for index in range(count):
        queue.enqueue(mission_id=f"{prefix}:{index:03d}", objective="dolgu",
                      primary_department="studio", max_attempts=max_attempts)


def test_running_failure_at_capacity_goes_blocked_then_requeued(tmp_path):
    """300 pending iken RUNNING görev başarısız olursa trigger patlamaz: BLOCKED'a düşer."""
    queue = PersistentMissionQueue(str(tmp_path / "retry.db"))
    _fill(queue, MAX_PENDING_MISSIONS - 1, "r")
    queue.enqueue(mission_id="r:retryable", objective="retry adayı",
                  primary_department="studio", max_attempts=2)
    claimed = queue.claim_next(owner="w1", lease_seconds=30, mission_id="r:retryable")
    assert claimed is not None and claimed.attempts == 1
    queue.enqueue(mission_id="r:refill", objective="doldur", primary_department="studio")
    assert len(queue.list(statuses=[QueueStatus.PENDING])) == MAX_PENDING_MISSIONS

    status = queue.fail("r:retryable", owner="w1", error="motor hatası",
                        retry_delay_seconds=0)
    assert status is QueueStatus.BLOCKED, "retry PENDING'e zorlanmamalı (trigger)"
    row = queue.get("r:retryable")
    assert row.status is QueueStatus.BLOCKED
    assert row.attempts == 1, "deneme kaydı korunmalı"
    assert row.lease_owner is None, "kira bırakılmalı"
    assert row.last_error.startswith("retry_deferred_pending_capacity")

    # Kapasite hâlâ dolu: geri alma yok, görev kaybolmaz.
    assert recover(queue)["requeued_blocked"] == 0
    assert queue.get("r:retryable").status is QueueStatus.BLOCKED

    # Bir görev terminale düşünce yer açılır → kurtarma geri kuyruklar.
    job = queue.claim_next(owner="w2", lease_seconds=30)
    assert job is not None
    queue.fail(job.mission_id, owner="w2", error="bitti", retry_delay_seconds=0)
    assert recover(queue)["requeued_blocked"] == 1
    row = queue.get("r:retryable")
    assert row.status is QueueStatus.PENDING and row.attempts == 1
    again = queue.claim_next(owner="w3", lease_seconds=30, mission_id="r:retryable")
    assert again is not None and again.attempts == 2


def test_expired_lease_at_full_capacity_does_not_stall_claims(tmp_path):
    """300 pending + süresi geçmiş lease: claim çağrısı kilitlenmemeli."""
    queue = PersistentMissionQueue(str(tmp_path / "stall.db"))
    _fill(queue, MAX_PENDING_MISSIONS, "s")
    claimed = queue.claim_next(owner="w1", lease_seconds=5, mission_id="s:000")
    assert claimed is not None
    queue.enqueue(mission_id="s:refill", objective="doldur", primary_department="studio")
    assert len(queue.list(statuses=[QueueStatus.PENDING])) == MAX_PENDING_MISSIONS

    with queue._connect() as conn:  # noqa: SLF001 - test kurulumu
        conn.execute("UPDATE missions SET lease_until=? WHERE mission_id=?",
                     (time.time() - 60, "s:000"))

    # Kapasite dolu: kurtarma geri açamaz, ama görevi kaybetmez (ertelenir).
    report = recover(queue)
    assert report["expired_leases"] == 0
    assert report["capacity_deferred"] == 1
    assert queue.get("s:000").status is QueueStatus.RUNNING

    nxt = queue.claim_next(owner="w2", lease_seconds=30)
    assert nxt is not None, "kapasite doluyken claim kilitlenmemeli"
    assert nxt.mission_id != "s:000"
    assert queue.get("s:000").status is QueueStatus.RUNNING  # ertelenir, kaybolmaz

    queue.fail(nxt.mission_id, owner="w2", error="bitti", retry_delay_seconds=0)
    report = recover(queue)
    assert report["expired_leases"] == 1
    assert queue.get("s:000").status is QueueStatus.PENDING
    assert queue.get("s:000").lease_owner is None
