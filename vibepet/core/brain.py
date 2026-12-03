"""Brain: turns raw user text into a coarse "kind" with local heuristics.

No network, no LLM, nothing is stored: the prompt text is classified and dropped.
Port of ../brain.js (keep both in sync until the Electron version is retired).
"""
import random
import re
from datetime import datetime

_L = r"(?<!\w)"  # left word boundary that works for Cyrillic (str patterns are Unicode-aware)
_R = r"(?!\w)"   # right word boundary; \b is unreliable around non-letters, so \b in rules maps to this


def _rx(src):
    return re.compile(_L + "(?:" + src.replace(r"\b", _R) + ")", re.IGNORECASE)


RULES = [
    ("goodnight", _rx(r"на добраніч|добраніч|на сьогодні все|good ?night|going to sleep|йду спати|я спати")),
    ("greeting", _rx(r"привіт|вітаю|доброго ранку|добрий день|добрий вечір|хай\b|hello|hi\b|hey\b|good morning")),
    ("thanks", _rx(r"дякую|дяк[ау]ю|дякс|красно дякую|thanks|thank you|thx|супер|клас(но|ний|на)|чудово|відмінно|молодець|розумниця|ідеально|perfect|great job|nice")),
    ("affection", _rx(r"люблю тебе|обожнюю|скучив|сумував за тобою|ти гарна|ти красива|ти прекрасна|ти чарівна|ти неймовірна|мила|кохана|сонечко|цьом|обійм|i love you|you.re (beautiful|gorgeous|amazing)")),
    ("flirt", _rx(r"фліртуєш|підморгни|поцілуй|спокуси|сексуальн|спокусли|гаряч[аі]|кокетуєш|wink at me|kiss me|flirt")),
    ("frustration", _rx(r"не працює|знову не|знов не|не виходить|зламал[оа]с|помилка|помилку|баг\b|чорт|блін|капець|жах\b|набридло|дістало|не розумію чому|error|failed|broken|wtf|damn")),
    ("suggestion", _rx(r"давай(те)?\b|а що якщо|що як(що)? б|пропоную|може (спробуємо|зробимо|варто)|я думаю[, ]+(що )?(варто|можна)|ідея\b|ідею|let.s\b|what if|how about|i suggest|maybe we")),
    ("question", _rx(r"(що|як|чому|навіщо|де|коли|куди|звідки|скільки|який|яка|яке|які|хто|чи|а чи|чим|якого|what|how|why|where|when|which|who|can you|could you|should we)\b")),
]
_QUESTION_RE = RULES[-1][1]
_ORDER = ["goodnight", "flirt", "affection", "frustration", "thanks", "greeting", "suggestion", "question"]


def is_late(hour):
    return hour >= 23 or hour < 5


def classify(text, hour=None):
    t = str(text or "").strip()
    if hour is None:
        hour = datetime.now().hour
    tags = []
    if not t:
        return {"kind": "empty", "tags": tags, "hour": hour, "late": is_late(hour)}

    for kind, rx in RULES:
        if kind == "question":
            continue  # handled below: needs a sentence-shape check
        if rx.search(t):
            tags.append(kind)
    first = t.split("\n")[0]
    asks = bool(re.search(r"\?\s*$", t)) or "?" in first or (bool(_QUESTION_RE.search(first[:24])) and len(first) < 220)
    if asks:
        tags.append("question")

    # Priority: emotional kinds beat shape-based ones; a "?" inside a thank-you stays a thank-you.
    kind = next((k for k in _ORDER if k in tags), None)
    if not kind:
        kind = "longtask" if len(t) > 400 else "short" if len(t) < 40 else "command"
    return {"kind": kind, "tags": tags, "hour": hour, "late": is_late(hour), "length": len(t)}


# kind -> ordered reaction candidates. `flirt` entries are dropped when flirt mode is off; `p` is a probability.
REACTIONS = {
    "greeting": [{"r": "wave"}, {"r": "wink", "flirt": True, "p": 0.2}],
    "thanks": [{"r": "blush", "p": 0.3}, {"r": "tender", "p": 0.3}, {"r": "wink", "flirt": True, "p": 0.3}, {"r": "proud"}, {"r": "nod"}],
    "affection": [{"r": "blush"}, {"r": "blowkiss", "flirt": True, "p": 0.5}, {"r": "tender"}],
    "flirt": [{"r": "blowkiss", "flirt": True}, {"r": "wink", "flirt": True}, {"r": "tease"}, {"r": "blush"}],
    "frustration": [{"r": "worry"}, {"r": "tender", "p": 0.4}, {"r": "nod"}],
    "suggestion": [{"r": "excited", "p": 0.5}, {"r": "nod"}, {"r": "think"}],
    "question": [{"r": "think"}, {"r": "nod", "p": 0.2}],
    "goodnight": [{"r": "tender"}, {"r": "yawn"}, {"r": "wave"}],
    "command": [{"r": "nod"}],
    "longtask": [{"r": "think"}, {"r": "nod"}],
    "short": [],
    "empty": [],
}

MOOD_OF_KIND = {
    "greeting": ("happy", 600),
    "thanks": ("happy", 900),
    "affection": ("tender", 1200),
    "flirt": ("flirty", 1200),
    "frustration": ("worried", 600),
    "suggestion": ("playful", 600),
    "question": ("curious", 300),
    "goodnight": ("tired", 1800),
}


def pick_reaction(kind, flirt=True, rand=random.random):
    """First reaction that passes its probability roll and the flirt gate."""
    for c in REACTIONS.get(kind, []):
        if c.get("flirt") and not flirt:
            continue
        if "p" in c and rand() > c["p"]:
            continue
        return c["r"]
    return None
