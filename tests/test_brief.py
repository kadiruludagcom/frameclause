import copy
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from frameclause.agent import file_hash
from frameclause.brief import check_brief,prompt_hash
from frameclause.core import InputError
from frameclause.project import run_project


class BriefChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.root=Path(cls.tmp.name)
        cls.media=cls.root/"test.mp4"
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=c=gray:size=160x256:rate=24:duration=4",
                        "-c:v","libx264","-pix_fmt","yuv420p","-threads","1",str(cls.media)],check=True)
        f=cls.root/"record.json"
        f.write_text('{"fixture":"observations from an isolated synthetic case"}')
        cls.ref={"path":"record.json","sha256":file_hash(f)}
        clauses=["Use 160 pixels in width.","No overlay titles.","Open the door before walking out.",
                 "Keep the coat color across shots.","Avoid filler or repeated titles.","The door is red."]
        cls.brief={"version":1,"prompt":"\n".join(clauses),"rules":[
         {"id":"width","type":"media","clause":clauses[0],"metric":"width","equals":160},
         {"id":"no-overlay","type":"absence","clause":clauses[1],"fact":"overlay.visible","equals":True},
         {"id":"open-first","type":"order","clause":clauses[2],
          "before":{"fact":"door.open","equals":True},"after":{"fact":"person.exits","equals":True}},
         {"id":"coat","type":"continuity","clause":clauses[3],"fact":"coat.color"},
         {"id":"text","type":"text_quality","clause":clauses[4],"fact":"overlay.text","banned_phrases":["next level"]},
         {"id":"door-color","type":"fact","clause":clauses[5],"fact":"door.color","equals":"red"}]}

    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()

    def evidence(self, **over):
        def o(i,k,v,t=0,end=None,shot=None,coverage=False):
            return {"id":i,"fact":k,"value":v,"source":"reviewer","start":t,
                    "end":t if end is None else end,"coverage":coverage,"evidence":copy.deepcopy(self.ref),
                    **({"shot":shot} if shot else {})}
        observations=[o("overlay-off","overlay.visible",False,0,4,coverage=True),
                      o("door-open","door.open",True,1.1),
                      o("person-exits","person.exits",True,2.2),
                      o("c1","coat.color","red",.2,shot="a"),o("c2","coat.color","red",2.2,shot="b"),
                      o("text-coverage","overlay.text-coverage",True,0,4,coverage=True),o("door-red","door.color","red")]
        return {"version":1,"media_sha256":file_hash(self.media),"prompt_sha256":prompt_hash(self.brief["prompt"]),
                "observations":observations,**over}

    def audit(self,trace):
        return check_brief(self.media,copy.deepcopy(self.brief),trace,self.root)

    def test_positive_complete_pass(self):
        self.assertEqual(self.audit(self.evidence())["decision"],"pass")

    def test_wrong_order_state_and_banned_overlay_reported(self):
        trace=self.evidence();a=trace["observations"]
        a[0]["value"]=True;a[2].update(start=.5,end=.5);a[4]["value"]="blue"
        a.append({**a[6],"id":"bad-text","fact":"overlay.text","value":"Try the NEXT-LEVEL tool","start":1,"end":1})
        result=self.audit(trace)
        self.assertEqual(result["decision"],"fail")
        self.assertEqual({r["rule"] for r in result["findings"] if r["status"]=="fail"},
                         {"no-overlay","open-first","coat","text"})

    def test_agent_assertion_and_short_coverage_are_not_proof(self):
        x=self.evidence()
        x["observations"][0]["end"]=1
        x["observations"][-1]["source"]="agent"
        r=self.audit(x)
        self.assertEqual(r["decision"],"needs_review")
        self.assertEqual({v["rule"] for v in r["findings"] if v["status"]=="inconclusive"},{"no-overlay","door-color"})

    def test_neighboring_observations_are_one_title_but_reappearance_is_not(self):
        x=self.evidence();a=x["observations"];seed=a[6]
        a.extend({**seed,"id":"near"+str(i),"fact":"overlay.text","value":"Gece Vardiyasi","start":i*.1,"end":(i+1)*.1}
                 for i in range(3))
        self.assertEqual(self.audit(x)["decision"],"pass")
        a.append({**a[-1],"id":"return","start":1.2,"end":1.4})
        text=next(f for f in self.audit(x)["findings"] if f["rule"]=="text")
        self.assertEqual(text["status"],"fail")

    def test_sparse_ocr_cannot_count_reappearances(self):
        x=self.evidence();a=x["observations"];seed=a[6]
        for i in (1,2):
            a.append({**seed,"id":"sample"+str(i),"fact":"overlay.text","value":"Harbor","source":"ocr","start":i,"end":i})
        b=copy.deepcopy(self.brief)
        b["rules"][4]["sources"]=["ocr","reviewer"]
        r=check_brief(self.media,b,x,self.root)
        self.assertEqual(next(f for f in r["findings"] if f["rule"]=="text")["status"],"pass")

    def test_stale_digest_and_escape_rejected(self):
        for change in ({"media_sha256":"0"*64},{"prompt_sha256":"0"*64}):
            with self.assertRaisesRegex(InputError,"stale"):self.audit(self.evidence(**change))
        trace=self.evidence();trace["observations"][0]["evidence"]["path"]="../image.png"
        with self.assertRaisesRegex(InputError,"traverse"):self.audit(trace)
        trace=self.evidence();trace["observations"][0]["evidence"]["sha256"]="0"*64
        with self.assertRaisesRegex(InputError,"digest"):self.audit(trace)

    def test_unmapped_prompt_line_is_caught(self):
        d=copy.deepcopy(self.brief)
        d["prompt"]+="\nAlso use a natural pace."
        res=check_brief(self.media,d)
        self.assertEqual(res["unmapped_prompt_lines"],[7])
        self.assertEqual(res["decision"],"needs_review")

    def test_project_brief_lane(self):
        root=self.root
        (root/"project-brief.json").write_text(json.dumps(self.brief))
        (root/"project-trace.json").write_text(json.dumps(self.evidence()))
        manifest=root/"project.json"
        manifest.write_text(json.dumps({"version":1,"assets":[{"id":"scene","media":"test.mp4",
                  "brief":"project-brief.json","brief_trace":"project-trace.json"}]}))
        self.assertEqual(run_project(manifest,root,root/"p-out")["decision"],"pass")

if __name__=="__main__":unittest.main()
