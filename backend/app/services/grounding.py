"""Checks that text from the AI says nothing the stored data does not."""
import re
from typing import Iterable

# Digits inside a name, such as "T20", are not a claim about the match.
NUMBER = re.compile(r"(?<![^\W\d_])(?<![\d.])\d+(?:\.\d+)?")
# "One", "four" and "six" are left out: they are usually not counts here.
NUMBER_WORDS = {
    word: float(value) for word, value in {
        "two": 2, "three": 3, "five": 5, "seven": 7, "eight": 8, "nine": 9,
        "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
        "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
        "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30,
        "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
        "ninety": 90, "hundred": 100, "third": 3, "fourth": 4, "fifth": 5,
        "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10,
    }.items()
}
WORD = re.compile(r"[^\W\d_][\w'’]*")
# Common words that may be written in capitals anywhere.
ALWAYS_ALLOWED = {
    "i", "lbw", "four", "six", "out", "wicket", "wide", "no", "ball", "dot",
    "free", "hit", "bye", "byes", "leg", "run", "runs", "innings", "cycle",
    "match", "target", "over", "overs",
}


def numbers(text: str) -> set[float]:
    found = {float(number) for number in NUMBER.findall(text)}
    return found | {
        NUMBER_WORDS[word] for word in re.findall(r"[a-z]+", text.lower())
        if word in NUMBER_WORDS
    }


def _plain(word: str) -> str:
    return re.sub(r"['’]s?$", "", word).casefold()


def words(text: str) -> set[str]:
    return {_plain(word) for word in WORD.findall(text)}


def mentions(name: str, text: str) -> bool:
    return re.search(
        rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE) is not None


def unknown_numbers(text: str, facts: str) -> set[float]:
    return numbers(text) - numbers(facts)


def unknown_names(text: str, facts: str) -> set[str]:
    """Capitalised words that are not in the facts.

    A word that starts a sentence is capitalised anyway, so it is skipped.
    """
    known = words(facts) | ALWAYS_ALLOWED
    return {
        match.group() for match in WORD.finditer(text)
        if match.group()[0].isupper()
        and _plain(match.group()) not in known
        and re.search(r"[^\s\"'“‘(]\s*[\"'“‘(]*$", text[:match.start()])
        and not re.search(r"[.!?:]\s*[\"'“‘(]*$", text[:match.start()])
    }


def misplaced_names(
    text: str, facts: str, everyone: Iterable[str]
) -> set[str]:
    """Known players and teams that the text names but `facts` does not.

    Part of a name counts, unless it belongs to someone who is in the facts.
    """
    def named_in_part(name: str) -> bool:
        return any(
            len(word) > 2 and word[0].isupper()
            and re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text)
            and not mentions(word, facts)
            for word in name.split())

    return {
        name for name in everyone
        if not mentions(name, facts)
        and (mentions(name, text) or named_in_part(name))
    }
