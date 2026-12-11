import copy
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from frameclause.core import InputError
from frameclause.reference import read_reference, reference_check


def frame(x=10):
    image=Image.new("RGB",(96,64),"#162039")
    d=ImageDraw.Draw(image)
    d.rectangle((x,10,x+26,35),fill="#ffaa33")
    d.ellipse((61,26,83,48),fill="#58bdd0")
    return image


def rule(rid="one",**kw):
    return {"id":rid,"reference":"ref.png","at_s":.25,"limits":{"max_rgb_mae":0., "max_layout_mae":0.001,"max_edge_mae":.001},**kw}


class ReferenceCheck(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.out = self.root / "evidence"
        self.seq = self.root / "seq"
        self.seq.mkdir()
        frame().save(self.root/"ref.png")
        frame(42).save(self.root/"diff.png")
        for i,im in enumerate((frame(),frame(42),frame(42),frame())):
            im.save(self.seq/f"frame{i}.png")

    def run_rules(self,*rules,media=None):
        return reference_check(media or self.seq,{"version":1,"checks":list(rules)},self.root,self.out,
                               sequence_fps=4 if media is None else None)

    def test_numbered_png_exact_and_altered_with_evidence(self):
        result = self.run_rules(rule("match",at_s=.12),rule("changed"))
        good,bad = result["findings"]
        self.assertEqual(result["exit_code"],1)
        self.assertEqual((good["status"],good["metrics"]["rgb_mae"],good["actual_time_s"]),("pass",0.,0.))
        self.assertEqual(bad["status"],"fail")
        self.assertGreater(bad["metrics"]["layout_mae"], .01)
        self.assertGreater(bad["metrics"]["edge_mae"],.001)
        self.assertEqual(len(bad["reference_sha256"]),64)
        with Image.open(self.out/bad["evidence"][0]) as proof:
            self.assertGreater(proof.width,3*96)

    def test_require_aligned_or_explicit_crops(self):
        bigger=Image.new("RGB",(120,96),"white")
        bigger.paste(frame(),(12,16))
        bigger.save(self.root/"bigger.png")
        both=self.run_rules(rule("bad_shape",reference="bigger.png",at_s=0),
                            rule("authored",reference="bigger.png",at_s=0,
                                 media_region=[0,0,1,1], reference_region=[.1,1/6,.8,2/3]))
        self.assertEqual(both["exit_code"],2)
        self.assertEqual([a["status"] for a in both["findings"]],["inconclusive","pass"])

    def test_missing_corrupted_out_of_bounds_and_path_escape(self):
        (self.root/"forged.png").write_bytes(b"broken")
        result=self.run_rules(rule("missing",reference="absent.png"),rule("forged",reference="forged.png"),rule("outside_time",at_s=2))
        self.assertEqual({r["status"] for r in result["findings"]},{"inconclusive"})
        self.assertTrue(all(not r["evidence"] for r in result["findings"]))
        with self.assertRaisesRegex(InputError,"local PNG"):
            self.run_rules(rule(reference="../ref.png"))
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        ext = Path(outside.name)/"not-authorized.png"
        frame().save(ext)
        (self.root/"escape.png").symlink_to(ext)
        result=self.run_rules(rule(reference="escape.png"))
        self.assertEqual(result["exit_code"],2)
        self.assertIn("outside the workspace",result["findings"][0]["message"])

    def test_gif_presentation_intervals(self):
        gif=self.root/"video.gif"
        frame().save(gif,save_all=True,append_images=[frame(42)],duration=[250,500])
        result=self.run_rules(rule("gif-first",at_s=.22,limits={"max_rgb_mae":.01}),
                              rule("gif-next",at_s=.25,limits={"max_rgb_mae":.01}),media=gif)
        self.assertEqual([f["status"] for f in result["findings"]],["pass","fail"])
        self.assertEqual(result["findings"][1]["actual_time_s"],.25)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"requires local FFmpeg")
    def test_mp4_real_frame_timestamp(self):
        clip=self.root/"clip.mp4"
        subprocess.run(["ffmpeg","-v","error","-threads","1","-framerate","4","-i",str(self.seq/"frame%d.png"),
                        "-c:v","libx264","-pix_fmt","yuv420p","-threads","1",str(clip)],check=True)
        result=self.run_rules(rule("exact-time",at_s=.25,reference="diff.png",limits={"max_rgb_mae":.03}),
                              rule("close-time",at_s=.20,reference="diff.png",limits={"max_rgb_mae":.03}),
                              rule("not-close",at_s=.05),media=clip)
        good, close, distant = result["findings"]
        self.assertEqual([a["status"] for a in (good,close,distant)],["pass","pass","inconclusive"],result)
        self.assertAlmostEqual(close["actual_time_s"],.25,places=4)
        self.assertAlmostEqual(close["offset_s"],.05,places=4)

    def test_manifest_is_strict_and_bounded(self):
        cfg=self.root/"references.json"
        cfg.write_text('{"version":1,"version":1,"checks":[]}')
        with self.assertRaisesRegex(InputError,"duplicate"):
            read_reference(cfg)
        cfg.write_bytes(b" "*131073)
        with self.assertRaisesRegex(InputError,"128 KiB"):
            read_reference(cfg)
        partial=copy.deepcopy(rule())
        partial["reference_region"]=[0,0,1,1]
        with self.assertRaisesRegex(InputError,"both regions"):
            self.run_rules(partial)
