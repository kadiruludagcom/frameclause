import json
import math
import shutil
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path
import numpy as np

from frameclause.core import InputError, analyze
from frameclause.project import compare_projects, run_project
from frameclause.rig import rig_check
from frameclause.sound import evaluate_sound


def encode(path,mode):
    rate=48000;t=np.arange(2*rate)/rate
    a=np.sin(t*math.tau*428)*.2
    if mode=="bad":
        a[int(.48*rate):int(1.14*rate)]=0
        a[int(1.40*rate):int(1.44*rate)]=.99999
    fx=path.with_suffix(".wav")
    with wave.open(str(fx),"wb") as p:
        p.setparams((2,2,rate,0,"NONE","not compressed"))
        p.writeframes((np.column_stack((a,-a))*32767).astype("<i2").tobytes())
    frames=np.full((48,128,160),48,np.uint8)
    if mode=="bad":frames[20:23]=210
    cmd=["ffmpeg","-y","-v","error","-f","rawvideo","-pixel_format","gray","-video_size","160x128","-framerate","24","-i","-","-i",str(fx),
         "-c:v","libx264","-pix_fmt","yuv420p","-threads","1","-c:a","pcm_s16le",str(path)]
    subprocess.run(cmd,input=frames.tobytes(),capture_output=True,check=True)
    fx.unlink()


def trace(fault):
    samples=[]
    for i in range(9):
        y=.05 if fault and 2<=i<=5 else .5
        samples.append({"time":i/10,"joints":{"arm_base":[-1,0,0],"arm_tip":[1,0,0],"prop_low":[0,y,-1],"prop_high":[0,y,1]}})
    return {"version":1,"units":"m","up_axis":"z","samples":samples,"rules":[{"id":"arm-clearance","type":"capsule_overlap","joint":"arm_base",
        "tip_joint":"arm_tip","other_joint":"prop_low","other_tip_joint":"prop_high","radius_m":.1,"other_radius_m":.1,"max_overlap_m":.02}]}


class CapsuleRule(unittest.TestCase):
    def test_crossing_capsules_report_real_interval_and_overlap(self):
        data=rig_check(trace(True))
        f=data["findings"][0]
        self.assertEqual(data["exit_code"],1)
        self.assertEqual(f["intervals"],[{"start":.2,"end":.5}])
        self.assertAlmostEqual(f["metrics"]["overlap_m"]["max"],.15)
        self.assertEqual(rig_check(trace(False))["exit_code"],0)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"ffmpeg suite")
class ProjectAndAudio(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)

    def fixture(self,variant,policy=None):
        root=self.root/variant
        root.mkdir()
        bad=variant.startswith("bad")
        encode(root/"scene.mkv","bad" if bad else "clean")
        (root/"rig.json").write_text(json.dumps(trace(bad)))
        (root/"visual.json").write_text(json.dumps({"version":1,"sample_fps":24,"rules":[{"id":"pulse","type":"flash","min_delta":policy or .25}]}))
        (root/"project.json").write_text(json.dumps({"version":1,"assets":[{"id":"opening","media":"scene.mkv","contract":"visual.json","rig":"rig.json",
                    "audio":{"silence":{"min_duration_s":.3},"near_clip":{"threshold_dbfs":-.15,"min_samples":8},"max_peak_dbfs":-1}}]}))
        return root,root/"project.json"

    def test_combined_report_catches_three_independent_lanes(self):
        root,man=self.fixture("bad")
        out=self.root/"proof"
        r=run_project(man,root,out)
        self.assertEqual(r["exit_code"],1)
        self.assertEqual({(f["scope"],f["rule"]) for f in r["findings"] if f["status"]=="fail"},
                         {("visual","pulse"),("rig","arm-clearance"),("audio","silence"),("audio","near_clip"),("audio","max_peak_dbfs")})
        pulse=next(f for f in r["findings"] if f["rule"]=="pulse")
        self.assertTrue((out/pulse["intervals"][0]["evidence"][0]).is_file())
        self.assertIn("arm-clearance",(out/"project-report.html").read_text())

    def test_compare_detects_regressions_and_rule_changes(self):
        a,am=self.fixture("clean")
        b,bm=self.fixture("bad")
        comp=compare_projects(am,a,bm,b,self.root/"compare")
        self.assertEqual(comp["exit_code"],1)
        self.assertEqual(sum(x["change"]=="regression" for x in comp["findings"]),5)
        c,cm=self.fixture("changed",policy=.55)
        comp=compare_projects(am,a,cm,c,self.root/"changed-compare")
        self.assertEqual(comp["exit_code"],2)
        self.assertTrue(any(x["change"]=="changed_policy" for x in comp["findings"]))

    def test_opposite_phase_stereo_is_not_silence(self):
        path=self.root/"scene.mkv";encode(path,"clean")
        r=evaluate_sound(path,{"silence":{"min_duration_s":.2},"min_rms_dbfs":-26})
        self.assertEqual(r["exit_code"],0)
        self.assertEqual(r["metrics"]["channels"],2)

    def test_audio_intervals_report_real_times(self):
        path=self.root/"scene.mkv";encode(path,"bad")
        r=evaluate_sound(path,{"silence":{"min_duration_s":.2},"near_clip":{"min_samples":8}})
        items={f["rule"]:f for f in r["findings"]}
        self.assertEqual(len(items["silence"]["intervals"]),1)
        interval=items["silence"]["intervals"][0]
        self.assertAlmostEqual(interval["start"],.48,delta=.021)
        self.assertAlmostEqual(interval["end"],1.14,delta=.021)
        self.assertTrue(all(abs(x["start"]-1.4)<.001 for x in items["near_clip"]["intervals"]))

    def test_workspace_traversal_is_rejected_before_output(self):
        path=self.root/"project.json"
        path.write_text(json.dumps({"version":1,"assets":[{"id":"demo","rig":"../out.json"}]}))
        out=self.root/"report"
        with self.assertRaisesRegex(InputError,"traverse"):run_project(path,self.root,out)
        self.assertFalse(out.exists())


if __name__=="__main__":unittest.main()
