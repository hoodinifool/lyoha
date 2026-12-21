"""Remove web addresses and search citations from text intended for speech."""
import re


ADDRESS = re.compile(
    r"(?:https?://|ftp://|www\.)[^\s]+|"
    r"(?<![\w-])(?:[\w-]+\.)+(?:[a-z]{2,63}|рф)\b(?:[:/?#][^\s]*)?",
    re.I,
)
CITATION = re.compile(r"\ue200[^\ue201]*?(?:\ue201|$)")
TOKEN = re.compile(r"\S+")


def clean_token(match):
    word = CITATION.sub("", match[0])
    # Keep a Markdown link's readable label. Its target may contain parentheses.
    word = re.sub(r"\]\([^\s]*", "", word)
    word = ADDRESS.sub("", word).strip("[]")
    return word if re.search(r"\w", word) or word == match[0] else ""


def without_links(text):
    return TOKEN.sub(clean_token, text)
