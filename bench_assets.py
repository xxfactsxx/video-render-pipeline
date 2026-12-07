#!/usr/bin/env python3
"""Generate synthetic assets for a timing run: N stills plus a tone of the same
total length, and a manifest that render.py can read. No real content involved."""
import argparse, json, os, subprocess

ap = argparse.ArgumentParser()
ap.add_argument("--minutes", type=float, default=13)
ap.add_argument("--images", type=int, default=40)
ap.add_argument("--out", default="assets")
a = ap.parse_args()

os.makedirs(a.out, exist_ok=True)
total = a.minutes * 60.0
per = total / a.images
colours = ["0x1b2a41", "0x2e4057", "0x4a6fa5", "0x6b8f71", "0x8c5a3c"]
images = []
for i in range(a.images):
    p = os.path.join(a.out, f"{i:03d}.png")
    c = colours[i % len(colours)]
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", f"color=c={c}:s=1920x1080:d=1", "-frames:v", "1", p],
                   check=True)
    images.append({"file": p, "duration": round(per, 3), "zoom": i % 2 == 0})
audio = os.path.join(a.out, "tone.m4a")
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                f"sine=frequency=220:duration={total}", "-c:a", "aac", audio],
               check=True)
manifest = {"fps": 30, "width": 1920, "height": 1080, "audio": audio,
            "loudnorm": True, "images": images}
with open(os.path.join(a.out, "manifest.json"), "w") as fh:
    json.dump(manifest, fh, indent=2)
print(f"assets: {a.images} images, {total:.0f}s total, manifest at {a.out}/manifest.json")
