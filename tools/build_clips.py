#!/usr/bin/env python3
"""Turn green-screen mp4 clips into transparent VP9 webm clips and write assets/manifest.json.

Usage:
  python3 tools/build_clips.py                 # build every source/*.mp4 whose spec or file changed
  python3 tools/build_clips.py --force         # rebuild everything
  python3 tools/build_clips.py stand.idle ...  # build only these clips

Source layout (source/):
  <name>.mp4      green-screen clip; <name> follows the engine grammar, e.g. stand.idle, sit.think,
                  stand_to_sit, lie.sleep, stand.wink.2, drag.left
  clips.json      optional per-clip overrides: {"<name>": {"start": 21, "end": 138, "fade": 8, "loop": true, "zoom": 0.94}}
                  (zoom rescales the figure around the bottom centre so poses shot at a different scale line up)
                  Editing keys, so that clips chain without a pose jump:
                    "src": "other.mp4"  cut this clip from another source file (a name with "src" needs no mp4 of its own)
                    "reverse": true     play start..end backwards (stand_to_sit reversed is a sit_to_stand that fits exactly)
                    "breathe": 108      turn start..end into a seamless loop of that many frames: eased forth and back
                    "skip": true        do not build this source at all
                    "xfade": 350        playback only: dissolve (ms) used when the player enters this clip

Loops (names ending in .idle .busy .waiting .sleep, or "loop": true) get a cross-dissolve of their tail
into the frames before `start`, which hides the seam. One-shot clips play start..end once.
Requires: ffmpeg (libvpx-vp9), numpy, scipy, Pillow.
"""
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

HERE = Path(__file__).resolve().parent.parent
SRC = HERE / "source"
OUT = HERE / "assets"
CLIPS_OUT = OUT / "clips"

CANON_W, CANON_H = 720, 1280  # every source is brought to this size first, so the figure has the same scale in every pose
SCALE = 0.35  # source px -> clip px. Standing figure (~1175 px tall in the source) becomes ~411 px.
LOOP_SUFFIXES = (".idle", ".busy", ".waiting", ".sleep")
DEFAULT_FADE = 6
KEY_LOW, KEY_HIGH = 30, 80  # green - max(red, blue) mapped from opaque to transparent
MAX_HOLE_PX = 200  # keyed-out holes smaller than this are filled (green-tinted nails and the like)
REST_DIFF = 12  # a frame this close to the clip's first frame is a "rest" frame: a safe place to switch clips


def key_frame(rgb):
    """RGBA from an RGB frame with the green screen removed and green spill neutralised.
    Same keyer as Pet/Ver 2/build_pet.py, so the companion looks identical to the Orca pet."""
    rgb = rgb.astype(np.float32)
    other = np.maximum(rgb[..., 0], rgb[..., 2])
    greenness = rgb[..., 1] - other
    alpha = 1 - np.clip((greenness - KEY_LOW) / (KEY_HIGH - KEY_LOW), 0, 1)

    solid = alpha > 0.5
    labels, count = ndimage.label(solid)
    if count:
        sizes = ndimage.sum(solid, labels, range(1, count + 1))
        keep = np.isin(labels, np.flatnonzero(sizes >= sizes.max() * 0.002) + 1)
        alpha[~keep & solid] = 0
        holes, hole_count = ndimage.label(ndimage.binary_fill_holes(keep) & ~keep)
        if hole_count:
            hole_sizes = ndimage.sum(holes > 0, holes, range(1, hole_count + 1))
            alpha[np.isin(holes, np.flatnonzero(hole_sizes <= MAX_HOLE_PX) + 1)] = 1

    alpha = ndimage.grey_erosion(alpha, size=3)
    rgb[..., 1] = np.minimum(rgb[..., 1], other)
    return np.dstack([rgb, alpha * 255]).round().astype(np.uint8)


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
         "-show_entries", "stream=width,height,r_frame_rate,nb_read_packets", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    s = json.loads(out)["streams"][0]
    num, den = s["r_frame_rate"].split("/")
    return int(s["width"]), int(s["height"]), float(num) / float(den), int(s["nb_read_packets"])


def spec_for(name, overrides, nframes):
    s = dict(overrides.get(name, {}))
    s.setdefault("loop", name.endswith(LOOP_SUFFIXES))
    s.setdefault("start", 0)
    s.setdefault("end", nframes)
    s.setdefault("fade", DEFAULT_FADE if s["loop"] else 0)
    s.setdefault("zoom", 1.0)
    s["end"] = min(s["end"], nframes)
    s.pop("xfade", None)  # playback only: must not change the signature
    return s


def breathe(frames, count):
    """A seamless loop from a short, almost still range: glide first -> last -> first on a cosine, blending neighbours."""
    out = []
    for t in range(count):
        x = (len(frames) - 1) * (0.5 - 0.5 * math.cos(2 * math.pi * t / count))
        a, k = int(x), x - int(x)
        b = min(a + 1, len(frames) - 1)
        mix = frames[a].astype(np.float32) * (1 - k) + frames[b].astype(np.float32) * k
        out.append(mix.round().astype(np.uint8))
    return out


def frame_diff(a, b):
    """Mean colour difference (0..255, alpha-weighted) over the area either frame covers."""
    ma, mb = a[..., 3] > 127, b[..., 3] > 127
    union = ma | mb
    if not union.any():
        return 0.0
    pa = a[..., :3].astype(np.float32) * (a[..., 3:] / 255.0)
    pb = b[..., :3].astype(np.float32) * (b[..., 3:] / 255.0)
    return float(np.abs(pa - pb).mean(-1)[union].mean())


def decode(path, w, h):
    """Frames of a built webm as RGBA arrays (libvpx-vp9 is the decoder that keeps the alpha plane)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-c:v", "libvpx-vp9", "-i", str(path), "-f", "rawvideo",
                          "-pix_fmt", "rgba", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 4)


def rest_ranges(frames):
    """Inclusive [first, last] index ranges of the frames that look like frame 0 (the pose every clip starts from)."""
    ok = [frame_diff(f, frames[0]) <= REST_DIFF for f in frames]
    ok[-1] = True  # a one-shot ends in the rest pose by convention; for a loop the last frame precedes frame 0
    out = []
    for i, good in enumerate(ok):
        if good and out and out[-1][1] == i - 1:
            out[-1][1] = i
        elif good:
            out.append([i, i])
    return out


def signature(path, spec):
    h = hashlib.sha1()
    h.update(f"{path.stat().st_size}:{int(path.stat().st_mtime)}:{SCALE}".encode())
    h.update(json.dumps(spec, sort_keys=True).encode())
    return h.hexdigest()[:12]


def build_clip(name, src, spec, w, h, fps):
    start, end, fade = spec["start"], spec["end"], spec["fade"]
    span = end - start
    src_w, src_h = w, h
    w, h = CANON_W, CANON_H
    ow, oh = round(w * SCALE), round(h * SCALE)
    ow += ow % 2
    oh += oh % 2
    partners = set()
    if spec["loop"] and fade and span > fade:
        partners = {max(0, i - span) for i in range(end - fade, end)}

    dec = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-i", str(src), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        stdout=subprocess.PIPE,
    )
    out_path = CLIPS_OUT / f"{name}.webm"
    enc = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{ow}x{oh}", "-r", f"{fps:g}",
         "-i", "-", "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "28",
         "-auto-alt-ref", "0", "-row-mt", "1", "-an", str(out_path)],
        stdin=subprocess.PIPE,
    )
    kept, frames_out, icon = {}, [], None
    frame_bytes = src_w * src_h * 3
    for idx in range(end):
        buf = dec.stdout.read(frame_bytes)
        if len(buf) < frame_bytes:
            break
        frame = np.frombuffer(buf, np.uint8).reshape(src_h, src_w, 3)
        if (src_w, src_h) != (w, h):  # odd-sized source (e.g. 480x858): resize the green-screen frame, then key it
            frame = np.asarray(Image.fromarray(frame).resize((w, h), Image.LANCZOS))
        if spec["zoom"] != 1.0:  # match the figure scale of the neighbouring clips; anchored at the bottom centre
            nw, nh = round(w * spec["zoom"]), round(h * spec["zoom"])
            canvas = np.empty_like(frame)
            canvas[:] = frame[0, 0]  # the flat green of the screen
            small = np.asarray(Image.fromarray(frame).resize((nw, nh), Image.LANCZOS))
            x0, y0 = (w - nw) // 2, h - nh
            if spec["zoom"] < 1:
                canvas[y0:, x0:x0 + nw] = small
            else:  # zoom in: crop the overflow evenly at the sides and top
                canvas = small[-h:, (nw - w) // 2:(nw - w) // 2 + w]
            frame = canvas
        if idx in partners:
            kept[idx] = frame.copy()
        if idx < start:
            continue
        if partners and end - idx <= fade:
            weight = 1 - (end - idx) / fade
            mix = frame.astype(np.float32) * (1 - weight) + kept[max(0, idx - span)].astype(np.float32) * weight
            frame = mix.round().astype(np.uint8)
        rgba = key_frame(frame)
        if icon is None and name == "stand.idle":
            icon = rgba
        img = Image.fromarray(rgba, "RGBA").convert("RGBa").resize((ow, oh), Image.LANCZOS).convert("RGBA")
        frames_out.append(np.asarray(img))
    dec.stdout.close()
    dec.wait()
    if spec.get("reverse"):
        frames_out.reverse()
    if spec.get("breathe") and len(frames_out) > 1:
        frames_out = breathe(frames_out, spec["breathe"])
    for f in frames_out:
        enc.stdin.write(f.tobytes())
    written = len(frames_out)
    enc.stdin.close()
    if enc.wait() != 0 or not written:
        raise RuntimeError(f"encoding {name} failed")
    if icon is not None:
        head = Image.fromarray(icon, "RGBA").crop((int(w * 0.2), int(h * 0.1), int(w * 0.8), int(h * 0.1) + int(w * 0.6)))
        head.resize((64, 64), Image.LANCZOS).save(OUT / "icon.png")
    return dict(file=f"clips/{name}.webm", loop=bool(spec["loop"]), w=ow, h=oh, frames=written,
                ms=round(written / fps * 1000), fps=fps)


def main():
    global SRC, OUT, CLIPS_OUT
    raw = sys.argv[1:]
    args = []
    force = False
    i = 0
    while i < len(raw):
        if raw[i] == "--force":
            force = True
        elif raw[i] == "--src" and i + 1 < len(raw):
            SRC = Path(raw[i + 1]).resolve()
            i += 1
        elif raw[i] == "--out" and i + 1 < len(raw):
            OUT = Path(raw[i + 1]).resolve()
            CLIPS_OUT = OUT / "clips"
            i += 1
        elif not raw[i].startswith("--"):
            args.append(raw[i])
        i += 1
    CLIPS_OUT.mkdir(parents=True, exist_ok=True)
    overrides = json.loads((SRC / "clips.json").read_text()) if (SRC / "clips.json").exists() else {}
    manifest_path = OUT / "manifest.json"
    old = json.loads(manifest_path.read_text()) if manifest_path.exists() else {"clips": {}}
    clips = {}
    names = {p.stem for p in SRC.glob("*.mp4")} | {n for n, o in overrides.items() if o.get("src")}
    for name in sorted(names):
        if overrides.get(name, {}).get("skip"):
            continue
        src = SRC / overrides.get(name, {}).get("src", f"{name}.mp4")
        if args and name not in args:
            if name in old["clips"]:
                clips[name] = old["clips"][name]
            continue
        w, h, fps, n = probe(src)
        spec = spec_for(name, overrides, n)
        sig = signature(src.resolve(), spec)
        prev = old["clips"].get(name)
        if prev and prev.get("sig") == sig and not force and (OUT / prev["file"]).exists():
            clips[name] = prev
            print(f"= {name} (unchanged)")
            continue
        info = build_clip(name, src, spec, w, h, fps)
        info["sig"] = sig
        clips[name] = info
        print(f"+ {name}: {info['frames']} frames, {info['w']}x{info['h']}, loop={info['loop']}")
    for name, clip in clips.items():
        if "rest" not in clip:  # derived from the built file, so older clips get it without a re-encode
            clip["rest"] = rest_ranges(decode(OUT / clip["file"], clip["w"], clip["h"]))
        clip.pop("xfade", None)
        if overrides.get(name, {}).get("xfade"):
            clip["xfade"] = overrides[name]["xfade"]
    for stale in set(old["clips"]) - set(clips):
        (OUT / old["clips"][stale]["file"]).unlink(missing_ok=True)
        print(f"- {stale} (removed)")
    stage = dict(w=max((c["w"] for c in clips.values()), default=0), h=max((c["h"] for c in clips.values()), default=0))
    manifest_path.write_text(json.dumps(dict(stage=stage, clips=clips), indent=1, sort_keys=True))
    print(f"manifest: {len(clips)} clips, stage {stage['w']}x{stage['h']}")


if __name__ == "__main__":
    main()
