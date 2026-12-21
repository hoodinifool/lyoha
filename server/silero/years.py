"""Разворачивает записанные цифрами годы перед синтезом русской речи."""
import re

from num2words import num2words


YEAR = re.compile(
    r"(?<![\w/.,-])(?P<number>[1-9][0-9]{3})"
    r"(?:[-‑](?P<ending>го|му|ом|ем|ым|им|ый|ий|ой|й|м))?"
    r"(?:\s+(?P<noun>годом|году|года|годе|год|г\.))?(?!\w)",
    re.IGNORECASE,
)
NOUN_CASE = {"год": "n", "года": "g", "году": "p", "годом": "i", "годе": "p"}
ENDING_CASE = dict.fromkeys(("ый", "ий", "ой", "й"), "n") | {
    "го": "g", "му": "d", "ом": "p", "ем": "p", "ым": "i", "им": "i", "м": "p",
}
PREPOSITION = re.compile(r"\b(в|во|к|ко|до|после|из|с|от|на|за|перед)\s+$", re.I)
PREP_CASE = {"в": "p", "во": "p", "к": "d", "ко": "d", "до": "g", "после": "g",
             "из": "g", "с": "g", "от": "g", "перед": "i", "на": "n", "за": "n"}
FULL_NOUN = {"n": "год", "g": "года", "p": "году", "d": "году", "i": "годом"}


def spoken_years(text):
    def expand(match):
        noun = (match["noun"] or "").lower()
        ending = (match["ending"] or "").lower()
        before, after = text[:match.start()], text[match.end():]
        prep_match = PREPOSITION.search(before)
        prep = prep_match[1].lower() if prep_match else ""
        if noun in NOUN_CASE:
            case = "d" if noun == "году" and prep in ("к", "ко") else NOUN_CASE[noun]
        elif ending:
            case = ENDING_CASE[ending]
        elif noun or ((prep or not before.strip()) and re.fullmatch(r"[.!?…\s]*", after)):
            case = PREP_CASE.get(prep, "n")
        else:
            return match[0]
        words = num2words(int(match["number"]), lang="ru", to="ordinal", case=case)
        if noun == "г.":
            return words + " " + FULL_NOUN[case] + ("." if not after.strip() else "")
        return words + (" " + noun if noun else "")

    return YEAR.sub(expand, text)
