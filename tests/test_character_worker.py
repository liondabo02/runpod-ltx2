import os, sys, json, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import character_worker as cw

BIBLE = {"characters": [
    {"id": "pelin", "name": "Pelin", "age": 5, "role": "kız", "look": "sarı yağmurluk"},
    {"id": "tosun", "name": "Tosun", "age": 4, "role": "kirpi", "look": "dikenli"},
    {"id": "nine", "name": "Bulut Nine", "age": 70, "role": "nine"}]}


class T(unittest.TestCase):
    def test_sanitize_clamps(self):
        s = cw.sanitize({"class": "child", "height_m": 9, "eye_scale": 5,
                         "palette": {"shirt": [2, -1, 0.5], "bogus": [1, 1, 1]}}, BIBLE["characters"][0])
        self.assertEqual(s["height_m"], 1.55); self.assertEqual(s["eye_scale"], 1.4)
        self.assertEqual(s["palette"]["shirt"], [1.0, 0.0, 0.5, 1.0]); self.assertNotIn("bogus", s["palette"])

    def test_default_on_llm_failure_and_nonhuman_flag(self):
        def bad(*a, **k): raise RuntimeError("x")
        s = cw.design(BIBLE["characters"][1], bad)
        self.assertEqual(s["design_source"], "default"); self.assertEqual(s["class"], "toddler")
        self.assertTrue(s["humanoid_approximation"])

    def test_run_with_fake_backend_and_lock(self):
        d = tempfile.mkdtemp()
        llm = lambda *a, **k: {"class": "child", "height_m": 1.1, "palette": {"shirt": [1, .8, 0]}}
        def be(plan, job, ev):
            ids = json.load(open(plan))["cast"]
            return {"status": "PASSED", "artifacts": [{"cast": i, "path": f"character-model/{i}.glb", "sha256": "ab"} for i in ids]}
        r = cw.run(d, BIBLE, llm, be)
        self.assertEqual(r["status"], "PASSED"); self.assertIn("tosun", r["approximations"])
        self.assertIn("model_sha256", BIBLE["characters"][0]["identity_lock"])
        # kilit: ikinci çalışmada LLM çağrılmaz
        def boom(*a, **k): raise AssertionError("tekrar tasarlandı")
        cw.run(d, BIBLE, boom, be)

    def test_blocked_backend(self):
        d = tempfile.mkdtemp()
        r = cw.run(d, {"characters": [BIBLE["characters"][0]]}, lambda *a, **k: {},
                   lambda p, j, e: {"status": "BLOCKED", "blocked": [{"code": "BLENDER_MISSING"}]})
        self.assertEqual(r["status"], "BLOCKED")

if __name__ == "__main__":
    unittest.main()


def test_existing_2d_worker_preserves_shape_and_never_uses_blender(tmp_path):
    import puppet2d
    from PIL import Image, ImageChops

    cast = {"characters": [
        {"id": "shape-a", "name": "Shape A", "age": 9},
        {"id": "shape-b", "name": "Shape B", "age": 9},
    ]}
    profiles = iter([
        {"eye_shape": "round", "brow_shape": "arched", "nose": "button", "face_w": 0.84},
        {"eye_shape": "almond", "brow_shape": "thick", "nose": "long", "face_w": 1.18},
    ])
    palette = {"hair": [.22, .15, .12], "skin": [.96, .8, .68], "shirt": [.1, .5, .3],
               "shorts": [.2, .2, .2], "accent": [.7, .18, .2]}

    def fixtures(*args, **kwargs):
        return dict(next(profiles), class_ignored=True, palette=palette,
                    eye_color=[0.35, 0.25, 0.17], hair_style="short")

    def unexpected(*args, **kwargs):
        raise AssertionError("locked spec re-generated or Blender started on a 2D job")

    result = cw.run(str(tmp_path), cast, llm=fixtures, backend=unexpected, engine="2d")
    a = tmp_path / "assets"
    evidence = json.loads((a / "character_2d_evidence.json").read_text())
    assert result["engine"] == "2d" and evidence["engine"] == "puppet2d"
    assert evidence["owner_approval"] == "PENDING" and evidence["creative_quality"] == "NOT_EVALUATED"
    ds = puppet2d.designs_for(cast, a)
    assert ds["shape-a"]["eye_shape"] == "round"
    assert ds["shape-b"]["eye_shape"] == "almond" and ds["shape-b"]["nose"] == "long"
    assert ds["shape-b"]["brow_shape"] == "thick"
    assert ds["shape-a"]["shirt"] == ds["shape-b"]["shirt"]
    with Image.open(a / "character-2d/shape-a.png") as im_a, Image.open(a / "character-2d/shape-b.png") as im_b:
        assert ImageChops.difference(im_a.crop((70, 50, 450, 320)), im_b.crop((70, 50, 450, 320))).getbbox()
    original = {cid: (a / f"{cid}.spec.json").read_bytes() for cid in ds}
    cw.run(str(tmp_path), cast, llm=unexpected, backend=unexpected, engine="2d")
    assert original == {cid: (a / f"{cid}.spec.json").read_bytes() for cid in ds}


def test_offline_character_design_does_not_call_configured_provider():
    def unexpected(*args, **kwargs):
        raise AssertionError("offline worker called a provider")
    a = cw.design(BIBLE["characters"][0], unexpected, offline=True)
    b = cw.design(BIBLE["characters"][0], unexpected, offline=True)
    assert a == b and a["design_source"] == "default_offline"


def test_accepted_roster_2d_uses_locked_visuals_across_episode_inputs(tmp_path):
    from pathlib import Path
    from PIL import Image, ImageChops
    import puppet2d

    root = Path(cw.ROOT)
    source = json.loads((root / "series/ahos-bizim-aile/series-bible.json").read_text())
    expected = {"aden": (40, 110, 200), "kaan": (220, 90, 70), "berzan": (207, 88, 35)}
    lower = {"aden": (40, 50, 70), "kaan": (60, 60, 90), "berzan": (29, 28, 41)}
    chars = [ch for ch in source["characters"] if ch["id"] in expected]
    hashes = []
    for episode, cast in (("e910", chars), ("e911", list(reversed(chars)))):
        directory = tmp_path / episode
        assets = directory / "assets"
        assets.mkdir(parents=True)
        bible = {"series_id": source["series_id"], "episode_id": episode, "characters": cast}
        # Existing locked input files can still have old fallback colors; no mutation.
        before = {}
        for ch in cast:
            path = assets / (ch["id"] + ".spec.json")
            path.write_text(json.dumps(cw.design(ch, offline=True)))
            before[path] = path.read_bytes()
        assert cw.run(str(directory), bible, engine="2d", offline=True)["status"] == "PASSED"
        assert all(p.read_bytes() == data for p, data in before.items())
        designs = puppet2d.designs_for(bible, assets)
        assert designs["kaan"]["class"] == "infant"
        assert puppet2d.head_share(designs["kaan"]) > puppet2d.head_share(designs["aden"])
        proof = json.loads((assets / "character_2d_evidence.json").read_text())
        hashes.append({cid: r["image_sha256"] for cid, r in proof["characters"].items()})
        for cid, shirt in expected.items():
            assert designs[cid]["shirt"] == shirt
            with Image.open(assets / "character-2d" / (cid + ".png")) as im:
                pixels = im.convert("RGB")
                colors = {color: count for count, color in pixels.getcolors(pixels.width * pixels.height)}
                assert colors.get(shirt, 0) > 100
                assert designs[cid]["lower_color"] == lower[cid]
                assert colors.get(lower[cid], 0) > 100
                if cid == "berzan":
                    assert colors.get((244, 174, 74), 0) > 15
                if cid != "aden":
                    assert designs[cid]["lowerwear"] == "pants"
                if cid == "aden":
                    # Star above eye line and kite on torso are independently visible.
                    assert (255, 214, 60) in {c for _, c in pixels.crop((0, 70, 520, 225)).getcolors(520 * 155)}
                    assert (255, 214, 60) in {c for _, c in pixels.crop((0, 300, 520, 500)).getcolors(520 * 200)}
                    # Render with only freckles disabled; exactly three separated
                    # islands appear, all on the character's anatomical left.
                    import face_visibility as fv
                    bare = fv.render(dict(designs[cid], freckles=0), fv.pose("front", 0, 0),
                                     {"mouth": "X", "emotion": "neutral"})
                    changed = ImageChops.difference(pixels, bare.convert("RGB"))
                    xs, ys, xe, ye = changed.getbbox()
                    assert xs > pixels.width // 2
                    cols = [x for x in range(xs, xe) if changed.crop((x, ys, x + 1, ye)).getbbox()]
                    assert 1 + sum(b - a > 1 for a, b in zip(cols, cols[1:])) == 3
    assert hashes[0] == hashes[1]
    # Same name/id without the accepted roster binding remains independent.
    generic = dict(chars[0], identity_lock={})
    spec = cw.design(generic, offline=True)
    assert puppet2d.derive_design(generic, spec)["shirt"] != expected[generic["id"]]
