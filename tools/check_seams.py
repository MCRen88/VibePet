#!/usr/bin/env python3
"""Measure every hand-over the engine can make between clips: does the last frame of one match the first of the next?

Usage:  python3 -I tools/check_seams.py        (reads assets/manifest.json and assets/clips/*.webm, changes nothing)

Run it after adding or re-cutting clips. Each line is one seam with the mean colour difference (0..255) between the
two frames: up to OK_DIFF is invisible under the player's dissolve, up to SOFT_DIFF is a visible morph (give the
entered clip a longer "xfade" in source/clips.json, or re-cut / regenerate it), above that it is a jump: exit code 1.
Requires: ffmpeg (libvpx-vp9), numpy.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_clips import OUT, decode, frame_diff  # noqa: E402

POSTURES = ["stand", "sit", "lie"]
OK_DIFF, SOFT_DIFF = 25, 80


def main():
    clips = json.loads((OUT / "manifest.json").read_text())["clips"]
    ends = {}
    for name, c in clips.items():
        frames = decode(OUT / c["file"], c["w"], c["h"])
        ends[name] = (frames[0].copy(), frames[-1].copy())

    def home(p):  # the loop a posture rests in
        return next((n for n in (f"{p}.idle", f"{p}.sleep") if n in clips), None)

    seams = []  # (label, frame before, frame after)
    for name, c in sorted(clips.items()):
        first, last = ends[name]
        head = name.split(".")[0]
        if c["loop"]:
            seams.append((f"{name} loops", last, first))
            if head in POSTURES and home(head) not in (None, name):
                seams.append((f"{home(head)} -> {name}", ends[home(head)][0], first))
        elif "_to_" in head:
            a, b = head.split("_to_")
            before = ends["lie.wake"][1] if name.endswith(".awake") and "lie.wake" in clips else ends[home(a)][0] if home(a) else None
            if before is not None:
                seams.append((f"{'lie.wake' if name.endswith('.awake') else home(a)} -> {name}", before, first))
            if home(b):
                seams.append((f"{name} -> {home(b)}", last, ends[home(b)][0]))
        elif head in POSTURES and home(head):
            seams.append((f"{home(head)} -> {name}", ends[home(head)][0], first))
            if name != "lie.wake":  # the wake clip is followed by a *_to_*.awake step, checked above
                seams.append((f"{name} -> {home(head)}", last, ends[home(head)][0]))

    worst = 0
    for label, a, b in seams:
        d = frame_diff(a, b)
        worst = max(worst, d)
        mark = "ok  " if d <= OK_DIFF else "soft" if d <= SOFT_DIFF else "JUMP"
        if mark != "ok  " or "-v" in sys.argv:
            print(f"[{mark}] {d:5.1f}  {label}")
    print(f"{len(seams)} seams, worst {worst:.1f}" + ("" if worst <= SOFT_DIFF else "  <- pose jumps: re-cut these clips"))
    return 0 if worst <= SOFT_DIFF else 1


if __name__ == "__main__":
    sys.exit(main())
