"""Behaviour engine for the VibePet desktop companion. Pure logic: no Qt, no timers of its own.

The host injects `play(name, loop)` / `bubble(text, ms)` callbacks and calls `tick()` every few seconds.
Port of ../engine.js (keep both in sync until the Electron version is retired).

Clip naming (see assets/manifest.json):
  <posture>.<reaction>[.<n>]   e.g. stand.idle, sit.think, lie.sleep, stand.wink.2
  <from>_to_<to>               e.g. stand_to_sit, sit_to_lie, lie_to_sit, sit_to_stand
  <from>_to_<to>.awake         the same step when she has just played the wake clip (starts from its last pose)
A posture with a `.sleep` loop but no `.idle` loop is for sleeping only: she falls asleep on arrival, and once
woken she moves to the nearest posture she can be awake in.
  drag.left / drag.right       played while she is dragged
  lie.fallasleep               optional one-shot from the lie.idle pose into the lie.sleep pose
Bed: with a lie.sleep loop and no lie.idle the bed is only for sleeping. She falls asleep as she lies down
(sit_to_lie ends in the sleeping pose) and waking always brings her back to the chair. With a lie.idle loop
she rests awake first: lie.fallasleep / lie.wake join the two poses, and lie_to_sit starts from lie.idle.
A reaction with no clip degrades gracefully: FALLBACK chain, then another posture, then a bubble only.
"""
import math
import random
import time
from datetime import datetime

from .brain import MOOD_OF_KIND, classify, pick_reaction

POSTURES = ["stand", "sit", "lie"]
# Postures off the main chain, reached only from their hub (turned away to read, from standing).
SIDE_POSTURES = {"back": "stand"}
ALL_POSTURES = POSTURES + list(SIDE_POSTURES)

FALLBACK = {
    "think": ["waiting", "shrug"],
    "nod": ["proud", "tender"],
    "excited": ["laugh", "wave"],
    "laugh": ["excited"],
    "wave": ["excited", "nod"],
    "proud": ["nod", "tender"],
    "tender": ["blush", "proud"],
    "blush": ["tender", "tease"],
    "flirt": ["wink", "tease", "blush"],
    "wink": ["tease", "flirt"],
    "blowkiss": ["wink", "flirt", "tease"],
    "tease": ["wink", "laugh"],
    "worry": ["sad", "shrug"],
    "sad": ["worry"],
    "fail": ["facepalm", "sad", "worry", "shrug"],
    "facepalm": ["fail", "sad"],
    "surprise": ["excited"],
    "yawn": ["stretch", "bored"],
    "stretch": ["yawn", "bored"],
    "bored": ["lookaround", "yawn"],
    "lookaround": ["bored"],
    "shrug": ["think"],
}

# Reactions that only play when flirt mode is on; otherwise they degrade to a neutral cousin.
FLIRTY = {"flirt", "wink", "blowkiss", "lean", "hairflip", "seduce"}
NEUTRAL_OF = {"flirt": "tease", "wink": "tease", "blowkiss": "tender", "lean": "tease", "hairflip": "proud", "seduce": "tease"}

GLYPH = {
    "think": "?", "excited": "!", "blush": "♥", "flirt": "♥", "wink": "♥", "blowkiss": "♥", "tender": "♥",
    "lean": "♥", "hairflip": "♥", "worry": "…", "fail": "…", "sad": "…", "yawn": "zZ", "sleep": "zZ",
    "laugh": "ha", "proud": "✓", "nod": "✓", "wave": "♪", "surprise": "!",
}

AMBIENT_STAND = ["lookaround", "stretch", "bored", "shrug"]
AMBIENT_SIT = ["lookaround", "stretch", "bored", "yawn"]
AMBIENT_LIE = ["yawn", "stretch", "bored"]
AMBIENT_BACK = ["lookaround", "think"]
POKE = ["surprise", "laugh", "tease", "blush", "wink", "wave"]
# Sitting or lying with no clip for a reaction in that posture, she only gets up for these big ones
# (greeting someone, a startle, a victory); anything else stays a bubble, because she is resting.
STAND_UP_FOR = {"wave", "excited", "surprise", "laugh", "fail"}
# What she is likely to do on her own, by mood (added to the plain ambient list, standing).
MOOD_AMBIENT = {
    "happy": ["laugh", "hairflip"],
    "playful": ["tease", "laugh", "hairflip", "wink"],
    "flirty": ["wink", "hairflip", "lean", "blowkiss"],
    "tender": ["tender", "blush"],
    "tired": ["yawn", "stretch", "yawn"],
    "worried": ["worry", "sad"],
    "sulky": ["bored", "shrug"],
    "curious": ["lookaround", "think"],
}
POKE_WINDOW = 30 * 1000   # this many pokes inside the window make her cross
POKE_LIMIT = 3
SULK_SECONDS = 120

MIN = 60 * 1000


def _now_ms():
    return time.time() * 1000


class Engine:
    def __init__(self, manifest, play, bubble=lambda text, ms: None, config=None,
                 now=_now_ms, rand=random.random, on_change=lambda: None, phrases=None):
        self.manifest = manifest
        self.clips = manifest.get("clips", {})
        self.play_cb = play
        self.bubble_cb = bubble
        self.on_change = on_change
        self.now = now
        self.rand = rand
        self.config = {"flirt": True, "autonomy": True, "timeScale": 1, "chatter": 1, **(config or {})}
        self.phrases = phrases  # optional Phrases: speech bubble lines
        self.away = False       # the boss is away from the desk: she dozes off sooner
        self.quiet = False      # something is fullscreen: no idle behaviour, no chatter
        self.last_say = 0

        self.posture = "stand" if self.has("stand.idle") else self.first_posture()
        self.mood = "neutral"
        self.mood_until = 0
        self.asleep = False
        self.busy_until = 0
        self.waiting = False
        self.current = None  # dict: name, loop, prio, started_at, ms, after
        self.queue = []
        self.last_event_at = now()
        self.posture_since = now()
        self.next_ambient_at = now() + self.ambient_delay()
        self.pokes = []          # timestamps of recent pokes
        self.flirts = []         # timestamps of recent flirty prompts
        self.bedtime = False     # the boss said goodnight: she goes to bed on her own
        self.bedtime_at = 0
        self.last_bored = now()
        self.was_sulky = False

    # ---- clip lookup ------------------------------------------------------------------------

    def has(self, name):
        return name in self.clips

    def first_posture(self):
        return next((p for p in POSTURES if self.has(f"{p}.idle")), "stand")

    def posture_available(self, p):
        return self.has(f"{p}.idle") or self.has(f"{p}.sleep")

    def sleep_only(self, p):
        """No awake loop for this posture in the clip set: being there means sleeping."""
        return self.has(f"{p}.sleep") and not self.has(f"{p}.idle")

    def bed_is_for_sleep(self):
        return self.sleep_only("lie")

    def variants(self, base):
        out = [base] if self.has(base) else []
        out += [f"{base}.{i}" for i in range(2, 12) if self.has(f"{base}.{i}")]
        return out

    def pick_variant(self, base):
        v = self.variants(base)
        return v[math.floor(self.rand() * len(v))] if v else None

    def find(self, posture, reaction):
        """Resolve a reaction inside one posture, following the fallback chain."""
        for r in [reaction, *FALLBACK.get(reaction, [])]:
            hit = self.pick_variant(f"{posture}.{r}")
            if hit:
                return hit
        return None

    # ---- public API -------------------------------------------------------------------------

    def set_mood(self, mood, seconds=600):
        self.mood = mood
        self.mood_until = self.now() + seconds * 1000
        self.on_change()

    def handle(self, ev):
        t = self.now()
        kind = ev.get("type")
        if kind == "prompt":
            self.touch()
            self.waiting = False
            c = classify(ev.get("text"), hour=ev.get("hour"))
            kind_ = c["kind"]
            sulky = self.mood == "sulky"
            if sulky and kind_ in ("thanks", "affection", "greeting"):
                self.make_up()  # a kind word ends the sulk
                sulky = False
            m = MOOD_OF_KIND.get(kind_)
            if m and not sulky:
                self.set_mood(m[0], m[1])
            reaction = pick_reaction(kind_, flirt=self.config["flirt"], rand=self.rand)
            if kind_ in ("flirt", "affection"):
                self.flirts = [x for x in self.flirts if t - x < 5 * MIN] + [t]
                if len(self.flirts) >= 3 and self.rand() < 0.7:
                    reaction = "blush"  # too much too fast: she gets shy
            if sulky and kind_ == "flirt":
                reaction = "shrug"      # still cross: cool reply
            if c["late"] and not reaction and self.rand() < 0.3:
                reaction = "yawn"
            if self.mood == "flirty" and self.config["flirt"] and kind_ not in ("frustration", "goodnight") and not sulky and reaction != "blush" and self.rand() < 0.25:
                reaction = "wink"
            if reaction:
                self.react(reaction)
            else:
                self.wake()
            if kind_ == "goodnight":
                self.say("goodnight", important=True)
                self.bedtime, self.bedtime_at = True, t + 25 * 1000
            else:
                self.say(f"reply_{kind_}", 0.45)
            self.resettle()
            return {"kind": kind_, "reaction": reaction}
        if kind == "working":
            self.touch()
            self.waiting = False
            self.busy_until = t + 25 * 1000
            p = self.posture
            self.wake(rising=p != "stand" and not self.has(f"{p}.busy") and self.has("stand.busy"))
            if not self.current or self.current["loop"]:
                self.settle()
            return {}
        if kind == "done":
            self.touch()
            self.busy_until = 0
            self.waiting = False
            r = "proud"
            roll = self.rand()
            if self.mood == "flirty" and self.config["flirt"] and roll < 0.5:
                r = "wink"
            elif self.mood == "happy" and roll < 0.4:
                r = "laugh"
            elif roll < 0.35:
                r = "nod"
            self.react(r)
            self.say("done", 0.5)
            self.resettle()
            return {"reaction": r}
        if kind == "waiting":
            self.touch()
            if not self.waiting:
                self.say("waiting", 0.6)
            self.waiting = True
            self.wake()
            if not self.current or self.current["loop"]:
                self.settle()
            return {}
        if kind == "fail":
            self.touch()
            self.busy_until = 0
            self.set_mood("worried", 300)
            self.react("fail")
            self.say("fail", 0.7)
            self.resettle()
            return {}
        if kind == "session":
            self.touch()
            if ev.get("what") == "end":
                self.busy_until = 0
            else:
                self.react("wave")
                self.say("hello", 0.7)
            return {}
        if kind == "do":
            self.touch()
            self.react(ev.get("reaction"))
            return {}
        if kind == "posture":
            self.touch()
            if self.posture_available(ev.get("posture")) and ev["posture"] != self.posture:
                self.asleep = False
                self.goto(ev["posture"])
            return {}
        if kind == "mood":
            self.set_mood(ev.get("mood"), ev.get("seconds") or 600)
            return {}
        if kind == "say":
            self.bubble_cb(str(ev.get("text") or "")[:80], 5000)
            return {}
        if kind == "poke":
            self.touch()
            self.pokes = [x for x in self.pokes if t - x < POKE_WINDOW] + [t]
            if len(self.pokes) >= POKE_LIMIT and self.mood != "sulky":
                self.pokes = []
                self.set_mood("sulky", SULK_SECONDS)
                self.react("worry")
                self.say("poke_many", important=True)
                return {}
            pool = [r for r in POKE if self.config["flirt"] or r not in FLIRTY]
            if self.mood == "sulky":
                pool = ["shrug", "bored"]
            self.react(pool[math.floor(self.rand() * len(pool))])
            self.say("poke", 0.5)
            return {}
        if kind == "away":
            self.away = True
            return {}
        if kind == "back":
            self.away = False
            self.touch()
            self.set_mood("happy", 300)
            self.react("wave")
            self.say("back_long" if (ev.get("seconds") or 0) >= 3600 else "back_short", important=True)
            self.resettle()
            return {}
        if kind == "startup":
            return self.startup(ev.get("hour"))
        if kind == "hover":
            self.touch()
            self.react("surprise")
            self.say("hover", 0.7)
            return {}
        if kind == "window":
            clip = self.pick_variant(f"{self.posture}.wind")
            if clip and not self.quiet and t >= self.busy_until and not self.asleep and (not self.current or (self.current["loop"] and self.current.get("prio") != "drag")):
                self.enqueue({"name": clip, "loop": False, "prio": "ambient"})
            return {}
        if kind == "quiet":
            self.quiet = bool(ev.get("on"))
            return {}
        if kind == "break":
            self.react("stretch")
            self.say("break", important=True)
            return {}
        if kind == "late":
            self.react("yawn")
            self.say("late", important=True)
            return {}
        if kind == "drag":
            name = f"drag.{ev.get('dir')}"
            if self.has(name) and not (self.current and self.current["name"] == name):
                self.touch()
                self.asleep = False
                self.queue = []
                if self.posture != "stand" and self.posture_available("stand"):
                    self.posture = "stand"  # the drag clips are on her feet: she is put down standing
                    self.posture_since = t
                self.current = {"name": name, "loop": True, "prio": "drag", "started_at": t}
                self.play_cb(name, True)
            return {}
        if kind == "dragend":
            self.current = None
            self.settle()
            return {}
        if kind == "config":
            self.config.update(ev.get("config") or {})
            self.on_change()
            return {}
        return {"error": f"unknown event type: {kind}"}

    def on_ended(self, name):
        """The player reports that the clip with this name ended (or failed to load)."""
        if not self.current or self.current["name"] != name or self.current["loop"]:
            return
        after = self.current.get("after")
        self.current = None
        if after:
            after()
        self.advance()

    def tick(self):
        t = self.now()
        if self.mood != "neutral" and t > self.mood_until:
            sulky = self.mood == "sulky"
            self.set_mood("neutral", 0)
            if sulky:
                self.make_up()
        # Watchdog: a non-loop clip that never reported its end must not freeze her.
        cur = self.current
        if cur and not cur["loop"] and t - cur["started_at"] > (cur.get("ms") or 8000) + 3000:
            self.on_ended(cur["name"])
        if self.waiting and t - self.last_event_at > 10 * MIN:
            self.waiting = False
            if not self.current or self.current["loop"]:
                self.settle()
        if not self.config["autonomy"] or self.quiet:
            return
        if self.current and (not self.current["loop"] or self.current.get("prio") == "drag"):
            return  # a clip is playing, or she is being dragged / walking
        if self.queue or t < self.busy_until or self.waiting:
            return
        self.autonomy(t)

    def status(self):
        return {
            "posture": self.posture, "mood": self.mood, "asleep": self.asleep, "busy": self.now() < self.busy_until,
            "waiting": self.waiting, "playing": self.current["name"] if self.current else None,
            "queue": len(self.queue), "flirt": self.config["flirt"], "autonomy": self.config["autonomy"],
            "clips": len(self.clips),
        }

    # ---- speech -----------------------------------------------------------------------------

    def say(self, category, p=1.0, important=False):
        """Show a phrase. chatter 0 = silent, 1 = rare, 2 = normal. `important` lines (breaks, returns) skip the
        probability and the spacing rule, but never the off switch or quiet mode."""
        level = self.config.get("chatter", 1)
        if not self.phrases or not level or self.quiet:
            return
        t = self.now()
        if not important:
            if t - self.last_say < 15_000 or self.rand() > p * (0.4 if level == 1 else 1.0):
                return
        line = self.phrases.pick(category)
        if line:
            self.last_say = t
            self.bubble_cb(line, min(7000, 2200 + 55 * len(line)))

    # ---- character --------------------------------------------------------------------------

    def daypart(self, hour=None):
        h = datetime.fromtimestamp(self.now() / 1000).hour if hour is None else hour
        return "night" if (h >= 23 or h < 5) else "morning" if h < 11 else "day" if h < 18 else "evening"

    def startup(self, hour=None):
        """First appearance on the desktop: greets according to the time of day, like a person arriving."""
        self.touch()
        part = self.daypart(hour)
        if part == "night":
            self.set_mood("tired", 1800)
            self.react("yawn")
        elif part == "morning":
            self.set_mood("happy", 900)
            self.react("stretch" if self.rand() < 0.35 else "wave")
        else:
            self.set_mood("happy", 600)
            self.react("wave")
        self.say(f"startup_{part}", important=True)
        self.resettle()
        return {"part": part}

    def make_up(self):
        """She stops being cross: a small gesture and a line, then back to normal."""
        if self.mood == "sulky":
            self.set_mood("neutral", 0)
        self.react("tender" if self.rand() < 0.5 else "tease")
        self.say("poke_sorry", important=True)

    # ---- internals --------------------------------------------------------------------------

    def touch(self):
        self.last_event_at = self.now()
        self.next_ambient_at = self.now() + self.ambient_delay()
        self.bedtime = False  # any new activity cancels the plan to go to bed

    def resettle(self):
        """State flags changed (busy/waiting cleared): if she is only looping, pick the loop that now fits."""
        if not self.current or self.current["loop"]:
            self.settle()

    def scale(self):
        return self.config["timeScale"] * (0.25 if self.away else 1)

    def ambient_delay(self):
        return (40 + self.rand() * 80) * 1000 * self.scale()

    def is_late(self):
        h = datetime.fromtimestamp(self.now() / 1000).hour
        return h >= 23 or h < 5

    def wake(self, rising=False):
        """Wake her up and return the posture she ends up in. `rising`: the caller is about to send her to
        another posture, so nothing is queued here: lie_to_sit starts from the sleeping pose, and playing
        lie.wake first would end in a different pose and make her "rewind"."""
        if not self.asleep:
            return self.posture
        self.asleep = False
        self.say("wake", 0.5)
        w = self.pick_variant("lie.wake") or self.pick_variant("lie.yawn")
        if rising and self.posture != "stand":
            if self.posture == "lie" and self.has("lie.idle") and self.has("lie.wake"):
                # lie_to_sit starts from the awake pose here, and lie.wake is what takes her there.
                self.enqueue({"name": self.pick_variant("lie.wake"), "prio": "transition"})
            return self.posture
        if self.sleep_only(self.posture):  # nothing to loop here while awake: she gets up
            here = POSTURES.index(self.posture)
            awake = [p for p in reversed(POSTURES[:here]) if self.has(f"{p}.idle")]
            if awake:
                # Slow way: wake up and stretch, then rise from the pose the wake clip ends in (*_to_*.awake).
                # Without that pair the plain transition does it in one go, straight from the sleeping pose.
                slow = bool(w) and self.has(f"{self.posture}_to_{POSTURES[here - 1]}.awake")
                if slow:
                    self.enqueue({"name": w, "prio": "transition"})
                self.goto(awake[0], awake=slow)
                return awake[0]
        if w:
            self.enqueue({"name": w, "prio": "transition"})
        return self.posture

    def react(self, reaction):
        if not reaction:
            return
        if reaction in FLIRTY and not self.config["flirt"]:
            reaction = NEUTRAL_OF[reaction]

        # Woken from a bed that is only for sleeping she will be sitting, so that is where the reaction plays.
        waking_to_sit = (self.asleep and self.posture == "lie" and self.bed_is_for_sleep()
                         and self.posture_available("sit"))
        base = "sit" if waking_to_sit else self.posture
        hit = self.find(base, reaction)
        if not hit and base in SIDE_POSTURES:
            # Turned away (reading): she turns round to face the boss, then reacts from the hub posture.
            self.goto(SIDE_POSTURES[base])
            base = SIDE_POSTURES[base]
            hit = self.find(base, reaction)
        route = None  # (posture, clip) when she has to change posture to do it
        if not hit and (base == "stand" or reaction in STAND_UP_FOR):
            # Not available while sitting/lying: look in the other postures, nearest first.
            here = POSTURES.index(base)
            others = sorted((p for p in POSTURES if p not in (base, self.posture) and self.posture_available(p)),
                            key=lambda p: abs(POSTURES.index(p) - here))
            for p in others:
                h = self.find(p, reaction)
                if h:
                    route = (p, h)
                    break
        self.wake(rising=route is not None)
        self.bubble_cb(GLYPH.get(reaction, ""), 1800)

        if hit:
            self.say(f"react_{reaction}", 0.3)
            return self.enqueue({"name": hit, "prio": "reaction"})
        if route:
            self.say(f"react_{reaction}", 0.3)
            self.goto(route[0])
            return self.enqueue({"name": route[1], "prio": "reaction"})
        # No clip at all (or not worth getting up for): the bubble above is the whole reaction.

    def goto(self, target, awake=False):
        """Walk the stand <-> sit <-> lie chain, one adjacent step at a time.
        Side postures (SIDE_POSTURES) hang off one hub posture: leaving one goes to its hub first,
        reaching one walks to its hub and then steps aside.
        `awake`: the wake clip was just queued, so the first step starts from its last pose."""
        if not self.posture_available(target) or target == self.posture:
            return
        cur = self.posture
        if cur in SIDE_POSTURES:
            hub = SIDE_POSTURES[cur]
            self.step_to(cur, hub)
            cur = hub
        side = None
        if target in SIDE_POSTURES:
            side, target = target, SIDE_POSTURES[target]
            if not self.posture_available(target):
                return
        frm, to = POSTURES.index(cur), POSTURES.index(target)
        step = 1 if to > frm else -1
        i = frm
        while i != to:
            a, b = POSTURES[i], POSTURES[i + step]
            if not self.posture_available(b):
                side = None  # the chain is cut short: she never reaches the hub
                break
            self.step_to(a, b, awake)
            awake = False
            i += step
        if side:
            self.step_to(target, side)

    def step_to(self, a, b, awake=False):
        """Queue the transition clip from posture a to b (none: an instant switch)."""
        name = (awake and self.pick_variant(f"{a}_to_{b}.awake")) or self.pick_variant(f"{a}_to_{b}")
        self.enqueue({"name": name, "prio": "transition", "after": lambda b=b: self.arrive(b)})

    def arrive(self, posture):
        """A transition clip ended: she is in the new posture now."""
        self.posture = posture
        self.posture_since = self.now()
        if self.sleep_only(posture) and not self.queue:
            # sit_to_lie ends curled up with her eyes closed; with more steps queued she is only passing through.
            self.asleep = True
            self.bedtime = False
            self.bubble_cb("zZ", 4000)
        self.on_change()

    def enqueue(self, item):
        cur = self.current
        if not cur or cur["loop"]:
            self.queue.append(item)
            self.advance()
        elif cur["prio"] == "ambient" and item["prio"] != "ambient":
            self.queue = [item]
            self.current = None
            self.advance()
        elif len(self.queue) < 4:
            self.queue.append(item)

    def advance(self):
        while self.queue:
            item = self.queue.pop(0)
            if not item.get("name"):  # instant posture switch: no clip for this step
                if item.get("after"):
                    item["after"]()
                continue
            if item["prio"] in ("reaction", "ambient") and item["name"].split(".")[0] not in (self.posture, "drag"):
                continue  # picked for the posture she was in when it was queued; she has moved since
            c = self.clips.get(item["name"])
            self.current = {"name": item["name"], "loop": False, "prio": item["prio"], "after": item.get("after"),
                            "started_at": self.now(), "ms": c.get("ms") if c else None}
            self.play_cb(item["name"], False)
            self.on_change()
            return
        self.settle()

    def settle(self):
        """Pick the looping clip that matches the current situation and start it if it isn't already playing."""
        if self.current and self.current.get("prio") == "drag":
            return  # being dragged or walking: dragend settles her afterwards
        name = None
        p = self.posture
        if p == "lie" and not self.asleep and self.bed_is_for_sleep() and self.now() >= self.busy_until:
            self.asleep = True  # nothing else to do in this bed (when busy she gets up below)
        if self.asleep:
            name = self.pick_loop(f"{p}.sleep") or self.pick_loop(f"{p}.idle")
        elif self.now() < self.busy_until:
            name = self.pick_loop(f"{p}.busy")
            if not name and p != "stand" and self.has("stand.busy"):
                # Typing happens standing up: walk there; goto() re-enters settle() when the steps finish.
                self.goto("stand")
                return
        elif self.waiting:
            name = self.pick_loop(f"{p}.waiting")
        if not name and not self.asleep:
            name = self.pick_loop(f"{p}.idle")
        if not name:
            return
        if self.current and self.current["loop"] and self.current["name"] == name:
            return
        self.current = {"name": name, "loop": True, "prio": "loop", "started_at": self.now()}
        self.play_cb(name, True)
        self.on_change()

    def pick_loop(self, base):
        return base if self.has(base) else None

    def autonomy(self, t):
        idle_for = t - self.last_event_at
        s = self.scale() * (0.5 if self.is_late() else 1)
        p = self.posture
        roll = self.rand()

        if self.bedtime and t >= self.bedtime_at:
            if p != "lie" and self.posture_available("lie"):
                self.say("sleepy", important=True)
                return self.goto("lie")
            if p == "lie" and not self.asleep and self.has("lie.sleep"):
                self.bedtime = False
                return self.fall_asleep()
            if not self.posture_available("lie"):
                self.bedtime = False

        if p == "stand":
            if (idle_for > 12 * MIN * s and t - self.last_bored > 20 * MIN and not self.away
                    and t >= self.next_ambient_at):
                self.last_bored = t  # nobody has talked to her for a while: she asks for attention
                self.say("bored", important=True)
                self.next_ambient_at = t + self.ambient_delay()
                return self.react(["wave", "lookaround", "tease", "bored"][math.floor(self.rand() * 4)])
            back_after = (2 + self.rand() * 4) * MIN * s
            if (self.posture_available("back") and idle_for > back_after and roll >= 0.75
                    and t >= self.next_ambient_at and not self.is_late()):
                self.next_ambient_at = t + self.ambient_delay()
                return self.goto("back")  # turns away to read for a while
            sit_after = (4 + self.rand() * 4) * MIN * s
            if self.posture_available("sit") and idle_for > sit_after and roll < 0.4 and t >= self.next_ambient_at:
                self.next_ambient_at = t + self.ambient_delay()
                return self.goto("sit")
            if t >= self.next_ambient_at:
                self.ambient(AMBIENT_STAND, t)
        elif p == "back":
            if t - self.posture_since > (2 + self.rand() * 3) * MIN * s or self.bedtime:
                return self.goto("stand")  # done reading: faces the room again
            if t >= self.next_ambient_at:
                self.ambient(AMBIENT_BACK, t)
        elif p == "sit":
            lie_after = (8 + self.rand() * 8) * MIN * s
            if self.posture_available("lie") and t - self.posture_since > lie_after and idle_for > lie_after:
                return self.goto("lie")
            if not self.posture_available("lie") and t - self.posture_since > (1.5 + self.rand() * 2.0) * MIN * s:
                return self.goto("stand")
            if t >= self.next_ambient_at:
                self.ambient(AMBIENT_SIT, t)
        elif p == "lie":
            sleep_after = (10 + self.rand() * 10) * MIN * s
            if not self.asleep and idle_for > sleep_after and self.has("lie.sleep"):
                return self.fall_asleep()
            if not self.asleep and t >= self.next_ambient_at:
                self.ambient(AMBIENT_LIE, t)

    def fall_asleep(self):
        """From resting awake in bed to sleep, through the lie.fallasleep clip when there is one."""
        self.asleep = True
        self.bubble_cb("zZ", 4000)
        clip = self.pick_variant("lie.fallasleep")
        if clip:
            return self.enqueue({"name": clip, "prio": "transition"})
        self.settle()

    def ambient(self, lst, t):
        self.next_ambient_at = t + self.ambient_delay()
        self.say(f"idle_{self.mood}" if self.mood in ("tender", "playful", "tired") else "idle", 0.35)
        pool = list(lst) + MOOD_AMBIENT.get(self.mood, [])
        pool += self.manifest.get("ambient") or []  # extra idle reactions of the active theme
        if self.config["flirt"] and self.mood in ("flirty", "playful"):
            pool += ["wink", "hairflip", "lean"]
        if self.is_late():
            pool += ["yawn", "yawn"]
        r = pool[math.floor(self.rand() * len(pool))]
        hit = self.find(self.posture, NEUTRAL_OF[r] if r in FLIRTY and not self.config["flirt"] else r)
        if not hit and self.posture != "stand":
            return
        if hit:
            self.enqueue({"name": hit, "prio": "ambient"})
