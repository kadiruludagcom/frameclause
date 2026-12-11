import copy
import json
import tempfile
import unittest
from pathlib import Path

from frameclause.anatomy import anatomy_check, read_anatomy
from frameclause.core import InputError


def trace():
    p = {
        "shoulder_l": [0, 0, 0], "elbow_l": [1, 0, 0], "wrist_l": [1, 1, 0],
        "shoulder_r": [0, -2, 0], "elbow_r": [.8, -2, 0],
        "normal_root": [0, 0, 0], "normal_tip": [0, 0, 1],
    }
    return {
        "version": 1, "units": "m", "up_axis": "z",
        "samples": [{"time": i / 10, "joints": copy.deepcopy(p)} for i in range(5)],
        "rules": [
            {"id": "side-match", "type": "bilateral_symmetry", "left": ["shoulder_l", "elbow_l"],
             "right": ["shoulder_r", "elbow_r"], "rest_ratio": 1.25, "max_deviation_ratio": .05},
            {"id": "forearm-proportion", "type": "segment_proportion",
             "joints": ["shoulder_l", "elbow_l", "wrist_l"], "rest_ratio": 1, "max_deviation_ratio": .04},
            {"id": "elbow-orientation", "type": "signed_bend", "joints": ["shoulder_l", "elbow_l", "wrist_l"],
             "normal": ["normal_root", "normal_tip"], "min_deg": 0, "max_deg": 110},
        ],
    }


class TestAnatomy(unittest.TestCase):
    def test_authored_asymmetry_is_valid(self):
        r = anatomy_check(trace())
        self.assertEqual(r["exit_code"], 0)
        self.assertEqual([f["status"] for f in r["findings"]], ["pass"] * 3)

    def test_matching_unsigned_angle_cannot_hide_reverse_bend(self):
        t = trace()
        t["samples"][2]["joints"]["wrist_l"] = [1, -1, 0]
        r = anatomy_check(t)
        self.assertEqual([f["status"] for f in r["findings"]], ["pass", "pass", "fail"])
        signed = r["findings"][2]
        self.assertEqual(signed["metrics"]["signed_degrees"]["min"], -90)
        self.assertEqual(signed["intervals"], [{"start": .2, "end": .2}])

    def test_declared_normals_follow_rigid_transforms(self):
        t = trace()
        for sample in t["samples"]:
            for joint, (x, y, z) in sample["joints"].items():
                sample["joints"][joint] = [8 + z, 12 + x, .4 + y]
        self.assertEqual(anatomy_check(t)["decision"], "pass")

    def test_stretching_both_arms_can_keep_symmetry_but_break_proportion(self):
        t = trace()
        for sample in t["samples"][1:3]:
            sample["joints"]["wrist_l"] = [1, 2, 0]
        r = anatomy_check(t)
        self.assertEqual(r["decision"], "fail")
        self.assertEqual([f["status"] for f in r["findings"]], ["pass", "fail", "pass"])
        self.assertEqual(r["findings"][1]["intervals"], [{"start": .1, "end": .2}])
        t["samples"][3]["joints"]["elbow_r"] = [2, -2, 0]
        self.assertEqual(anatomy_check(t)["findings"][0]["intervals"], [{"start": .3, "end": .3}])

    def test_missing_and_axis_parallel_do_not_pass(self):
        t = trace()
        t["samples"][0]["joints"].pop("wrist_l")
        r = anatomy_check(t)
        self.assertEqual(r["decision"], "needs_review")
        self.assertEqual([f["status"] for f in r["findings"]], ["pass", "inconclusive", "inconclusive"])
        t = trace()
        t["samples"][2]["joints"]["wrist_l"] = [1, 0, 1]
        r = anatomy_check(t)
        self.assertEqual(r["findings"][2]["inconclusive_intervals"], [{"start": .2, "end": .2}])
        self.assertEqual(r["exit_code"], 2)

    def test_sampling_gap_declared_threshold_and_folded_sign(self):
        t = trace()
        del t["samples"][1]
        self.assertTrue(all(f["status"] == "inconclusive" for f in anatomy_check(t)["findings"]))
        t = trace()
        t["rules"][2]["max_deg"] = 180
        t["samples"][3]["joints"]["wrist_l"] = [0, 0, 0]
        self.assertEqual(anatomy_check(t)["findings"][2]["status"], "inconclusive")

    def test_invalid_config_is_rejected_even_without_coverage(self):
        cases = (
            (1, "rest_ratio", 0),
            (2, "min_deg", 150),
            (2, "normal", ["normal_root", "normal_root"]),
            (1, "unknown", 0),
        )
        for idx, key, value in cases:
            t = trace()
            t["rules"][idx].update(start=1, end=2)
            t["rules"][idx][key] = value
            with self.subTest(key=key), self.assertRaises(InputError):
                anatomy_check(t)

    def test_bounds_reader_rejects_oversize_and_invalid_utf8(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "trace.json"
            p.write_text(json.dumps(trace()), encoding="utf-8")
            self.assertEqual(read_anatomy(p)["version"], 1)
            p.write_bytes(b"\xff")
            with self.assertRaises(InputError):
                read_anatomy(p)
            with p.open("wb") as f:
                f.truncate(16 * 1024**2 + 1)
            with self.assertRaises(InputError):
                read_anatomy(p)


if __name__ == "__main__":
    unittest.main()

