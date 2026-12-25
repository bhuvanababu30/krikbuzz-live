import pytest

from app.services.word_filter import is_abusive


@pytest.mark.parametrize("text", [
    "fuck this umpire", "FUCKING hell", "fuuuuck", "f u c k off", "f.u.c.k",
    "f_u_c_k", "f**k you", "f*** off", "sh!t bowling", "$hit", "a$$hole",
    "sh1t", "b!tch", "fu\u200bck", "fúck", "ｆｕｃｋ", "fuсk",  # Cyrillic с
    "you idiot", "what an IDIOT!!", "you are such a loser", "you're trash",
    "ur pathetic", "kill yourself", "go and die", "I'll kill you", "kys",
    "chutiya umpire", "madarchod", "तू चूतिया है",
])
def test_abuse_is_blocked(text):
    assert is_abusive(text)


@pytest.mark.parametrize("text", [
    "Great shot!", "What a killer yorker", "He is out for a duck",
    "Death overs now, we will destroy them", "Terrible shot, drop him",
    "Rohit 100* off 45 balls!", "Kohli 82*", "4! 6! 4!", "455 all out",
    "Shital and Sunny from Scunthorpe", "Pakistan and Nigeria", "Niger",
    "Sunni and Shia fans together", "Dikshit to bowl", "Gandhi stadium",
    "First class assist, Hancock", "You beauty!", "You are all brilliant",
    "Is this pitch dead?", "a b c d", "வாழ்த்துக்கள் சென்னை", "शानदार छक्का",
    "🔥🔥🏏", "I will be there", "Kill the game in this over", "***",
])
def test_ordinary_talk_is_allowed(text):
    assert not is_abusive(text)
