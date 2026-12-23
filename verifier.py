"""Check an extracted Procedure against the page text it came from.

A small model sometimes invents things. Every check here looks for something the model
wrote that cannot be found in the page. A warning does not delete anything: it tells the
human reviewer where to look first.
"""
import re

from schema import Procedure

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")  # Arabic digits -> 0-9
_ARABIC_MARKS = re.compile(r"[\u064B-\u0652\u0640]")  # diacritics and the stretching mark


def _normalize(text: str) -> str:
    text = _ARABIC_MARKS.sub("", text.translate(_DIGITS))
    return re.sub(r"\s+", " ", text).strip().casefold()


def _numbers(text: str) -> set[str]:
    """All numbers in a text, with thousands separators removed (6 000 / 6,000 / 6.000 -> 6000)."""
    text = text.translate(_DIGITS)
    text = re.sub(r"(?<=\d)[\s\u00a0\u202f,'.](?=\d{3}(?!\d))", "", text)
    return set(re.findall(r"\d+", text))


def verify_procedure(procedure: Procedure, page_text: str) -> list[str]:
    """Return a list of warnings (an empty list means every check passed)."""
    warnings: list[str] = []
    page = _normalize(page_text)

    for doc in procedure.required_documents:
        quote = _normalize(doc.source_quote or "")
        if not quote:
            warnings.append(f"Document '{doc.name}': the model gave no source quote")
        elif quote not in page:
            warnings.append(f"Document '{doc.name}': its source quote is not in the page (possibly invented)")

    if procedure.fees:
        missing = sorted(_numbers(procedure.fees) - _numbers(page_text), key=int)
        if missing:
            warnings.append(f"Fees mention number(s) {', '.join(missing)} that are not in the page")

    if procedure.online_link and _normalize(procedure.online_link) not in page:
        warnings.append(f"online_link '{procedure.online_link}' is not written in the page text")

    if not procedure.required_documents and not procedure.steps:
        warnings.append("No documents and no steps were found: the page may not describe a procedure")

    return warnings
