"""Offline emotion detection from text. A simple stand-in for analysing the voice itself."""

from __future__ import annotations

import re

EMOTIONS = (
    "joy",
    "anger",
    "sadness",
    "calm",
    "love",
    "surprise",
    "fear",
    "confusion",
    "curiosity",
)

_LEXICON: dict[str, tuple[str, ...]] = {
    "joy": (
        "happy",
        "glad",
        "great",
        "awesome",
        "amazing",
        "yay",
        "excited",
        "wonderful",
        "fantastic",
        "celebrate",
        "celebrating",
        "fun",
        "haha",
        "hooray",
        "thrilled",
        "😊",
        "😄",
        "🎉",
    ),
    "sadness": (
        "sad",
        "unhappy",
        "cry",
        "crying",
        "lonely",
        "depressed",
        "hurt",
        "heartbroken",
        "miserable",
        "grief",
        "upset",
        "😢",
        "😞",
        "💔",
    ),
    "anger": (
        "angry",
        "mad",
        "hate",
        "annoyed",
        "furious",
        "irritated",
        "rage",
        "worst",
        "stupid",
        "pissed",
        "frustrated",
        "😡",
        "🤬",
    ),
    "fear": (
        "scared",
        "afraid",
        "fear",
        "worried",
        "nervous",
        "anxious",
        "panic",
        "terrified",
        "danger",
        "frightened",
        "😨",
        "😱",
    ),
    "calm": (
        "calm",
        "relaxed",
        "relax",
        "peaceful",
        "peace",
        "chill",
        "quiet",
        "soothing",
        "serene",
        "breathe",
        "😌",
    ),
    "love": (
        "love",
        "loved",
        "adore",
        "thank you",
        "thanks",
        "sweet",
        "darling",
        "care",
        "grateful",
        "❤",
        "😍",
        "🥰",
    ),
    "surprise": (
        "wow",
        "whoa",
        "omg",
        "suddenly",
        "unexpected",
        "shocked",
        "shock",
        "unbelievable",
        "no way",
        "😮",
        "😲",
    ),
    "confusion": (
        "confused",
        "confusing",
        "huh",
        "lost",
        "unclear",
        "puzzled",
        "don't understand",
        "what do you mean",
        "😕",
    ),
    "curiosity": (
        "curious",
        "wonder",
        "how does",
        "why does",
        "how do",
        "what if",
        "tell me about",
        "explain",
        "interesting",
        "fascinating",
        "🤔",
    ),
}


def _contains(text: str, word: str) -> bool:
    if re.search(r"[a-z]", word):
        pattern = r"\b" + re.escape(word).replace("'", "'?") + r"\b"
        return re.search(pattern, text) is not None
    return word in text


def detect_emotion(text: str) -> tuple[str | None, int]:
    """Return (emotion, confidence percent), or (None, 0) when no emotion is found."""
    lowered = text.lower()
    best: str | None = None
    best_hits = 0
    for emotion, words in _LEXICON.items():
        hits = sum(1 for word in words if _contains(lowered, word))
        if hits > best_hits:
            best, best_hits = emotion, hits
    if best is None:
        return None, 0
    return best, min(97, 52 + best_hits * 18)
