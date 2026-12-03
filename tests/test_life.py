"""Awareness, phrases and the engine behaviour built on them."""
from datetime import datetime

from vibepet.core.awareness import AWAY_MS, BREAK_MS, HOVER_COOLDOWN_MS, HOVER_MS, Awareness
from vibepet.core.engine import Engine
from vibepet.core.phrases import Phrases

RECT = (100, 100, 300, 500)


def types(events):
    return [e["type"] for e in events]


# ---- awareness --------------------------------------------------------------------------------

def test_away_and_back():
    a = Awareness(hour=lambda: 12)
    a.sample(0, 10, 10, "orca", False)
    assert a.tick(AWAY_MS - 1) == []
    assert types(a.tick(AWAY_MS)) == ["away"]
    assert a.tick(AWAY_MS + 5000) == []  # only once
    ev = a.sample(AWAY_MS + 6000, 200, 10, "orca", False)
    assert types(ev) == ["back"] and ev[0]["seconds"] == (AWAY_MS + 6000) // 1000


def test_jitter_is_not_activity():
    a = Awareness(hour=lambda: 12)
    a.sample(0, 10, 10, "orca", False)
    a.sample(AWAY_MS - 10, 11, 11, "orca", False)  # 1.4 px
    assert types(a.tick(AWAY_MS)) == ["away"]


def test_window_change_counts_as_activity():
    a = Awareness(hour=lambda: 12)
    a.sample(0, 10, 10, "orca", False)
    a.sample(AWAY_MS - 10, 10, 10, "konsole", False)
    assert a.tick(AWAY_MS) == []


def test_fullscreen_toggles_quiet():
    a = Awareness(hour=lambda: 12)
    a.sample(0, 0, 0, "orca", False)
    assert a.sample(1000, 50, 50, "mpv", True) == [{"type": "quiet", "on": True}]
    assert a.sample(2000, 90, 50, "orca", False) == [{"type": "quiet", "on": False}]


def test_hover_needs_dwell_and_has_cooldown():
    a = Awareness(hour=lambda: 12)
    a.sample(0, 500, 500, "orca", False, RECT)
    assert a.sample(1000, 150, 150, "orca", False, RECT) == []          # entered
    assert a.sample(1000 + HOVER_MS - 1, 150, 150, "orca", False, RECT) == []
    assert types(a.sample(1000 + HOVER_MS, 150, 150, "orca", False, RECT)) == ["hover"]
    assert a.sample(3000 + HOVER_MS, 150, 150, "orca", False, RECT) == []  # cooldown
    a.sample(4000, 600, 600, "orca", False, RECT)                         # leaves, comes back later
    a.sample(HOVER_COOLDOWN_MS + 10_000, 150, 150, "orca", False, RECT)
    assert types(a.sample(HOVER_COOLDOWN_MS + 10_000 + HOVER_MS, 150, 150, "orca", False, RECT)) == ["hover"]


def test_no_hover_while_dragging():
    a = Awareness(hour=lambda: 12)
    a.sample(0, 150, 150, "orca", False, None)
    a.sample(1000, 150, 150, "orca", False, None)
    assert a.sample(5000, 150, 150, "orca", False, None) == []


def test_break_after_long_presence_then_repeats():
    a = Awareness(hour=lambda: 12)
    a.sample(0, 0, 0, "orca", False)
    t = 0
    events = []
    while t < BREAK_MS * 2 + 1000:  # the boss keeps moving the mouse
        t += 60_000
        a.sample(t, t // 1000 % 500, 0, "orca", False)
        events += a.tick(t)
    assert types(events) == ["break", "break"]


def test_late_night_once_per_gap():
    a = Awareness(hour=lambda: 2)
    a.sample(0, 0, 0, "orca", False)
    assert types(a.tick(1000)) == ["late"]
    assert a.tick(2000) == []


def test_not_late_in_the_afternoon():
    a = Awareness(hour=lambda: 15)
    a.sample(0, 0, 0, "orca", False)
    assert a.tick(1000) == []


# ---- phrases ----------------------------------------------------------------------------------

def test_phrase_never_repeats_back_to_back():
    seq = iter([0.0, 0.0, 0.0, 0.0])
    p = Phrases({"x": ["a", "b", "c"]}, rand=lambda: next(seq))
    first, second = p.pick("x"), p.pick("x")
    assert first != second


def test_broken_phrase_file_is_survivable(tmp_path):
    f = tmp_path / "p.json"
    f.write_text("{oops")
    assert Phrases.load(f).pick("hello") is None
    assert Phrases.load(tmp_path / "missing.json").pick("hello") is None


def test_underscore_keys_and_non_lists_are_ignored():
    p = Phrases({"_note": ["hidden"], "ok": ["yes"], "bad": "string"})
    assert p.pick("_note") is None and p.pick("bad") is None and p.pick("ok") == "yes"


# ---- engine ------------------------------------------------------------------------------------

def mk(names, config=None, rand=lambda: 0.0):
    log, bubbles = [], []
    t = [datetime(2026, 11, 7, 12, 0).timestamp() * 1000]
    e = Engine(manifest={"clips": {n: {"ms": 1000} for n in names}},
               play=lambda n, loop: log.append(n), bubble=lambda s, ms: bubbles.append(s),
               config=config or {}, now=lambda: t[0], rand=rand,
               phrases=Phrases({"back_short": ["hi again"], "back_long": ["finally"], "break": ["rest"],
                                "done": ["done!"], "hover": ["hey"]}, rand=lambda: 0.0))

    def advance(ms):
        t[0] += ms
    return e, log, bubbles, advance


def test_back_greets_with_the_right_phrase():
    e, log, bubbles, _ = mk(["stand.idle", "stand.wave"])
    e.settle()
    e.handle({"type": "away"})
    e.handle({"type": "back", "seconds": 600})
    assert log[-1] == "stand.wave" and bubbles[-1] == "hi again"
    e.handle({"type": "back", "seconds": 7200})
    assert bubbles[-1] == "finally"


def test_away_makes_her_doze_off_sooner():
    names = ["stand.idle", "sit.idle", "stand_to_sit"]

    def minutes_until_sit(away):
        e, _, _, advance = mk(names, rand=lambda: 0.1)
        e.settle()
        if away:
            e.handle({"type": "away"})
        for i in range(2000):
            advance(15000)
            e.tick()
            if e.current and not e.current["loop"]:
                e.on_ended(e.current["name"])
            if e.posture == "sit":
                return i * 15 / 60
        return None

    present, away = minutes_until_sit(False), minutes_until_sit(True)
    assert present is not None and away is not None and away < present / 2


def test_quiet_mode_silences_chatter_and_autonomy():
    e, log, bubbles, advance = mk(["stand.idle", "stand.lookaround"], rand=lambda: 0.1)
    e.settle()
    e.handle({"type": "quiet", "on": True})
    n = len(log)
    for _ in range(200):
        advance(15000)
        e.tick()
    assert len(log) == n
    e.handle({"type": "break"})
    assert "rest" not in bubbles


def test_chatter_off_is_silent_but_reactions_still_play():
    e, log, bubbles, _ = mk(["stand.idle", "stand.nod"], {"chatter": 0})
    e.settle()
    e.handle({"type": "done"})
    assert "done!" not in bubbles and log[-1] == "stand.nod"


def test_important_lines_ignore_probability_and_spacing():
    e, _, bubbles, _ = mk(["stand.idle"], {"chatter": 1}, rand=lambda: 0.99)  # rolls always fail
    e.handle({"type": "break"})
    e.handle({"type": "break"})
    assert bubbles.count("rest") == 2
    e.handle({"type": "done"})  # not important: the roll fails
    assert "done!" not in bubbles


def test_no_idle_behaviour_while_walking_or_dragged():
    e, log, _, advance = mk(["stand.idle", "stand.bored", "drag.left"], rand=lambda: 0.1)
    e.settle()
    e.handle({"type": "drag", "dir": "left"})
    n = len(log)
    for _ in range(100):
        advance(15000)
        e.tick()
    assert len(log) == n


def test_agent_events_do_not_cut_a_drag():
    e, log, _, _ = mk(["stand.idle", "stand.busy", "drag.left"])
    e.settle()
    e.handle({"type": "drag", "dir": "left"})
    e.handle({"type": "working"})
    assert log[-1] == "drag.left"
    e.handle({"type": "dragend"})
    assert log[-1] == "stand.busy"


def test_window_change_emits_event_with_cooldown():
    a = Awareness()
    assert a.sample(0, 10, 10, "firefox", False) == []
    evs = a.sample(1000, 10, 10, "konsole", False)
    assert any(ev["type"] == "window" for ev in evs)
    # Rapid switch within cooldown does not spam
    assert all(ev["type"] != "window" for ev in a.sample(3000, 10, 10, "code", False))
    # After cooldown, switching fires again
    evs2 = a.sample(15000, 10, 10, "firefox", False)
    assert any(ev["type"] == "window" for ev in evs2)
    # Fullscreen suppresses wind event
    evs3 = a.sample(30000, 10, 10, "mpv", True)
    assert all(ev["type"] != "window" for ev in evs3)


def test_window_event_plays_wind_when_clip_exists():
    e, log, _, _ = mk(["stand.idle", "stand.wind", "stand.busy"])
    e.settle()
    e.handle({"type": "window"})
    assert log[-1] == "stand.wind"
    e.on_ended("stand.wind")
    assert log[-1] == "stand.idle"
    # Does not interrupt active work
    e.handle({"type": "working"})
    assert log[-1] == "stand.busy"
    e.handle({"type": "window"})
    assert log[-1] == "stand.busy"


def test_window_event_noop_without_wind_clip():
    e, log, _, _ = mk(["stand.idle", "stand.stretch"])
    e.settle()
    n = len(log)
    e.handle({"type": "window"})
    assert len(log) == n
