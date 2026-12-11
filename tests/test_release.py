import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from frameclause.core import InputError
from frameclause.quality import compare_quality
from frameclause.release import run_release,verify_release


def video(path,mode,res="160x256"):
    w,h=map(int,res.split("x"))
    y,x=np.mgrid[0:h,0:w]
    matrices=[]
    for f in range(48):
        raw=np.uint8(55+110*(((x+f)//4+y//4)%2)+27*np.sin(y/8))
        if mode=="blur":
            raw=np.repeat(np.repeat(raw.reshape(h//8,8,w//8,8).mean((1,3)),8,0),8,1).astype(np.uint8)
        elif mode=="alternate":
            raw=np.clip(raw.astype(int)+(20 if f%2 else -20),0,255).astype(np.uint8)
        matrices.append(raw.tobytes())
    subprocess.run(["ffmpeg","-v","error","-f","rawvideo","-pixel_format","gray","-video_size",res,
                    "-framerate","24","-i","pipe:0","-c:v","libx264","-crf","11","-pix_fmt","yuv420p","-threads","1",str(path)],
                   input=b"".join(matrices),check=True,capture_output=True)


CFG={"version":1,"sample_fps":24,"analysis_width":160,"regions":[{"id":"detail","start":.1,"end":1.8,"min_ssim":.90,
                     "min_detail_ratio":.7,"max_temporal_residual":.075,"max_bad_fraction":.1}]}


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg fixture tools")
class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.root=Path(tmp.name);self.addCleanup(tmp.cleanup)
        self.master=self.root/"master.mp4";self.final=self.root/"final.mp4"
        video(self.master,"clean");video(self.final,"clean")
        (self.root/"format.json").write_text(json.dumps({"version":1,"rules":[{"id":"delivery","type":"format","width":160}]}))
        (self.root/"quality.json").write_text(json.dumps(CFG))
        (self.root/"project.json").write_text(json.dumps({"version":1,"assets":[{"id":"film","media":"final.mp4","contract":"format.json"}]}))
        self.manifest={"version":1,"project":"project.json","exports":["final.mp4"],
           "required":[{"asset":"film","scope":"visual","rule":"delivery"}],
           "quality":[{"id":"master-match","master":"master.mp4","candidate":"final.mp4","contract":"quality.json"}]}

    def run_gate(self):
        path=self.root/"release.json";path.write_text(json.dumps(self.manifest))
        out=self.root/"release"
        return run_release(path,self.root,out),out

    def test_ready_then_media_or_report_mutation_blocks(self):
        r,d=self.run_gate()
        self.assertEqual(r["decision"],"ready")
        receipt=d/"release-receipt.json"
        self.assertEqual(verify_release(receipt,self.root)["decision"],"verified")
        with self.final.open("ab") as f:f.write(b"modified")
        self.assertEqual(verify_release(receipt,self.root)["changed"],[{"path":"final.mp4","scope":"input"}])
        (d/"project"/"project-result.json").write_text("{}")
        self.assertIn({"path":"project/project-result.json","scope":"report"},verify_release(receipt,self.root)["changed"])

    def test_failed_quality_blocks_and_creates_timed_repair_items(self):
        self.final.unlink();video(self.final,"blur")
        r,out=self.run_gate()
        self.assertEqual(r["decision"],"blocked")
        q=json.loads((out/"repair-queue.json").read_text())["items"]
        self.assertTrue(any(a["scope"]=="quality" and a["start"] is not None for a in q))
        self.assertTrue((out/"quality"/"master-match"/"quality-01.png").is_file())

    def test_missing_required_check_is_never_ready(self):
        self.manifest["required"][0]["rule"]="not-run"
        r,_=self.run_gate()
        self.assertEqual(r["decision"],"needs_review")
        self.assertEqual(r["missing"][0]["rule"],"not-run")

    def test_same_asset_cannot_be_its_own_master(self):
        self.manifest["quality"][0]["master"]="final.mp4"
        with self.assertRaisesRegex(InputError,"distinct"):self.run_gate()

    def test_brightness_pulses_measured_relative_to_same_motion_in_master(self):
        self.final.unlink();video(self.final,"alternate")
        conf={"version":1,"analysis_width":160,"sample_fps":24,
              "regions":[{"id":"temporal-only","max_temporal_residual":.06}]}
        r=compare_quality(self.master,self.final,conf,self.root/"temporal")
        self.assertEqual(r["decision"],"fail")
        self.assertGreater(r["findings"][0]["metrics"]["temporal_residual"]["p95"],.10)

    def test_canvas_mismatch_needs_review(self):
        self.final.unlink();video(self.final,"clean","160x240")
        r=compare_quality(self.master,self.final,CFG,self.root/"mismatch")
        self.assertEqual(r["decision"],"needs_review")

if __name__=="__main__":unittest.main()
