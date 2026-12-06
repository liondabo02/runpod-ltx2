"""Senaryo → kadro spec üretimi: determinizm, ayrışma, destek kontrolü."""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from tools.character3d import cast_spec as CS  # noqa: E402


def _brief(text: str = "Bir kız ve bir robot, terk edilmiş lunaparkta.") -> str:
    return text


def test_specs_are_deterministic():
    first = CS.build_specs(_brief(), ["mira", "orkun"], production_id="film-a")
    second = CS.build_specs(_brief(), ["mira", "orkun"], production_id="film-a")
    assert [row["identity_sha256"] for row in first["cast"]] == \
           [row["identity_sha256"] for row in second["cast"]]
    assert first["status"] == "CAST_READY"


def test_characters_differ_from_each_other_and_across_productions():
    a = CS.build_specs(_brief(), ["mira", "orkun"], production_id="film-a")
    b = CS.build_specs(_brief(), ["mira", "orkun"], production_id="film-b")
    hashes_a = [row["identity_sha256"] for row in a["cast"]]
    hashes_b = [row["identity_sha256"] for row in b["cast"]]
    assert hashes_a[0] != hashes_a[1], "aynı yapımda iki karakter aynı olamaz"
    assert hashes_a[0] != hashes_b[0], "farklı yapım aynı kimliği üretmemeli"
    palettes = [json.dumps(row["spec"]["palette"], sort_keys=True) for row in a["cast"]]
    assert palettes[0] != palettes[1]


def test_unsupported_character_type_is_blocked_not_faked():
    result = CS.build_specs(_brief(), [{"id": "dodo", "type": "quadruped"},
                                      {"id": "mira", "type": "humanoid_3d"}],
                            production_id="film-c")
    by_id = {row["character_id"]: row for row in result["cast"]}
    assert by_id["dodo"]["status"] == "BLOCKED_UNSUPPORTED_TYPE"
    assert "spec" not in by_id["dodo"]
    assert by_id["mira"]["status"] == "READY_SPEC"
    assert result["status"] == "CAST_PARTIAL"
    assert result["blocked"] == ["dodo"] and result["ready"] == ["mira"]


def test_spec_matches_mesh_factory_contract(tmp_path):
    result = CS.build_specs(_brief(), [{"id": "mira", "age_band": "5-9"}],
                            production_id="film-d", write_dir=tmp_path)
    row = result["cast"][0]
    spec = row["spec"]
    assert spec["schema"] == "ahos.model-spec.v1"
    assert spec["class"] in CS.HEIGHT_BY_CLASS
    assert isinstance(spec["height_m"], float) and 0.5 < spec["height_m"] < 2.2
    assert set(spec["palette"]) == set(CS.PALETTE_KEYS)
    assert all(len(value) == 4 for value in spec["palette"].values())
    written = json.loads(Path(row["spec_path"]).read_text(encoding="utf-8"))
    assert written["identity_sha256"] == row["identity_sha256"]


def test_example_characters_are_not_injected():
    result = CS.build_specs(_brief(), ["nilo"], production_id="film-e")
    assert [row["character_id"] for row in result["cast"]] == ["nilo"]
    serialized = json.dumps(result, ensure_ascii=False)
    for example in ("aden", "kaan", "esra", "ramin"):
        assert example not in serialized.lower()


def test_invalid_cast_is_reported():
    result = CS.build_specs("", [], production_id="")
    assert result["status"] == "CAST_INVALID"
    assert "PRODUCTION_ID_EMPTY" in result["problems"]
    assert "BRIEF_EMPTY" in result["problems"]
