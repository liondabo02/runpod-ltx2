"""ANI-05 (takip/bindirme) ve ANI-06 (ikincil hareket) birim testleri."""
import sys, os, math
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
from motion_secondary import follow_through, secondary_motion

FPS = 24.0

def _ramp(n=48, channel="yaw"):
    """n kare: yaw 0→1 rampası, t=kare/fps."""
    frames = []
    for i in range(n):
        t = i / FPS
        v = i / (n - 1)
        f = {"t": t, "head": [0.0, 0.0, v], "lean": v * 0.1, "yaw": v * 0.5, "z": 0.0}
        frames.append(f)
    return frames

# --- ANI-05: follow_through ---

def test_ft_adds_hair_channels():
    frames = follow_through(_ramp(), appendages=("hair",))
    assert "hair_yaw" in frames[0]
    assert "hair_lean" in frames[0]

def test_ft_adds_ear_channel():
    frames = follow_through(_ramp(), appendages=("ear",))
    assert "ear_yaw" in frames[0]

def test_ft_adds_coat_channels():
    frames = follow_through(_ramp(), appendages=("coat",))
    assert "coat_lean" in frames[0]
    assert "coat_yaw" in frames[0]

def test_ft_adds_tail_channels():
    frames = follow_through(_ramp(), appendages=("tail",))
    assert "tail_yaw" in frames[0]
    assert "tail_lean" in frames[0]

def test_ft_hair_lags_behind_head():
    """Saç yaw her zaman baş yaw'ından geride olmalı (ilk kare hariç)."""
    frames = follow_through(_ramp(72), appendages=("hair",))
    head_yaws = [f["head"][2] for f in frames]
    hair_yaws = [f["hair_yaw"] for f in frames]
    # Son 20 karede saç hâlâ geride
    lag_count = sum(1 for i in range(10, 72) if hair_yaws[i] < head_yaws[i])
    assert lag_count >= 50, f"Saç gecikmesi az: {lag_count}/62"

def test_ft_ear_lags_less_than_hair():
    """Kulak daha az gecikir (alpha daha büyük)."""
    ramp = _ramp(60)
    fh = follow_through([dict(f) for f in ramp], appendages=("hair",))
    fe = follow_through([dict(f) for f in ramp], appendages=("ear",))
    # Orta noktada kulak saçtan daha yakın hedefine
    idx = 30
    head_val = ramp[idx]["head"][2]
    hair_diff = abs(fh[idx]["hair_yaw"] - head_val)
    ear_diff  = abs(fe[idx]["ear_yaw"]  - head_val)
    assert ear_diff < hair_diff, f"Kulak ({ear_diff:.4f}) saçtan ({hair_diff:.4f}) daha fazla gecikiyor"

def test_ft_no_lag_on_static():
    """Statik pozda takip kanalları kaynak değeriyle eşleşmeli."""
    frames = [{"t": i/FPS, "head": [0.0, 0.0, 0.5], "lean": 0.1, "yaw": 0.3, "z": 0.0}
              for i in range(60)]
    result = follow_through(frames, appendages=("hair", "ear", "coat"))
    for f in result[20:]:  # başlangıç geçici dönemini atla
        assert abs(f["hair_yaw"] - 0.5) < 0.02, f"Statik hair_yaw beklenen ~0.5: {f['hair_yaw']}"

def test_ft_does_not_modify_original():
    """Orijinal gövde kanalları değişmemeli."""
    ramp = _ramp(30)
    originals = [f["head"][2] for f in ramp]
    follow_through(ramp, appendages=("hair", "ear", "coat", "tail"))
    for i, f in enumerate(ramp):
        assert f["head"][2] == originals[i], "follow_through orijinal head'i değiştirdi"

def test_ft_empty_input():
    assert follow_through([]) == []

# --- ANI-06: secondary_motion ---

def test_sm_modifies_z():
    # 0.22 Hz nefes = 4.5 sn döngü; tam salınımı görmek için 6 sn (144 kare) gerekli
    frames = [{"t": i/FPS, "head": [0.0, 0.0, 0.0], "lean": 0.0, "z": 0.0} for i in range(144)]
    result = secondary_motion(frames, fps=FPS, energy=1.0)
    z_vals = [f["z"] for f in result]
    assert max(z_vals) > 0.001, "z ekseni nefes yok (pozitif)"
    assert min(z_vals) < -0.001, "z ekseni negatif hareket yok"

def test_sm_modifies_lean():
    frames = [{"t": i/FPS, "head": [0.0, 0.0, 0.0], "lean": 0.0, "z": 0.0} for i in range(96)]
    result = secondary_motion(frames, fps=FPS, energy=1.0)
    leans = [f["lean"] for f in result]
    assert max(leans) - min(leans) > 0.001, "lean ağırlık kayması yok"

def test_sm_modifies_head():
    frames = [{"t": i/FPS, "head": [0.0, 0.0, 0.0], "lean": 0.0, "z": 0.0} for i in range(96)]
    result = secondary_motion(frames, fps=FPS, energy=1.0)
    nods = [f["head"][0] for f in result]
    assert max(nods) - min(nods) > 0.001, "kafa mikro-hareketi yok"

def test_sm_energy_zero_no_effect():
    """Enerji 0 ise ikincil hareket uygulanmamalı."""
    frames = [{"t": i/FPS, "head": [0.0, 0.0, 0.0], "lean": 0.0, "z": 0.0} for i in range(48)]
    result = secondary_motion(frames, fps=FPS, energy=0.0)
    assert all(f["z"] == 0.0 for f in result), "energy=0 z değişti"
    assert all(f["lean"] == 0.0 for f in result), "energy=0 lean değişti"

def test_sm_energy_scales_amplitude():
    """Yüksek enerji daha büyük hareket."""
    frames = lambda: [{"t": i/FPS, "head": [0.0, 0.0, 0.0], "lean": 0.0, "z": 0.0} for i in range(96)]
    low  = secondary_motion(frames(), fps=FPS, energy=0.3)
    high = secondary_motion(frames(), fps=FPS, energy=1.5)
    amp_low  = max(f["z"] for f in low)  - min(f["z"] for f in low)
    amp_high = max(f["z"] for f in high) - min(f["z"] for f in high)
    assert amp_high > amp_low * 2, f"Enerji ölçekleme yetersiz: {amp_low:.4f} vs {amp_high:.4f}"

def test_sm_different_seeds_different_phase():
    """Farklı tohumlar farklı faz → farklı karakterler senkron görünmez."""
    frames = lambda: [{"t": i/FPS, "head": [0.0, 0.0, 0.0], "lean": 0.0, "z": 0.0} for i in range(96)]
    r0 = secondary_motion(frames(), fps=FPS, energy=1.0, seed=0)
    r7 = secondary_motion(frames(), fps=FPS, energy=1.0, seed=7)
    diff = sum(abs(r0[i]["z"] - r7[i]["z"]) for i in range(96))
    assert diff > 0.1, "Farklı tohumlar aynı z üretiyor"

def test_sm_does_not_erase_existing_z():
    """Mevcut z değeri korunmalı (eklenir)."""
    frames = [{"t": i/FPS, "head": [0.0, 0.0, 0.0], "lean": 0.0, "z": 0.5} for i in range(48)]
    result = secondary_motion(frames, fps=FPS, energy=1.0)
    # Ortalam z ~0.5 civarında olmalı (nefes ±0.012 eklenir)
    assert all(abs(f["z"] - 0.5) < 0.03 for f in result), "Mevcut z ezildi"

def test_sm_empty_input():
    assert secondary_motion([]) == []

# --- ANI-05 + ANI-06 birlikte ---

def test_combined_pipeline():
    frames = _ramp(48)
    frames = follow_through(frames, appendages=("hair", "coat"))
    frames = secondary_motion(frames, fps=FPS, energy=0.8)
    assert "hair_yaw" in frames[0]
    assert "coat_lean" in frames[0]
    z_vals = [f["z"] for f in frames]
    assert max(z_vals) - min(z_vals) > 0.001
