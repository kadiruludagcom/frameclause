"""Unit, media pipeline, and loopback Studio acceptance tests."""
import http.client
import json
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path

import numpy as np

from frameclause.cli import main
from frameclause.compare import summarize
from frameclause.core import Finding, InputError, Report, SampleRule, Video, validate
from frameclause.studio import Server, Studio
from test_core import BASE, fixture


class MotionTests(unittest.TestCase):
    def test_background_translation_does_not_hide_held_subject(self):
        textured = np.random.default_rng(81).integers(20, 235, (144, 216), dtype=np.uint8)
        raw = {"id": "actor", "type": "motion", "start": 0, "end": 2, "region": [.15, .45, .55, .4]}
        shifted = dict(raw, anchor=[.16, .08, .60, .29])
        fps = 8
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            base = Video(216, 144, 2, 24, False)
            rules = [SampleRule(r, i, out, base, 216, 144, fps)
                     for i, r in enumerate(validate({"version": 1, "rules": [raw, dict(shifted, id="corrected")]})["rules"], 1)]
            for i in range(fps * 2):
                f = np.roll(textured, (i, 2*i), axis=(0, 1))
                for rule in rules:
                    rule.feed(f, i/fps)
            self.assertEqual(rules[0].finish()[0].status, "pass")
            corrected = rules[1].finish()[0]
            self.assertEqual(corrected.status, "fail")
            self.assertGreater(corrected.end-corrected.start, 1.5)
            self.assertEqual(len(corrected.evidence), 2)

    def test_untextured_anchor_is_inconclusive(self):
        meta = Video(216, 144, 2, 24, False)
        raw = {"id": "actor", "type": "motion", "region": [.1, .4, .5, .4], "anchor": [.2, .1, .4, .2]}
        config = validate({"version": 1, "rules": [raw]})["rules"][0]
        with tempfile.TemporaryDirectory() as d:
            rule = SampleRule(config, 1, Path(d), meta, 216, 144, 8)
            for i in range(16):
                rule.feed(np.full((144, 216), i, dtype=np.uint8), i/8)
            self.assertEqual(rule.finish()[0].status, "inconclusive")

    def test_invalid_anchor_confidence_requires_anchor(self):
        raw = {"id": "actor", "type": "motion", "region": [.1, .4, .5, .4], "min_confidence": 8}
        with self.assertRaisesRegex(InputError, "requires an anchor"):
            validate({"version": 1, "rules": [raw]})


class CompareTests(unittest.TestCase):
    def test_status_precedence_and_changes(self):
        m = Video(640, 360, 6, 24, False)
        def f(k, st):
            return Finding(k, "motion", st, "fixture")
        a = Report("baseline", m, 8, [f("fixed", "fail"), f("regression", "pass"), f("uncertain", "fail"),
                                        f("uncertain", "inconclusive"), f("stable", "pass")])
        b = Report("candidate", m, 8, [f("fixed", "pass"), f("regression", "fail"), f("uncertain", "pass"),
                                        f("stable", "pass")])
        j = summarize(a, b)
        self.assertEqual(j["candidate_exit_code"], 1)
        self.assertEqual(j["comparison_exit_code"], 2)
        self.assertEqual({r["rule"]: r["change"] for r in j["rules"]},
                         {"fixed":"fixed","regression":"regression","uncertain":"needs_review","stable":"unchanged_pass"})


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg/FFprobe unavailable")
class StudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.work = Path(cls.tmp.name)
        cls.baseline = cls.work/"freeze.mp4"
        cls.candidate = cls.work/"pass.mp4"
        fixture.generate(cls.baseline, "freeze")
        fixture.generate(cls.candidate, "pass")
        cls.contract = json.loads((BASE/"examples/demo-contract.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.local = tempfile.TemporaryDirectory(dir=self.work)
        self.state = Studio(self.candidate, self.baseline, self.contract, Path(self.local.name))
        self.server = Server(0, self.state)
        self.loop = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .05})
        self.loop.start()

    def tearDown(self):
        self.server.shutdown()
        self.loop.join(5)
        if self.state.worker:
            self.state.worker.join(8)
        self.server.server_close()
        self.local.cleanup()

    def request(self, url, method="GET", headers=None, payload=None):
        with_headers = dict(headers or {})
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            conn.request(method, url, body=payload, headers=with_headers)
            r = conn.getresponse()
            return r.status, dict(r.getheaders()), r.read()
        finally:
            conn.close()

    def test_assets_private_boundary_and_video_ranges(self):
        status, headers, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn(b"FrameClause Studio", body)
        self.assertEqual(headers["Cross-Origin-Resource-Policy"], "same-origin")
        self.assertEqual(self.request("/app.js")[0], 200)
        self.assertEqual(self.request("/style.css")[0], 200)
        self.assertEqual(self.request("/api/session", headers={"Host":"example.invalid"})[0], 403)
        self.assertEqual(self.request("/api/session", headers={"Sec-Fetch-Site":"cross-site"})[0], 403)
        status, headers, body = self.request("/video/candidate", headers={"Range":"bytes=8-23"})
        self.assertEqual(status, 206)
        self.assertEqual(body, self.candidate.read_bytes()[8:24])
        self.assertTrue(headers["Content-Range"].startswith("bytes 8-23/"))
        status, _, body = self.request("/video/candidate", headers={"Range":"bytes=-16"})
        self.assertEqual((status, body), (206, self.candidate.read_bytes()[-16:]))
        self.assertEqual(self.request("/video/candidate", headers={"Range":"bytes=9999999-"})[0], 416)
        self.assertEqual(self.request("/video/candidate", method="HEAD")[2], b"")

    def test_run_token_poll_compare_and_evidence(self):
        state = json.loads(self.request("/api/session")[2])
        self.assertEqual(set(state["videos"]), {"baseline", "candidate"})
        payload = json.dumps(self.contract)
        h = {"Content-Type":"application/json", "X-FrameClause-Token":state["token"]}
        self.assertEqual(self.request("/api/run", "POST", {"Content-Type":"application/json"}, payload)[0], 403)
        self.assertEqual(self.request("/api/run", "POST", {**h, "Origin":"https://example.invalid"}, payload)[0], 403)
        self.assertEqual(self.request("/api/run", "POST", h, "{}")[0], 400)
        status, _, body = self.request("/api/run", "POST", h, payload)
        self.assertEqual(status, 202)
        job_id = json.loads(body)["id"]
        deadline = time.monotonic()+15
        job = {"status":"running"}
        while job["status"]=="running" and time.monotonic()<deadline:
            job = json.loads(self.request("/api/job")[2])
            if job["status"]=="running":
                time.sleep(.05)
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["id"], job_id)
        rows = {r["rule"]:r["change"] for r in job["comparison"]["rules"]}
        self.assertEqual(rows["left-subject-should-move"], "fixed")
        proof = next(r for r in job["baseline"]["findings"] if r["status"]=="fail")
        self.assertTrue(proof["region"])
        status, _, image = self.request(f"/evidence/{job_id}/baseline/{proof['evidence'][0]}")
        self.assertEqual(status, 200)
        self.assertEqual(image[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(self.request(f"/evidence/{job_id}/baseline/../pass.mp4")[0], 404)

    def test_compare_cli_saves_both_reports(self):
        root = Path(self.local.name)/"reports"
        code = main(["compare", str(self.baseline), str(self.candidate), "--contract",
                     str(BASE/"examples/demo-contract.json"), "--out", str(root)])
        self.assertEqual(code, 0)
        self.assertTrue((root/"baseline/report.html").is_file())
        self.assertTrue((root/"candidate/report.html").is_file())
        self.assertTrue((root/"compare.json").is_file())
