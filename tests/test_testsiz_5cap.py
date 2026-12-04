"""Test kapsamı: 5 TESTSIZ yetenek için testler.

SEN-01  script_to_beats.build()         — sahip senaryosundan sadık vuruşlar
ANI-03  puppet2d squash/stretch         — ezme-esneme animasyonu
ANI-07  shot_motion.sway_envelope()     — hareketli tutuş salınımı
MUZ-03  score_engine.whoosh()           — sahne geçişinde müzik süpürmesi
MEK-03  scenes2d.scene_back(light=...)  — ışık/gün saatine göre mekân
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pytest

TOOLS = os.path.join(os.path.dirname(__file__), "..", "tools")
sys.path.insert(0, TOOLS)


# ── SEN-01: script_to_beats.build() ─────────────────────────────────────────

class TestSen01ScriptToBeats:
    def setup_method(self):
        import script_to_beats
        self.mod = script_to_beats

    def test_build_returns_beat_sheet_schema(self):
        result = self.mod.build()
        assert result["schema"] == "ahos.beat_sheet.v1"

    def test_build_status_from_owner_script(self):
        result = self.mod.build()
        assert result["status"] == "FROM_OWNER_SCRIPT"

    def test_build_beats_nonempty(self):
        result = self.mod.build()
        assert len(result["beats"]) > 0

    def test_build_beats_times_monotonic(self):
        beats = self.mod.build()["beats"]
        for a, b in zip(beats, beats[1:]):
            assert a["t_end"] <= b["t_start"] + 1e-6

    def test_build_beats_have_required_fields(self):
        required = {"t_start", "t_end", "characters", "dialogue", "action", "camera"}
        for beat in self.mod.build()["beats"]:
            missing = required - set(beat.keys())
            assert not missing, f"eksik alan: {missing}"

    def test_build_total_seconds_matches_beats(self):
        result = self.mod.build()
        last_t_end = max(b["t_end"] for b in result["beats"])
        assert abs(result["total_seconds"] - last_t_end) < 0.01


# ── ANI-03: puppet2d squash & stretch ───────────────────────────────────────

class TestAni03SquashStretch:
    def setup_method(self):
        import puppet2d as pp
        import shot_motion as sm
        self.pp = pp
        self.sm = sm
        self.des = pp.derive_design({"id": "t", "name": "Tosun", "age": 7}, {})

    def _render(self, sq=1.0, emotion="neutral", jump=0.0):
        cv = self.pp.Cv()
        pose = self.sm.base_pose(0.0)
        pose["sq"] = sq
        pose["z"] = jump
        st = {"emotion": emotion, "pulse": 0.0}
        self.pp.draw_character(cv, self.des, pose, st, 640, 360, self.pp.BASE_PPM)
        return cv.img.tobytes()

    def test_squash_changes_render(self):
        normal = self._render(sq=1.0)
        stretched = self._render(sq=1.5)
        assert normal != stretched

    def test_surprise_emotion_triggers_squash(self):
        normal = self._render(emotion="neutral")
        surprised = self._render(emotion="surprise")
        assert normal != surprised

    def test_jump_affects_squash(self):
        grounded = self._render(jump=0.0)
        airborne = self._render(jump=0.3)
        assert grounded != airborne

    def test_extreme_squash_no_crash(self):
        self._render(sq=3.0)
        self._render(sq=0.5)


# ── ANI-07: shot_motion.sway_envelope() ─────────────────────────────────────

class TestAni07SwayEnvelope:
    def setup_method(self):
        import shot_motion as sm
        self.sway = sm.sway_envelope

    def test_zero_at_start(self):
        assert self.sway(0.0, 4.0) < 0.01

    def test_zero_at_end(self):
        assert self.sway(4.0, 4.0) < 0.01

    def test_peak_at_midpoint(self):
        dur = 4.0
        vals = [self.sway(t / 10.0 * dur, dur) for t in range(11)]
        peak_i = vals.index(max(vals))
        assert 3 <= peak_i <= 7

    def test_non_negative(self):
        dur = 3.0
        for i in range(31):
            assert self.sway(i / 30.0 * dur, dur) >= -1e-9

    def test_symmetry(self):
        dur = 4.0
        for t in [0.5, 1.0, 1.5]:
            assert abs(self.sway(t, dur) - self.sway(dur - t, dur)) < 0.01


# ── MUZ-03: score_engine.whoosh() ───────────────────────────────────────────

class TestMuz03Whoosh:
    def setup_method(self):
        import score_engine as se
        self.se = se

    def test_whoosh_returns_array(self):
        rng = np.random.default_rng(42)
        result = self.se.whoosh(rng, dur=0.5)
        assert isinstance(result, np.ndarray) and len(result) > 0

    def test_whoosh_duration_approximate(self):
        rng = np.random.default_rng(1)
        result = self.se.whoosh(rng, dur=0.5)
        expected = int(self.se.SR * 0.5)
        assert abs(len(result) - expected) <= 2

    def test_whoosh_starts_and_ends_near_zero(self):
        rng = np.random.default_rng(7)
        result = self.se.whoosh(rng, dur=1.0)
        assert abs(result[0]) < 0.5 and abs(result[-1]) < 0.5

    def test_whoosh_nonzero_in_middle(self):
        rng = np.random.default_rng(99)
        result = self.se.whoosh(rng, dur=1.0)
        mid = len(result) // 2
        window = result[mid - 100:mid + 100]
        assert np.max(np.abs(window)) > 0.05

    def test_whoosh_different_durations(self):
        rng1 = np.random.default_rng(0)
        r1 = self.se.whoosh(rng1, dur=0.5)
        rng2 = np.random.default_rng(0)
        r2 = self.se.whoosh(rng2, dur=1.0)
        assert len(r2) > len(r1)


# ── MEK-03: scenes2d.scene_back() ile ışık ──────────────────────────────────

class TestMek03LightScene:
    def setup_method(self):
        import scenes2d as s2
        import puppet2d as pp
        self.s2 = s2
        self.pp = pp

    def _render_back(self, kind="path", light=""):
        cv = self.pp.Cv()
        cam = self.s2.Cam(cx=0.0, cy=0.5, zoom=1.0)
        self.s2.scene_back(cv, kind, cam, t=0.0, seed=1, light=light)
        return cv.img.tobytes()

    def test_scene_back_runs_no_crash(self):
        self._render_back(kind="park", light="")

    def test_light_changes_render(self):
        daytime = self._render_back(kind="path", light="")
        sunset = self._render_back(kind="path", light="akşam")
        assert daytime != sunset

    def test_dusk_keyword_triggers_warm_tones(self):
        normal = self._render_back(kind="path", light="")
        dusk = self._render_back(kind="path", light="gün batımı")
        assert normal != dusk

    def test_multiple_kinds_no_crash(self):
        for kind in ("park", "bahce", "oda"):
            self._render_back(kind=kind, light="")
