"""
ipc_calculator.py
─────────────────
IPC-7351B Land Pattern calculator for QFP packages.

Reference: IPC-7351B "Generic Requirements for Surface Mount Design and
           Land Pattern Standard" — Appendix F (QFP).

Density Level B (Nominal) is used as the default.
Units: mm throughout.

Land Pattern Geometry
──────────────────────
For each pad on a QFP side:

   ┌──────────────────────────────────────────────┐
   │  BODY                                        │
   │         ← heel_fillet →[pad]← toe_fillet →  │
   │              Zmax = E_max + 2*(JT + JH + L) │
   └──────────────────────────────────────────────┘

  pad_length  = L_max + JT + JH
  pad_width   = b_max + 2 * JS
  pad_x_ctr   = body_half + L_max/2 + (JT - JH)/2
             = body_half + (JT + L_max - JH + L_max)/2   # simplified
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import Optional
from dimension_extractor import QFPDimensions


# ──────────────────────────────────────────────────────────────────────────────
# IPC-7351B Density Level tolerances  (mm)
# ──────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class DensityLevel:
    name: str
    JT: float   # toe  extension beyond lead tip
    JH: float   # heel extension inside lead root
    JS: float   # side extension either side of lead width

IPC_LEVELS = {
    "A": DensityLevel("A – Maximum (Hand Solder)", JT=0.55, JH=0.45, JS=0.05),
    "B": DensityLevel("B – Nominal (Wave/Reflow)", JT=0.35, JH=0.35, JS=0.03),
    "C": DensityLevel("C – Minimum (High Density)", JT=0.15, JH=0.25, JS=0.01),
}
DEFAULT_LEVEL = "B"


# ──────────────────────────────────────────────────────────────────────────────
# Output data structure
# ──────────────────────────────────────────────────────────────────────────────

@dataclass
class QFPLandPattern:
    """
    Computed land pattern geometry for a QFP.

    Pin assignments follow JEDEC counter-clockwise convention:
      • Side S (South / bottom): pins  1 … n_per_side   (left → right)
        Wait — standard is actually:
        Starting pin 1 at the top-left corner, going counter-clockwise:
          Left  side (West):  pins 1 … n_ps   (top → bottom)
          Bottom (South):     pins n_ps+1 … 2*n_ps
          Right  (East):      pins 2*n_ps+1 … 3*n_ps  (bottom → top)
          Top    (North):     pins 3*n_ps+1 … N       (right → left)

    pad_length  → dimension along lead axis (perpendicular to row)
    pad_width   → dimension along row axis  (parallel to row)
    """
    # ── Per-pad dimensions ────────────────────────────────────────────────
    pad_length: float        # along lead axis  (L direction)
    pad_width:  float        # along row direction

    # ── Pad centre offset from package centre ────────────────────────────
    # For left/right columns use pad_ctr_x (X-axis distance)
    # For top/bottom rows    use pad_ctr_y (Y-axis distance)
    pad_ctr_x: float         # half-span for East/West pads  (E direction)
    pad_ctr_y: float         # half-span for North/South pads (D direction)

    # ── Pin layout ────────────────────────────────────────────────────────
    n_total:    int
    n_per_side: int
    pitch:      float

    # ── Courtyard & silkscreen ────────────────────────────────────────────
    courtyard_x: float       # ±half-width of courtyard (X axis)
    courtyard_y: float       # ±half-height of courtyard (Y axis)
    silk_x:      float       # ±half of silkscreen body outline (X)
    silk_y:      float       # ±half of silkscreen body outline (Y)

    # ── Source info ───────────────────────────────────────────────────────
    density_level: str = DEFAULT_LEVEL

    # ──────────────────────────────────────────────────────────────────────

    def pin_positions(self) -> list[tuple[int, float, float, float]]:
        """
        Returns list of (pin_number, x, y, rotation_deg).

        rotation_deg: pad orientation in Allegro convention
          0°   = long axis horizontal  (East/West pads)
          90°  = long axis vertical    (North/South pads)
        """
        positions = []
        n  = self.n_per_side
        e  = self.pitch
        cx = self.pad_ctr_x
        cy = self.pad_ctr_y

        # Helper: row of pins along X axis
        def row_x(start_pin: int, y: float, rot: float,
                  left_to_right: bool) -> None:
            for k in range(n):
                offset = (k - (n - 1) / 2) * e
                x = offset if left_to_right else -offset
                positions.append((start_pin + k, round(x, 4),
                                   round(y, 4), rot))

        # Helper: column of pins along Y axis
        def col_y(start_pin: int, x: float, rot: float,
                  top_to_bottom: bool) -> None:
            for k in range(n):
                offset = (k - (n - 1) / 2) * e
                y = -offset if top_to_bottom else offset
                positions.append((start_pin + k, round(x, 4),
                                   round(y, 4), rot))

        # JEDEC CCW: West (top→bottom), South (left→right),
        #            East (bottom→top), North (right→left)
        col_y (1,       -cx,  0.0, top_to_bottom=True)   # West  (pin 1)
        row_x (n + 1,   -cy, 90.0, left_to_right=True)   # South
        col_y (2*n + 1,  cx,  0.0, top_to_bottom=False)  # East
        row_x (3*n + 1,  cy, 90.0, left_to_right=False)  # North

        return positions

    def summary(self) -> str:
        lines = [
            f"  Pad size      : {self.pad_length:.4f} × {self.pad_width:.4f} mm  (L × W)",
            f"  Pad ctr (E/W) : ±{self.pad_ctr_x:.4f} mm from package centre",
            f"  Pad ctr (N/S) : ±{self.pad_ctr_y:.4f} mm from package centre",
            f"  Pitch         : {self.pitch:.4f} mm",
            f"  Total pins    : {self.n_total}  ({self.n_per_side}/side)",
            f"  Courtyard     : {self.courtyard_x*2:.3f} × {self.courtyard_y*2:.3f} mm",
            f"  Silkscreen    : {self.silk_x*2:.3f} × {self.silk_y*2:.3f} mm",
            f"  Density level : {self.density_level}",
        ]
        return "\n".join(lines)


# ──────────────────────────────────────────────────────────────────────────────
# Calculator
# ──────────────────────────────────────────────────────────────────────────────

def calculate(dims: QFPDimensions,
              level: str = DEFAULT_LEVEL,
              courtyard_excess: float = 0.50) -> QFPLandPattern:
    """
    Compute the IPC-7351B QFP land pattern from extracted dimensions.

    Parameters
    ──────────
    dims             : QFPDimensions from dimension_extractor
    level            : "A", "B", or "C"  (density level)
    courtyard_excess : mm added around the outermost pad toe for courtyard
    """
    lv = IPC_LEVELS[level]

    # ── Use max values for pad sizing; fallback to nom ─────────────────────
    b_max = dims.b_max or dims.b_nom
    L_max = dims.L_max or dims.L_nom
    e     = dims.e

    if any(v is None for v in (b_max, L_max, e)):
        raise ValueError(
            "Need at least b (lead width), L (lead length), e (pitch).\n"
            f"  b_max={b_max}  L_max={L_max}  e={e}"
        )

    # ── Pad dimensions (IPC-7351B §5.5.2) ─────────────────────────────────
    pad_length = round(L_max + lv.JT + lv.JH, 4)
    pad_width  = round(b_max + 2 * lv.JS,     4)

    # ── Body half-spans ────────────────────────────────────────────────────
    # For pad centre distance from package centre:
    # The lead heel sits at the body edge.
    # body_half  = D1_nom/2 (or D_nom/2 if D1 not available)
    # pad_centre = body_half + L_max/2 + (JT - JH)/2
    #            = body_half + (L_max + JT - JH) / 2

    body_x_half = (dims.D1_nom or dims.D_nom or 0.0) / 2
    body_y_half = (dims.E1_nom or dims.E_nom or 0.0) / 2

    if body_x_half == 0.0 or body_y_half == 0.0:
        raise ValueError(
            "Need body dimensions D (or D1) and E (or E1) to place pads."
        )

    delta = (lv.JT - lv.JH) / 2           # asymmetric extension correction
    pad_ctr_x = round(body_y_half + L_max / 2 + delta, 4)  # East/West pads
    pad_ctr_y = round(body_x_half + L_max / 2 + delta, 4)  # North/South pads

    # ── Pin count validation ───────────────────────────────────────────────
    N = dims.N or 0
    if N % 4 != 0:
        raise ValueError(
            f"Pin count N={N} must be divisible by 4 for a square QFP.\n"
            "Use rectangular QFP mode for unequal sides (not yet implemented)."
        )
    n_per_side = N // 4

    # ── Courtyard (pad toe + excess) ──────────────────────────────────────
    toe_reach_x = pad_ctr_x + pad_length / 2   # furthest X extent of pad
    toe_reach_y = pad_ctr_y + pad_length / 2
    cyd_x = round(toe_reach_x + courtyard_excess, 4)
    cyd_y = round(toe_reach_y + courtyard_excess, 4)

    # ── Silkscreen: just outside the body ────────────────────────────────
    silk_gap = 0.20  # mm clearance from pad edge to silk line
    # Keep silk on body outline (D1×E1); notch at pin-1 corner
    silk_x = round(body_x_half, 4)
    silk_y = round(body_y_half, 4)

    return QFPLandPattern(
        pad_length    = pad_length,
        pad_width     = pad_width,
        pad_ctr_x     = pad_ctr_x,
        pad_ctr_y     = pad_ctr_y,
        n_total       = N,
        n_per_side    = n_per_side,
        pitch         = float(e),
        courtyard_x   = cyd_x,
        courtyard_y   = cyd_y,
        silk_x        = silk_x,
        silk_y        = silk_y,
        density_level = level,
    )
