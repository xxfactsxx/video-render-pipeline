#!/usr/bin/env python3
"""Build a short vertical video entirely inside one machine:
TTS narration, generated stills, camera motion, burned-in captions, a
synthesised music bed. No API keys. Everything it needs it makes itself."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import time
import urllib.parse
import urllib.request

W, H, FPS = 720, 1280, 30
GAP = 0.35


def run(cmd):
    print("+ " + " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def dur(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", path],
        capture_output=True, text=True, check=True).stdout.strip()
    return float(out)


def tts(text, out, voice):
    try:
        import asyncio
        import edge_tts

        async def go():
            await edge_tts.Communicate(text, voice).save(out)

        asyncio.run(go())
        if os.path.getsize(out) > 1000:
            return "edge-tts"
    except Exception as exc:  # fall back to a plain Google voice
        print(f"edge-tts failed: {exc}", flush=True)
    from gtts import gTTS

    gTTS(text=text, lang="ar").save(out)
    return "gTTS"


def still(prompt, out, seed):
    query = urllib.parse.urlencode({"width": W, "height": H, "model": "flux",
                                    "nologo": "true", "seed": seed})
    url = ("https://image.pollinations.ai/prompt/"
           + urllib.parse.quote(prompt) + "?" + query)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=150) as resp:
                data = resp.read()
            if len(data) > 5000:
                with open(out, "wb") as fh:
                    fh.write(data)
                return
            print(f"image attempt {attempt}: {len(data)} bytes", flush=True)
        except Exception as exc:
            print(f"image attempt {attempt} failed: {exc}", flush=True)
        time.sleep(4)
    raise SystemExit(f"image generation failed: {prompt[:50]}")


def clip(image, seconds, index, out):
    frames = max(2, int(round(seconds * FPS)))
    if index % 2 == 0:
        motion = f"zoompan=z='min(zoom+0.0009,1.12)'"
    else:
        motion = "zoompan=z='if(lte(on,1),1.12,max(zoom-0.0009,1.0))'"
    vf = (
        f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase,"
        f"crop={W * 2}:{H * 2},"
        f"{motion}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={frames}:s={W}x{H}:fps={FPS},setsar=1"
    )
    run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", image,
         "-t", f"{seconds:.3f}", "-vf", vf, "-an", "-c:v", "libx264",
         "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p", out])


def srt_time(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", default="sample/script.json")
    ap.add_argument("--out", default="sample.mp4")
    ap.add_argument("--work", default="/tmp/sample_build")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--stills-dir", default="")
    args = ap.parse_args()

    with open(args.script) as fh:
        spec = json.load(fh)
    voice = spec.get("voice", "ar-EG-SalmaNeural")
    sentences = spec["sentences"]
    if args.limit:
        sentences = sentences[: args.limit]

    shutil.rmtree(args.work, ignore_errors=True)
    os.makedirs(args.work, exist_ok=True)

    clips, audios, cues, clock, engines = [], [], [], 0.0, set()
    for i, item in enumerate(sentences):
        audio = os.path.join(args.work, f"a{i}.m4a")
        raw = os.path.join(args.work, f"v{i}.mp3")
        engines.add(tts(item["text"], raw, voice))
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", raw,
             "-af", f"apad=pad_dur={GAP}", "-c:a", "aac", "-b:a", "128k",
             audio])
        length = dur(audio)

        image = os.path.join(args.work, f"i{i}.jpg")
        if args.stills_dir:
            supplied = sorted(f for f in os.listdir(args.stills_dir)
                              if f.lower().endswith((".jpg", ".jpeg", ".png")))
            if not supplied:
                raise SystemExit("no stills in " + args.stills_dir)
            shutil.copyfile(os.path.join(args.stills_dir, supplied[i % len(supplied)]), image)
        else:
            still(item["image"], image, seed=100 + i)

        clip_path = os.path.join(args.work, f"c{i}.mp4")
        clip(image, length, i, clip_path)

        clips.append(clip_path)
        audios.append(audio)
        cues.append((clock, clock + length, item["text"]))
        clock += length

    def concat(paths, out):
        lst = out + ".txt"
        with open(lst, "w") as fh:
            for p in paths:
                fh.write(f"file '{os.path.abspath(p)}'\n")
        run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
             "-i", lst, "-c", "copy", out])

    silent = os.path.join(args.work, "silent.mp4")
    narration = os.path.join(args.work, "narration.m4a")
    concat(clips, silent)
    concat(audios, narration)

    subs = os.path.join(args.work, "subs.srt")
    with open(subs, "w") as fh:
        for n, (start, end, text) in enumerate(cues, 1):
            fh.write(f"{n}\n{srt_time(start)} --> {srt_time(end)}\n{text}\n\n")

    total = dur(silent)
    music = os.path.join(args.work, "music.m4a")
    bed = (f"aevalsrc=0.05*sin(2*PI*196*t)*(0.75+0.25*sin(2*PI*0.07*t))"
           f"|0.05*sin(2*PI*294*t)*(0.75+0.25*sin(2*PI*0.05*t)):s=44100:d={total:.3f}")
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", bed,
         "-c:a", "aac", "-b:a", "128k", music])

    style = ("FontName=Noto Sans Arabic,FontSize=17,PrimaryColour=&H00FFFFFF,"
             "OutlineColour=&H90000000,BorderStyle=3,Outline=1,Shadow=0,"
             "Alignment=2,MarginV=110")
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", silent, "-i", narration,
         "-i", music,
         "-filter_complex",
         f"[1:a]loudnorm=I=-14:TP=-1.5:LRA=11[n];[2:a]volume=0.09[m];"
         f"[n][m]amix=inputs=2:duration=first:normalize=0[a]",
         "-map", "0:v", "-map", "[a]",
         "-vf", f"subtitles={subs}:force_style='{style}'",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
         "-shortest", args.out])

    size = os.path.getsize(args.out)
    print(f"wrote {args.out}: {size} bytes, {dur(args.out):.1f}s, "
          f"tts={','.join(sorted(engines))}", flush=True)


if __name__ == "__main__":
    main()
