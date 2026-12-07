# video-render-pipeline

Manifest-driven video assembly with ffmpeg, built to run on GitHub Actions so a
long encode happens on a free runner instead of a local machine.

Nothing here is channel content: this repo holds the tool, not the assets.

## What it does

`render.py` turns a JSON manifest into an MP4:

- still images, each with its own duration, optional slow push-in
- narration audio muxed in, normalised to -14 LUFS (YouTube's target)
- optional subtitles burned in
- 1080p30 by default, H.264 + AAC, `yuv420p` so every player accepts it

```json
{
  "fps": 30,
  "width": 1920,
  "height": 1080,
  "audio": "assets/narration.mp3",
  "captions": "assets/subs.srt",
  "loudnorm": true,
  "images": [
    {"file": "assets/001.png", "duration": 4.0, "zoom": true},
    {"file": "assets/002.png", "duration": 5.5}
  ]
}
```

## Running it

Locally:

```bash
python3 render.py --manifest manifest.json --out out.mp4
python3 render.py --selftest --out selftest.mp4   # no assets needed
```

On GitHub:

- the workflow installs ffmpeg with apt first: the standard runner image does not ship it, which the first test run proved.
- every push to `main` runs `selftest`, which renders 3 seconds of colour plus a
  tone and uploads it as an artifact. That proves the runner and ffmpeg work.
- Actions -> render -> Run workflow takes a manifest path and uploads `out.mp4`
  as an artifact.

## Cost and limits

- Standard GitHub-hosted runners are free for public repositories; they do not
  use the account's included compute minutes.
- A job may run up to 6 hours; the runner has 14 GB of disk. Long-form renders
  fit, but keep intermediates small and clean up per-image clips if you scale up.
- This repo is public. Never commit channel assets, scripts or logs you would not
  publish: pass assets in as workflow inputs or artifacts, not as commits.
