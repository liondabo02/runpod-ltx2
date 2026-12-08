from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import props2d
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


if __name__ == "__main__":
    unittest.main()
