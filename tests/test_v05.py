import copy
import json
import tempfile
import unittest
from pathlib import Path
from PIL import Image, ImageDraw

from frameclause.cli import main
from frameclause.core import InputError, analyze, probe
from frameclause.rig import rig_check


def pattern(x):
    p=Image.new("RGB",(160,128),"#17202b")
    d=ImageDraw.Draw(p)
    d.rectangle((x,18,x+55,106),fill="#ffe76c")
    return p


def gif(path,fault=False):
    pos=[19,20,21,22,23,24,25,26,27,28,29] if fault else [19,21,23,21]
    durations=[80,80,900]+[80]*(len(pos)-3) if fault else [80,120,80,120]
    frames=[pattern(x) for x in pos]
    frames[0].save(path,save_all=True,append_images=frames[1:],duration=durations,loop=1 if fault else 0,optimize=False)


class Animations(unittest.TestCase):
    def test_native_gif_metadata_and_bad_seam_and_pause(self):
        with tempfile.TemporaryDirectory() as p:
            d=Path(p); path=d/"test.gif";gif(path,True)
            cfg={"version":1,"rules":[{"id":"seam","type":"loop","max_ratio":2,"max_seam_delta":.03},
                 {"id":"cadence","type":"cadence","min_frames":4,"max_hold_s":.2,"infinite_loop":True}]}
            result=analyze(path,cfg,d/"evidence")
            self.assertEqual(result.exit_code,1)
            self.assertEqual(result.video.frame_count,11)
            self.assertEqual(sum(f.status=="fail" for f in result.findings),3)
            f=next(f for f in result.findings if f.start==.16)
            self.assertEqual(f.end,1.06)
            self.assertEqual(probe(path).loop_count,1)

    def test_clean_gif_passes_the_same_kind_of_rules(self):
        with tempfile.TemporaryDirectory() as p:
            d=Path(p);path=d/"ok.gif";gif(path)
            cfg={"version":1,"rules":[{"id":"seam","type":"loop","max_ratio":2,"max_seam_delta":.03},
                 {"id":"cadence","type":"cadence","min_frames":4,"max_hold_s":.2,"infinite_loop":True}]}
            result=analyze(path,cfg,d/"evidence")
            self.assertEqual(result.exit_code,0)
            self.assertAlmostEqual(result.video.duration,.4)

    def test_numbered_png_from_varied_start_and_cli(self):
        with tempfile.TemporaryDirectory() as p:
            d=Path(p);seq=d/"frames";seq.mkdir()
            for i in range(101,105):pattern(20+i).save(seq/f"shot_{i:04}.png")
            cfg=d/"check.json";cfg.write_text(json.dumps({"version":1,"rules":[{"id":"delivery","type":"format","width":160,"fps":24,"audio":False}]}))
            self.assertEqual(main(["check",str(seq),"--sequence-fps","24","--contract",str(cfg),"--out",str(d/"out")]),0)
            (seq/"shot_0102.png").unlink()
            with self.assertRaisesRegex(InputError,"missing PNG frame at index 102"):probe(seq,24)

    def test_numbered_png_does_not_allow_corrupt_dimensions(self):
        with tempfile.TemporaryDirectory() as p:
            d=Path(p);pattern(5).save(d/"a001.png");Image.new("RGB",(144,128)).save(d/"a002.png")
            with self.assertRaisesRegex(InputError,"dimensions changed"):probe(d,12)

    def test_gif_rejects_zero_delay_instead_of_guessing(self):
        with tempfile.TemporaryDirectory() as p:
            path=Path(p)/"unknown.gif"
            pattern(1).save(path,save_all=True,append_images=[pattern(22)],duration=[0,100])
            with self.assertRaisesRegex(InputError,"zero delay"):probe(path)


def telemetry(bad=False):
    samples=[]
    for i in range(25):
        t=i/24
        x=0.0 if not bad else .25*t
        foot=[x,-.06 if bad and i>11 else 0,0]
        knee=[x,foot[1]+(.5 if bad else .4),0]
        hip=[x+(1.0 if bad and i>=12 else 0),knee[1]+.4,0]
        samples.append({"time":t,"joints":{"foot":foot,"knee":knee,"hip":hip,
            "ball":[t,2+4*t-(2 if bad else 4.905)*t*t,0]}})
    return {"version":1,"units":"m","up_axis":"y","samples":samples,"rules":[
        {"id":"plant","type":"foot_slide","joint":"foot","start":0,"end":1},
        {"id":"floor","type":"floor_penetration","joint":"foot"},
        {"id":"tibia","type":"bone_length","joint":"knee","other_joint":"foot","rest_m":.4},
        {"id":"airborne","type":"ballistic","joint":"ball","start":0,"end":1},
        {"id":"knee","type":"joint_angle","joint":"knee","parent_joint":"hip","child_joint":"foot","min_deg":135},
        {"id":"root-pop","type":"joint_jump","joint":"hip"}]}


class MotionTelemetry(unittest.TestCase):
    def test_six_rules_are_clean_on_matched_fixture(self):
        out=rig_check(telemetry());self.assertEqual(out["exit_code"],0)
        self.assertEqual(len(out["findings"]),6)

    def test_six_seeded_faults_report_intervals(self):
        out=rig_check(telemetry(True));self.assertEqual(out["exit_code"],1)
        self.assertTrue(all(f["status"]=="fail" and f["intervals"] for f in out["findings"]))

    def test_missing_joint_or_missing_samples_are_never_clean(self):
        doc=telemetry();doc["samples"][9]["joints"].pop("foot")
        self.assertEqual(rig_check(doc)["exit_code"],2)
        doc=telemetry();doc["samples"]=doc["samples"][::7]
        self.assertEqual(rig_check(doc)["exit_code"],2)

    def test_no_claim_about_gravity_without_an_explicit_window(self):
        doc=telemetry();del doc["rules"][3]["end"]
        with self.assertRaisesRegex(InputError,"explicitly declare"):rig_check(doc)


if __name__=="__main__":unittest.main()
