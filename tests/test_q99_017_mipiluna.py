"""Q99-017: Mipiluna undefined-icon patch testleri."""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from tools.apply_mipiluna_patch import apply


PLAY_GAMES_BROKEN = (
    "'use strict';\n\n"
    "for(const [id,base]of Object.entries({animalPark:'animals'}))ART_ICONS[id]=ART_ICONS[base]||ART_ICONS.explore;\n\n\n\n"
    "for(const card of simpleCards.filter(c=>PLAY_IDS.includes(c.dataset.game)))"
    "{card.querySelector('span').innerHTML=illustratedIcon(ART_ICONS[card.dataset.game]);"
    "card.querySelector('span').classList.add('illustratedCardIcon')}\n\n"
)

SIMULATIONS_BROKEN = (
    "'use strict';\n\n"
    "ART_ICONS.simGarden=ART_ICONS.explore;\n"
    "for(const id of SIM_IDS){const card=simpleCards.find(c=>c.dataset.game===id);"
    "card.querySelector('span').innerHTML=illustratedIcon(ART_ICONS[id]);"
    "card.querySelector('span').classList.add('illustratedCardIcon')}\n\n"
)


def _make_www(d: Path, files: dict[str, str]) -> Path:
    www = d / "www"
    www.mkdir()
    for name, content in files.items():
        (www / name).write_text(content, encoding="utf-8")
    return www


def test_patch_play_games():
    with tempfile.TemporaryDirectory() as d:
        www = _make_www(Path(d), {"play-games.js": PLAY_GAMES_BROKEN})
        result = apply(www)
        assert result["ok"]
        patched = (www / "play-games.js").read_text()
        assert "||ART_ICONS.explore" in patched
        assert "illustratedIcon(ART_ICONS[card.dataset.game])" not in patched


def test_patch_simulations():
    with tempfile.TemporaryDirectory() as d:
        www = _make_www(Path(d), {"simulations.js": SIMULATIONS_BROKEN})
        result = apply(www)
        assert result["ok"]
        patched = (www / "simulations.js").read_text()
        assert "||ART_ICONS.explore" in patched


def test_patch_idempotent():
    with tempfile.TemporaryDirectory() as d:
        www = _make_www(Path(d), {"play-games.js": PLAY_GAMES_BROKEN})
        apply(www)
        result2 = apply(www)
        statuses = {r["file"]: r["status"] for r in result2["results"]}
        assert statuses["play-games.js"] == "ALREADY_APPLIED"


def test_patch_missing_www_dir():
    result = apply("/nonexistent/path/xyz/www")
    assert result["ok"] is False
    assert "bulunamadı" in result["reason"]


def test_patch_missing_file_skipped():
    with tempfile.TemporaryDirectory() as d:
        www = d + "/www_empty"
        os.makedirs(www)
        result = apply(www)
        assert result["ok"]  # SKIP kabul edilir
        for r in result["results"]:
            assert r["status"] == "SKIP"


def test_patch_both_files():
    with tempfile.TemporaryDirectory() as d:
        www = _make_www(Path(d), {
            "play-games.js": PLAY_GAMES_BROKEN,
            "simulations.js": SIMULATIONS_BROKEN,
        })
        result = apply(www)
        assert result["ok"]
        patched_pg = (www / "play-games.js").read_text()
        patched_sim = (www / "simulations.js").read_text()
        assert "||ART_ICONS.explore" in patched_pg
        assert "||ART_ICONS.explore" in patched_sim
