"""The player: leaving a clip through a rest frame, and the hand-over that follows."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from vibepet.ui import stage as stage_mod  # noqa: E402

MANIFEST = {"stage": {"w": 20, "h": 40}, "clips": {
    "stand.idle": {"w": 20, "h": 40, "fps": 24, "frames": 100, "rest": [[0, 9], [90, 99]]},
    "stand.nod": {"w": 20, "h": 40, "fps": 24, "frames": 48, "rest": [[0, 5], [44, 47]], "xfade": 300},
    "drag.left": {"w": 20, "h": 40, "fps": 24, "frames": 20, "rest": [[0, 0]]},
}}


class FakeCache(stage_mod.ClipCache):
    def _load(self, name, scale, dpr):
        return [QImage(20, 40, QImage.Format_ARGB32_Premultiplied) for _ in range(self.manifest[name]["frames"])]


@pytest.fixture
def stage(monkeypatch):
    app = QApplication.instance() or QApplication([])  # noqa: F841
    clock = [100.0]
    monkeypatch.setattr(stage_mod.time, "monotonic", lambda: clock[0])
    s = stage_mod.Stage(FakeCache("unused", MANIFEST), MANIFEST, 1.0)
    s.timer.stop()

    def run(seconds, step=0.016):
        for _ in range(round(seconds / step)):
            clock[0] += step
            s._tick()

    s.run = run
    return s


def test_from_a_rest_frame_the_next_clip_starts_at_once(stage):
    stage.play("stand.idle", True)
    stage.run(0.2)  # frame 4: still in the rest pose
    stage.play("stand.nod", False)
    assert stage.clip_name == "stand.nod" and stage.hurry is None
    assert stage.xfade == pytest.approx(0.3)


def test_mid_motion_she_hurries_to_the_nearest_rest_frame_first(stage):
    stage.play("stand.idle", True)
    stage.run(1.25)  # frame 30: nearest rest frame is 9, backwards
    stage.play("stand.nod", False)
    assert stage.clip_name == "stand.idle" and stage.hurry["target"] == 9
    stage.run(0.1)
    assert 9 < stage.frame_idx < 30  # rewinding, faster than real time
    stage.run(0.5)
    assert stage.clip_name == "stand.nod" and stage.hurry is None


def test_a_loop_is_left_through_its_seam_when_that_is_nearer(stage):
    stage.play("stand.idle", True)
    stage.run(3.4)  # frame 81: frame 90 ahead is nearer than frame 9 behind
    stage.play("stand.nod", False)
    assert stage.hurry["target"] == 90


def test_drag_never_waits(stage):
    stage.play("stand.idle", True)
    stage.run(1.25)
    stage.play("drag.left", True)
    assert stage.clip_name == "drag.left"
    stage.play("stand.idle", True)
    assert stage.clip_name == "stand.idle"


def test_a_finished_one_shot_hands_over_at_once_and_reports_its_end_once(stage):
    ended = []
    stage.ended.connect(ended.append)
    stage.play("stand.nod", False)
    stage.run(2.5)
    assert ended == ["stand.nod"]
    stage.play("stand.idle", True)
    assert stage.clip_name == "stand.idle"


def test_asked_back_into_the_loop_she_is_leaving_she_just_carries_on(stage):
    stage.play("stand.idle", True)
    stage.run(1.25)
    stage.play("stand.nod", False)
    stage.play("stand.idle", True)
    assert stage.hurry is None and stage.clip_name == "stand.idle"
    stage.run(0.5)
    assert stage.clip_name == "stand.idle"


def test_the_dissolve_keeps_her_opaque(stage):
    """Half-way through a hand-over between two opaque frames she must not let the desktop show through."""
    from PySide6.QtGui import QColor

    for name in ("stand.idle", "stand.nod"):
        for img in stage.cache.get(name):
            img.fill(QColor(200, 40, 40) if name == "stand.idle" else QColor(40, 40, 200))
    stage.play("stand.idle", True)
    stage.play("stand.nod", False)  # frame 0 is a rest frame: starts now, dissolving for 300 ms
    stage.run(0.15)
    out = stage.grab().toImage()
    px = out.pixelColor(stage.width() // 2, stage.height() - 10)
    assert px.alpha() >= 250
    assert 90 < px.red() < 150 and 90 < px.blue() < 150  # an even mix of both frames
