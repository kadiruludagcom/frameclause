import asyncio
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from frameclause.agent import inspect_video
from frameclause.cli import main
from frameclause.core import InputError
from frameclause.mcp_server import Workspace

BASE=Path(__file__).resolve().parents[1]
X=importlib.util.spec_from_file_location("v03_demo",BASE/"examples/make_demo.py")
demo=importlib.util.module_from_spec(X)
X.loader.exec_module(demo)
FEATURE=bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
with_mcp=importlib.util.find_spec("mcp") is not None


class WorkspaceTests(unittest.TestCase):
    def test_only_relative_workspace_files(self):
        with tempfile.TemporaryDirectory() as a:
            w=Workspace(Path(a))
            self.assertEqual(w.resolve("shots/v1.mp4"),Path(a).resolve()/"shots/v1.mp4")
            for unsafe in ("../outside.mp4","/var/tmp/demo.mp4","C:\\temp\\private.mp4","shots\\..\\outside.mp4"):
                with self.subTest(path=unsafe),self.assertRaises(InputError):
                    w.resolve(unsafe)
            with self.assertRaises(InputError):w.evidence("shot.png")

    def test_output_cannot_follow_external_symlink(self):
        with tempfile.TemporaryDirectory() as a,tempfile.TemporaryDirectory() as b:
            w=Workspace(Path(a))
            try:(Path(a)/".frameclause").symlink_to(b,target_is_directory=True)
            except OSError:self.skipTest("Symlinks unavailable")
            with self.assertRaises(InputError):w.output()


@unittest.skipUnless(FEATURE,"ffmpeg and ffprobe required")
class AgentCLI(unittest.TestCase):
    def test_headless_inspection(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);v=root/"baseline.mp4"
            demo.generate(v,"freeze")
            result=inspect_video(v,root/"inspection",6)
            self.assertEqual(len(result["contact_sheet_times"]),6)
            self.assertTrue((root/"inspection/contact-sheet.png").is_file())
            seed=json.loads((root/"inspection/seed-contract.json").read_text())
            self.assertEqual(seed["rules"][0]["aspect"],"16:9")
            buf=io.StringIO()
            with contextlib.redirect_stdout(buf):
                n=main(["check",str(v),"--contract",str(BASE/"examples/demo-contract.json"),"--out",str(root/"report"),"--json","--hash-input"])
            r=json.loads(buf.getvalue());self.assertEqual(n,1);self.assertEqual(r["decision"],"fail")
            self.assertEqual(len(r["video_sha256"]),64)
            self.assertEqual(r["findings"][0]["rule"],"left-subject-should-move")
            self.assertTrue(r["findings"][0]["evidence"])

    def test_cli_bad_input_is_a_single_json_document(self):
        with tempfile.TemporaryDirectory() as d,contextlib.redirect_stdout(io.StringIO()) as stdout:
            code=main(["inspect",str(Path(d)/"missing.mp4"),"--out",str(Path(d)/"inspection"),"--json"])
            self.assertEqual(code,2)
            self.assertEqual(json.loads(stdout.getvalue())["decision"],"needs_review")

    @unittest.skipUnless(with_mcp,"mcp SDK is optional")
    def test_standard_mcp_client_runs_approval_loop(self):
        from mcp import ClientSession,StdioServerParameters
        from mcp.client.stdio import stdio_client
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for name,variant in [("baseline","freeze"),("candidate","pass")]:
                demo.generate(root/(name+".mp4"),variant)
            cfg=json.loads((BASE/"examples/demo-contract.json").read_text())
            params=StdioServerParameters(command=sys.executable,
             args=["-m","frameclause","mcp","--root",str(root)],
             env={**os.environ,"PYTHONPATH":str(BASE/"src")})
            async def run():
                async with stdio_client(params) as (r,w):
                    async with ClientSession(r,w) as session:
                        await session.initialize()
                        tools={t.name for t in (await session.list_tools()).tools}
                        self.assertEqual(len(tools),20)
                        self.assertIn("frameclause_pose2d_check",tools)
                        pose=json.loads((BASE/"examples/pose2d/clean.json").read_text())
                        pose["source"]="model_estimate"
                        (root/"pose.json").write_text(json.dumps(pose))
                        pr=await session.call_tool("frameclause_pose2d_check",{"trace":"pose.json"})
                        self.assertFalse(pr.isError)
                        self.assertEqual(pr.structuredContent["decision"],"needs_review")
                        self.assertTrue((root/pr.structuredContent["report"]).is_file())
                        world={"version":1,"samples":[{"time":0,"channels":{"door":-10}},
                                                      {"time":1,"channels":{"door":20}}],
                               "rules":[{"id":"hinge","type":"range","channel":"door","min":0,"max":90,"repair_max":15}]}
                        (root/"world.json").write_text(json.dumps(world))
                        wr=await session.call_tool("frameclause_world_check",{"trace":"world.json","repair":True})
                        self.assertFalse(wr.isError)
                        self.assertEqual(wr.structuredContent["decision"],"pass")
                        self.assertEqual(wr.structuredContent["applied"][0]["changed_samples"],1)
                        motion=json.loads((BASE/"examples/production/plan.json").read_text())
                        repair=await session.call_tool("frameclause_motion_repair",{"plan":motion})
                        self.assertFalse(repair.isError)
                        self.assertEqual(repair.structuredContent["decision"],"pass")
                        self.assertEqual(repair.structuredContent["applied"][0]["track"],"mint")
                        self.assertTrue((root/repair.structuredContent["motion_fixed"]).is_file())
                        text_trace={"version":1,"duration":5,"cues":[{"id":"caption","start":0,"end":3,"text":"Signal ready"}]}
                        (root/"caption.json").write_text(json.dumps(text_trace))
                        text_result=await session.call_tool("frameclause_text_check",{"trace":"caption.json"})
                        self.assertFalse(text_result.isError)
                        self.assertEqual(text_result.structuredContent["decision"],"pass")

                        import shutil
                        shutil.copy2(root/"baseline.mp4",root/"quality-copy.mp4")
                        q=await session.call_tool("frameclause_quality_check",{"master":"baseline.mp4","candidate":"quality-copy.mp4",
                                    "contract":{"version":1,"analysis_width":160,"sample_fps":4,
                                                "regions":[{"id":"whole","min_ssim":.99}]}})
                        self.assertFalse(q.isError)
                        self.assertEqual(q.structuredContent["decision"],"pass")
                        (root/"gate-format.json").write_text(json.dumps({"version":1,"rules":[{"id":"delivery","type":"format","audio":False}]}))
                        (root/"gate-project.json").write_text(json.dumps({"version":1,"assets":[{"id":"asset","media":"baseline.mp4","contract":"gate-format.json"}]}))
                        (root/"gate.json").write_text(json.dumps({"version":1,"project":"gate-project.json","exports":["baseline.mp4"],
                                                                   "required":[{"asset":"asset","scope":"visual","rule":"delivery"}]}))
                        gate=await session.call_tool("frameclause_release_check",{"manifest":"gate.json"})
                        self.assertFalse(gate.isError)
                        self.assertEqual(gate.structuredContent["decision"],"ready")

                        brief={"version":1,"prompt":"No audio stream.","rules":[{
                            "id":"sound","type":"media","clause":"No audio stream.","metric":"audio","equals":False}]}
                        (root/"brief.json").write_text(json.dumps(brief))
                        b=await session.call_tool("frameclause_brief_check",{"media":"baseline.mp4","brief":"brief.json"})
                        self.assertFalse(b.isError)
                        self.assertEqual(b.structuredContent.get("decision"),"pass")

                        perf={"version":1,"samples":[{"time":k/10,"subjects":{"actor":[0.2,0.2,0.3,0.4]}} for k in range(4)],
                              "rules":[{"id":"framing","type":"framing","subject":"actor"}]}
                        (root/"performance.json").write_text(json.dumps(perf))
                        res=await session.call_tool("frameclause_performance_check",{"trace":"performance.json"})
                        self.assertFalse(res.isError)
                        self.assertEqual(res.structuredContent["decision"],"pass")

                        telemetry={"version":1,"units":"m","up_axis":"z",
                                   "samples":[{"time":0,"joints":{"foot":[0,0,0]}},
                                              {"time":0.1,"joints":{"foot":[0,0,0]}}],
                                   "rules":[{"id":"floor","type":"floor_penetration","joint":"foot"}]}
                        (root/"rig.json").write_text(json.dumps(telemetry))
                        rig=await session.call_tool("frameclause_rig_check",{"telemetry":"rig.json"})
                        self.assertFalse(rig.isError)
                        self.assertEqual(rig.structuredContent["decision"],"pass")
                        blocked=await session.call_tool("frameclause_rig_check",{"telemetry":"../rig.json"})
                        self.assertTrue(blocked.isError)
                        (root/"project.json").write_text(json.dumps({"version":1,"assets":[{"id":"shot","rig":"rig.json"}]}))
                        project=await session.call_tool("frameclause_project_check",{"manifest":"project.json"})
                        self.assertFalse(project.isError)
                        self.assertEqual(project.structuredContent.get("decision"),"pass")
                        audio=await session.call_tool("frameclause_audio_check",{"video":"baseline.mp4","contract":{"required":True}})
                        self.assertFalse(audio.isError)
                        self.assertEqual(audio.structuredContent.get("decision"),"fail")

                        compiled=await session.call_tool("frameclause_compile",{"shot_list":{
                            "version": 1, "delivery": {"fps": 24}, "check_black": False}})
                        self.assertFalse(compiled.isError)
                        self.assertEqual(compiled.structuredContent["contract"]["rules"][0]["fps"],24)
                        found=await session.call_tool("frameclause_inspect",{"video":"baseline.mp4","photos":4})
                        self.assertFalse(found.isError)
                        data=found.structuredContent
                        self.assertIn("contact_sheet",data)
                        img=await session.call_tool("frameclause_read_image",{"path":data["contact_sheet"]})
                        self.assertFalse(img.isError)
                        self.assertEqual(img.content[0].mimeType,"image/png")
                        r1=await session.call_tool("frameclause_check",{"video":"baseline.mp4","contract":cfg})
                        self.assertFalse(r1.isError)
                        self.assertEqual(r1.structuredContent.get("decision"),"fail")
                        cmp=await session.call_tool("frameclause_compare",{"baseline":"baseline.mp4","candidate":"candidate.mp4","contract":cfg})
                        self.assertFalse(cmp.isError)
                        self.assertEqual([x["change"] for x in cmp.structuredContent["rules"]],["unchanged_pass","fixed","unchanged_pass"])
                        denial=await session.call_tool("frameclause_inspect",{"video":"../external.mp4"})
                        self.assertTrue(denial.isError)
            asyncio.run(run())
