import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from frameclause.core import InputError, probe, VIDEO_DEMUXERS

class DecoderBoundary(unittest.TestCase):
    def test_all_allowed_video_demuxers_are_standalone_containers(self):
        formats=VIDEO_DEMUXERS.split(",")
        self.assertIn("matroska",formats)
        self.assertNotIn("concat",formats)
        self.assertNotIn("hls",formats)
        self.assertNotIn("image2",formats)

    def test_probe_passes_video_demuxer_allowlist(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"sample.mp4";p.write_bytes(b"not a video")
            with patch("frameclause.core.tool", return_value="ffprobe"), patch(
                "frameclause.core.subprocess.run", side_effect=subprocess.CalledProcessError(1,"ffprobe")
            ) as sp:
                with self.assertRaises(InputError):probe(p)
                args=sp.call_args.args[0]
                self.assertEqual(args[args.index("-format_whitelist")+1], VIDEO_DEMUXERS)
                self.assertEqual(args[args.index("-protocol_whitelist")+1], "file")
