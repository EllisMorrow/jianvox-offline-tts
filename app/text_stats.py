"""Accurate mixed CJK/English text statistics for the editor counter and hover tooltip."""
from __future__ import annotations

from dataclasses import dataclass
import re

_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf\uf900-\ufaff]")
_EN_WORD_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)*")
_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
_NON_SPACE_RE = re.compile(r"\S")


@dataclass(frozen=True)
class TextStats:
    total_words: int
    cjk_chars: int
    en_words: int
    numbers: int
    punctuation: int
    non_space_chars: int
    raw_chars: int
    paragraphs: int


def count_text_stats(text: str) -> TextStats:
    """Count Chinese characters, English words, numbers, punctuation, and character totals.

    - total_words = cjk_chars + en_words + numbers (matches Word/WPS mixed-language convention).
    - raw_chars excludes Tk's synthetic trailing newline when callers pass 'end-1c'.
    """
    if not text:
        return TextStats(0, 0, 0, 0, 0, 0, 0, 0)
    raw_chars = len(text)
    non_space_chars = len(_NON_SPACE_RE.findall(text))
    cjk_chars = len(_CJK_RE.findall(text))
    en_matches = _EN_WORD_RE.findall(text)
    en_words = len(en_matches)
    en_chars = sum(len(w) for w in en_matches)
    num_matches = _NUMBER_RE.findall(text)
    numbers = len(num_matches)
    num_chars = sum(len(n) for n in num_matches)
    punctuation = max(0, non_space_chars - cjk_chars - en_chars - num_chars)
    paragraphs = sum(1 for line in text.splitlines() if line.strip())
    total_words = cjk_chars + en_words + numbers
    return TextStats(
        total_words=total_words,
        cjk_chars=cjk_chars,
        en_words=en_words,
        numbers=numbers,
        punctuation=punctuation,
        non_space_chars=non_space_chars,
        raw_chars=raw_chars,
        paragraphs=paragraphs,
    )


def format_text_stats_tooltip(stats: TextStats) -> str:
    return (
        f"字词统计（汉字 + 英文词 + 数字）：{stats.total_words}\n"
        f"中文字数：{stats.cjk_chars} 字\n"
        f"英文单词：{stats.en_words} 词\n"
        f"数字组数：{stats.numbers} 组\n"
        f"标点与符号：{stats.punctuation} 个\n"
        f"字符数（不含空白）：{stats.non_space_chars}\n"
        f"字符数（含空白）：{stats.raw_chars}\n"
        f"非空行数 / 段落：{stats.paragraphs} 行"
    )
