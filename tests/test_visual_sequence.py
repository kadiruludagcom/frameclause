import tempfile
from pathlib import Path
import unittest

from PIL import Image

from frameclause.visual_review import visual_review


class VisualSequenceTest(unittest.TestCase):
    def test_gif_color_review_uses_embedded_delays(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            red, green, blue = [Image.new("RGB", (20, 20), x) for x in ("red", "lime", "blue")]
            red.save(p/"timed.gif", save_all=True, append_images=[green, blue], duration=[750, 200, 550], loop=0)
            out = p/"review"
            result = visual_review(p/"timed.gif", out)
            self.assertEqual(result["source_timing"], "gif")
            self.assertEqual([(x["time_s"], x["mean_luma"]) for x in result["samples"]],
                             [(0., 54.21), (.5, 54.21), (1., 18.41)])
            with Image.open(out/"visual-review.png") as sheet:
                self.assertEqual(sheet.getpixel((384,30)), (255,0,0))

    def test_numbered_png_sample_timeline_and_alpha(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            seq = p/"frames"
            seq.mkdir()
            Image.new("RGBA", (20,20), (255,255,255,0)).save(seq/"f001.png")
            Image.new("RGBA", (20,20), (255,0,0,255)).save(seq/"f002.png")
            result = visual_review(seq, p/"review", sequence_fps=2.)
            self.assertEqual(result["source_timing"], "numbered_png")
            self.assertEqual([x["mean_luma"] for x in result["samples"]], [24., 54.21])
