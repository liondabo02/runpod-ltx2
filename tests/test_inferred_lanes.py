import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from action_staging import keep_inferred_paths_clear


def mark(kind, start, end):
    return {"kind": kind, "x0": start, "x1": end}


class InferredPaths(unittest.TestCase):
    def setUp(self):
        self.designs = {"a": {"height": 1.1}, "b": {"height": 1.1}}

    def test_inferred_walk_shortens_before_crossing_stationary_actor(self):
        paths = {"a": mark("look", -.625, -.625), "b": mark("walk", .625, -1.175)}
        keep_inferred_paths_clear(paths, self.designs)
        self.assertEqual(paths["a"], mark("look", -.625, -.625))
        self.assertEqual(paths["b"]["kind"], "walk")
        self.assertGreater(paths["b"]["x1"], paths["a"]["x1"])
        self.assertLess(paths["b"]["x1"], paths["b"]["x0"])

    def test_conflicting_guessed_motions_keep_order_and_do_not_reduce_clearance(self):
        paths = {"a": mark("walk", -1, 1), "b": mark("walk", 1, -1)}
        keep_inferred_paths_clear(paths, self.designs)
        self.assertLess(paths["a"]["x1"], paths["b"]["x1"])
        self.assertGreater(paths["b"]["x1"] - paths["a"]["x1"], .6)

    def test_authored_and_unopposed_movement_are_not_rewritten(self):
        paths = {"a": mark("walk", -1, 1), "b": mark("look", 1, 1)}
        keep_inferred_paths_clear(paths, self.designs, authored={"a"})
        self.assertEqual(paths["a"], mark("walk", -1, 1))
        paths = {"a": mark("walk", -1, -2)}
        keep_inferred_paths_clear(paths, self.designs)
        self.assertEqual(paths["a"], mark("walk", -1, -2))


if __name__ == "__main__":
    unittest.main()
