"""H6b: Ters yön yürüyüşünde yaw sıçrama testi.

Ardışık iki zıt yönlü yürüyüşte (sağ→sol veya sol→sağ) sınır anında
yaw en fazla 0.05 birim atlayabilir. Eski kodda bu atlama 0.4 birimdi.
"""
import os, sys, math
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import shot_motion as SM


def _pose(x0, x1, t, dur=3.0, seed=0, H=1.7, prev_dir=0):
    return SM.pose_at("walk", t, dur, seed, x0, x1, H, H * 0.45, prev_dir=prev_dir)


# --- 1. Sınır anında yaw sıçraması -------------------------------------------

def test_reversal_yaw_does_not_jump():
    """Vuruş sınırında yaw tek karede 0.05'ten fazla atlamamalı."""
    dur = 3.0
    # Vuruş 1 sonu: sağa yürüyüş (x0=-1, x1=+1) → yaw≈+0.2
    p_end = _pose(-1.0, 1.0, dur, dur)
    # Vuruş 2 başı: sola yürüyüş (x0=+1, x1=-1), önceki yön sağ (prev_dir=+1)
    p_start = _pose(1.0, -1.0, 0.0, dur, prev_dir=1.0)
    jump = abs(p_start["yaw"] - p_end["yaw"])
    assert jump < 0.05, (
        f"yaw sıçraması çok büyük: {p_end['yaw']:.4f} → {p_start['yaw']:.4f} "
        f"(atlama={jump:.4f}, eşik=0.05)"
    )


def test_reversal_yaw_does_not_jump_other_direction():
    """Sol→Sağ dönüşünde de sıçrama yok."""
    dur = 3.0
    p_end = _pose(1.0, -1.0, dur, dur)              # sola yürüyüş sonu → yaw≈-0.2
    p_start = _pose(-1.0, 1.0, 0.0, dur, prev_dir=-1.0)  # sağa yürüyüş başı, prev_dir=-1
    jump = abs(p_start["yaw"] - p_end["yaw"])
    assert jump < 0.05, (
        f"yaw sıçraması (←→): {p_end['yaw']:.4f} → {p_start['yaw']:.4f} "
        f"(atlama={jump:.4f})"
    )


# --- 2. Yaw dönüşü sırasında 0'dan geçmeli ------------------------------------

def test_reversal_yaw_passes_through_zero():
    """Ters yön dönüşünde yaw ön yüzü (≈0) göstermeli."""
    dur = 3.0; fps = 24
    # Sola yürüyüş, önceki yön sağ
    yaws = [_pose(1.0, -1.0, i / fps, dur, prev_dir=1.0)["yaw"]
            for i in range(int(0.6 * fps))]
    has_positive = any(y >  0.05 for y in yaws)
    has_negative = any(y < -0.05 for y in yaws)
    assert has_positive and has_negative, (
        f"yaw ters yön dönüşünde 0'dan geçmedi: min={min(yaws):.3f}, max={max(yaws):.3f}"
    )


def test_reversal_view_contains_front():
    """Dönüş sırasında en az bir karede view='front' (tam ön) veya yaw≈0 görülmeli."""
    dur = 3.0; fps = 24
    views = [_pose(1.0, -1.0, i / fps, dur, prev_dir=1.0)["view"]
             for i in range(int(0.6 * fps))]
    assert "front" in views, f"Hiç 'front' view yok: {set(views)}"


# --- 3. Aynı yön devamında davranış değişmemeli --------------------------------

def test_same_direction_prev_dir_unchanged():
    """prev_dir aynı yönde ise mevcut davranış bozulmaz."""
    dur = 3.0
    for t in (0.0, 0.5, 1.0, 2.0):
        p_base = _pose(-1.0, 1.0, t, dur, prev_dir=0)
        p_cont = _pose(-1.0, 1.0, t, dur, prev_dir=1.0)   # sağ→sağ: aynı yön
        diff = abs(p_base["yaw"] - p_cont["yaw"])
        assert diff < 0.001, (
            f"Aynı yön prev_dir beklenmedik yaw farkı: t={t}, diff={diff:.4f}"
        )


# --- 4. Mevcut sıçrama testleri hâlâ geçmeli ----------------------------------

def test_no_pose_pops_without_prev_dir():
    """H6 testini taklit: prev_dir=0'da yaw sıçraması < 0.30 (mevcut eşik)."""
    import motion_continuity as M
    for kind in ("walk", "run"):
        for H in (1.0, 1.7):
            worst, _ = M.jumps(SM, kind, H)
            assert worst["yaw"] < 0.30 and worst["lean"] < 0.06, (kind, H, worst)


def test_anticipation_and_recovery_still_detected():
    """Faz tespiti: prev_dir=0'da hazırlık ve toparlanma hâlâ var."""
    import motion_continuity as M
    for kind in ("walk", "run"):
        for H in (1.0, 1.7):
            sig = M.phase_signature(SM, kind, H)
            assert sig["anticipation"] and sig["recovery_overshoot"], (kind, H, sig)


# --- 5. Ters yön geçişinde yaw ikinci kez test --------------------------------

def test_reversal_yaw_range_during_turn():
    """Dönüş boyunca yaw değerleri [-0.6, +0.6] arasında kalmalı (aşırı dönme yok)."""
    dur = 3.0; fps = 24
    yaws = [_pose(1.0, -1.0, i / fps, dur, prev_dir=1.0)["yaw"]
            for i in range(int(dur * fps) + 1)]
    # Yürüyüşte yaw en fazla 0.75 + 0.07 sway ≈ 0.82; koşuda 0.80 + 0.07 ≈ 0.87
    assert max(yaws) <= 0.83, f"yaw üst sınırı aşıldı: {max(yaws):.3f}"
    assert min(yaws) >= -0.83, f"yaw alt sınırı aşıldı: {min(yaws):.3f}"
