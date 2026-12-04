"""test_c3h_prop_catalog_len.py — C3h: Nesne kataloğu boyu çizimle eşleşiyor mu?

Her nesne için: PROPS[p]["len"] ≈ props2d.prop_above_world(p) (±0.05 m tolerans).
Carry_style sınıflandırması da doğrulanır.

C3h (04.12.2026): Katalog len değerleri çizimden türetildi; bu test devamlılık güvencesidir.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import unittest
import tools.object_state as O
import tools.props2d as P

PROPS = ["bottle", "stone", "shovel", "hat", "flower", "seed", "mic", "balloon", "lantern", "kite"]
TOL = 0.05  # metre, çizim ölçüm toleransı


class TestC3hCatalogLen(unittest.TestCase):

    def test_catalog_len_matches_drawn_extent_for_all_props(self):
        """Her nesnenin katalog boyu, çizimden ölçülen yükseklikle ±TOL m içinde olmalı."""
        mismatches = []
        for kind in PROPS:
            cat_len = O.PROPS[kind]["len"]
            drawn = P.prop_above_world(kind)
            diff = abs(cat_len - drawn)
            if diff > TOL:
                mismatches.append(f"{kind}: katalog={cat_len:.3f}m, çizim={drawn:.3f}m, fark={diff:.3f}m")
        self.assertEqual([], mismatches,
            "Katalog len ≠ çizim ölçüsü (±0.05 m):\n" + "\n".join(mismatches))

    def test_prop_above_world_helper_exists_and_matches_extent(self):
        """prop_above_world() yardımcısı extent()[1] ile aynı sonucu vermeli."""
        for kind in PROPS:
            self.assertAlmostEqual(P.prop_above_world(kind), P.extent(kind, scale=1.0)[1], places=6,
                msg=f"{kind}: prop_above_world() ≠ extent()[1]")

    def test_carry_style_mic_balloon_kite_are_shoulder(self):
        """Mikrofon, balon, uçurtma çizimde >1.0 m → 'shoulder' taşıma biçimi."""
        for kind in ["mic", "balloon", "kite"]:
            style = O.carry_style(kind)
            self.assertEqual("shoulder", style,
                f"{kind} 'shoulder' olmalı (çizim >1.0 m), ama: '{style}'")

    def test_carry_style_shovel_is_two_hand_front(self):
        """Kürek çizimde 0.60 m (<1.0 m eşiği) ama ağır (1.8 kg) → 'two_hand_front'."""
        self.assertEqual("two_hand_front", O.carry_style("shovel"))

    def test_carry_style_bottle_stone_hat_are_one_hand(self):
        """Şişe, taş, şapka: hafif ve kısa → 'one_hand' (taş: ağır ama taş carry_style 'two_hand_front')."""
        self.assertEqual("one_hand", O.carry_style("bottle"))
        self.assertEqual("one_hand", O.carry_style("hat"))
        # Taş 2.5 kg (ağır eşiği 1.5 kg'ın üstünde) → two_hand_front
        self.assertEqual("two_hand_front", O.carry_style("stone"))

    def test_intentional_break_catches_wrong_len(self):
        """Katalog len yanlış girişe karşı test kırılmalı (savunma testi)."""
        original = O.PROPS["mic"]["len"]
        O.PROPS["mic"]["len"] = 0.25  # eski yanlış değer
        try:
            cat_len = O.PROPS["mic"]["len"]
            drawn = P.prop_above_world("mic")
            diff = abs(cat_len - drawn)
            self.assertGreater(diff, TOL,
                "Bilerek bozma testi başarısız: yanlış değer (0.25) tolerans içinde sayıldı")
        finally:
            O.PROPS["mic"]["len"] = original  # geri al

    def test_catalog_covers_all_drawable_kinds(self):
        """Çizilebilir her nesne katalogda olmalı."""
        drawable = ["bottle", "stone", "shovel", "hat", "flower", "seed", "mic", "balloon", "lantern", "kite"]
        for kind in drawable:
            self.assertIn(kind, O.PROPS, f"'{kind}' PROPS kataloğunda yok")


if __name__ == "__main__":
    unittest.main()
