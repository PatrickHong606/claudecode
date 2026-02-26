"""
pdf_parser.py
─────────────
Coordinate-based PDF text extraction for mechanical dimension drawings.

Datasheet drawings scatter numbers around a figure (not in a table).
We need (text, x, y) so the downstream extractor can group them spatially.
"""

from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
import pdfplumber


@dataclass(frozen=True)
class Word:
    text: str
    x0: float   # left edge  (pts, from left of page)
    y0: float   # top edge   (pts, from top of page)
    x1: float   # right edge
    y1: float   # bottom edge
    page: int   # 0-based

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2

    def __str__(self) -> str:
        return f"Word({self.text!r} @({self.cx:.1f},{self.cy:.1f}))"


def extract_words(pdf_path: str | Path, page: int = 0) -> list[Word]:
    """
    Return every word-token with its bounding box from the given page.

    pdfplumber 'extract_words' splits on whitespace and gives x/y per token.
    We use tight tolerances so stacked numbers stay separate items.
    """
    words: list[Word] = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        pg = pdf.pages[page]
        raw = pg.extract_words(
            x_tolerance=2,       # tight: don't merge adjacent numbers
            y_tolerance=2,
            keep_blank_chars=False,
            use_text_flow=False,  # preserve physical layout, not reading order
        )
        for w in raw:
            words.append(Word(
                text=w["text"],
                x0=float(w["x0"]),
                y0=float(w["top"]),
                x1=float(w["x1"]),
                y1=float(w["bottom"]),
                page=page,
            ))
    return words


def find_dimension_page(pdf_path: str | Path) -> int:
    """
    Scan all pages and return 0-based index of the page most likely to
    contain mechanical outline/dimension drawing.

    Heuristic: page with most numeric tokens + dimension keywords.
    Falls back to page 0 if nothing found.
    """
    keywords = {"OUTLINE", "DIMENSION", "MECHANICAL", "PACKAGE", "DRAWING"}

    import re
    num_re = re.compile(r"^\d+\.?\d*$")

    best_page = 0
    best_score = -1

    with pdfplumber.open(str(pdf_path)) as pdf:
        for i, pg in enumerate(pdf.pages):
            text = (pg.extract_text() or "").upper()
            # Keyword hit
            kw_score = sum(1 for k in keywords if k in text)
            # Number density
            words = pg.extract_words(x_tolerance=2, y_tolerance=2,
                                     keep_blank_chars=False)
            num_count = sum(1 for w in words if num_re.match(w["text"]))
            score = kw_score * 10 + num_count
            if score > best_score:
                best_score = score
                best_page = i

    return best_page


def get_page_count(pdf_path: str | Path) -> int:
    with pdfplumber.open(str(pdf_path)) as pdf:
        return len(pdf.pages)
