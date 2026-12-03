"""Port of ../test/engine.test.js: the behaviour must stay identical across both shells."""
from datetime import datetime

from vibepet.core.brain import classify, pick_reaction
from vibepet.core.engine import Engine


def setup(names, config=None, rand=lambda: 0.5):
    log, bubbles = [], []
    t = [datetime(2026, 11, 7, 12, 0).timestamp() * 1000]
    e = Engine(
        manifest={"clips": {n: {"ms": 1000} for n in names}},
        play=lambda name, loop: log.append(name),
        bubble=lambda s, ms: bubbles.append(s),
        config=config or {},
        now=lambda: t[0],
        rand=rand,
    )

    def advance(ms):
        t[0] += ms

    return e, log, bubbles, advance


# ---- brain ------------------------------------------------------------------------------------

def test_classify_intents():
    k = lambda s: classify(s, hour=12)["kind"]  # noqa: E731
    assert k("Як працює цей хук?") == "question"
    assert k("Давай зробимо через сокет") == "suggestion"
    assert k("дякую, супер!") == "thanks"
    assert k("Привіт, Айріс") == "greeting"
    assert k("блін, знову не працює") == "frustration"
    assert k("ти гарна сьогодні") == "affection"
    assert k("на добраніч") == "goodnight"
    assert k("what if we used a socket?") == "suggestion"
    assert k("прибери файл") == "short"
    assert k("") == "empty"


def test_thank_you_with_question_mark_stays_thanks():
    assert classify("дякую, а можна ще?", hour=12)["kind"] == "thanks"


def test_late_hour_flag():
    assert classify("привіт", hour=2)["late"] is True
    assert classify("привіт", hour=14)["late"] is False


def test_flirt_gate_removes_flirty_options():
    assert pick_reaction("flirt", flirt=False, rand=lambda: 0) == "tease"
    assert pick_reaction("flirt", flirt=True, rand=lambda: 0) == "blowkiss"


# ---- engine -----------------------------------------------------------------------------------

def test_starts_on_idle_loop():
    e, log, *_ = setup(["stand.idle"])
    e.settle()
    assert log == ["stand.idle"]


def test_question_thinks_then_returns_to_idle():
    e, log, *_ = setup(["stand.idle", "stand.think"])
    e.settle()
    e.handle({"type": "prompt", "text": "Чому це так?"})
    assert log[-1] == "stand.think"
    e.on_ended("stand.think")
    assert log[-1] == "stand.idle"


def test_missing_reaction_falls_back_along_chain():
    e, log, *_ = setup(["stand.idle", "stand.waiting"])
    e.settle()
    e.handle({"type": "prompt", "text": "Чому це так?"})
    assert log[-1] == "stand.waiting"  # think -> waiting


def test_no_clip_at_all_only_a_bubble():
    e, log, bubbles, _ = setup(["stand.idle"])
    e.settle()
    e.handle({"type": "prompt", "text": "Чому це так?"})
    assert log == ["stand.idle"]
    assert "?" in bubbles


def test_flirt_off_turns_wink_into_tease():
    e, log, *_ = setup(["stand.idle", "stand.wink", "stand.tease"], {"flirt": False})
    e.settle()
    e.handle({"type": "do", "reaction": "wink"})
    assert log[-1] == "stand.tease"


def test_flirt_on_plays_wink():
    e, log, *_ = setup(["stand.idle", "stand.wink", "stand.tease"], {"flirt": True})
    e.settle()
    e.handle({"type": "do", "reaction": "wink"})
    assert log[-1] == "stand.wink"


def test_posture_change_walks_transitions():
    names = ["stand.idle", "sit.idle", "lie.idle", "stand_to_sit", "sit_to_lie", "lie_to_sit", "sit_to_stand"]
    e, log, *_ = setup(names)
    e.settle()
    e.handle({"type": "posture", "posture": "lie"})
    assert log[-1] == "stand_to_sit"
    assert e.posture == "stand"
    e.on_ended("stand_to_sit")
    assert e.posture == "sit"
    assert log[-1] == "sit_to_lie"
    e.on_ended("sit_to_lie")
    assert e.posture == "lie"
    assert log[-1] == "lie.idle"


def test_missing_transition_clip_switches_instantly():
    e, log, *_ = setup(["stand.idle", "sit.idle"])
    e.settle()
    e.handle({"type": "posture", "posture": "sit"})
    assert e.posture == "sit"
    assert log[-1] == "sit.idle"


def test_posture_without_idle_is_refused():
    e, *_ = setup(["stand.idle"])
    e.handle({"type": "posture", "posture": "lie"})
    assert e.posture == "stand"


def test_reaction_only_standing_she_stands_up_first():
    e, log, *_ = setup(["stand.idle", "sit.idle", "stand_to_sit", "sit_to_stand", "stand.excited"])
    e.settle()
    e.handle({"type": "posture", "posture": "sit"})
    e.on_ended("stand_to_sit")
    e.handle({"type": "do", "reaction": "excited"})
    assert log[-1] == "sit_to_stand"
    e.on_ended("sit_to_stand")
    assert log[-1] == "stand.excited"


def test_busy_loop_then_back_to_idle():
    e, log, _, advance = setup(["stand.idle", "stand.busy"])
    e.settle()
    e.handle({"type": "working"})
    assert log[-1] == "stand.busy"
    advance(30000)
    e.tick()
    e.settle()
    assert log[-1] == "stand.idle"


def test_busy_while_sitting_stands_up_then_types():
    e, log, *_ = setup(["stand.idle", "sit.idle", "stand.busy", "stand_to_sit", "sit_to_stand"])
    e.settle()
    e.handle({"type": "posture", "posture": "sit"})
    e.on_ended("stand_to_sit")
    e.handle({"type": "working"})
    assert log[-1] == "sit_to_stand"
    e.on_ended("sit_to_stand")
    assert log[-1] == "stand.busy"


def test_waiting_loops_until_next_event():
    e, log, *_ = setup(["stand.idle", "stand.waiting"])
    e.settle()
    e.handle({"type": "waiting"})
    assert log[-1] == "stand.waiting"
    e.handle({"type": "done"})
    e.on_ended(log[-1])
    assert log[-1] == "stand.idle"


def test_ambient_interrupted_by_reaction_reaction_not():
    e, log, *_ = setup(["stand.idle", "stand.bored", "stand.think", "stand.nod"])
    e.settle()
    e.enqueue({"name": "stand.bored", "prio": "ambient"})
    e.handle({"type": "prompt", "text": "Чому?"})
    assert log[-1] == "stand.think"
    e.handle({"type": "do", "reaction": "nod"})  # queued, does not cut think
    assert log[-1] == "stand.think"
    e.on_ended("stand.think")
    assert log[-1] == "stand.nod"


def test_autonomy_sits_lies_sleeps_and_event_wakes():
    names = ["stand.idle", "sit.idle", "lie.idle", "lie.sleep", "lie.yawn", "stand_to_sit", "sit_to_lie"]
    e, log, _, advance = setup(names, {"timeScale": 1}, lambda: 0.1)
    e.settle()
    for _ in range(400):
        if e.posture == "lie":
            break
        advance(15000)
        e.tick()
        if e.current and not e.current["loop"]:
            e.on_ended(e.current["name"])
    assert e.posture == "lie"
    for _ in range(400):
        if e.asleep:
            break
        advance(15000)
        e.tick()
    assert e.asleep is True
    assert log[-1] == "lie.sleep"
    e.handle({"type": "prompt", "text": "привіт"})
    assert e.asleep is False


def _asleep_in_bed(names):
    e, log, _, advance = setup(names)
    e.posture, e.asleep = "lie", True
    e.settle()
    assert log[-1] == "lie.sleep"
    return e, log


def test_waking_to_get_up_skips_wake_clip():
    # lie.wake ends in a different pose than lie_to_sit starts from, so playing both made her "rewind".
    names = ["stand.idle", "sit.idle", "lie.sleep", "lie.wake", "stand.wave", "stand.busy",
             "lie_to_sit", "sit_to_stand"]
    e, log = _asleep_in_bed(names)
    e.handle({"type": "do", "reaction": "wave"})
    assert log[-1] == "lie_to_sit"
    assert "lie.wake" not in log
    e.on_ended("lie_to_sit")
    e.on_ended("sit_to_stand")
    assert log[-1] == "stand.wave"

    e, log = _asleep_in_bed(names)
    e.handle({"type": "working"})
    assert log[-1] == "lie_to_sit"
    assert "lie.wake" not in log


def test_waking_without_getting_up_still_plays_wake_clip():
    names = ["stand.idle", "lie.idle", "lie.sleep", "lie.wake", "stand.nod", "lie_to_sit", "sit_to_stand", "sit.idle"]
    e, log = _asleep_in_bed(names)
    e.handle({"type": "do", "reaction": "nod"})  # not worth getting up for
    assert log[-1] == "lie.wake"
    assert "lie_to_sit" not in log


# The real clip set has no awake loop for the bed (no lie.idle): lying down means sleeping.
BED = ["stand.idle", "sit.idle", "lie.sleep", "lie.wake", "lie_to_sit.awake", "stand.wave", "stand.busy",
       "stand_to_sit", "sit_to_lie", "lie_to_sit", "sit_to_stand", "drag.left"]


def test_lying_down_goes_straight_to_sleep():
    e, log, bubbles, _ = setup(BED)
    e.handle({"type": "posture", "posture": "lie"})
    e.on_ended("stand_to_sit")
    assert e.posture == "sit" and not e.asleep  # passing through the chair
    e.on_ended("sit_to_lie")
    assert e.posture == "lie" and e.asleep
    assert log == ["stand_to_sit", "sit_to_lie", "lie.sleep"]
    assert "zZ" in bubbles


def test_gentle_wake_stretches_then_sits_up():
    e, log = _asleep_in_bed(BED)
    e.handle({"type": "do", "reaction": "nod"})  # not worth standing up for
    assert log[-1] == "lie.wake" and not e.asleep
    e.on_ended("lie.wake")
    assert log[-1] == "lie_to_sit.awake" and e.posture == "lie"
    e.on_ended("lie_to_sit.awake")
    assert e.posture == "sit" and log[-1] == "sit.idle"
    assert "lie_to_sit" not in log


def test_getting_up_from_sleep_uses_the_direct_clip():
    e, log = _asleep_in_bed(BED)
    e.handle({"type": "working"})
    assert log[-1] == "lie_to_sit" and "lie.wake" not in log
    e.on_ended("lie_to_sit")
    e.on_ended("sit_to_stand")
    assert e.posture == "stand" and log[-1] == "stand.busy"

    e, log = _asleep_in_bed(BED)
    e.handle({"type": "do", "reaction": "wave"})
    assert log[-1] == "lie_to_sit" and "lie.wake" not in log
    e.on_ended("lie_to_sit")
    e.on_ended("sit_to_stand")
    assert log[-1] == "stand.wave"


def test_wake_without_rise_clip_sits_up_directly():
    e, log = _asleep_in_bed([n for n in BED if n != "lie_to_sit.awake"])
    e.handle({"type": "do", "reaction": "nod"})
    assert log[-1] == "lie_to_sit" and "lie.wake" not in log
    e.on_ended("lie_to_sit")
    assert e.posture == "sit" and log[-1] == "sit.idle"


def test_dragged_out_of_bed_she_lands_on_her_feet():
    e, log = _asleep_in_bed(BED)
    e.handle({"type": "drag", "dir": "left"})
    e.handle({"type": "dragend"})
    assert e.posture == "stand" and not e.asleep and log[-1] == "stand.idle"


def test_reaction_queued_before_lying_down_is_not_played_in_bed():
    e, log, _, _ = setup(BED)
    e.handle({"type": "posture", "posture": "lie"})
    e.handle({"type": "do", "reaction": "wave"})  # arrives while she is on her way to bed
    e.on_ended("stand_to_sit")
    e.on_ended("sit_to_lie")
    assert "stand.wave" not in log and log[-1] == "lie.sleep"


# A clip set with an awake loop in bed: lie.idle <-> lie.sleep are joined by lie.fallasleep / lie.wake.
REST = ["stand.idle", "sit.idle", "lie.idle", "lie.sleep", "lie.wake", "lie.fallasleep", "stand.wave", "stand.busy",
        "stand_to_sit", "sit_to_lie", "lie_to_sit", "sit_to_stand"]


def test_resting_in_bed_dozes_off_through_the_clip():
    e, log, _, advance = setup(REST, rand=lambda: 0.1)
    e.posture = "lie"
    e.settle()
    assert log[-1] == "lie.idle"
    for _ in range(40):
        advance(60_000)
        e.tick()
        if e.asleep:
            break
    assert e.asleep and log[-1] == "lie.fallasleep"
    e.on_ended("lie.fallasleep")
    assert log[-1] == "lie.sleep"


def test_getting_up_from_sleep_passes_through_the_awake_pose():
    e, log = _asleep_in_bed(REST)
    e.handle({"type": "working"})
    assert log[-1] == "lie.wake"  # lie_to_sit starts from lie.idle, so she wakes into that pose first
    e.on_ended("lie.wake")
    assert log[-1] == "lie_to_sit"
    e.on_ended("lie_to_sit")
    e.on_ended("sit_to_stand")
    assert e.posture == "stand" and log[-1] == "stand.busy"


def test_autonomy_from_chair_to_bed_falls_asleep():
    e, log, _, advance = setup(BED, rand=lambda: 0.1)
    e.posture = "sit"
    e.settle()
    for _ in range(40):
        advance(60_000)
        e.tick()
        if log[-1] == "sit_to_lie":
            break
    assert log[-1] == "sit_to_lie"
    e.on_ended("sit_to_lie")
    assert e.asleep and log[-1] == "lie.sleep"


def test_autonomy_off_she_stays_put():
    e, log, _, advance = setup(["stand.idle", "sit.idle"], {"autonomy": False}, lambda: 0.1)
    e.settle()
    for _ in range(200):
        advance(15000)
        e.tick()
    assert log == ["stand.idle"]


def test_watchdog_frees_stuck_clip():
    e, log, _, advance = setup(["stand.idle", "stand.think"])
    e.settle()
    e.handle({"type": "do", "reaction": "think"})
    advance(20000)
    e.tick()
    assert log[-1] == "stand.idle"


def test_mood_expires_to_neutral():
    e, _, _, advance = setup(["stand.idle"])
    e.handle({"type": "mood", "mood": "flirty", "seconds": 60})
    assert e.mood == "flirty"
    advance(61000)
    e.tick()
    assert e.mood == "neutral"


# ---- a bed for sleeping only (no lie.idle clip): lying down means dozing off ---------------------

SLEEP_BED = ["stand.idle", "sit.idle", "lie.sleep", "lie.wake", "stand.nod", "stand.wave", "stand_to_sit", "sit_to_lie",
             "lie_to_sit", "lie_to_sit.awake", "sit_to_stand", "drag.left"]


def test_lying_down_without_an_awake_loop_she_falls_asleep_on_arrival():
    e, log, *_ = setup(SLEEP_BED)
    e.settle()
    e.handle({"type": "posture", "posture": "lie"})
    e.on_ended("stand_to_sit")
    assert e.asleep is False
    e.on_ended("sit_to_lie")
    assert e.posture == "lie" and e.asleep is True and log[-1] == "lie.sleep"


def test_woken_in_a_sleep_only_bed_she_wakes_and_sits_up():
    e, log = _asleep_in_bed(SLEEP_BED)
    e.handle({"type": "do", "reaction": "nod"})  # not worth standing up for, but there is no awake lying loop
    assert log[-1] == "lie.wake"
    e.on_ended("lie.wake")
    assert log[-1] == "lie_to_sit.awake"  # continues from the pose the wake clip ends in
    e.on_ended("lie_to_sit.awake")
    assert e.posture == "sit" and e.asleep is False and log[-1] == "sit.idle"


def test_getting_up_from_sleep_uses_the_plain_transition():
    e, log = _asleep_in_bed(SLEEP_BED)
    e.handle({"type": "do", "reaction": "wave"})
    assert log[-1] == "lie_to_sit" and "lie.wake" not in log


def test_dragged_out_of_the_chair_she_is_put_down_standing():
    e, log, *_ = setup(SLEEP_BED)
    e.posture = "sit"
    e.settle()
    e.handle({"type": "drag", "dir": "left"})
    e.handle({"type": "dragend"})
    assert e.posture == "stand" and log[-1] == "stand.idle"


# ---- side posture: turned away to read (back) ---------------------------------------------------

BACK = ["stand.idle", "stand.wave", "stand.busy", "sit.idle", "stand_to_sit", "sit_to_stand",
        "back.idle", "back.lookaround", "stand_to_back", "back_to_stand"]


def test_back_posture_is_reached_from_stand_and_loops():
    e, log, *_ = setup(BACK)
    e.settle()
    e.handle({"type": "posture", "posture": "back"})
    assert log[-1] == "stand_to_back"
    e.on_ended("stand_to_back")
    assert e.posture == "back"
    assert log[-1] == "back.idle"


def test_from_sit_to_back_stands_up_first():
    e, log, *_ = setup(BACK)
    e.handle({"type": "posture", "posture": "sit"})
    e.on_ended("stand_to_sit")
    e.handle({"type": "posture", "posture": "back"})
    assert log[-1] == "sit_to_stand"
    e.on_ended("sit_to_stand")
    assert log[-1] == "stand_to_back"
    e.on_ended("stand_to_back")
    assert e.posture == "back"


def test_reaction_without_back_clip_turns_her_round_first():
    e, log, *_ = setup(BACK)
    e.handle({"type": "posture", "posture": "back"})
    e.on_ended("stand_to_back")
    e.react("wave")
    assert log[-1] == "back_to_stand"
    e.on_ended("back_to_stand")
    assert e.posture == "stand"
    assert log[-1] == "stand.wave"


def test_reaction_with_back_clip_plays_while_turned_away():
    e, log, *_ = setup(BACK)
    e.handle({"type": "posture", "posture": "back"})
    e.on_ended("stand_to_back")
    e.react("lookaround")
    assert log[-1] == "back.lookaround"
    assert e.posture == "back"


def test_agent_work_turns_her_round_to_type():
    e, log, *_ = setup(BACK)
    e.handle({"type": "posture", "posture": "back"})
    e.on_ended("stand_to_back")
    e.handle({"type": "working"})
    assert log[-1] == "back_to_stand"
    e.on_ended("back_to_stand")
    assert log[-1] == "stand.busy"


def test_autonomy_turns_away_to_read_and_comes_back():
    e, log, _, advance = setup(BACK, rand=lambda: 0.8)
    e.settle()
    advance(7 * 60 * 1000)
    e.tick()
    assert log[-1] == "stand_to_back"
    e.on_ended("stand_to_back")
    assert e.posture == "back"
    advance(6 * 60 * 1000)
    e.tick()
    assert log[-1] == "back_to_stand"


def test_no_back_clips_means_no_back_posture():
    e, log, _, advance = setup(["stand.idle", "stand.lookaround"], rand=lambda: 0.8)
    e.handle({"type": "posture", "posture": "back"})
    assert e.posture == "stand"


def test_theme_ambient_reactions_join_the_idle_pool():
    log = []
    e = Engine(
        manifest={"clips": {n: {"ms": 1000} for n in ("stand.idle", "stand.snowball")}, "ambient": ["snowball"]},
        play=lambda name, loop: log.append(name),
        now=lambda: datetime(2026, 12, 20, 12, 0).timestamp() * 1000,  # midday: no late-night yawns in the pool
        rand=lambda: 0.99,  # last pool entry: the theme's reaction
    )
    e.ambient(["lookaround"], 0)
    assert "stand.snowball" in log
