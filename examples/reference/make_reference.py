"""Write synthetic, aligned candidate and control clips for Reference Check."""
from pathlib import Path
import shutil
import subprocess
import sys
from PIL import Image, ImageDraw


def still(x):
    im = Image.new("RGB", (192, 128), "#172039")
    d = ImageDraw.Draw(im)
    d.rectangle((x, 22, x+48, 74), fill="#ffaa33")
    d.ellipse((126, 60, 171, 103), fill="#58bdd0")
    return im


def main(destination):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise SystemExit("FFmpeg is required")
    destination.mkdir(parents=True, exist_ok=False)
    for name, x in (("approved", 20), ("shifted", 79)):
        still(x).save(destination/f"{name}.png")
        subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-threads", "1", "-loop", "1", "-framerate", "12",
                        "-i", str(destination/f"{name}.png"), "-t", "1", "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", "-threads", "1", str(destination/f"{name}.mp4")], check=True)
    shutil.copyfile(Path(__file__).with_name("reference.json"), destination/"reference.json")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
