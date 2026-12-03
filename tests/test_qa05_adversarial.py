"""QA-05: Adversarial QA — kapı mantığı testleri."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
from qa_adversarial import _simulate_gate, run_adversarial, CASES, main

def test_empty_audio_blocked():
    assert _simulate_gate("audio_qa", {"audio_duration": 0.0}) is True

def test_negative_duration_blocked():
    assert _simulate_gate("continuity", {"duration": -1.0}) is True

def test_ghost_character_blocked():
    assert _simulate_gate("canon", {"character_id": "HAYALET_KARAKTER_XYZ"}) is True

def test_zero_frames_blocked():
    assert _simulate_gate("render_qa", {"frame_count": 0}) is True

def test_invalid_lang_blocked():
    assert _simulate_gate("lipsync_qa", {"language": "xx-INVALID", "has_lipsync": False}) is True

def test_valid_input_not_blocked():
    assert _simulate_gate("audio_qa",  {"audio_duration": 2.5}) is False
    assert _simulate_gate("continuity",{"duration": 10.0}) is False
    assert _simulate_gate("canon",     {"character_id": "aden"}) is False
    assert _simulate_gate("render_qa", {"frame_count": 288}) is False
    assert _simulate_gate("lipsync_qa",{"language": "tr", "has_lipsync": True}) is False

def test_all_cases_caught():
    results, caught, missed = run_adversarial(CASES)
    assert len(results) == 5
    assert caught == 5
    assert missed == 0

def test_main_exit_zero():
    assert main([]) == 0
