import re
import unicodedata
ZERO_WIDTH_RE = re.compile(r"[\u200B-\u200F\u202A-\u202E\u2060-\u206F\uFEFF]")
TAG_RE = re.compile(r"<[^>]{1,200}>")
def strip_control_unicode(text: str) -> str:
    cleaned = ZERO_WIDTH_RE.sub("", text)
    return "".join(ch for ch in cleaned if unicodedata.category(ch)[0] != "C" or ch in "\n\t\r")
def sanitize_text(text: str, max_length: int = 100_000, strip_tags: bool = True) -> str:
    text = strip_control_unicode(text)
    if strip_tags:
        text = TAG_RE.sub(" ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text[:max_length]
