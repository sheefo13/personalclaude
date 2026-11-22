#!/usr/bin/env python3
"""Render a vertical short-form video (TikTok / Reels / Shorts) from an edit spec JSON.

Spec shape:
{
  "output": "out.mp4",
  "mirror": true,                       # un-flip front-camera footage
  "clips": [ {"src": "a.mov", "in": 0.7, "out": 9.1,
              "cuts": [[7.30, 7.58]],   # optional internal dead-air removals (src time)
              "zoom": 1.0,              # punch-in for this clip (alternate to hide jump cuts)
              "words": [["If",0.7], ["you're",0.9], ...] } ],  # src-time word starts; "*word" = highlight
  "hook": {"text": "POV: ...", "start": 0, "end": 3.2},
  "cta":  {"text": "Link in bio", "dur": 2.8},
  "highlight_color": "&H0000D4FF&"      # ASS BGR
}
"""
import json, os, subprocess, sys, tempfile

W, H, FPS = 1080, 1920, 30
FONT = "Inter Black"

def ass_time(t):
    t = max(0, t); h = int(t // 3600); m = int(t % 3600 // 60); s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"

def esc(s): return s.replace("{", "(").replace("}", ")")

def build_segments(clip):
    """Split clip into kept [a,b] src ranges after removing cuts."""
    segs, cur = [], clip["in"]
    for a, b in sorted(clip.get("cuts", [])):
        segs.append((cur, a)); cur = b
    segs.append((cur, clip["out"]))
    return segs

def main(spec_path):
    spec = json.load(open(spec_path))
    base = os.path.dirname(os.path.abspath(spec_path))
    tmp = tempfile.mkdtemp(dir=base, prefix="render_")
    parts, words_out, t_out = [], [], 0.0
    pi = 0
    for ci, clip in enumerate(spec["clips"]):
        segs = build_segments(clip)
        z = clip.get("zoom", 1.0)
        for si, (a, b) in enumerate(segs):
            # alternate punch-in inside a clip too, so internal cuts read as intentional
            zz = z if si % 2 == 0 else (1.0 if z > 1.0 else 1.08)
            vf = ["hflip"] if spec.get("mirror") else []
            vf += [f"scale={int(W*zz)}:{int(H*zz)}:force_original_aspect_ratio=increase",
                   f"crop={W}:{H}", "eq=contrast=1.05:saturation=1.12", f"fps={FPS}", "format=yuv420p"]
            p = os.path.join(tmp, f"p{pi:03d}.mp4"); pi += 1
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(a), "-to", str(b), "-i", clip["src"],
                            "-vf", ",".join(vf), "-af", "afade=t=in:d=0.02,areverse,afade=t=in:d=0.03,areverse",
                            "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", p],
                           check=True)
            for w, ts in clip.get("words", []):
                if a - 0.05 <= ts < b:
                    words_out.append([w, t_out + max(0, ts - a)])
            t_out += b - a
            parts.append(p)
    total = t_out

    # captions: group into chunks of <=3 words / <=16 chars, break after punctuation
    chunks, cur = [], []
    for i, (w, ts) in enumerate(words_out):
        cur.append((w, ts))
        txt = " ".join(x[0].lstrip("*") for x in cur)
        if len(cur) >= 3 or len(txt) >= 11 or w.endswith((",", ".", "?", "!")):
            chunks.append(cur); cur = []
    if cur: chunks.append(cur)
    hl = spec.get("highlight_color", "&H0000D4FF&")
    ev = []
    for i, ch in enumerate(chunks):
        st = ch[0][1]
        en = chunks[i + 1][0][1] if i + 1 < len(chunks) else total
        en = min(en, st + 2.2)
        toks = []
        for w, _ in ch:
            if w.startswith("*"): toks.append(f"{{\\c{hl}}}{esc(w[1:].upper())}{{\\c&HFFFFFF&}}")
            else: toks.append(esc(w.upper()))
        ev.append(f"Dialogue: 1,{ass_time(st)},{ass_time(en)},Cap,,0,0,0,,{{\\fscx88\\fscy88\\t(0,90,\\fscx100\\fscy100)}}" + " ".join(toks))
    if spec.get("hook"):
        hk = spec["hook"]
        ev.append(f"Dialogue: 2,{ass_time(hk.get('start',0))},{ass_time(hk['end'])},Hook,,0,0,0,,{{\\fad(0,200)}}{esc(hk['text'])}")
    if spec.get("cta"):
        c = spec["cta"]
        ev.append(f"Dialogue: 2,{ass_time(total-c['dur'])},{ass_time(total)},Hook,,0,0,0,,{{\\fad(150,0)}}{esc(c['text'])}")
    ass = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{FONT},96,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,7,3,2,90,90,470,1
Style: Hook,{FONT},84,&H00000000,&H00000000,&H00FFFFFF,&H00FFFFFF,1,0,0,0,100,100,0,0,3,26,0,8,80,80,260,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(ev) + "\n"
    ass_path = os.path.join(tmp, "subs.ass"); open(ass_path, "w").write(ass)
    lst = os.path.join(tmp, "list.txt")
    open(lst, "w").write("".join(f"file '{p}'\n" for p in parts))
    joined = os.path.join(tmp, "joined.mkv")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", joined], check=True)
    out = spec["output"] if os.path.isabs(spec["output"]) else os.path.join(base, spec["output"])
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", joined,
                    "-vf", f"ass={ass_path}",
                    "-af", "highpass=f=80,acompressor=threshold=-20dB:ratio=3:attack=5:release=80,loudnorm=I=-14:TP=-1.5:LRA=9",
                    "-c:v", "libx264", "-profile:v", "high", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", out], check=True)
    print(f"wrote {out}  ({total:.2f}s)")

if __name__ == "__main__":
    main(sys.argv[1])
