#!/usr/bin/env python3
"""Manifest-driven video assembler.

Builds a 16:9 MP4 from a JSON manifest of still images plus optional narration
and subtitles, using ffmpeg. Intended to run on a GitHub Actions runner so the
slow encode happens off the local machine.

Manifest format (see manifest.example.json):

{
  "fps": 30,
  "width": 1920,
  "height": 1080,
  "audio": "narration.mp3",        # optional
  "captions": "subs.srt",          # optional, burned in
  "loudnorm": true,                # normalise speech to -14 LUFS
  "images": [
    {"file": "img/001.png", "duration": 4.0, "zoom": true},
    {"file": "img/002.png", "duration": 5.5}
  ]
}

Usage:
    python3 render.py --manifest manifest.json --out out.mp4
    python3 render.py --selftest --out selftest.mp4   # no assets needed
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile


def run(cmd: list[str]) -> None:
    print("+ " + " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def ffmpeg_bin() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        sys.exit("ffmpeg not found on PATH")
    return exe


def clip_from_image(ff: str, image: str, duration: float, fps: int,
                    width: int, height: int, zoom: bool, out: str) -> None:
    """One still image to a silent clip, optionally with a slow push-in."""
    frames = max(1, int(round(duration * fps)))
    if zoom:
        # Slow 8% push-in. zoompan needs the scale-up first or the motion is blocky.
        vf = (
            f"scale={width * 2}:{height * 2}:force_original_aspect_ratio=increase,"
            f"crop={width * 2}:{height * 2},"
            f"zoompan=z='min(zoom+0.0004,1.08)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={frames}:s={width}x{height}:fps={fps},"
            f"setsar=1"
        )
    else:
        vf = (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},setsar=1,fps={fps}"
        )
    run([ff, "-y", "-loop", "1", "-i", image, "-t", f"{duration:.3f}",
         "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-pix_fmt", "yuv420p", out])


def concat_clips(ff: str, clips: list[str], out: str) -> None:
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as fh:
        for c in clips:
            fh.write(f"file '{os.path.abspath(c)}'\n")
        listfile = fh.name
    try:
        run([ff, "-y", "-f", "concat", "-safe", "0", "-i", listfile,
             "-c", "copy", out])
    finally:
        os.unlink(listfile)


def assemble(ff: str, manifest: dict, workdir: str) -> str:
    fps = int(manifest.get("fps", 30))
    width = int(manifest.get("width", 1920))
    height = int(manifest.get("height", 1080))
    images = manifest.get("images") or []
    if not images:
        sys.exit("manifest has no images")

    clips = []
    for i, item in enumerate(images):
        clip = os.path.join(workdir, f"clip_{i:04d}.mp4")
        clip_from_image(ff, item["file"], float(item.get("duration", 4.0)), fps,
                        width, height, bool(item.get("zoom", False)), clip)
        clips.append(clip)

    silent = os.path.join(workdir, "video.mp4")
    concat_clips(ff, clips, silent)
    return silent


def finish(ff: str, silent: str, manifest: dict, out: str) -> None:
    audio = manifest.get("audio")
    captions = manifest.get("captions")
    vf = []
    if captions:
        vf.append(f"subtitles={captions}")
    cmd = [ff, "-y", "-i", silent]
    if audio:
        cmd += ["-i", audio]
        af = []
        if manifest.get("loudnorm", True):
            af.append("loudnorm=I=-14:TP=-1.5:LRA=11")
        if vf:
            cmd += ["-vf", ",".join(vf)]
        if af:
            cmd += ["-af", ",".join(af)]
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-c:a", "aac", "-b:a", "192k", "-shortest", "-pix_fmt", "yuv420p", out]
    else:
        if vf:
            cmd += ["-vf", ",".join(vf)]
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-pix_fmt", "yuv420p", out]
    run(cmd)


def selftest(ff: str, out: str, workdir: str) -> None:
    """Render 3 seconds of colour plus a tone: proves ffmpeg and the runner work."""
    images = []
    colours = ["red", "green", "blue"]
    for i, colour in enumerate(colours):
        p = os.path.join(workdir, f"frame_{i}.png")
        run([ff, "-y", "-f", "lavfi", "-i", f"color=c={colour}:s=1920x1080:d=1",
             "-frames:v", "1", p])
        images.append({"file": p, "duration": 1.0, "zoom": i == 1})
    tone = os.path.join(workdir, "tone.m4a")
    run([ff, "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
         "-c:a", "aac", tone])
    manifest = {"fps": 30, "width": 1920, "height": 1080, "audio": tone,
                "loudnorm": True, "images": images}
    silent = assemble(ff, manifest, workdir)
    finish(ff, silent, manifest, out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest")
    ap.add_argument("--out", default="out.mp4")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    ff = ffmpeg_bin()
    with tempfile.TemporaryDirectory() as workdir:
        if args.selftest:
            selftest(ff, args.out, workdir)
        else:
            if not args.manifest:
                sys.exit("pass --manifest or --selftest")
            with open(args.manifest) as fh:
                manifest = json.load(fh)
            silent = assemble(ff, manifest, workdir)
            finish(ff, silent, manifest, args.out)

    size = os.path.getsize(args.out)
    print(f"wrote {args.out} ({size} bytes)", flush=True)


if __name__ == "__main__":
    main()
