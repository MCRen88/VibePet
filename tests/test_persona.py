"""Girl-like behaviour: moods, being cross, shyness, bedtime, boredom, greetings by the time of day."""
from datetime import datetime

from vibepet.core.engine import MIN, Engine
from vibepet.core.phrases import Phrases

ALL = ["stand.idle", "stand.wave", "stand.yawn", "stand.stretch", "stand.tease", "stand.tender", "stand.blush",
       "stand.worry", "stand.shrug", "stand.bored", "stand.lookaround", "stand.wink", "stand.blowkiss",
       "stand.surprise", "stand.laugh", "stand.hairflip", "stand.proud", "stand.nod", "stand.think",
       "sit.idle", "lie.idle", "lie.sleep", "lie.wake", "stand_to_sit", "sit_to_stand", "sit_to_lie", "lie_to_sit"]
PHRASES = {k: [k.upper()] for k in (
    "startup_morning", "startup_day", "startup_evening", "startup_night", "poke", "poke_many", "poke_sorry",
    "goodnight", "sleepy", "bored", "reply_thanks", "reply_flirt", "react_blush", "idle", "idle_tender")}


def mk(names=ALL, hour=12, rand=lambda: 0.0, config=None):
    log, bubbles = [], []
    t = [datetime(2026, 11, 7, hour, 0).timestamp() * 1000]
    e = Engine(manifest={"clips": {n: {"ms": 1000} for n in names}},
               play=lambda n, loop: log.append(n), bubble=lambda s, ms: bubbles.append(s),
               config={"flirt": True, "chatter": 2, **(config or {})}, now=lambda: t[0], rand=rand,
               phrases=Phrases(PHRASES, rand=lambda: 0.0))

    def advance(ms):
        t[0] += ms
    e.settle()
    return e, log, bubbles, advance


def finish(e):
    """Let every queued one-shot clip end."""
    for _ in range(12):
        if e.current and not e.current["loop"]:
            e.on_ended(e.current["name"])
        else:
            break


# ---- start-up ----------------------------------------------------------------------------------

def test_startup_greets_by_time_of_day():
    for hour, part in ((8, "morning"), (14, "day"), (20, "evening"), (2, "night")):
        e, log, bubbles, _ = mk(hour=hour)
        e.handle({"type": "startup"})
        assert e.daypart() == part
        assert f"STARTUP_{part.upper()}" in bubbles


def test_startup_at_night_is_sleepy():
    e, log, _, _ = mk(hour=2)
    e.handle({"type": "startup"})
    assert e.mood == "tired" and log[-1] == "stand.yawn"


def test_startup_by_day_waves_and_is_happy():
    e, log, _, _ = mk(hour=14)
    e.handle({"type": "startup"})
    assert e.mood == "happy" and log[-1] == "stand.wave"


# ---- being cross --------------------------------------------------------------------------------

def test_three_quick_pokes_make_her_cross():
    e, log, bubbles, advance = mk()
    for _ in range(3):
        e.handle({"type": "poke"})
        finish(e)
        advance(2000)
    assert e.mood == "sulky"
    assert "POKE_MANY" in bubbles and "stand.worry" in log


def test_slow_pokes_do_not():
    e, _, _, advance = mk()
    for _ in range(5):
        e.handle({"type": "poke"})
        finish(e)
        advance(40_000)
    assert e.mood != "sulky"


def test_sulk_ends_on_its_own_with_a_peace_offering():
    e, log, bubbles, advance = mk()
    for _ in range(3):
        e.handle({"type": "poke"})
        finish(e)
    advance(121_000)
    e.tick()
    assert e.mood == "neutral" and "POKE_SORRY" in bubbles


def test_kind_word_ends_the_sulk_early():
    e, _, bubbles, _ = mk()
    for _ in range(3):
        e.handle({"type": "poke"})
        finish(e)
    e.handle({"type": "prompt", "text": "дякую, ти молодець"})
    assert e.mood != "sulky" and "POKE_SORRY" in bubbles


def test_cool_reply_to_flirting_while_cross():
    e, log, _, _ = mk()
    e.set_mood("sulky", 120)
    finish(e)
    e.handle({"type": "prompt", "text": "підморгни мені"})
    assert log[-1] == "stand.shrug" and e.mood == "sulky"


# ---- shyness ------------------------------------------------------------------------------------

def test_too_much_flirting_makes_her_blush():
    e, log, _, advance = mk()
    for _ in range(3):
        e.handle({"type": "prompt", "text": "підморгни мені"})
        finish(e)
        advance(10_000)
    assert "stand.blush" in log


# ---- bedtime ------------------------------------------------------------------------------------

def test_goodnight_sends_her_to_bed_and_to_sleep():
    e, log, bubbles, advance = mk(hour=23)
    e.handle({"type": "prompt", "text": "на добраніч"})
    finish(e)
    assert "GOODNIGHT" in bubbles and e.posture == "stand"
    advance(26_000)
    e.tick()
    assert "SLEEPY" in bubbles and log[-1] == "stand_to_sit"
    for _ in range(4):
        finish(e)
        advance(1000)
        e.tick()
    assert e.posture == "lie"
    advance(6000)
    e.tick()
    assert e.asleep and log[-1] == "lie.sleep"


def test_new_activity_cancels_bedtime():
    e, log, _, advance = mk(hour=23)
    e.handle({"type": "prompt", "text": "на добраніч"})
    finish(e)
    e.handle({"type": "prompt", "text": "Чекай, ще одне питання?"})
    finish(e)
    advance(30_000)
    e.tick()
    assert e.posture == "stand" and not e.asleep


# ---- resting, boredom, mood ---------------------------------------------------------------------

def test_small_gestures_do_not_make_her_get_up():
    e, log, _, _ = mk()
    e.handle({"type": "posture", "posture": "sit"})
    finish(e)
    finish(e)
    assert e.posture == "sit"
    n = len(log)
    e.handle({"type": "do", "reaction": "shrug"})
    assert e.posture == "sit" and log[n:] == []


def test_idle_in_the_chair_she_never_gets_up_on_her_own():
    for roll in (0.0, 0.5, 0.99):
        e, log, _, advance = mk(rand=lambda r=roll: r, config={"autonomy": True})
        e.handle({"type": "posture", "posture": "sit"})
        finish(e)
        finish(e)
        assert e.posture == "sit"
        n = len(log)
        for _ in range(90):          # 45 minutes of nothing happening
            advance(30_000)
            e.tick()
            finish(e)
        assert "sit_to_stand" not in log[n:] and "stand_to_sit" not in log[n:]


def test_big_reaction_still_stands_her_up():
    e, log, _, _ = mk()
    e.handle({"type": "posture", "posture": "sit"})
    finish(e)
    e.handle({"type": "do", "reaction": "laugh"})
    assert log[-1] == "sit_to_stand"


def test_goodnight_while_lying_does_not_get_her_up():
    e, log, bubbles, _ = mk(hour=23)
    e.handle({"type": "posture", "posture": "lie"})
    for _ in range(4):
        finish(e)
    n = len(log)
    e.handle({"type": "prompt", "text": "на добраніч"})
    assert e.posture == "lie" and log[n:] == [] and "GOODNIGHT" in bubbles


def test_ignored_for_a_long_time_she_asks_for_attention():
    e, log, bubbles, advance = mk(rand=lambda: 0.0)
    advance(21 * MIN)
    e.next_ambient_at = 0
    e.tick()
    assert "BORED" in bubbles and log[-1] == "stand.wave"


def test_mood_shapes_idle_behaviour():
    e, log, bubbles, advance = mk(rand=lambda: 0.0)
    e.set_mood("tender", 3600)
    advance(2 * MIN)
    e.next_ambient_at = 0
    e.tick()
    assert "IDLE_TENDER" in bubbles


def test_reaction_comes_with_its_own_line():
    e, _, bubbles, _ = mk(rand=lambda: 0.0)
    e.handle({"type": "do", "reaction": "blush"})
    assert "REACT_BLUSH" in bubbles
