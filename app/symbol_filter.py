"""Markdown syntax normalization and delimited literal symbol/pattern filtering.

Never interprets user entries as regex and never modifies editor source text.
"""
from __future__ import annotations

import re

SYMBOL_SEPARATOR = "、"
LEGACY_DEFAULT_IGNORED_SYMBOLS = "*#_~=`>|"
_PREV_DEFAULT_IGNORED_SYMBOLS = (
    "*、#、_、~、=、`、>、<、|、[、]、{、}、\\、^、"
    "---、***、___、===、```、~~~、<!--、-->、:::、[ ]、[x]、[X]、->、=>、$$"
)
# Built-in high-frequency non-spoken symbols (arrows, bullets, checkmarks, decorators, box-drawing lines).
BUILTIN_COMMON_SYMBOLS = (
    "→、←、↑、↓、↔、⇒、➜、➤、▸、►、"
    "•、·、◆、◇、●、○、■、□、▪、▫、"
    "★、☆、✦、✓、✔、✗、✘、☐、☑、☒、"
    "※、§、¶、†、‡、─、━、═、│、┃"
)
BUILTIN_COMMON_SYMBOLS_LIST = tuple(s.strip() for s in BUILTIN_COMMON_SYMBOLS.split(SYMBOL_SEPARATOR) if s.strip())
DEFAULT_IGNORED_SYMBOLS = ""
OLD_DEFAULT_IGNORED_SYMBOLS = (
    LEGACY_DEFAULT_IGNORED_SYMBOLS,
    _PREV_DEFAULT_IGNORED_SYMBOLS,
    BUILTIN_COMMON_SYMBOLS,
)

_MARKDOWN_INLINE_TOKENS = (
    "```", "~~~", "<!--", "-->", ":::", "---", "***", "___", "===",
    "[ ]", "[x]", "[X]", "->", "=>", "$$",
    "*", "#", "_", "~", "=", "`", ">", "<", "|", "[", "]", "{", "}", "\\", "^",
)
_MARKDOWN_INLINE_RE = re.compile(
    "|".join(re.escape(tok) for tok in sorted(_MARKDOWN_INLINE_TOKENS, key=len, reverse=True))
)
_BUILTIN_SYMBOLS_RE = re.compile(
    "|".join(re.escape(sym) for sym in sorted(BUILTIN_COMMON_SYMBOLS_LIST, key=len, reverse=True))
)

_HTML_COMMENT_RE = re.compile(r"<!--[\s\S]*?-->")
_FENCE_LINE_RE = re.compile(r"(?m)^[ \t]*(?:`{3,}|~{3,})[^\n]*$")
_REF_DEF_LINE_RE = re.compile(
    r"(?m)^[ \t]*\[(?!\^)[^\[\]\n]+\]:[ \t]*(?:<[^\n>]+>|https?://\S+|\S+)(?:[ \t]+[\"'(][^\n\"')]*[\"')])?[ \t]*$"
)
_HR_OR_SETEXT_LINE_RE = re.compile(
    r"(?m)^[ \t]*(?:(?:-[ \t]*){3,}|(?:\*[ \t]*){3,}|(?:_[ \t]*){3,}|(?:=[ \t]*){3,})$"
)
_TABLE_SEP_LINE_RE = re.compile(
    r"(?m)^[ \t]*\|?(?:[ \t]*:?-{2,}:?[ \t]*\|)+[ \t]*:?-{2,}:?[ \t]*\|?[ \t]*$"
)
_TABLE_SINGLE_SEP_LINE_RE = re.compile(r"(?m)^[ \t]*\|[ \t]*:?-{2,}:?[ \t]*\|[ \t]*$")
_HTML_TAG_RE = re.compile(r"</?[A-Za-z][A-Za-z0-9-]*(?:\s+[^<>]*)?\s*/?>")
_AUTOLINK_URL_RE = re.compile(r"<(?:https?|ftp)://[^>\s]+>", re.IGNORECASE)
_AUTOLINK_MAILTO_RE = re.compile(r"<mailto:[^>\s]+>", re.IGNORECASE)
_AUTOLINK_EMAIL_RE = re.compile(r"<[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+>")
_WIKI_EMBED_ALIAS_RE = re.compile(r"!\[\[[^\[\]|]+\|([^\[\]]+)\]\]")
_WIKI_EMBED_RE = re.compile(r"!\[\[[^\[\]]+\]\]")
_WIKI_LINK_ALIAS_RE = re.compile(r"\[\[[^\[\]|]+\|([^\[\]]+)\]\]")
_WIKI_LINK_RE = re.compile(r"\[\[([^\[\]]+)\]\]")
_IMAGE_RE = re.compile(r"!\[([^\[\]]*)\]\([^)\n]*\)")
_INLINE_LINK_RE = re.compile(r"\[([^\[\]]+)\]\([^)\n]*\)")
_REF_LINK_RE = re.compile(r"\[([^\[\]]+)\]\[[^\[\]\n]*\]")
_FOOTNOTE_DEF_PREFIX_RE = re.compile(r"(?m)^[ \t]*\[\^[^\[\]\s]+\]:[ \t]*")
_FOOTNOTE_REF_RE = re.compile(r"\[\^[^\[\]\s]+\]")
_CALLOUT_PREFIX_RE = re.compile(r"(?m)^[ \t]*(?:>[ \t]*)+(\[![A-Za-z0-9_-]+\][+-]?[ \t]*)")
_BLOCKQUOTE_PREFIX_RE = re.compile(r"(?m)^[ \t]*(?:>[ \t]*)+")
_HEADING_PREFIX_RE = re.compile(r"(?m)^[ \t]*#{1,6}[ \t]+")
_HEADING_SUFFIX_RE = re.compile(r"(?m)[ \t]+#+[ \t]*$")
_TASK_LIST_PREFIX_RE = re.compile(r"(?m)^[ \t]*[-*+][ \t]+\[[ xX]\][ \t]+")
_UNORDERED_LIST_PREFIX_RE = re.compile(r"(?m)^[ \t]*[-*+][ \t]+")
_MD_ESCAPE_RE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|>~<])")
_INLINE_SPACES_RE = re.compile(r"[ \t]{2,}")
_BLANK_LINES_RE = re.compile(r"\n{3,}")


def parse_ignored_symbols(symbols: str) -> tuple[bool, list[str]]:
    """Parse configured ignored symbols.

    Returns (is_token_mode, entries):
    - When SYMBOL_SEPARATOR ('、') is present, splits on '、' and newlines.
      Each trimmed non-empty entry is matched literally (single or multi-char).
    - Otherwise preserves legacy single-character mode for backward compatibility.
    """
    if not symbols:
        return False, []
    if SYMBOL_SEPARATOR in symbols:
        seen: set[str] = set()
        tokens: list[str] = []
        for line in symbols.splitlines():
            for raw in line.split(SYMBOL_SEPARATOR):
                token = raw.strip()
                if token and token not in seen:
                    seen.add(token)
                    tokens.append(token)
        return True, tokens
    seen_chars: set[str] = set()
    chars: list[str] = []
    for char in symbols:
        if not char.isspace() and char not in seen_chars:
            seen_chars.add(char)
            chars.append(char)
    return False, chars


def _strip_markdown_syntax(text: str) -> str:
    """Normalize Markdown structures that commonly cause TTS hallucinations."""
    text = _HTML_COMMENT_RE.sub("", text)
    text = _FENCE_LINE_RE.sub("", text)
    text = _REF_DEF_LINE_RE.sub("", text)
    text = _HR_OR_SETEXT_LINE_RE.sub("", text)
    text = _TABLE_SEP_LINE_RE.sub("", text)
    text = _TABLE_SINGLE_SEP_LINE_RE.sub("", text)
    text = _AUTOLINK_URL_RE.sub("", text)
    text = _AUTOLINK_MAILTO_RE.sub("", text)
    text = _AUTOLINK_EMAIL_RE.sub("", text)
    text = _HTML_TAG_RE.sub("", text)
    text = _WIKI_EMBED_ALIAS_RE.sub(r"\1", text)
    text = _WIKI_EMBED_RE.sub("", text)
    text = _WIKI_LINK_ALIAS_RE.sub(r"\1", text)
    text = _WIKI_LINK_RE.sub(r"\1", text)
    text = _IMAGE_RE.sub(r"\1", text)
    text = _INLINE_LINK_RE.sub(r"\1", text)
    text = _REF_LINK_RE.sub(r"\1", text)
    text = _FOOTNOTE_DEF_PREFIX_RE.sub("", text)
    text = _FOOTNOTE_REF_RE.sub("", text)
    text = _CALLOUT_PREFIX_RE.sub("", text)
    text = _BLOCKQUOTE_PREFIX_RE.sub("", text)
    text = _HEADING_PREFIX_RE.sub("", text)
    text = _HEADING_SUFFIX_RE.sub("", text)
    text = _TASK_LIST_PREFIX_RE.sub("", text)
    text = _UNORDERED_LIST_PREFIX_RE.sub("", text)
    text = text.replace("$$", "")
    text = _MD_ESCAPE_RE.sub(r"\1", text)
    text = _MARKDOWN_INLINE_RE.sub("", text)
    return text


def _normalize_whitespace(text: str) -> str:
    lines = [_INLINE_SPACES_RE.sub(" ", line).strip(" \t") for line in text.split("\n")]
    return _BLANK_LINES_RE.sub("\n\n", "\n".join(lines)).strip()


def filter_symbols(text, enabled=False, symbols="", markdown_enabled=False, builtin_enabled=False):
    if not text:
        return text
    if not markdown_enabled and not builtin_enabled and (not enabled or not symbols):
        return text
    cleaned = text
    token_mode = False
    if markdown_enabled:
        cleaned = _strip_markdown_syntax(cleaned)
    if builtin_enabled:
        cleaned = _BUILTIN_SYMBOLS_RE.sub("", cleaned)
    if enabled and symbols:
        token_mode, entries = parse_ignored_symbols(symbols)
        if entries:
            if not token_mode:
                excluded = {ord(char): None for char in entries}
                cleaned = cleaned.translate(excluded)
            else:
                pattern = re.compile(
                    "|".join(re.escape(entry) for entry in sorted(entries, key=len, reverse=True))
                )
                cleaned = pattern.sub("", cleaned)
    if markdown_enabled or builtin_enabled or token_mode:
        cleaned = _normalize_whitespace(cleaned)
    return cleaned
