"""Warn (not block) about words Midjourney is known to reject. Ported from SINner."""

import re
from functools import cache
from pathlib import Path

WORDS_FILE = Path(__file__).with_name("banned_words.txt")


@cache
def _patterns() -> list[tuple[str, re.Pattern]]:
    words = [w.strip().lower() for w in WORDS_FILE.read_text().splitlines() if w.strip()]
    return [(w, re.compile(rf"(?i)(?<![\w]){re.escape(w)}(?![\w])")) for w in words]


def find_banned(text: str) -> list[str]:
    return [word for word, pattern in _patterns() if pattern.search(text or "")]
