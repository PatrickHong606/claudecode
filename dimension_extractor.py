"""
dimension_extractor.py
──────────────────────
Spatial clustering to extract QFP dimensions from scattered drawing text.

Mechanical drawings use stacked numbers like:
      0.35          ← max
      0.30          ← nom    ← all at nearly the same X, different Y
      0.25          ← min

Nearby words like "BSC", "SQ", "REF", "MAX" give semantic context.

Strategy
────────
1. Separate numeric tokens from keyword tokens.
2. Cluster numerics by X-proximity (same column = same dimension).
3. Tag each cluster with the nearest keyword.
4. Apply a rule table to map clusters to parameter names (D, E, b, e, L, ...).
"""

from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import Optional
from pdf_parser import Word


# ──────────────────────────────────────────────────────────────────────────────
# Data structures
# ──────────────────────────────────────────────────────────────────────────────

NUM_RE   = re.compile(r"^-?\d+(\.\d+)?$")
LABEL_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,5}$")   # e.g. BSC, SQ, REF, MAX

CONTEXT_KEYWORDS = {
    "BSC", "SQ", "REF", "MAX", "MIN", "NOM", "TYP",
    "BASIC", "SQUARE",
}


@dataclass
class NumCluster:
    """
    A group of vertically-stacked dimension values.
    raw_values is sorted descending  (max first).
    """
    raw_values: list[float]
    cx: float            # geometric centre X
    cy: float            # geometric centre Y
    label: str = ""      # nearest keyword token (BSC, SQ, …)

    # ── Convenience accessors ──────────────────────────────────────────────

    @property
    def maximum(self) -> Optional[float]:
        return self.raw_values[0] if self.raw_values else None

    @property
    def nominal(self) -> Optional[float]:
        n = len(self.raw_values)
        if n == 0:
            return None
        if n == 1:
            return self.raw_values[0]
        if n == 2:
            return round((self.raw_values[0] + self.raw_values[-1]) / 2, 4)
        return sorted(self.raw_values)[len(self.raw_values) // 2]  # middle

    @property
    def minimum(self) -> Optional[float]:
        return self.raw_values[-1] if self.raw_values else None

    def __repr__(self) -> str:
        vals = "/".join(f"{v:.3f}" for v in self.raw_values)
        return f"Cluster({vals}, cx={self.cx:.1f}, label={self.label!r})"


@dataclass
class QFPDimensions:
    """
    All QFP package parameters with max / nom / min where applicable.
    Units: mm.

    JEDEC notation (MS-026 / MS-022 families):
      D    overall body length  (X-direction, including leads)
      D1   body length only     (X, no leads)
      E    overall body width   (Y-direction, including leads)
      E1   body width only      (Y, no leads)
      b    lead width
      e    lead pitch  (BSC)
      L    lead length (from body to tip)
      A    overall height (max)
      A1   standoff height (min)
      N    total pin count
    """
    # ── With max / nom / min ──────────────────────────────────────────────
    D_max:  Optional[float] = None
    D_nom:  Optional[float] = None
    D_min:  Optional[float] = None

    D1_max: Optional[float] = None
    D1_nom: Optional[float] = None

    E_max:  Optional[float] = None
    E_nom:  Optional[float] = None
    E_min:  Optional[float] = None

    E1_max: Optional[float] = None
    E1_nom: Optional[float] = None

    b_max:  Optional[float] = None
    b_nom:  Optional[float] = None
    b_min:  Optional[float] = None

    L_max:  Optional[float] = None
    L_nom:  Optional[float] = None
    L_min:  Optional[float] = None

    # ── Single-value ──────────────────────────────────────────────────────
    e:      Optional[float] = None    # pitch (BSC = exact)

    A_max:  Optional[float] = None
    A1_min: Optional[float] = None

    N:      Optional[int]   = None    # total pin count

    def missing(self) -> list[str]:
        critical = ["D_nom or D_max", "E_nom or E_max", "b_nom", "e", "L_nom", "N"]
        missing = []
        for c in critical:
            if "or" in c:
                a, b_ = [x.strip() for x in c.split("or")]
                if getattr(self, a, None) is None and getattr(self, b_, None) is None:
                    missing.append(c)
            else:
                if getattr(self, c, None) is None:
                    missing.append(c)
        return missing

    def body_x(self) -> float:
        """Nominal body length (D1 preferred, fallback D_nom)."""
        return self.D1_nom or self.D_nom or 0.0

    def body_y(self) -> float:
        """Nominal body width (E1 preferred, fallback E_nom)."""
        return self.E1_nom or self.E_nom or 0.0

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v is not None}


# ──────────────────────────────────────────────────────────────────────────────
# Step 1: Cluster numbers
# ──────────────────────────────────────────────────────────────────────────────

def cluster_numbers(
    words: list[Word],
    x_tol: float = 12.0,   # pts; how close in X = same column
    y_gap: float = 20.0,   # pts; max vertical gap still part of same cluster
) -> list[NumCluster]:
    """
    Group numeric tokens that share approximately the same X centre.
    Uses a greedy single-pass with X-tolerance.
    """
    nums: list[tuple[float, float, float]] = []   # (value, cx, cy)

    for w in words:
        if NUM_RE.match(w.text):
            try:
                nums.append((float(w.text), w.cx, w.cy))
            except ValueError:
                pass

    # Sort by cx so the greedy grouping is deterministic
    nums.sort(key=lambda t: t[1])

    used = [False] * len(nums)
    clusters: list[NumCluster] = []

    for i, (vi, xi, yi) in enumerate(nums):
        if used[i]:
            continue
        group = [(vi, xi, yi)]
        used[i] = True

        for j, (vj, xj, yj) in enumerate(nums):
            if used[j]:
                continue
            # Same X column
            if abs(xi - xj) <= x_tol:
                group.append((vj, xj, yj))
                used[j] = True

        vals = sorted([g[0] for g in group], reverse=True)  # max first
        cx   = sum(g[1] for g in group) / len(group)
        cy   = sum(g[2] for g in group) / len(group)
        clusters.append(NumCluster(raw_values=vals, cx=cx, cy=cy))

    return clusters


# ──────────────────────────────────────────────────────────────────────────────
# Step 2: Tag with nearby keywords
# ──────────────────────────────────────────────────────────────────────────────

def tag_clusters(clusters: list[NumCluster], words: list[Word],
                 radius: float = 70.0) -> list[NumCluster]:
    """Attach the nearest keyword token to each cluster."""
    kw_words = [w for w in words if w.text.upper() in CONTEXT_KEYWORDS]

    for c in clusters:
        best, best_d = "", float("inf")
        for kw in kw_words:
            d = ((kw.cx - c.cx) ** 2 + (kw.cy - c.cy) ** 2) ** 0.5
            if d < radius and d < best_d:
                best, best_d = kw.text.upper(), d
        c.label = best

    return clusters


# ──────────────────────────────────────────────────────────────────────────────
# Step 3: Heuristic mapping → QFPDimensions
# ──────────────────────────────────────────────────────────────────────────────

def heuristic_assign(clusters: list[NumCluster]) -> QFPDimensions:
    """
    Apply size/label rules to assign cluster values to named parameters.

    This is intentionally conservative — the semi-auto confirmation step
    in main.py lets the user correct any mis-assignment.

    Rules (rough):
    ┌────────────────────────────┬──────────────────────────────┐
    │ Cluster characteristics    │ Likely parameter             │
    ├────────────────────────────┼──────────────────────────────┤
    │ label == BSC               │ e  (pitch)                   │
    │ label == SQ, val 2–32      │ D and E together (square)    │
    │ val 0.05–0.10              │ A1 (standoff)                │
    │ val 0.10–0.55, 3 stacked   │ b  (lead width)              │
    │ val 0.30–1.5,  3 stacked   │ L  (lead length)             │
    │ val 0.50–2.0,  height-like │ A  (overall height)          │
    │ val 3–32, large body       │ D  or E                      │
    └────────────────────────────┴──────────────────────────────┘
    """
    dims = QFPDimensions()

    # Sort clusters by nominal value ascending for sequential assignment
    sorted_c = sorted(clusters, key=lambda c: c.nominal or 0.0)

    body_candidates: list[NumCluster] = []

    for c in sorted_c:
        nom = c.nominal
        if nom is None:
            continue

        # ── Pitch (BSC) ─────────────────────────────────────────────────
        if c.label == "BSC":
            if dims.e is None:
                dims.e = nom
            continue

        # ── Square body (SQ) ────────────────────────────────────────────
        if c.label in ("SQ", "SQUARE"):
            if dims.D_nom is None:
                dims.D_max = c.maximum
                dims.D_nom = nom
                dims.D_min = c.minimum
                dims.E_max = c.maximum
                dims.E_nom = nom
                dims.E_min = c.minimum
            continue

        # ── Height / standoff ────────────────────────────────────────────
        if 0.05 <= nom <= 0.30 and len(c.raw_values) == 1:
            if dims.A1_min is None:
                dims.A1_min = c.minimum or nom
            continue

        if 0.50 <= nom <= 2.50 and len(c.raw_values) <= 2:
            if dims.A_max is None:
                dims.A_max = c.maximum or nom
            continue

        # ── Lead width b ─────────────────────────────────────────────────
        if 0.08 <= nom <= 0.60 and len(c.raw_values) >= 2:
            if dims.b_nom is None:
                dims.b_max = c.maximum
                dims.b_nom = nom
                dims.b_min = c.minimum
            continue

        # ── Lead length L ────────────────────────────────────────────────
        if 0.30 <= nom <= 1.60 and len(c.raw_values) >= 2:
            if dims.L_nom is None:
                dims.L_max = c.maximum
                dims.L_nom = nom
                dims.L_min = c.minimum
            continue

        # ── Large values: body dimensions ────────────────────────────────
        if nom >= 2.0:
            body_candidates.append(c)

    # Assign body candidates (D, E, D1, E1)
    # Sort by nominal ascending; first two are body, next two are overall
    body_candidates.sort(key=lambda c: c.nominal or 0)

    # Typically in QFP drawings: inner body (D1/E1) < outer span (D/E)
    assigned = 0
    for c in body_candidates:
        nom = c.nominal or 0
        if assigned == 0:
            dims.D1_nom = nom
            dims.D1_max = c.maximum
            assigned += 1
        elif assigned == 1:
            dims.E1_nom = nom
            dims.E1_max = c.maximum
            assigned += 1
        elif assigned == 2:
            if dims.D_nom is None:
                dims.D_nom = nom
                dims.D_max = c.maximum
                dims.D_min = c.minimum
            assigned += 1
        elif assigned == 3:
            if dims.E_nom is None:
                dims.E_nom = nom
                dims.E_max = c.maximum
                dims.E_min = c.minimum
            assigned += 1

    return dims


# ──────────────────────────────────────────────────────────────────────────────
# Public entrypoint
# ──────────────────────────────────────────────────────────────────────────────

def extract_qfp_dimensions(words: list[Word]) -> tuple[QFPDimensions, list[NumCluster]]:
    """
    Full pipeline: words → clusters → tagged → dims.
    Returns both the dims and the raw clusters (so main.py can show them).
    """
    clusters = cluster_numbers(words)
    clusters = tag_clusters(clusters, words)
    dims     = heuristic_assign(clusters)
    return dims, clusters
