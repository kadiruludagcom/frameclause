import copy
import json
from pathlib import Path
import tempfile
import unittest
from frameclause.cli import main
from frameclause.core import InputError
from frameclause.motion_repair import repair_motion


class BlockingTest(unittest.TestCase):
    def setUp(self):
        self.data=json.loads((Path(__file__).parents[1]/"examples/production/plan.json").read_text())

    def test_crossing_between_samples_is_fixed_without_overwrite(self):
        original=copy.deepcopy(self.data)
        candidate, outcome=repair_motion(self.data)
        self.assertEqual(self.data, original)
        self.assertAlmostEqual(outcome["before"][0]["time_s"], 7/24)
        self.assertEqual(outcome["after"], [])
        self.assertAlmostEqual(outcome["applied"][0]["shift_x_m"], .52)
        self.assertEqual(candidate["tracks"][1]["points"][0][1:], original["tracks"][1]["points"][0][1:])

    def test_no_space_returns_review(self):
        self.data["max_shift"]=.1
        _, outcome=repair_motion(self.data)
        self.assertEqual(outcome["decision"], "needs_review")
        self.assertEqual(outcome["before"], outcome["after"])

    def test_intentional_contact_protects_both_tracks(self):
        known=dict(id="held",radius=.23,half_height=.44,points=copy.deepcopy(self.data["tracks"][1]["points"]))
        self.data["tracks"].append(known)
        self.data["allowed_contacts"]=[["mint","held"]]
        _,outcome=repair_motion(self.data)
        self.assertFalse(outcome["applied"])
        self.assertEqual(len(outcome["after"]),2)

    def test_different_heights_do_not_trigger(self):
        for p in self.data["tracks"][1]["points"]: p[2]+=2
        _,outcome=repair_motion(self.data)
        self.assertEqual(outcome["before"],[])

    def test_missing_data_is_not_accepted(self):
        self.data["tracks"][1]["points"][0]=[0,1,float("inf")]
        with self.assertRaises(InputError): repair_motion(self.data)

    def test_cli_keeps_blocked_report(self):
        self.data["max_shift"]=0
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/"plan.json"
            src.write_text(json.dumps(self.data))
            dest=Path(tmp)/"audit"
            self.assertEqual(main(["motion-repair",str(src),"--out",str(dest)]),2)
            self.assertTrue((dest/"motion-result.json").is_file())


class TextRepairTest(unittest.TestCase):
    def test_exact_and_spoken_are_protected_by_default(self):
        from frameclause.textqa import repair_text
        value={"version":1,"duration":9,"glossary":{"grey":"gray"},"cues":[
            {"id":"sub","start":0,"end":2,"text":"grey 42"},
            {"id":"spoken","start":2,"end":4,"text":"grey 43","kind":"spoken"},
            {"id":"exact","start":4,"end":8,"text":"Draft","expected":"Final"}]}
        fixed,receipt=repair_text(value)
        self.assertEqual([c["text"] for c in fixed["cues"]],["gray 42","grey 43","Draft"])
        self.assertEqual(value["cues"][0]["text"],"grey 42")
        self.assertEqual(len(receipt["applied"]),1)
        fixed,_=repair_text(value,apply_exact=True)
        self.assertEqual(fixed["cues"][2]["text"],"Final")
