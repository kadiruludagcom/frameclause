"""Find short luma excursions which return to a similar preceding level."""
import numpy as np

from .core import Finding, proof, window


class FlashRule:
    def __init__(self,r,n,out,video,w,h,hz):
        self.r=r;self.n=n;self.out=out;self.hz=hz
        self.end=min(r.get("end",video.duration),video.duration)
        self.bad=r.get("end",video.duration)>video.duration+1/hz or r["max_pulse_s"]+1e-9<1/hz
        self.box=window(r["region"],w,h)
        self.count=0;self.hits=[];self.total=0
        self.prev=None;self.pending=None

    def feed(self,frame,t):
        if self.bad or not self.r["start"]<=t<self.end:return
        x,y,xx,yy=self.box
        if min(xx-x,yy-y)<3:return
        val=float(np.mean(frame[y:yy,x:xx])/255)
        self.count+=1
        if self.pending is not None:
            before,at,delta,evidence=self.pending
            if t-at>self.r["max_pulse_s"]+1e-8:self.pending=None
            elif abs(val-before)<=self.r["return_delta"]:
                self.total+=1
                if len(self.hits)<40:
                    refs=[]
                    if len(self.hits)<8:
                        z=len(self.hits)+1
                        refs=[proof(evidence,self.box,f"rule-{self.n:02}-{z:02}-start.png",self.out),
                              proof(frame,self.box,f"rule-{self.n:02}-{z:02}-end.png",self.out)]
                    self.hits.append(Finding(self.r["id"],"flash","fail","Short luma excursion returned near its prior level.",
                                             round(at,3),round(t,3),round(delta,6),"no short luma excursion",refs))
                self.prev=val;self.pending=None;return
        if self.prev is not None and self.pending is None and abs(val-self.prev)>=self.r["min_delta"]:
            self.pending=(self.prev,t,abs(val-self.prev),frame)
        self.prev=val

    def finish(self):
        if self.bad or self.count<3:return [Finding(self.r["id"],"flash","inconclusive","Insufficient temporal coverage or sampling rate for the requested pulse.")]
        if self.total>40:self.hits.append(Finding(self.r["id"],"flash","fail",f"{self.total} short luma excursions; only first 40 shown."))
        return self.hits or [Finding(self.r["id"],"flash","pass","No qualifying luma excursion detected in the sampled window.")]
