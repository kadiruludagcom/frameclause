import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from frameclause.core import Video
from frameclause.production import production_check


class ProductionTests(unittest.TestCase):
    def setup_example(self):
        plan={"version":1,"asset":"video","profile":"shorts","shots":[
            {"id":"scene","start":0,"end":3,"focus":["hands","speech","prop"],
             "windows":{"hands":[0,1.05],"speech":[1.25,2.2]},
             "checks":{"hands":[{"scope":"contact","rule":"hand-lock"}],
                       "speech":[{"scope":"performance","rule":"mouth"}],
                       "prop":[{"scope":"rig","rule":"no-overlap"}],
                       "review":[{"scope":"brief","rule":"visual-approval"}]}}]}
        def row(scope,key,kind,a,b,status="pass"):
            return {"asset":"video","scope":scope,"rule":key,"kind":kind,"window_start":a,"window_end":b,"status":status}
        proof={"findings":[row("contact","hand-lock","support_contact",0,1.05),
                           row("performance","mouth","mouth_pose",1.25,2.2),
                           row("rig","no-overlap","capsule_overlap",0,3),
                           {**row("brief","visual-approval","fact",0,3),"evidence":[{"source":"reviewer","start":0,"end":3}]}]}
        return plan,proof

    def evaluate(self,plan,proof,meta=None):
        with patch("frameclause.production.probe",return_value=meta or Video(1080,1920,3,24,True)):
            return production_check(Path("not-needed.mp4"),plan,proof)

    def test_realism_gate_accepts_only_suitable_scoped_proof(self):
        plan,p=self.setup_example()
        self.assertEqual(self.evaluate(plan,p)["decision"],"pass")
        p["findings"][0]["window_end"]=.15
        r=self.evaluate(plan,p)
        self.assertEqual(r["decision"],"needs_review")
        self.assertEqual(r["repair_tasks"][0]["rule"],"scene/hands")

    def test_confirmed_interpenetration_is_never_pass(self):
        plan,p=self.setup_example()
        p["findings"][2]["status"]="fail"
        r=self.evaluate(plan,p)
        self.assertEqual(r["decision"],"fail")
        self.assertIn("prop",r["repair_tasks"][0]["rule"])

    def test_auto_agent_cannot_self_certify_visual_realism(self):
        plan,p=self.setup_example()
        p["findings"][3]["evidence"][0]["source"]="agent"
        self.assertEqual(self.evaluate(plan,p)["decision"],"needs_review")

    def test_landscape_and_uncovered_timeline_fail_closed(self):
        plan,p=self.setup_example()
        r=self.evaluate(plan,p,Video(1920,1080,3,24,True))
        self.assertEqual(r["decision"],"fail")
        plan["shots"][0]["end"]=2.5
        self.assertEqual(self.evaluate(plan,p)["decision"],"needs_review")

if __name__=="__main__":unittest.main()
