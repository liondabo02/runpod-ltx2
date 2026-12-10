from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import props2d
import puppet2d as pp
import render2d as r2
import readability as qa
import scenes2d as sc


def paint(bounds, rgb):
    def draw(cv, _cam):
        cv.img.paste(rgb, bounds)
    return draw


class PropFaceCover(unittest.TestCase):
    def test_only_visible_face_details_and_foreground_props_count(self):
        face = paint((200, 200, 240, 240), (255, 255, 255))
        no_details = paint((200, 200, 240, 240), (255, 180, 90))
        near = paint((200, 200, 220, 240), (60, 110, 180))
        actor = ("character", "a", face, None)
        prop = ("object", "kite", near, None)

        def sample(layers):
            def render(_plan, _designs, _t, trace):
                trace.update(cam=sc.Cam(0, 0, 1), layers=layers, face_layers={"a": (face, no_details)})
            with patch.object(qa.r2, "frame", render):
                return qa.face_prop_cover({}, {}, 0)

        self.assertEqual(sample([prop, actor]), {})
        self.assertAlmostEqual(sample([actor, prop])["a"], .5)
        spectator = ("character", "b", near, None)
        self.assertEqual(sample([actor, spectator, prop]), {"a": 0.0})

    def test_handheld_scale_does_not_change_other_default_shapes(self):
        self.assertLess(props2d.track_scale("kite"), .55)
        self.assertEqual(props2d.track_scale("bottle"), .55)


    def test_tracked_kite_winds_the_line_without_shrinking_the_diamond(self):
        from PIL import Image, ImageChops
        cam = sc.Cam(0, 0, 1)
        boxes = []
        for tracked in (False, True):
            cv = pp.Cv(ss=1)
            props2d.draw(cv, cam, "kite", 0.0, 0.0, 0, scale=.32, tracked=tracked)
            blue = Image.new("RGB", cv.img.size, (90, 170, 235))
            red, green, b = ImageChops.difference(cv.img, blue).split()
            diff = ImageChops.lighter(ImageChops.lighter(red, green), b)
            boxes.append(diff.point(lambda p: 255 if p == 0 else 0).getbbox())
        flown, carried = boxes
        self.assertEqual((flown[0], flown[2]), (carried[0], carried[2]))
        self.assertGreater(carried[1] - flown[1], 25)
        self.assertLess(props2d.extent("kite", .32)[1], .37)

    def test_decorative_hat_follows_the_head_on_crouch_and_jump(self):
        design = {"height": .9, "class": "child"}
        base = {"x": .4, "z": 0.0, "sq": 1.0}
        def where(pose):
            return r2._decorative_headwear([("test", design, pose, {}, 0.0, 0.0)])
        x, y, scale = where(base)
        self.assertAlmostEqual(x, base["x"])
        self.assertLess(scale, 1.0)
        self.assertGreater(where(dict(base,z=.1))[1], y+.08)
        self.assertLess(where(dict(base,crouch=.1))[1], y-.07)


if __name__ == "__main__":
    unittest.main()
