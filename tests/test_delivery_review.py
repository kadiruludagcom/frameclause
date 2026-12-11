import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from frameclause.cli import main
from frameclause.core import probe
from frameclause.agent import file_hash
from frameclause.sound import evaluate_sound

def cli(*args):
    with contextlib.redirect_stdout(io.StringIO()):
        return main(list(map(str,args)))


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
class DeliveryReview(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)

    def fixture(self,name,color,audio=True):
        path=self.root/(name+".mp4")
        cmd=["ffmpeg","-nostdin","-v","error","-f","lavfi","-i",f"color={color}:s=320x180:r=24:d=1.5"]
        if audio:
            cmd+=["-f","lavfi","-i","aevalsrc=0.88*sin(2*PI*440*t):s=48000:d=1.5","-c:a","aac"]
        subprocess.run(cmd+["-c:v","libx264","-pix_fmt","yuv420p","-threads","2",str(path)],
                       check=True,capture_output=True,timeout=30)
        return path

    def test_fit_without_blender_and_verify_peaks(self):
        source=self.fixture("source","red")
        orig=file_hash(source)
        raw=evaluate_sound(source,{"required":True})
        self.assertGreater(raw["metrics"]["sample_peak_dbfs"],-6)
        out=self.root/"repair"
        self.assertEqual(cli("repair-media",source,"--out",out,"--canvas","portrait","--max-peak-dbfs","-6"),0)
        p=out/"repaired.mp4"
        meta=probe(p)
        self.assertEqual((meta.width,meta.height),(1080,1920))
        self.assertTrue(meta.audio)
        self.assertEqual(file_hash(source),orig)
        receipt=json.loads((out/"repair-result.json").read_text())
        self.assertLessEqual(receipt["encoded_sample_peak_dbfs"],-6)
        self.assertLess(receipt["gain_db"],0)
        # The color region survives, surrounded by padding: no crop to fill.
        cmd=["ffmpeg","-nostdin","-v","error","-i",str(p),"-vf","scale=18:32","-frames:v","1",
             "-pix_fmt","rgb24","-threads:v","1","-f","rawvideo","-"]
        f=subprocess.run(cmd,check=True,capture_output=True,timeout=30).stdout
        self.assertLess(f[9*3],8)
        self.assertGreater(f[(16*18+9)*3],200)

    def test_dry_run_no_mp4_and_no_overwrite(self):
        source=self.fixture("source","white",False)
        out=self.root/"plan"
        self.assertEqual(cli("repair-media",source,"--out",out,"--canvas","square","--dry-run"),0)
        self.assertFalse((out/"repaired.mp4").exists())
        self.assertEqual(json.loads((out/"repair-result.json").read_text())["decision"],"planned")

    def test_no_audio_does_not_add_fake_track(self):
        source=self.fixture("silent","black",False)
        out=self.root/"repair"
        self.assertEqual(cli("repair-media",source,"--out",out,"--canvas","square"),0)
        self.assertFalse(probe(out/"repaired.mp4").audio)
        self.assertEqual(cli("repair-media",source,"--out",self.root/"without","--max-peak-dbfs","-6","--json"),2)

    def test_color_review_does_not_approve(self):
        source=self.fixture("dark","black",False)
        out=self.root/"look"
        self.assertEqual(cli("visual-review",source,"--out",out),0)
        r=json.loads((out/"visual-review.json").read_text())
        self.assertEqual(r["decision"],"editorial_review_required")
        self.assertGreaterEqual(r["cue_counts"]["mostly_dark"],2)
        self.assertTrue((out/"visual-review.png").is_file())

    def test_doctor_json_lists_optional_blender(self):
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(main(["doctor","--json"]),0)
        d=json.loads(stdout.getvalue())
        self.assertFalse(d["checks"]["blender"]["required"])
