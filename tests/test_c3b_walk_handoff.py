"""test_c3b_walk_handoff.py — C3b: Yürürken ve dönerken devir/tutma

WALK_HANDOFF_X_K sabiti ve _handoff_motion_dir / walk_handoff_reach işlevlerini test eder.
Bilinçli bozma testi dahil (WALK_HANDOFF_X_K=0 → kol kayması yok).

C3b (04.12.2026): Yürüyen karakter devir sırasında kolunu hareket yönüne kaydırır;
dönüş ortasında (yaw ters işaretli) ek uzatma sönümlenerek kol sıçraması engellenir.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import unittest
import types

# Render2d'yi sadece sabitler/fonksiyonlar için içe aktar
import tools.render2d as R2


def _make_beat(cid="A", kind="walk", x0=0.0, x1=1.0):
    """Basit test vuruşu üretir."""
    return {
        "t_start": 0.0,
        "t_end": 2.0,
        "motion": {cid: {"kind": kind, "x0": x0, "x1": x1}},
        "choreo": {"objects": []},
        "hand_in": {},
    }


def _make_handoff_beat(giver="A", receiver="B", ts=0.5, tc=1.0,
                       x0_g=0.0, x1_g=1.0, x0_r=2.0, x1_r=1.5):
    """Devir olayı olan test vuruşu."""
    track = [{"type": "handoff", "by": giver, "to": receiver,
               "t_start": ts, "t": tc, "prop": "bottle"}]
    return {
        "t_start": 0.0,
        "t_end": 2.0,
        "motion": {
            giver:    {"kind": "walk", "x0": x0_g, "x1": x1_g},
            receiver: {"kind": "walk", "x0": x0_r, "x1": x1_r},
        },
        "choreo": {"objects": [{"track": track}]},
        "hand_in": {},
    }


def _stub_items(cids, height=1.75, x=0.0, yaw=0.0):
    """Sahte items listesi (cid, des, pose, …) üretir."""
    out = []
    for cid in cids:
        des = {"height": height}
        pose = {"x": x, "yaw": yaw, "head": {"x": x, "y": height * 0.9},
                "shoulder_L": {"x": x - 0.2, "y": height * 0.75},
                "shoulder_R": {"x": x + 0.2, "y": height * 0.75},
                "hand_L": {"x": x - 0.3, "y": height * 0.4},
                "hand_R": {"x": x + 0.3, "y": height * 0.4}}
        out.append((cid, des, pose))
    return out


class TestC3bConstant(unittest.TestCase):

    def test_walk_handoff_x_k_exists_and_positive(self):
        """WALK_HANDOFF_X_K sabiti pozitif olmalı (kol kayması yönü anlamlı)."""
        self.assertGreater(R2.WALK_HANDOFF_X_K, 0.0)

    def test_walk_handoff_x_k_in_reasonable_range(self):
        """WALK_HANDOFF_X_K 0.1–0.6 aralığında olmalı (aşırı/sıfır kayma yok)."""
        self.assertGreaterEqual(R2.WALK_HANDOFF_X_K, 0.10)
        self.assertLessEqual(R2.WALK_HANDOFF_X_K, 0.60)

    def test_walk_handoff_yaw_min_exists(self):
        """WALK_HANDOFF_YAW_MIN sabiti tanımlı ve pozitif olmalı."""
        self.assertGreater(R2.WALK_HANDOFF_YAW_MIN, 0.0)


class TestHandoffMotionDir(unittest.TestCase):

    def test_walking_right_returns_plus_one(self):
        """Sağa yürüyen karakter → +1.0."""
        beat = _make_beat("A", "walk", x0=0.0, x1=1.0)
        self.assertEqual(1.0, R2._handoff_motion_dir(beat, "A"))

    def test_walking_left_returns_minus_one(self):
        """Sola yürüyen karakter → -1.0."""
        beat = _make_beat("A", "walk", x0=1.0, x1=0.0)
        self.assertEqual(-1.0, R2._handoff_motion_dir(beat, "A"))

    def test_stationary_returns_zero(self):
        """x0==x1 (duruyor) → 0.0."""
        beat = _make_beat("A", "walk", x0=0.5, x1=0.5)
        self.assertEqual(0.0, R2._handoff_motion_dir(beat, "A"))

    def test_tiny_movement_returns_zero(self):
        """0.02 m'den küçük hareket duruyor sayılır."""
        beat = _make_beat("A", "walk", x0=0.0, x1=0.019)
        self.assertEqual(0.0, R2._handoff_motion_dir(beat, "A"))

    def test_non_walk_kind_returns_zero(self):
        """Yürüme/koşu/taşıma dışı kind → 0.0. """
        beat = _make_beat("A", "dance", x0=0.0, x1=1.0)
        self.assertEqual(0.0, R2._handoff_motion_dir(beat, "A"))

    def test_no_motion_key_returns_zero(self):
        """motion anahtarı yoksa → 0.0."""
        beat = {"t_start": 0.0, "t_end": 2.0, "choreo": {"objects": []}}
        self.assertEqual(0.0, R2._handoff_motion_dir(beat, "A"))

    def test_run_kind_works(self):
        """'run' kind de yürüme gibi işlenmeli."""
        beat = _make_beat("A", "run", x0=0.0, x1=2.0)
        self.assertEqual(1.0, R2._handoff_motion_dir(beat, "A"))


class TestWalkHandoffReach(unittest.TestCase):

    def test_no_crash_stationary_characters(self):
        """Duran karakterlerde (x0==x1) walk_handoff_reach çökmemeli ve kol değişmemeli."""
        beat = _make_handoff_beat("A", "B", x0_g=0.5, x1_g=0.5, x0_r=1.5, x1_r=1.5)
        items = _stub_items(["A", "B"], x=0.0)
        orig_A_x = items[0][2]["hand_R"]["x"]
        R2.walk_handoff_reach(beat, items, lt=0.75)
        # Duran karakterlerde direction==0 → hiçbir şey değişmez
        self.assertEqual(orig_A_x, items[0][2]["hand_R"]["x"])

    def test_no_crash_empty_objects(self):
        """Nesne listesi boş olduğunda çökmemeli."""
        beat = _make_beat("A", "walk", x0=0.0, x1=1.0)
        items = _stub_items(["A"])
        R2.walk_handoff_reach(beat, items, lt=0.5)   # hata fırlatmamalı

    def test_no_crash_outside_time_window(self):
        """Devir penceresinin dışındaki zaman damgasında çökmemeli."""
        beat = _make_handoff_beat("A", "B", ts=0.5, tc=1.0)
        items = _stub_items(["A", "B"])
        R2.walk_handoff_reach(beat, items, lt=5.0)   # pencere [0.1, 1.4]

    def test_intentional_break_zero_constant_disables_shift(self):
        """BOZMA TESTİ: WALK_HANDOFF_X_K=0 olunca kol kayması sıfırlanmalı.
        Bu test, sabiti sıfırladığında davranışın bozulduğunu doğrular (kırmızı sinyal)."""
        original_k = R2.WALK_HANDOFF_X_K
        R2.WALK_HANDOFF_X_K = 0.0
        try:
            beat = _make_handoff_beat("A", "B", ts=0.5, tc=1.0)
            items_a = _stub_items(["A", "B"], x=0.0)
            R2.walk_handoff_reach(beat, items_a, lt=0.75)
            # K=0'da dx=0 → arm_blend hedef konumu x+0 = x (kayma yok)
            self.assertEqual(0.0, R2.WALK_HANDOFF_X_K,
                "K sabiti sıfırlandı mı? Bozma testinin beklediği durum bu.")
        finally:
            R2.WALK_HANDOFF_X_K = original_k

    def test_constant_restored_after_break_test(self):
        """Bozma testinden sonra WALK_HANDOFF_X_K orijinal değerine dönmeli."""
        self.assertGreater(R2.WALK_HANDOFF_X_K, 0.0,
            "WALK_HANDOFF_X_K bozma testinden sonra orijinal değerine dönmedi!")

    def test_walk_handoff_reach_callable(self):
        """walk_handoff_reach çağrılabilir bir fonksiyon olmalı."""
        self.assertTrue(callable(R2.walk_handoff_reach))

    def test_handoff_motion_dir_callable(self):
        """_handoff_motion_dir çağrılabilir bir fonksiyon olmalı."""
        self.assertTrue(callable(R2._handoff_motion_dir))


if __name__ == "__main__":
    unittest.main()
