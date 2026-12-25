"""A built-in filter for abusive chat. It always runs, with or without AI.

It compares whole words, so that ordinary words which happen to contain a
blocked one are left alone. It sees through common disguises: symbols and
digits for letters, stretched or spaced-out letters, and masked letters.
"""
import re
import unicodedata

# Blocked with any ending: "...ing", "...er" and so on.
BLOCKED_STEMS = (
    "fuck", "motherfuck", "bullshit", "asshole", "arsehole", "bitch",
    "bastard", "cunt", "whore", "wanker", "dickhead", "nigger", "nigga",
    "faggot", "rapist",
    # Hindi, Punjabi and Tamil, as typed in English letters
    "chutiya", "chutia", "madarchod", "behenchod", "bhenchod", "bhosdi",
    "bhosad", "thevdiya", "thevidiya",
)
# Blocked only exactly as written, because names and ordinary words begin the
# same way: Shital, Pakistan. "Sunni" is left out: it is also a Tamil insult,
# but far more often a faith. The AI check can use the context.
BLOCKED_WORDS = (
    "shit", "shits", "shitty", "slut", "sluts", "kys", "stfu", "paki",
    "pakis", "fag", "fags", "idiot", "idiots", "moron", "morons", "scumbag",
    "scumbags", "retard", "retards", "retarded", "gandu", "harami", "randi",
    "punda", "otha", "lavde",
)
BLOCKED_PHRASES = re.compile(
    r"\b(kill (yourself|urself|yourselves)|go (and )?die|hope (you|u) die"
    r"|(i will|ill|i ll|gonna) (kill|rape|murder) (you|u)"
    r"|(you|u|ur|youre)( (are|r|re|a|an|all|so|such|just|bloody|total))* "
    r"(stupid|dumb|loser|losers|trash|garbage|scum|worthless|pathetic))\b"
)
# In their own scripts, matched anywhere.
BLOCKED_NATIVE = ("मादरचोद", "चूतिया", "भोसड़ी", "बहनचोद", "रंडी")

LOOKALIKES = str.maketrans({
    "0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a",
    "$": "s", "!": "i",
    # Cyrillic letters that look like Latin ones
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "х": "x", "у": "y",
    "і": "i", "к": "k",
})


def _plain(text: str) -> str:
    """Lower case, without accents or invisible characters."""
    text = unicodedata.normalize("NFKD", text).casefold()
    return "".join(
        char for char in text
        if unicodedata.category(char) != "Cf"
        and not "\u0300" <= char <= "\u036f"
    )


def _stretchy(words) -> str:
    """Match each word with any letter held down: "fuuuck"."""
    return "|".join(
        "".join(f"{letter}+" for letter in word) for word in words
    )


_NATIVE = tuple(_plain(word) for word in BLOCKED_NATIVE)
_BLOCKED = re.compile(
    f"(?:{_stretchy(BLOCKED_STEMS)}).*|{_stretchy(BLOCKED_WORDS)}"
)


def _is_blocked_word(word: str) -> bool:
    if "*" in word:
        # Each * hides one letter: "f**k".
        pattern = re.compile(re.escape(word).replace(r"\*", "[a-z]"))
        return any(
            pattern.fullmatch(blocked)
            for blocked in BLOCKED_STEMS + BLOCKED_WORDS
        )
    return _BLOCKED.fullmatch(word) is not None


def is_abusive(text: str) -> bool:
    plain = _plain(text)
    if any(word in plain for word in _NATIVE):
        return True

    words = []
    for raw in re.findall(r"[^\W_]+(?:[@$!*]+[^\W_]*)*|[@$][^\W_]+", plain):
        # Scores such as "100*" or "4!" are not disguised words.
        if any(char.isalpha() for char in raw):
            raw = raw.rstrip("!").translate(LOOKALIKES)
        words.append(raw)

    # Join letters that were spaced out: "f u c k" and "f.u.c.k".
    joined, letters = [], ""
    for word in words + [""]:
        if len(word) == 1 and word.isalpha():
            letters += word
        else:
            joined.append(letters)
            letters = ""

    if any(_is_blocked_word(word) for word in words + joined if word):
        return True
    return bool(BLOCKED_PHRASES.search(" ".join(words)))
