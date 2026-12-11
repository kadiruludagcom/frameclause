"""Synthesize a quiet stereo signal for the local encoding smoke test."""
import math
import struct
import sys
import wave
with wave.open(sys.argv[1],"wb") as f:
    f.setparams((2,2,48000,0,"NONE","not compressed"))
    f.writeframes(b"".join(struct.pack("<hh",int(4000*math.sin(2*math.pi*260*i/48000)),
                                     int(3900*math.sin(2*math.pi*263*i/48000))) for i in range(48000)))
