"""300 pending sert sınırı: enqueue + DB trigger + boşalma sonrası normale dönüş.

İzole `tmp_path` SQLite kullanılır; canlı kuyruğa yazılmaz.
"""
from __future__ import annotations

import pytest

from ahos.autonomous_company import (
    MAX_PENDING_MISSIONS,
    PersistentMissionQueue,
    QueueCapacityError,
    QueueStatus,
)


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


def test_pending_cap_blocks_running_to_pending_retry_at_full_capacity(tmp_path):
    """Sınır doluyken RUNNING -> PENDING (retry) dönüşü de engellenir (DB trigger)."""
    queue = PersistentMissionQueue(str(tmp_path / "cap2.db"))
    for index in range(MAX_PENDING_MISSIONS - 1):
        queue.enqueue(mission_id=f"cap2:{index:03d}", objective="dolgu",
                      primary_department="studio")
    queue.enqueue(mission_id="cap2:retryable", objective="retry adayı",
                  primary_department="studio", max_attempts=2)
    assert len(queue.list(statuses=[QueueStatus.PENDING])) == MAX_PENDING_MISSIONS

    claimed = queue.claim_next(owner="w-cap", lease_seconds=30, mission_id="cap2:retryable")
    assert claimed is not None and claimed.attempts == 1

    # pending 299 -> yeni görevle yeniden 300
    queue.enqueue(mission_id="cap2:refill", objective="tekrar doldur",
                  primary_department="studio")
    assert len(queue.list(statuses=[QueueStatus.PENDING])) == MAX_PENDING_MISSIONS

    # attempts < max_attempts olduğu için fail() PENDING'e döndürmek ister; trigger engeller.
    with pytest.raises(Exception):
        queue.fail("cap2:retryable", owner="w-cap", error="retry", retry_delay_seconds=0)
    assert queue.get("cap2:retryable").status is QueueStatus.RUNNING
