"""ANI-05: Takip ve bindirme (saç, kulak, giysi gecikmesi) testleri."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))

from shot_motion import pose_at, follow_through

H = 1.8
HIP = H * 0.45
DUR = 4.0
SEED = 42


def _ft(kind, t, x0=0.0, x1=1.8):
    return follow_through(pose_at, t, DUR, SEED, x0, x1, H, HIP, kind=kind)


def test_idle_trail_not_active():
    r = _ft("idle", 2.0, x0=0.0, x1=0.0)
    assert not r["trail_active"]


def test_walk_trail_active():
    r = _ft("walk", 1.0)
    assert r["trail_active"]


def test_cloth_lag_greater_than_hair_lag_during_walk():
    r = _ft("walk", 1.0)
    assert abs(r["cloth_lag"]) >= abs(r["hair_lag"])


def test_t0_lag_zero():
    r = _ft("walk", 0.0)
    assert r["hair_lag"] == 0.0
    assert r["ear_lag"] == 0.0
    assert r["cloth_lag"] == 0.0


def test_negative_t_clamped():
    # max(0.0, t - trail) must not raise
    r = _ft("walk", -0.5)
    assert isinstance(r["hair_lag"], float)


def test_lag_values_are_floats():
    r = _ft("run", 1.5)
    assert all(isinstance(r[k], float) for k in ("hair_lag", "ear_lag", "cloth_lag"))


def test_dict_has_four_keys():
    r = _ft("idle", 1.0, x0=0.0, x1=0.0)
    assert set(r) == {"hair_lag", "ear_lag", "cloth_lag", "trail_active"}


def test_run_cloth_lag_nonzero():
    # run with actual movement produces nonzero cloth lag
    rr = _ft("run", 1.0)
    assert abs(rr["cloth_lag"]) > 0.0


def test_sit_trail_not_active():
    r = _ft("sit", 1.0, x0=0.0, x1=0.0)
    assert not r["trail_active"]


def test_no_value_error():
    try:
        _ft("jump", 2.5)
    except ValueError:
        raise AssertionError("follow_through ValueError fırlattı")
