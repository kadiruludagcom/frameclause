import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np

from frameclause.core import InputError, estimate_shift, motion_score, validate, window
from frameclause.cli import main

BASE=Path(__file__).resolve().parents[1]
X=importlib.util.spec_from_file_location("make_demo",BASE/"examples"/"make_demo.py")
fixture=importlib.util.module_from_spec(X)
X.loader.exec_module(fixture)


class Unit(unittest.TestCase):
    def test_identical_and_global_brightness(self):
        a=np.arange(110,dtype=np.uint8).reshape(10,11)
        self.assertEqual(motion_score(a,a),0)
        self.assertEqual(motion_score(a,a+24),0)
        self.assertGreater(motion_score(a,np.flip(a,axis=0)),.1)

    def test_phase_shift_and_texture(self):
        a=np.random.default_rng(801).integers(0,255,(105,128),dtype=np.uint8)
        b=np.roll(a,(4,-7),(0,1))
        x,y,conf=estimate_shift(a,b)
        self.assertEqual((x,y),(-7,4))
        self.assertGreater(conf,7)
        self.assertIsNone(estimate_shift(np.ones((30,30)),np.ones((30,30))))

    def test_roi_rounding(self):
        self.assertEqual(window([.1,.25,.45,.25],100,200),(10,50,55,100))

    def test_bad_configs(self):
        bad=[[],{"version":True,"rules":[{}]}, {"version":1,"sample_fps":0,"rules":[{}]},
             {"version":1,"rules":[{"id":"x","type":"format","audio":"yes"}]},
             {"version":1,"rules":[{"id":"x","type":"motion","region":[.99,0,.4,.4]}]},
             {"version":1,"rules":[{"id":"x","type":"motion","region":[0,0,.3,.4],"start":3,"end":2}]},
             {"version":1,"rules":[{"id":"x","type":"format","aspect":"9:0"}]},
             {"version":1,"rules":[{"id":"x","type":"format","duration":float("nan")}]},
             {"version":1,"rules":[{"id":"x","type":"format","duration":2,"extra":99}]}]
        for e in bad:
            with self.subTest(e=e),self.assertRaises(InputError):validate(e)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"video binaries unavailable")
class Integration(unittest.TestCase):
    def run_case(self,variant):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); v=p/(variant+".mp4");fixture.generate(v,variant)
            e=p/"evidence"
            code=main(["check",str(v),"--contract",str(BASE/"examples"/"demo-contract.json"),"--out",str(e)])
            r=json.loads((e/"report.json").read_text("utf-8"))
            self.assertTrue((e/"report.html").is_file())
            for f in r["findings"]:
                for item in f["evidence"]:self.assertTrue((e/item).is_file())
            return code,r

    def test_region_freezes_while_other_actor_moves(self):
        code,r=self.run_case("freeze")
        self.assertEqual(code,1)
        outcomes={f["rule"]:f["status"] for f in r["findings"]}
        self.assertEqual(outcomes,{"master-format":"pass","left-subject-should-move":"fail","camera-should-hold":"pass"})

    def test_clean_fixture(self):
        code,r=self.run_case("pass")
        self.assertEqual(code,0)
        self.assertTrue(all(x["status"]=="pass" for x in r["findings"]))

    def test_drift(self):
        code,r=self.run_case("drift")
        self.assertEqual(code,1)
        self.assertTrue(any(x["kind"]=="camera" and x["status"]=="fail" for x in r["findings"]))
