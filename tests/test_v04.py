import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from frameclause.cli import main
from frameclause.compare import comparable
from frameclause.core import InputError, probe
from frameclause.shotlist import compile_shotlist


def manifest():
    return {
        "version": 1, "sample_fps": 8, "analysis_width": 192,
        "delivery": {"width": 192, "height": 128, "fps": 8, "audio": False},
        "check_black": {"min_duration": .5},
        "shots": [{
            "id": "opening", "start": 0, "end": 3,
            "subjects": [
                {"id": "walker", "region": [.03, .15, .43, .61], "expect": "move"},
                {"id": "stationary-person", "region": [.55, .15, .43, .61], "expect": "hold"}
            ]
        }]
    }


def video(path, mode):
    f = []
    for i in range(24):
        a = np.full((128,192), 180, dtype=np.uint8)
        if mode == "black" and 8 <= i < 16:
            a[:] = 0
        else:
            for x in (12 + (i % 7)*8 if mode != "freeze" else 12, 132):
                a[31:44,x+6:x+17] = 20
                a[43:74,x:x+24] = 20
                a[74:93,x+2:x+8] = 20
                a[74:93,x+15:x+21] = 20
        f.append(a.tobytes())
    subprocess.run(["ffmpeg","-v","error","-f","rawvideo","-pixel_format","gray","-video_size","192x128",
                    "-framerate","8","-i","pipe:0","-c:v","libx264","-threads","1","-pix_fmt","yuv420p",str(path)],
                   input=b"".join(f),check=True,capture_output=True)


class ShotListTests(unittest.TestCase):
    def test_deliberately_missing_subject_coordinates_are_not_fabricated(self):
        shots = manifest()
        del shots["shots"][0]["subjects"][0]["region"]
        with self.assertRaises(InputError):
            compile_shotlist(shots)

    def test_stable_rule_names_and_updated_delivery_fields(self):
        cfg = compile_shotlist(manifest())
        self.assertEqual([r["id"] for r in cfg["rules"]],
                         ["delivery","black-screen","opening/walker","opening/stationary-person"])
        self.assertEqual(cfg["rules"][0]["fps"],8)

    def test_reframed_can_compare_threshold_changes_cannot(self):
        doc = manifest()
        a = compile_shotlist(doc)
        doc["shots"][0]["subjects"][0]["region"][0] = .04
        self.assertTrue(comparable(a,compile_shotlist(doc)))
        doc["shots"][0]["subjects"][0]["threshold"] = .03
        self.assertFalse(comparable(a,compile_shotlist(doc)))

    def test_unknown_fields_and_repeated_ids_fail(self):
        doc = manifest()
        doc["shots"][0]["subjects"][0]["misspelled"] = True
        with self.assertRaises(InputError):
            compile_shotlist(doc)
        doc = manifest()
        doc["shots"] *= 2
        with self.assertRaises(InputError):
            compile_shotlist(doc)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg is required")
class ShotListIntegration(unittest.TestCase):
    def run_example(self, mode, expected, options=None, adjust=None):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source = root/"clip.mp4"
            video(source, mode)
            doc=manifest()
            if adjust:
                adjust(doc)
            m = root/"shots.json"
            m.write_text(json.dumps(doc))
            result = root/"result"
            self.assertEqual(main(["check",str(source),"--shot-list",str(m),"--out",str(result),*(options or [])]),expected)
            parsed=json.loads((result/"report.json").read_text())
            for item in parsed["findings"]:
                if item["evidence_clip"]:
                    self.assertLessEqual(probe(result/item["evidence_clip"]).duration, 4.1)
                    self.assertFalse(probe(result/item["evidence_clip"]).audio)
            return parsed["findings"]

    def test_stationary_person_passes_when_hold_is_expected(self):
        result=self.run_example("clean",0)
        self.assertTrue(all(f["status"]=="pass" for f in result))

    def test_frozen_walker_produces_real_clip(self):
        f, = [f for f in self.run_example("freeze",1,["--clips"]) if f["status"]=="fail"]
        self.assertEqual(f["rule"],"opening/walker")
        self.assertEqual(f["severity"],"error")
        self.assertIsNotNone(f["evidence_clip"])
        self.assertEqual(f["start"],0)

    def test_sustained_black_with_timestamps(self):
        items=self.run_example("black",1)
        f = next(f for f in items if f["rule"]=="black-screen")
        self.assertEqual((f["start"], f["end"]),(1,2))

    def test_wrong_fps_is_reported(self):
        items=self.run_example("clean",1,adjust=lambda d:d["delivery"].update(fps=24))
        self.assertEqual(items[0]["status"],"fail")
        self.assertIn("8.000 fps",items[0]["message"])

    def test_unobservable_window_requires_review(self):
        items=self.run_example("clean",2,adjust=lambda d:d["shots"][0].update(start=4,end=6))
        self.assertEqual(items[-1]["status"],"inconclusive")


if __name__ == "__main__":
    unittest.main()
