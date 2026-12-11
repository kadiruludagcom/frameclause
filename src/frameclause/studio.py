"""A loopback-only review studio; no uploads and no external runtime."""
from __future__ import annotations

import json
import mimetypes
import re
import secrets
import shutil
import tempfile
import threading
import webbrowser
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from urllib.parse import urlsplit

from .compare import summarize
from .core import InputError, analyze, probe, validate


class Studio:
    def __init__(self, candidate: Path, baseline: Path | None, contract: dict | None, work: Path):
        self.paths={"candidate":candidate.resolve()}
        if baseline is not None:
            self.paths["baseline"]=baseline.resolve()
        self.videos={key:{"name":path.name,**asdict(probe(path))} for key,path in self.paths.items()}
        self.contract=contract or {"version":1,"sample_fps":6,"analysis_width":320,"rules":[]}
        self.work=work
        self.token=secrets.token_urlsafe(24)
        self.guard=threading.Lock()
        self.job: dict | None=None
        self.worker: threading.Thread | None=None

    def start(self, config: dict) -> str:
        checked=validate(config)
        with self.guard:
            if self.job is not None and self.job["status"]=="running":
                raise InputError("An analysis is already running.")
            if self.job is not None:
                shutil.rmtree(self.work/self.job["id"],ignore_errors=True)
            ident=secrets.token_hex(8)
            self.job={"id":ident,"status":"running","stage":"Decoding candidate"}
            self.worker=threading.Thread(target=self.run,args=(ident,checked),name="FrameClause analysis",daemon=True)
            self.worker.start()
        return ident

    def run(self, ident: str, config: dict) -> None:
        try:
            root=self.work/ident
            a=analyze(self.paths["candidate"],config,root/"candidate")
            result={"candidate":a.export()}
            if "baseline" in self.paths:
                with self.guard:
                    if self.job and self.job["id"]==ident:self.job["stage"]="Decoding baseline"
                b=analyze(self.paths["baseline"],config,root/"baseline")
                result["baseline"]=b.export()
                result["comparison"]=summarize(b,a)
            with self.guard:
                self.job={"id":ident,"status":"done",**result}
        except Exception as exc:
            detail=str(exc) if isinstance(exc,InputError) else "Analysis could not finish. Check the local file and FFmpeg."
            with self.guard:
                self.job={"id":ident,"status":"error","error":detail}


class Server(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=False

    def __init__(self, port: int, studio: Studio):
        self.studio=studio
        super().__init__(("127.0.0.1",port), Handler)
        self.authority=f"127.0.0.1:{self.server_port}"


ASSETS={"/":("index.html","text/html; charset=utf-8"),"/app.js":("app.js","text/javascript; charset=utf-8"),
        "/style.css":("style.css","text/css; charset=utf-8")}
RANGE=re.compile(r"bytes=(\d{0,20})-(\d{0,20})\Z")
PROOF=re.compile(r"/evidence/([0-9a-f]{16})/(candidate|baseline)/(rule-[0-9]{2}-(?:[0-9]{2}-(?:start|end)|drift)\.png)\Z")
VIDEO=re.compile(r"/video/(candidate|baseline)\Z")


class Handler(BaseHTTPRequestHandler):
    server: Server

    def log_message(self, *_):
        pass

    def _safe(self) -> bool:
        if self.headers.get("Host")!=self.server.authority or self.headers.get("Sec-Fetch-Site")=="cross-site":
            self._json(403,{"error":"Use the local Studio address."})
            return False
        return True

    def _headers(self,status:int,mime:str,count:int,extra=()):
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(count))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Cross-Origin-Resource-Policy","same-origin")
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; media-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        for k,v in extra:
            self.send_header(k,v)
        self.end_headers()

    def _json(self,status:int,payload:dict,head=False):
        body=json.dumps(payload,ensure_ascii=False,allow_nan=False).encode("utf-8")
        self._headers(status,"application/json; charset=utf-8",len(body))
        if not head:self.wfile.write(body)

    def _file(self,path:Path,mime:str,head:bool,ranges:bool=False):
        try:
            with path.open("rb") as f:
                size=path.stat().st_size
                lo,hi,status=0,size-1,200
                extra=[]
                if ranges:
                    extra.append(("Accept-Ranges","bytes"))
                    query=self.headers.get("Range")
                    if query:
                        m=RANGE.fullmatch(query)
                        if not m or (not m[1] and not m[2]):
                            self._headers(416,mime,0,[("Content-Range",f"bytes */{size}")])
                            return
                        if m[1]:
                            lo,hi=int(m[1]),min(int(m[2]),hi) if m[2] else hi
                        else:
                            lo=max(0,size-int(m[2]))
                        if not 0<=lo<=hi:
                            self._headers(416,mime,0,[("Content-Range",f"bytes */{size}")])
                            return
                        status=206
                        extra.append(("Content-Range",f"bytes {lo}-{hi}/{size}"))
                remaining=max(0,hi-lo+1)
                self._headers(status,mime,remaining,extra)
                if not head:
                    f.seek(lo)
                    while remaining>0:
                        b=f.read(min(256*1024,remaining))
                        if not b:break
                        self.wfile.write(b)
                        remaining-=len(b)
        except FileNotFoundError:
            self._json(404,{"error":"File unavailable."},head=head)
        except (BrokenPipeError,ConnectionResetError):
            pass

    def do_HEAD(self):
        self.do_GET(head=True)

    def do_GET(self,head:bool=False):
        if not self._safe():return
        path=urlsplit(self.path).path
        st=self.server.studio
        if path in ASSETS:
            name,mime=ASSETS[path]
            data=files("frameclause").joinpath("ui",name).read_bytes()
            self._headers(200,mime,len(data))
            if not head:self.wfile.write(data)
        elif path=="/api/session":
            self._json(200,{"token":st.token,"videos":st.videos,"contract":st.contract},head)
        elif path=="/api/job":
            with st.guard:
                response=st.job or {"status":"idle"}
            self._json(200,response,head)
        elif match:=VIDEO.fullmatch(path):
            video=st.paths.get(match[1])
            if video:
                ext={".m4v":"video/mp4",".mkv":"video/x-matroska",".mov":"video/quicktime"}
                self._file(video,ext.get(video.suffix.lower(),mimetypes.guess_type(video.name)[0] or "application/octet-stream"),head,True)
            else:
                self._json(404,{"error":"No such video in this Studio session."},head)
        elif match:=PROOF.fullmatch(path):
            with st.guard:
                current=bool(st.job and st.job["id"]==match[1] and st.job["status"]=="done")
            if current:
                self._file(st.work/match[1]/match[2]/match[3],"image/png",head)
            else:
                self._json(404,{"error":"Evidence unavailable."},head)
        else:
            self._json(404,{"error":"Not found."},head)

    def do_POST(self):
        if not self._safe():return
        origin=self.headers.get("Origin")
        st=self.server.studio
        token=self.headers.get("X-FrameClause-Token","")
        if ((origin and origin!=f"http://{self.server.authority}") or not secrets.compare_digest(token,st.token)):
            self._json(403,{"error":"Invalid Studio session."})
            return
        if self.path!="/api/run":
            self._json(404,{"error":"Not found."})
            return
        try:
            size=int(self.headers.get("Content-Length","-1"))
            if not 0<size<=262144 or self.headers.get_content_type()!="application/json":
                raise InputError("Expected a JSON contract of at most 256 KiB.")
            self.connection.settimeout(10)
            contract=json.loads(self.rfile.read(size))
            ident=st.start(contract)
            self._json(202,{"id":ident,"status":"running"})
        except (OSError,ValueError,InputError) as e:
            self._json(400,{"error":str(e)})


def launch(video: Path, baseline: Path | None, contract: dict | None, port: int, no_open: bool) -> int:
    if not 0<=port<=65535:
        raise InputError("port must be between 0 and 65535")
    with tempfile.TemporaryDirectory(prefix="frameclause-") as d:
        work=Path(d)
        studio=Studio(video,baseline,contract,work)
        with Server(port,studio) as server:
            url=f"http://{server.authority}/"
            print(f"FrameClause Studio: {url}\nCtrl+C to stop. No files are sent outside this computer.",flush=True)
            if not no_open:
                webbrowser.open(url)
            try:
                server.serve_forever(poll_interval=.2)
            except KeyboardInterrupt:
                pass
            if studio.worker and studio.worker.is_alive():
                studio.worker.join()
    return 0
