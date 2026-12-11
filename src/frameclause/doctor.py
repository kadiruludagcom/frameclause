"""Preflight for local CLI use; does not install or modify anything."""
import importlib.util
import shutil
import subprocess

from . import __version__


def doctor():
    checks={}
    for command in ("ffmpeg","ffprobe","blender"):
        path=shutil.which(command)
        checks[command]={"status":"missing","required":command!="blender"}
        if path:
            try:
                done=subprocess.run([path,"--version" if command=="blender" else "-version"],
                                    capture_output=True,text=True,timeout=10)
                if done.returncode==0 and done.stdout.strip():
                    checks[command].update(status="ready",version=done.stdout.splitlines()[0].strip())
            except (OSError,subprocess.SubprocessError):pass
    for pkg in ("numpy","PIL","mcp"):
        checks[pkg]={"required":pkg!="mcp","status":"ready" if importlib.util.find_spec(pkg) else "missing"}
    if checks["ffmpeg"]["status"]=="ready":
        try:
            q=subprocess.run([shutil.which("ffmpeg"),"-hide_banner","-encoders"],capture_output=True,text=True,timeout=10)
            supported={line.split()[1] for line in q.stdout.splitlines() if len(line.split())>=2}
        except (OSError,subprocess.SubprocessError):
            supported=set()
        for k in ("libx264","aac"):
            checks[k]={"required":False,"status":"ready" if k in supported else "missing"}
    missing=[k for k,v in checks.items() if v["required"] and v["status"]!="ready"]
    return {"schema":1,"version":__version__,"decision":"ready" if not missing else "needs_setup",
            "exit_code":2 if missing else 0,"checks":checks,
            "media_repair_ready":all(checks.get(k,{}).get("status")=="ready" for k in ("libx264","aac","ffprobe")),
            "note":"Blender and MCP are optional. A ready machine does not guarantee every source codec will work."}
