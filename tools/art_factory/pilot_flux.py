"""FLUX.1-schnell ile GERÇEK görsel pilotu: 2 karakter + 1 mekân + 16:9/9:16 MP4."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ahos_core"))
sys.path.insert(0, str(REPO))

from PIL import Image  # noqa: E402

from ahos import art_provider_flux as FLUX  # noqa: E402
from ahos import sprite_layers as SL  # noqa: E402
from ahos import studio_executor as SE  # noqa: E402

OUT = REPO / "artifacts" / "art-factory" / "pilot-flux"
STYLE = ("flat vector cartoon, thick clean outlines, flat colors, soft shadows, "
         "front view, plain pure white background, no text, no watermark")

PROMPTS = {
    "mira-head": f"child head only, brown skin, dark curly short hair, big friendly eyes, {STYLE}",
    "mira-torso": f"child torso only wearing teal jacket, arms not included, {STYLE}",
    "mira-arm-l": f"single cartoon child arm, teal sleeve, hanging down, {STYLE}",
    "mira-arm-r": f"single cartoon child arm, teal sleeve, hanging down, mirrored, {STYLE}",
    "mira-legs": ("flat vector cartoon navy shorts with orange sneakers, clothing and shoes "
                  "only, floating product layout, no person, no body, " + STYLE),
    "mira-mouth-neutral": f"tiny cartoon mouth, closed neutral smile, isolated on white, no face, {STYLE}",
    "mira-mouth-happy": f"tiny cartoon mouth, open happy smile, isolated on white, no face, {STYLE}",
    "mira-mouth-sad": f"tiny cartoon mouth, small sad frown, isolated on white, no face, {STYLE}",
    "orkun-head": f"friendly old maintenance robot head, rust and cream metal, round visor eyes, {STYLE}",
    "orkun-torso": f"old maintenance robot torso, boxy chest with rivets, {STYLE}",
    "orkun-arm-l": f"single robot arm, segmented metal, hanging down, {STYLE}",
    "orkun-arm-r": f"single robot arm, segmented metal, hanging down, mirrored, {STYLE}",
    "orkun-legs": ("flat vector cartoon robot leg units, metal boots, machine parts only, "
                   "no person, " + STYLE),
    "park-background": ("abandoned seaside amusement park at dusk, ferris wheel silhouette, "
                        "flat vector cartoon background, wide shot, no characters, no text"),
}


def generate_all() -> list[dict]:
    rows = []
    for index, (name, prompt) in enumerate(PROMPTS.items()):
        image = FLUX.generate(prompt, width=640, height=640, seed=100 + index)
        target = image.save(OUT / "source" / f"{name}.png")
        check = FLUX.validate_image_bytes(image.png)
        rows.append(dict(image.meta(), name=name, file=str(target), validate=check))
        print(f"GEN {name} {image.width}x{image.height} {len(image.png)}B "
              f"stddev={check.get('stddev')}")
    return rows


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_assets() -> dict:
    src = OUT / "source"
    sub = {name: src / f"{name}.png" for name in PROMPTS}

    def parts(prefix: str, mouth: str) -> dict:
        return {"head": sub[f"{prefix}-head"], "torso": sub[f"{prefix}-torso"],
                "shoulder.L": sub[f"{prefix}-arm-l"],
                "shoulder.R": sub[f"{prefix}-arm-r"],
                "hip.L": sub[f"{prefix}-legs"], "mouth": sub[mouth]}

    canonical = _sha(src / "mira-head.png")
    mira = SL.build_sprite_asset(parts("mira", "mira-mouth-neutral"),
                                 character_id="mira", canonical_sha256=canonical,
                                 out_dir=OUT / "sprites" / "mira")
    happy = SL.build_sprite_asset(parts("mira", "mira-mouth-happy"),
                                  character_id="mira", canonical_sha256=canonical,
                                  out_dir=OUT / "sprites" / "mira-happy")
    sad = SL.build_sprite_asset(parts("mira", "mira-mouth-sad"),
                                character_id="mira", canonical_sha256=canonical,
                                out_dir=OUT / "sprites" / "mira-sad")
    orkun = SL.build_sprite_asset({"head": sub["orkun-head"], "torso": sub["orkun-torso"],
                                   "shoulder.L": sub["orkun-arm-l"],
                                   "shoulder.R": sub["orkun-arm-r"],
                                   "hip.L": sub["orkun-legs"],
                                   "mouth": sub["mira-mouth-neutral"]},
                                  character_id="orkun",
                                  canonical_sha256=_sha(src / "orkun-head.png"),
                                  out_dir=OUT / "sprites" / "orkun")
    return {"mira": mira, "mira_happy": happy, "mira_sad": sad, "orkun": orkun}


def render(assets: dict) -> dict:
    background = Image.open(OUT / "source" / "park-background.png").convert("RGB")
    videos: dict = {}
    plans = {"16x9": (1280, 720, 0.55), "9x16": (720, 1280, 0.62)}
    for label, (width, height, scale) in plans.items():
        folder = OUT / "frames" / label
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True)
        for index in range(24):
            stage = 0 if index < 8 else (1 if index < 16 else 2)
            asset = [assets["mira"], assets["mira_happy"], assets["mira_sad"]][stage]["asset"]
            bob = int(4 * (index % 6) / 6.0)
            left = SL.compose_frame(asset, {"torso": (0, -bob)},
                                    canvas=(width, height), scale=scale)
            right = SL.compose_frame(assets["orkun"]["asset"], {"torso": (0, bob)},
                                     canvas=(width, height), scale=scale * 1.15)
            canvas = Image.new("RGB", (width, height), (255, 255, 255))
            canvas.paste(background.resize((width, height)), (0, 0))
            canvas.paste(left, (0, 0), left)
            shift = -int(width * 0.22) if label == "16x9" else 0
            canvas.paste(right, (shift, 0), right)
            canvas.save(folder / f"{index:03d}.png")
        clip = SE.make_video([str(folder / f"{i:03d}.png") for i in range(24)],
                             OUT / f"pilot-{label}.mp4", fps=24)
        probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                                "-show_entries", "stream=width,height,nb_frames",
                                "-show_entries", "format=duration", "-of", "json",
                                clip["video"]], capture_output=True, text=True)
        videos[label] = {"video": clip["video"],
                         "bytes": Path(clip["video"]).stat().st_size,
                         "probe": json.loads(probe.stdout)}
    return videos


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    status = FLUX.probe(allow_network=True)
    if status["status"] != "READY":
        (OUT / "PROVIDER-BLOCKED.json").write_text(
            json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
        print("PROVIDER_BLOCKED", status.get("reason"))
        return 2
    images = generate_all()
    assets = build_assets()
    videos = render(assets)
    payload = {"provider": status, "images": images,
               "sprite_qa": {key: value["qa"] for key, value in assets.items()},
               "videos": videos, "status": "PARTIAL_TECHNICAL"}
    (OUT / "EVIDENCE.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
    print("PILOT_DONE images=%d qa=%s videos=%s" % (
        len(images), {k: v["qa"]["status"] for k, v in assets.items()},
        {k: [v["probe"]["streams"][0]["width"], v["probe"]["streams"][0]["height"]]
         for k, v in videos.items()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
