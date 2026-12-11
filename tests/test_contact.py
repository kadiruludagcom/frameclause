"""Deterministic controls for moving surface and point contacts."""
import copy
import json
import math
from pathlib import Path
import tempfile
import unittest

from frameclause.contact import contact_check, read_contact
from frameclause.core import InputError


def trace(*, broken=False):
    samples = []
    for index in range(6):
        theta = index*.27
        x = [math.cos(theta),math.sin(theta),0]
        y = [-math.sin(theta),math.cos(theta),0]
        origin = [index*.17,index*.05,index*.10]
        def transform(a,b,h):
            return [origin[k]+a*x[k]+b*y[k]+(h if k==2 else 0) for k in range(3)]
        drag = .32 if broken and index == 3 else 0
        lift = .18 if broken and index == 3 else -.10 if broken and index == 4 else 0
        samples.append(dict(time=index/10,joints={
            "platform":origin,"platform_x":transform(1,0,0),"platform_y":transform(.05,1,0),
            "sole":transform(.22+drag,-.07,lift),"handle":transform(.3,.4,1),
            "finger":transform(.3,.4,1.17 if broken and index == 3 else 1),
        }))
    rules=[
        {"id":"sole-on-platform","type":"support_contact","joint":"sole","target":"platform",
         "surface_axes":["platform_x","platform_y"],"start":0,"end":.5,
         "max_gap_m":.02,"max_penetration_m":.015,"max_drift_m":.03,"max_speed_mps":.75},
        {"id":"finger-on-handle","type":"support_contact","joint":"finger","target":"handle",
         "start":0,"end":.5,"max_gap_m":.02,"max_drift_m":.03},
    ]
    return {"version":1,"units":"m","up_axis":"z","samples":samples,"rules":rules}


class TestContact(unittest.TestCase):
    def test_translating_rotating_lift_does_not_flag_riding_foot(self):
        result=contact_check(trace())
        self.assertEqual(result["decision"],"pass")
        m=result["findings"][0]["metrics"]
        self.assertEqual(m["separation_m"]["max"],0)
        self.assertEqual(m["drift_m"]["max"],0)

    def test_catches_support_loss_penetration_and_detached_finger(self):
        result=contact_check(trace(broken=True))
        self.assertEqual(result["decision"],"fail")
        a,b=result["findings"]
        self.assertEqual(a["metrics"]["separation_m"]["max"],.18)
        self.assertEqual(a["metrics"]["penetration_m"]["max"],.10)
        self.assertEqual(a["metrics"]["drift_m"]["max"],.32)
        self.assertEqual(a["metrics"]["separation_m"]["intervals"],[dict(start=.3,end=.3)])
        self.assertEqual(a["metrics"]["penetration_m"]["intervals"],[dict(start=.4,end=.4)])
        self.assertEqual(b["metrics"]["separation_m"]["max"],.17)

    def test_large_gap_and_hidden_locator_need_review(self):
        t=trace()
        del t["samples"][3]
        self.assertEqual(contact_check(t)["exit_code"],2)
        t=trace()
        del t["samples"][3]["joints"]["handle"]
        self.assertEqual([f["status"] for f in contact_check(t)["findings"]],["pass","inconclusive"])

    def test_degenerate_axis_never_passes(self):
        t=trace()
        row=t["samples"][3]["joints"]
        row["platform_y"]=copy.deepcopy(row["platform_x"])
        self.assertEqual(contact_check(t)["findings"][0]["status"],"inconclusive")

    def test_validates_rule_even_outside_coverage(self):
        t=trace()
        t["rules"][0].update(start=2,end=3,max_penetration_m=-1)
        with self.assertRaises(InputError):
            contact_check(t)

    def test_applies_rule_only_inside_declared_interval(self):
        t=trace(broken=True)
        for rule in t["rules"]:
            rule["end"]=.2
        self.assertEqual(contact_check(t)["decision"],"pass")

    def test_keeps_confirmed_failure_alongside_inconclusive(self):
        t=trace(broken=True)
        del t["samples"][2]["joints"]["platform_y"]
        r=contact_check(t)
        self.assertEqual(r["exit_code"],1)
        self.assertEqual([f["status"] for f in r["findings"]],["inconclusive","fail"])

    def test_grip_detects_flip_with_zero_separation(self):
        t=trace()
        for index,sample in enumerate(t["samples"]):
            q=sample["joints"];theta=index*.27
            q["sole_x"]=[q["sole"][0]+math.cos(theta),q["sole"][1]+math.sin(theta),q["sole"][2]]
            q["sole_y"]=[q["sole"][0]-math.sin(theta),q["sole"][1]+math.cos(theta),q["sole"][2]]
        t["rules"][0].update(joint_axes=["sole_x","sole_y"],normal_alignment="aligned",
                             max_normal_error_deg=25,max_twist_error_deg=35)
        clean=contact_check(t)
        self.assertEqual(clean["decision"],"pass")
        self.assertEqual(clean["findings"][0]["metrics"]["grip_twist_error_deg"]["max"],0)
        for j,key in enumerate(("sole_x","sole_y"),start=3):
            q=t["samples"][j]["joints"]
            q[key]=[2*a-b for a,b in zip(q["sole"],q[key])]
        failed=contact_check(t)["findings"][0]
        self.assertEqual(failed["metrics"]["separation_m"]["max"],0)
        self.assertEqual(failed["metrics"]["grip_normal_error_deg"]["intervals"],[dict(start=.3,end=.4)])
        self.assertEqual(failed["metrics"]["grip_twist_error_deg"]["intervals"],[dict(start=.3,end=.3)])
        self.assertEqual(failed["status"],"fail")

    def test_grip_requires_a_separate_complete_frame(self):
        t=trace()
        t["rules"][0]["max_normal_error_deg"]=30
        with self.assertRaises(InputError):
            contact_check(t)
        t["rules"][0].update(joint_axes=["sole_x","sole_y"],normal_alignment="opposed")
        result=contact_check(t)
        self.assertEqual(result["findings"][0]["status"],"inconclusive")

    def test_reader_limit(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"contact.json"
            p.write_text(json.dumps(trace()))
            self.assertEqual(read_contact(p)["version"],1)
            with p.open("wb") as f:
                f.truncate(16*1024**2+1)
            with self.assertRaises(InputError):
                read_contact(p)


if __name__=="__main__":
    unittest.main()

