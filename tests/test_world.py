import copy
import unittest
from frameclause.core import InputError
from frameclause.world import world_check


def fixture():
    return {"version":1,"samples":[
        {"time":i,"channels":{"cart":[i,.12,0],"door":angle,"head":[i,0,1.7],"hat":[i,0,1.8],
         "entry":i==1,"light":"green" if i==1 else "red","breath":v}}
        for i,(angle,v) in enumerate(zip((-15,90,100,70,25),(1.,1.4,1.,1.4,1.)))],
        "rules":[
            {"id":"rail","type":"route","channel":"cart","points":[[0,0,0],[4,0,0]],"max_error":.01,"repair_max":.2},
            {"id":"hinge","type":"range","channel":"door","min":0,"max":95,"repair_max":20},
            {"id":"traffic","type":"signal","channel":"entry","other":"light","allowed":["green"]},
            {"id":"hat","type":"stays-attached","channel":"hat","other":"head","offset":[0,0,.1],"max_error":.05},
            {"id":"breathing","type":"cycles","channel":"breath","low":1.05,"high":1.35,"min_count":2}]}


class WorldTest(unittest.TestCase):
    def test_repair_route_and_hinge(self):
        doc=fixture()
        src=copy.deepcopy(doc)
        fixed,r=world_check(doc,repair=True)
        self.assertEqual(doc,src)
        self.assertEqual(r["decision"],"pass")
        self.assertEqual([x["changed_samples"] for x in r["applied"]],[5,2])
        self.assertEqual(fixed["samples"][1]["channels"]["cart"],[1.,0.,0.])

    def test_real_failure_and_missing_evidence(self):
        doc=fixture()
        doc["samples"][1]["channels"]["light"]="red"
        del doc["samples"][2]["channels"]["hat"]
        _,r=world_check(doc,repair=True)
        self.assertEqual(r["decision"],"needs_review")
        self.assertEqual([x["status"] for x in r["findings"]],["pass","pass","fail","inconclusive","pass"])

    def test_repair_does_not_introduce_regression(self):
        doc=fixture()
        doc["rules"].append({"id":"distance","type":"distance","channel":"cart","other":"hat",
                             "min":1.803,"max":1.81})
        fixed,r=world_check(doc,repair=True)
        self.assertEqual(r["rejected_regressions"],["distance"])
        self.assertEqual(r["applied"],[])
        self.assertEqual(fixed,doc)

    def test_route_rejects_degenerate_segments(self):
        doc=fixture();doc["rules"][0]["points"]=[[0,0,0],[0,0,0]]
        with self.assertRaises(InputError):
            world_check(doc)

    def test_project_accepts_world_in_release_check(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from frameclause.project import run_project
        with TemporaryDirectory() as t:
            root=Path(t)
            trace=root/"observed.json"
            trace.write_text(json.dumps(fixture()))
            p=root/"project.json"
            p.write_text(json.dumps({"version":1,"assets":[{"id":"world","world":trace.name}]}))
            result=run_project(p,root,root/"result")
            self.assertEqual(result["counts"]["fail"],2)
            self.assertTrue(all(f["scope"]=="world" for f in result["findings"]))
