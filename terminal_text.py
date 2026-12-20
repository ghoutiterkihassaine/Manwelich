"""Make Arabic readable in terminals that cannot join or reorder Arabic letters.

The VS Code terminal and the Windows console draw text left to right and never join
Arabic letters, so a correct Arabic sentence shows up as separate, reversed letters.
This module fixes only what is PRINTED on screen:

  1. arabic_reshaper picks the right letter shape (start / middle / end of word)
  2. python-bidi reorders the characters so a left-to-right screen shows them correctly
  3. long lines are wrapped BEFORE reordering, so the lines still read top to bottom

The original text is never changed: JSON files, the web app and demo_answers.json
keep the real Arabic. Only terminal output goes through this. Do not copy Arabic from
the terminal into other files; copy it from the saved JSON instead.

Turn it off with the environment variable MANWELICH_ARABIC_FIX=0.
"""
import os
import re
import shutil
import textwrap

import arabic_reshaper

# Needs python-bidi 0.4.2 (pinned in pyproject.toml): newer versions do not mirror brackets,
# so "(text)" would show up backwards inside Arabic sentences.
from bidi.algorithm import get_display

ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")


def _enabled() -> bool:
    return os.environ.get("MANWELICH_ARABIC_FIX", "1").strip().lower() not in {"0", "false", "no"}


def _terminal_width() -> int:
    return max(shutil.get_terminal_size((100, 24)).columns - 3, 30)  # small safety margin


def _starts_with_arabic(text: str) -> bool:
    first_letter = next((char for char in text if char.isalpha()), "")
    return bool(first_letter and ARABIC_RE.match(first_letter))


def fix_arabic(text: str, width: int | None = None, align_right: bool = True) -> str:
    """Return text ready to be printed in a terminal. Lines without Arabic are untouched."""
    if not text or not ARABIC_RE.search(text):
        return text

    width = width or _terminal_width()
    result: list[str] = []
    for line in text.split("\n"):
        if not ARABIC_RE.search(line):
            result.append(line)
            continue
        # Wrap first (on the logical text), then reorder each piece on its own.
        pieces = textwrap.wrap(line, width=width, replace_whitespace=False) or [line]
        for piece in pieces:
            shown = get_display(arabic_reshaper.reshape(piece))
            if align_right and _starts_with_arabic(piece.strip()):
                shown = shown.rjust(width)  # Arabic reads from the right edge
            result.append(shown)
    return "\n".join(result)


class ArabicTerminal:
    """Wrap sys.stdout: Arabic is fixed on a real terminal, passed through untouched otherwise.

    print() sends its pieces separately (text, then the newline), so complete lines are
    collected first. Each full line is fixed as a whole, which keeps wrapping and
    right-alignment correct.
    """

    def __init__(self, stream) -> None:
        self._stream = stream
        self._buffer = ""
        self._active = _enabled() and stream.isatty()  # never alter files or pipes

    def write(self, text: str) -> int:
        if not self._active:
            self._stream.write(text)
            return len(text)
        self._buffer += text
        if "\n" in self._buffer:
            complete, self._buffer = self._buffer.rsplit("\n", 1)
            self._stream.write(fix_arabic(complete) + "\n")
        return len(text)

    def flush(self) -> None:
        if self._active and self._buffer:  # a line still being written (print(..., end=""))
            self._stream.write(fix_arabic(self._buffer, align_right=False))
            self._buffer = ""
        self._stream.flush()

    def __getattr__(self, name):  # isatty, fileno, encoding, reconfigure...
        return getattr(self._stream, name)


def terminal_prompt(text: str) -> str:
    """Use for input() prompts, because Python writes those without going through sys.stdout."""
    return fix_arabic(text, align_right=False) if _enabled() else text
