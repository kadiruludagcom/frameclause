"""Generate deterministic illustrative renderer-landmark traces."""
import argparse
import json
from pathlib import Path

def trace(bad=False):
    samples=[]
    for j in range(41):
        t=j/40
        closure=.010 if (not bad and 20<=j<=23) else .04
        mouth=.005 if (bad and j<16) or j>=26 else .045
        landmarks={"mouth_left":[.40,.61],"mouth_right":[.60,.61],"mouth_top":[.5,.61-mouth/2],
                   "mouth_bottom":[.5,.61+mouth/2],"nose":[.51 if not bad or j!=13 else .57,.51]}
        for side,x in [("left",.38),("right",.62)]:
            landmarks.update({f"{side}_eye_outer":[x-.055,.41],f"{side}_eye_inner":[x+.055,.41],
                              f"{side}_lid_top":[x,.41-closure/2],f"{side}_lid_bottom":[x,.41+closure/2]})
        samples.append({"time":t,"subjects":{"person":[-.22 if bad else .15,.15,.4,.65]},"faces":{"person":landmarks}})
    return {"version":1,"aspect":1,"samples":samples,"rules":[
        {"id":"safe-frame","type":"framing","subject":"person","edge_margin":.05,"min_visible":.95,"min_height":.55},
        {"id":"cue-ah","type":"mouth_pose","subject":"person","start":.20,"end":.60,
         "min_ratio":.18,"max_ratio":.35,"max_onset_lag_s":.10},
        {"id":"natural-blink","type":"blink","subject":"person","start":.40,"end":.80,"min_count":1},
        {"id":"head-stability","type":"face_jitter","subject":"person","max_step":.18}]}



if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    for bad,name in ((True,"bad"),(False,"good")):
        (args.output/(name+".json")).write_text(json.dumps(trace(bad),indent=2)+"\n",encoding="utf-8")
