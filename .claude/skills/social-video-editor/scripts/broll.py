#!/usr/bin/env python3
"""Text-over-B-roll edit (e.g. "Muslim to Muslim" style trend): muted shots + timed text cards.

Spec:
{
  "output": "out.mp4", "mirror": true,
  "shots": [ {"image": "photo.jpg", "dur": 2.0, "focus": [fx, fy], "zoom": 1.08, "fit": 480},  # still photo; fit = show whole photo at y px over blur
             {"src": "a.mov", "start": 0.0, "dur": 2.4,
              "crop": [cx, cy, w],  # optional 9:16 punch-in window in the upright 1080x1920 frame
              "shift": 300}         # optional: slide the frame down N px over a blurred copy (faces clear the text box)
           ],
  "cards": [ {"text": "line1\\Nline2", "start": 0, "end": 9.0, "style": "Box"|"Big"|"Tag"} ],
  "speed": 0.75,                 # optional global/per-shot slow-mo
  "audio": "mute" | "keep"     # mute = silent track; add the trending sound in-app
}
"""
import json, os, subprocess, sys, tempfile
W, H, FPS = 1080, 1920, 30

def t(x):
    return f"{int(x//3600)}:{int(x%3600//60):02d}:{x%60:05.2f}"

def main(p):
    s = json.load(open(p)); base = os.path.dirname(os.path.abspath(p))
    tmp = tempfile.mkdtemp(dir=base, prefix="broll_"); parts = []; total = 0
    for i, sh in enumerate(s["shots"]):
        if sh.get("image"):  # still photo: cover-crop to 9:16 around focus point, slow push-in
            fx, fy = sh.get("focus", [0.5, 0.5]); od = sh["dur"]; n = int(od * FPS)
            z1 = sh.get("zoom", 1.08)
            if sh.get("fit"):  # whole photo, full width, placed at y=fit (px), over a blurred copy
                y0 = int(sh["fit"]) * 2
                pre = [f"split[a][b];[a]scale={W*2}:{H*2}:force_original_aspect_ratio=increase,crop={W*2}:{H*2},boxblur=40:4,eq=brightness=-0.1[bg];"
                       f"[b]scale={W*2}:-2:flags=lanczos[fg];[bg][fg]overlay=0:{y0}"]
            else:
                pre = [f"scale={W*2}:{H*2}:force_original_aspect_ratio=increase:flags=lanczos",
                       f"crop={W*2}:{H*2}:(iw-{W*2})*{fx}:(ih-{H*2})*{fy}"]
            vf = pre + [
                  f"zoompan=z='1+({z1}-1)*on/{n}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s={W}x{H}:fps={FPS}",
                  "eq=contrast=1.04:saturation=1.08", "setsar=1", "format=yuv420p"]
            o = os.path.join(tmp, f"s{i:02d}.mp4"); parts.append(o)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", str(FPS), "-i", sh["image"], "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                            "-vf", ",".join(vf), "-frames:v", str(n), "-map", "0:v", "-map", "1:a", "-t", str(od),
                            "-c:v", "libx264", "-crf", "16", "-preset", "medium", "-c:a", "pcm_s16le", "-ar", "48000", o], check=True)
            total += od; continue
        vf = ["hflip"] if sh.get("mirror", s.get("mirror")) else []
        if sh.get("crop"):
            cx, cy, w = sh["crop"]; h = w * 16 // 9
            x = max(0, min(1080 - w, cx - w // 2)); y = max(0, min(1920 - h, cy - h // 2))
            vf.append(f"crop={w}:{h}:{x}:{y}")
        if sh.get("shift"):  # push the frame down by `shift` px over a blurred copy, so faces clear the text box
            dy = int(sh["shift"])
            vf.append(f"scale=1080:1920,setsar=1,split[a][b];[a]boxblur=30:3,eq=brightness=-0.12[bg];[bg][b]overlay=0:{dy}")
        sp = sh.get("speed", s.get("speed", 1.0))  # <1 = slow motion (dreamy B-roll)
        od = sh["dur"] / sp; n = int(od * FPS)
        vf += [f"setpts=PTS/{sp}", f"fps={FPS}", f"scale={W*2}:{H*2}:flags=lanczos",
               f"zoompan=z='1+0.03*on/{n}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s={W}x{H}:fps={FPS}",
               "eq=contrast=1.06:saturation=1.12", "unsharp=5:5:0.6", "setsar=1", "format=yuv420p"]
        o = os.path.join(tmp, f"s{i:02d}.mp4"); parts.append(o)
        aud = ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"] if s.get("audio", "mute") == "mute" else []
        cmd = ["ffmpeg", "-v", "error", "-y", "-ss", str(sh["start"]), "-t", str(sh["dur"]), "-i", sh["src"], *aud,
               "-vf", ",".join(vf), "-map", "0:v"] + (["-map", "1:a", "-t", str(od)] if aud else ["-map", "0:a"]) + \
              ["-c:v", "libx264", "-crf", "16", "-preset", "medium", "-c:a", "pcm_s16le", "-ar", "48000", o]
        subprocess.run(cmd, check=True); total += od
    ev = []
    for c in s["cards"]:
        fx = c.get("fx", "{\\fad(120,0)}")
        ev.append(f"Dialogue: 1,{t(c['start'])},{t(min(c['end'], total))},{c.get('style','Box')},,0,0,0,,{fx}{c['text']}")
    ass = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Box,Inter Black,74,&H00000000,&H00000000,&H00FFFFFF,&H00FFFFFF,1,0,0,0,100,100,0,0,3,24,0,8,70,70,150,1
Style: Big,Inter Black,104,&H00FFFFFF,&H00FFFFFF,&H00000000,&H78000000,1,0,0,0,100,100,0,0,1,8,4,5,70,70,0,1
Style: Tag,Inter Black,60,&H00FFFFFF,&H00FFFFFF,&H00000000,&H78000000,1,0,0,0,100,100,0,0,1,6,3,2,170,170,470,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(ev) + "\n"
    ap = os.path.join(tmp, "t.ass"); open(ap, "w").write(ass)
    lst = os.path.join(tmp, "l.txt"); open(lst, "w").write("".join(f"file '{x}'\n" for x in parts))
    j = os.path.join(tmp, "j.mkv")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", j], check=True)
    out = s["output"] if os.path.isabs(s["output"]) else os.path.join(base, s["output"])
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", j, "-vf", f"ass={ap}", "-c:v", "libx264", "-profile:v", "high",
                    "-crf", "18", "-preset", "slow", "-pix_fmt", "yuv420p", "-r", str(FPS), "-c:a", "aac", "-b:a", "128k",
                    "-movflags", "+faststart", out], check=True)
    print(f"wrote {out} ({total:.2f}s)")

if __name__ == "__main__":
    main(sys.argv[1])
