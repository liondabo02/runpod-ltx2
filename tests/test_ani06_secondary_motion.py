"""ANI-06: İkincil hareket testleri."""
import sys, os, math
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
from shot_motion import secondary_motion

def test_walk_bounce_nonzero():
    r = secondary_motion("walk", 1.0, 42)
    assert r["body_bounce"] != 0.0

def test_run_bounce_greater_than_walk():
    rw = secondary_motion("walk", 1.0, 42)
    rr = secondary_motion("run",  1.0, 42)
    assert abs(rr["body_bounce"]) >= abs(rw["body_bounce"])

def test_idle_tremor_nonzero():
    r = secondary_motion("idle", 1.0, 42)
    assert r["hand_tremor"] != 0.0

def test_dance_sway_nonzero():
    r = secondary_motion("dance", 1.0, 42)
    assert r["shoulder_sway"] != 0.0

def test_sit_bounce_zero():
    r = secondary_motion("sit", 1.0, 42)
    assert r["body_bounce"] == 0.0

def test_breath_always_nonzero():
    for kind in ("walk", "run", "idle", "sit", "dance"):
        r = secondary_motion(kind, 1.0, 42)
        assert r["breath_cycle"] != 0.0, f"breath_cycle == 0 for kind={kind}"

def test_acting_zero_all_near_zero():
    r = secondary_motion("walk", 1.0, 42, acting=0.0)
    assert all(abs(v) < 1e-9 for v in r.values())

def test_deterministic():
    r1 = secondary_motion("idle", 2.5, 7)
    r2 = secondary_motion("idle", 2.5, 7)
    assert r1 == r2

def test_values_in_range():
    for kind in ("walk", "run", "idle", "sit", "dance", "laugh"):
        r = secondary_motion(kind, 1.0, 1)
        for v in r.values():
            assert -1.0 <= v <= 1.0, f"{kind} {v} out of range"

def test_dict_four_keys():
    r = secondary_motion("idle", 0.0, 0)
    assert set(r) == {"body_bounce", "hand_tremor", "breath_cycle", "shoulder_sway"}
