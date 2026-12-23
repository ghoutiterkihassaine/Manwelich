"""Cut long pages into pieces for the model, and merge the pieces' results back together."""
import re

from schema import Procedure, RequiredDocument


def split_text(text: str, max_chars: int = 6000) -> list[str]:
    """Split text into pieces of at most max_chars, cutting only at line breaks.

    A line is cut in the middle only if it is longer than max_chars by itself.
    """
    chunks: list[str] = []
    current: list[str] = []
    size = 0
    for line in text.split("\n"):
        while len(line) > max_chars:  # one enormous line: cut it
            if current:
                chunks.append("\n".join(current))
                current, size = [], 0
            chunks.append(line[:max_chars])
            line = line[max_chars:]
        added = len(line) + 1  # +1 for the line break
        if current and size + added > max_chars:
            chunks.append("\n".join(current))
            current, size = [], 0
        current.append(line)
        size += added
    if current:
        chunks.append("\n".join(current))
    return chunks or [""]


def _key(text: str) -> str:
    """Same text with different spacing or capital letters counts as the same item."""
    return re.sub(r"\s+", " ", text).strip().casefold()


# If two parts of a page give different values for these, a human should look.
_CONFLICT_FIELDS = ("fees", "processing_time", "who_must_be_present", "online_link")
_FIRST_VALUE_FIELDS = ("title", "administration") + _CONFLICT_FIELDS


def merge_procedures(parts: list[Procedure]) -> tuple[Procedure, list[str]]:
    """Combine the results of several chunks into one Procedure. Returns (procedure, warnings)."""
    warnings: list[str] = []
    merged = Procedure()

    for field in _FIRST_VALUE_FIELDS:
        values: list[str] = []
        for part in parts:
            value = getattr(part, field)
            if value and value.strip() and value not in values:
                values.append(value)
        if values:
            setattr(merged, field, values[0])  # keep the first value found
            if field in _CONFLICT_FIELDS and len(values) > 1:
                warnings.append(f"Different parts of the page give different '{field}': {' | '.join(values)}")

    online_values = [part.available_online for part in parts if part.available_online is not None]
    if online_values:
        merged.available_online = any(online_values)

    documents: dict[str, RequiredDocument] = {}
    for part in parts:
        for doc in part.required_documents:
            key = _key(doc.name)
            if not key:
                continue
            if key not in documents:
                documents[key] = doc.model_copy()
                continue
            kept = documents[key]  # same document seen twice: fill in what is missing
            for field in ("original_or_copy", "copies", "notes", "source_quote"):
                if getattr(kept, field) in (None, "") and getattr(doc, field) not in (None, ""):
                    setattr(kept, field, getattr(doc, field))
    merged.required_documents = list(documents.values())

    for field in ("steps", "special_cases"):
        seen: set[str] = set()
        items: list[str] = []
        for part in parts:
            for item in getattr(part, field):
                if _key(item) and _key(item) not in seen:
                    seen.add(_key(item))
                    items.append(item)
        setattr(merged, field, items)

    return merged, warnings
