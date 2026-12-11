import copy
import json
import tempfile
import unittest
from pathlib import Path

from frameclause.core import InputError
from frameclause.project import run_project
from frameclause.textqa import text_check


def sample():
    return {"version":1,"duration":5,"profile":{"require_layout":True,"require_contrast":True,"max_chars_line":20},
        "glossary":{"Rokket":"Roket"},"banned_phrases":["next level"],"protected_terms":["Atlas"],"cues":[
            {"id":"title","kind":"subtitle","start":0,"end":2,"text":"Roket 2042","expected":"Roket 2042",
             "box":[.1,.75,.8,.10],"foreground":"#FFFFFF","background":"#232323"},
            {"id":"second","kind":"subtitle","start":2.1,"end":4.8,"text":"Atlas ile devam","box":[.1,.73,.8,.1],
             "foreground":"#FFFFFF","background":"#212121"}]}


class TextTests(unittest.TestCase):
    def test_clean(self):
        x=sample()
        self.assertEqual(text_check(x)["decision"],"pass")

    def test_cue_readability_spelling_exact_and_overlap(self):
        x=sample()
        x["cues"][0].update(text="Rokket 2042",end=.35,foreground="#262626",box=[.01,.75,.9,.1])
        x["cues"][1].update(start=.1,text="Next level Atlas",box=[.1,.75,.8,.10])
        r=text_check(x)
        self.assertEqual(r["decision"],"fail")
        failed={v["rule"] for v in r["findings"] if v["status"]=="fail"}
        self.assertTrue({"title/literal","title/read-time","title/safe-area","title/contrast","second/filler","title+second/overlap"}<=failed)
        self.assertEqual(r["suggestions"][0]["proposed"],"Roket 2042")
        self.assertEqual(x["cues"][0]["text"],"Rokket 2042")

    def test_glossary_wrap_preserves_numbers_and_terms(self):
        x=sample();x["cues"][0].pop("expected")
        x["cues"][0]["text"]="Rokket 2042 Atlas gece"
        r=text_check(x)
        self.assertEqual(r["suggestions"][0]["proposed"].replace("\n"," "),"Roket 2042 Atlas gece")
        self.assertEqual(r["suggestions"][0]["proposed"].splitlines()[0].split()[1],"2042")

    def test_currency_and_links_untouched_even_when_glossary_overlaps(self):
        x=sample();x["profile"]["max_chars_line"]=42
        x["glossary"]={"test":"verify","Atlas":"Rota"}
        x["cues"][0].pop("expected");x["cues"][0]["text"]="test 42 Atlas https://example.invalid/test"
        r=text_check(x)
        self.assertEqual(r["suggestions"][0]["proposed"].replace("\n"," "),"verify 42 Atlas https://example.invalid/test")

    def test_missing_layout_is_never_a_pass_when_required(self):
        x=sample();x["cues"][0].pop("box")
        self.assertEqual(text_check(x)["decision"],"needs_review")

    def test_reject_number_replacement_in_glossary(self):
        x=sample();x["glossary"]={"2042":"2009"}
        with self.assertRaisesRegex(InputError,"numbers"):text_check(x)

    def test_text_project_lane_standalone(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/"captions.json").write_text(json.dumps(sample()))
            manifest=p/"project.json"
            manifest.write_text(json.dumps({"version":1,"assets":[{"id":"captions","text":"captions.json"}]}))
            r=run_project(manifest,p,p/"out")
            self.assertEqual(r["decision"],"pass")
            self.assertTrue((p/"out"/"assets"/"captions"/"text.json").is_file())

if __name__=="__main__":unittest.main()
