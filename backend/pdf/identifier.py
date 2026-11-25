"""Select a display heading from first-page geometry, without inferring identity."""

from dataclasses import dataclass, field
from math import hypot, isfinite
import re
from statistics import median
import unicodedata

from pypdf import mult


def normalize_identifier(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("\ufeff", "").replace("\u200b", "")
    return " ".join(text.split())


_URL = re.compile(r"(?:[a-z][a-z0-9+.-]*://|www\.|(?:[\w-]+\.)+[a-z]{2,}(?=[/\s:]|$))", re.I)


@dataclass
class _Fragment:
    text: str
    x: float
    y: float
    size: float


@dataclass
class _Line:
    fragments: list[_Fragment] = field(default_factory=list)

    @property
    def size(self) -> float:
        # A large drop cap or logo must not make an otherwise small line win.
        return min(fragment.size for fragment in self.fragments)

    @property
    def text(self) -> str:
        fragments = sorted(self.fragments, key=lambda fragment: fragment.x)
        text = fragments[0].text
        for previous, current in zip(fragments, fragments[1:]):
            # Preserve supplied spaces; otherwise use a conservative half-em
            # width estimate to distinguish adjacent glyphs from separate words.
            gap = current.x - (previous.x + len(previous.text) * previous.size * 0.5)
            if not text[-1:].isspace() and not current.text[:1].isspace() and gap > current.size * 0.25:
                text += " "
            text += current.text
        return normalize_identifier(text)


class HeadingCollector:
    """Collect font/position data during the existing first-page text read.

    Unsupported rotations or incomplete header geometry/font information cause
    filename fallback. Visitor fragments with multiple lines have insufficient
    geometry to safely reconstruct a heading and also cause fallback.
    """

    def __init__(self, page):
        self.left, self.bottom, self.right, self.top = map(float, page.cropbox)
        self.header_bottom = self.bottom + (self.top - self.bottom) * 0.75
        self.unreliable = bool(page.rotation) or self.top <= self.bottom or self.right <= self.left
        self.fragments: list[_Fragment] = []
        self.body_sizes: list[float] = []

    def visit(self, text, cm, tm, font, font_size) -> None:
        if self.unreliable or not text.strip():
            return
        try:
            matrix = mult(tm, cm)
            x, y = float(matrix[4]), float(matrix[5])
            size = float(font_size) * hypot(matrix[2], matrix[3])
            if not all(isfinite(value) for value in (*matrix, size)):
                self.unreliable = True
                return
        except (TypeError, ValueError, IndexError):
            self.unreliable = True
            return

        if not (self.left <= x <= self.right and self.bottom <= y <= self.top):
            return
        if y < self.header_bottom:
            if font and size > 0:
                self.body_sizes.append(size)
            return
        if (
            not font or size <= 0
            or matrix[0] <= 0 or matrix[3] <= 0
            or abs(matrix[1]) > 0.01 or abs(matrix[2]) > 0.01
        ):
            self.unreliable = True
            return
        lines = [line for line in text.splitlines() if line.strip()]
        if len(lines) != 1:
            self.unreliable = True
            return
        # PDFs may draw identical text twice for a bold or shadow effect. Keep
        # the first drawing only when text, origin, and size nearly coincide.
        # Cap tolerance at one point and 5% of font size so adjacent repeated
        # glyphs and words are preserved, including at very small font sizes.
        for fragment in self.fragments:
            tolerance = min(1.0, min(fragment.size, size) * 0.05)
            if (
                fragment.text == lines[0]
                and abs(fragment.x - x) <= tolerance
                and abs(fragment.y - y) <= tolerance
                and abs(fragment.size - size) <= tolerance
            ):
                return
        self.fragments.append(_Fragment(lines[0], x, y, size))

    def choose(self, filename: str) -> str:
        fallback = normalize_identifier(filename) or "Document"
        if self.unreliable or not self.fragments:
            return fallback

        lines: list[_Line] = []
        for fragment in sorted(self.fragments, key=lambda item: (-item.y, item.x)):
            for line in lines:
                first = line.fragments[0]
                right = max(item.x + len(item.text) * item.size * 0.5 for item in line.fragments)
                if (
                    abs(first.y - fragment.y) <= max(2, min(first.size, fragment.size) * 0.15)
                    and fragment.x - right <= fragment.size * 3
                ):
                    line.fragments.append(fragment)
                    break
            else:
                lines.append(_Line([fragment]))

        candidates: dict[str, float] = {}
        for line in lines:
            text = line.text
            if (
                not text or len(text) > 120 or len(text.split()) > 12
                or "@" in text or _URL.search(text)
                or not any(character.isalpha() for character in text)
            ):
                continue
            candidates[text] = max(candidates.get(text, 0), line.size)
        ranked = sorted(candidates.items(), key=lambda item: item[1], reverse=True)
        if not ranked:
            return fallback
        heading, size = ranked[0]
        comparison_sizes = [item[1] for item in ranked[1:]]
        if self.body_sizes:
            comparison_sizes.append(median(self.body_sizes))
        # Require 25% prominence over both competing headings and typical body
        # text. With no comparison text, require an absolute 16-point heading.
        if comparison_sizes:
            return heading if size >= max(comparison_sizes) * 1.25 else fallback
        return heading if size >= 16 else fallback
