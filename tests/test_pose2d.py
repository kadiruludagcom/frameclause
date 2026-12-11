import copy
import unittest

from frameclause.core import InputError
from frameclause.pose2d import pose2d_check


def walk(broken=False):
    times=[0,.125,.25,.375,.5]
    points=[]
    for i,t in enumerate(times):
        x=i*5
        # The support moves. A fixed contact is defined in support-local coordinates.
        frame={"heel":[x+(2.6*i if broken else 0),20],"deck":[x,20],
               "hip":[x,0],"knee":[x+3,8],"ankle":[x,16],
               "wrist":[x+(38 if broken and i==3 else 0),12]}
        if broken and i==2:frame["knee"]=[x-3,8];frame["ankle"]=[x,22]
        points.append({"time":t,"points":frame})
    common=dict(track="walker",start=0,end=.5,max_gap_s=.13)
    return dict(version=1,source="renderer",space="scene_px",tracks={"walker":points},rules=[
        dict(common,id="plant",type="plant_drift",point="heel",anchor="deck",max_px=2),
        dict(common,id="bend",type="joint_bend",a="hip",joint="knee",b="ankle",side="clockwise",min_sine=.08),
        dict(common,id="seam",type="jump",point="wrist",max_px_s=90),
        dict(common,id="leg",type="limb_length",a="knee",b="ankle",rest_px=8.54,max_fraction=.15)])


class Pose2DTest(unittest.TestCase):
    def test_clean_and_error_categories(self):
        self.assertEqual(pose2d_check(walk())["decision"],"pass")
        result=pose2d_check(walk(True))
        self.assertEqual(result["decision"],"fail")
        self.assertEqual({x["rule"] for x in result["retry_queue"]},{"plant","bend","seam","leg"})
        self.assertEqual(result["findings"][1]["intervals"],[{"start_s":.25,"end_s":.25}])
        self.assertEqual(result["findings"][0]["worst"]["value"],10.4)

    def test_model_estimates_and_missing_coverage_never_pass(self):
        for source in (walk(),walk(True)):
            source["source"]="model_estimate"
            result=pose2d_check(source)
            self.assertEqual(result["exit_code"],2)
            self.assertFalse(any(x["status"]=="pass" for x in result["findings"]))
        s=walk(); s["tracks"]["walker"].pop(2)
        self.assertEqual(pose2d_check(s)["decision"],"needs_review")

    def test_ambiguous_bend_requests_review(self):
        s=walk(); points=s["tracks"]["walker"][2]["points"]
        points["knee"]=[points["hip"][0],8]
        r=pose2d_check(s)
        self.assertEqual(r["findings"][1]["status"],"needs_review")

    def test_bad_schema_and_cut_gap(self):
        s=walk();s["rules"].append(copy.deepcopy(s["rules"][0]))
        with self.assertRaises(InputError):
            pose2d_check(s)
        s=walk();s["tracks"]["walker"][3]["time"]=.42
        r=pose2d_check(s)
        self.assertFalse(r["findings"][2]["coverage_complete"])
