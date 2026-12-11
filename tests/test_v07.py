import copy
import json
import unittest
import tempfile
from pathlib import Path
from frameclause.performance import performance_check
from frameclause.project import run_project


def trace(bad=False):
    samples=[]
    for j in range(41):
        t=j/40
        closure=.010 if (not bad and 20<=j<=23) else .04
        mouth=.005 if (bad and j<16) or j>=26 else .045
        landmarks={"mouth_left":[.40,.61],"mouth_right":[.60,.61],"mouth_top":[.5,.61-mouth/2],
                   "mouth_bottom":[.5,.61+mouth/2],"nose":[.51 if not bad or j!=13 else .57,.51]}
        for side,x in [("left",.38),("right",.62)]:
            landmarks.update({f"{side}_eye_outer":[x-.055,.41],f"{side}_eye_inner":[x+.055,.41],
                              f"{side}_lid_top":[x,.41-closure/2],f"{side}_lid_bottom":[x,.41+closure/2]})
        samples.append({"time":t,"subjects":{"person":[-.22 if bad else .15,.15,.4,.65]},"faces":{"person":landmarks}})
    return {"version":1,"aspect":1,"samples":samples,"rules":[
        {"id":"safe-frame","type":"framing","subject":"person","edge_margin":.05,"min_visible":.95,"min_height":.55},
        {"id":"cue-ah","type":"mouth_pose","subject":"person","start":.20,"end":.60,
         "min_ratio":.18,"max_ratio":.35,"max_onset_lag_s":.10},
        {"id":"natural-blink","type":"blink","subject":"person","start":.40,"end":.80,"min_count":1},
        {"id":"head-stability","type":"face_jitter","subject":"person","max_step":.18}]}


class PerformanceTests(unittest.TestCase):
    def test_four_workflows_pass_trace(self):
        r=performance_check(trace())
        self.assertEqual(r["exit_code"],0)
        self.assertEqual(r["findings"][2]["metrics"]["complete_blinks"],1)

    def test_edge_cut_delayed_mouth_and_jerk_are_localized(self):
        r=performance_check(trace(True))
        self.assertEqual(r["exit_code"],1)
        self.assertTrue(all(row["status"]=="fail" for row in r["findings"]))
        self.assertAlmostEqual(r["findings"][1]["metrics"]["first_match_delay_s"],.20)
        self.assertEqual(r["findings"][3]["intervals"],[{"start":.325,"end":.35}])

    def test_missing_mouth_data_does_not_pass(self):
        a=trace(); a["samples"][11]["faces"]["person"].pop("mouth_top")
        self.assertEqual(performance_check(a)["exit_code"],2)

    def test_project_can_run_facial_trace_without_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/"trace.json").write_text(json.dumps(trace()))
            (root/"project.json").write_text(json.dumps({"version":1,"assets":[{"id":"talker","performance":"trace.json"}]}))
            out=root/"report"; result=run_project(root/"project.json",root,out)
            self.assertEqual(result["exit_code"],0)
            self.assertEqual(result["counts"]["pass"],4)
            self.assertTrue((out/"assets"/"talker"/"performance.json").is_file())

    def test_closed_at_start_is_not_a_blink(self):
        a=trace()
        a['rules']=[a['rules'][2]]
        for entry in a['samples']:
            for side in ('left','right'):
                f=entry['faces']['person']
                f[side+'_lid_top'][1]=.409
                f[side+'_lid_bottom'][1]=.411
        r=performance_check(a)
        self.assertEqual(r["findings"][0]["metrics"]["complete_blinks"],0)
        self.assertEqual(r["exit_code"],1)

if __name__=="__main__":unittest.main()
