"""
allegro_generator.py
────────────────────
Generates two output artefacts for Allegro PCB Designer 17.2:

  1.  <name>.pad   — Padstack definition (Allegro Pad Designer text format)
  2.  <name>.scr   — Symbol Editor command script (replay file)

How to use in Allegro 17.2
──────────────────────────
A) Create the padstack first:
   • Open Allegro Pad Designer  (paddesigner.exe)
   • File ▶ Run Script  →  select <name>.pad
   • File ▶ Save As     →  save to your padpath directory

B) Create the package symbol:
   • Open Allegro Symbol Editor  (symeditor.exe  or  PCB Editor ▶ File ▶ Open ▶ Symbol)
   • File ▶ Script ▶ Replay    →  select <name>.scr
   • File ▶ Save As            →  save as  <name>.psm

Notes on the script format
──────────────────────────
Allegro 17.2 Symbol Editor replay scripts use the internal command language
recorded by  File ▶ Script ▶ Record.  The exact verb names come from that
recording; the critical ones used here are:

  addpin  <padstack>  <x>  <y>  <rot>  — place one pin
  line    <layer>  <x1> <y1>  <x2> <y2>  — draw a line segment
  text    <layer>  <x>  <y>  <string>    — place text
  setprop <refdes|partname|...> <value>  — set properties

Layer names follow Allegro conventions:
  PACKAGE_GEOMETRY/SILKSCREEN_TOP     silk outline
  PACKAGE_GEOMETRY/ASSEMBLY_TOP       assembly outline
  PACKAGE_GEOMETRY/COURTYARD_TOP      courtyard (for DRC)
  REF_DES/SILKSCREEN_TOP              reference designator
"""

from __future__ import annotations
from pathlib import Path
from ipc_calculator import QFPLandPattern
from dimension_extractor import QFPDimensions


# ──────────────────────────────────────────────────────────────────────────────
# Padstack  (.pad  —  Allegro Pad Designer script format)
# ──────────────────────────────────────────────────────────────────────────────

def generate_padstack_script(lp: QFPLandPattern, pad_name: str) -> str:
    """
    Returns the content of a Pad Designer command script that creates
    a rectangular SMD padstack for QFP leads.

    The pad is defined at R0 with:
      long axis  = X direction  (pad_length along X)
      short axis = Y direction  (pad_width  along Y)

    Rotation applied per-pin in the symbol script (R90 for N/S rows).
    """
    pl   = lp.pad_length
    pw   = lp.pad_width
    sm_x = round(pl + 0.10, 4)   # solder mask expansion +0.05/side
    sm_y = round(pw + 0.10, 4)

    lines = [
        f"# Allegro Pad Designer 17.2 — Script",
        f"# Padstack : {pad_name}",
        f"# Size     : {pl:.4f} x {pw:.4f} mm  (L x W)",
        f"# Run from Pad Designer:  File > Run Script",
        "",
        "# ── Units ──────────────────────────────────────────────────────────",
        "setunit mm",
        "",
        "# ── Primary pad (copper on TOP layer) ──────────────────────────────",
        "padtype smd",
        f"setpadlayer  TOP",
        f"padshape  RECT  {pl:.4f}  {pw:.4f}",
        "",
        "# ── Solder mask (TOP) ───────────────────────────────────────────────",
        f"setpadlayer  SOLDERMASK_TOP",
        f"padshape  RECT  {sm_x:.4f}  {sm_y:.4f}",
        "",
        "# ── Paste mask (TOP) ────────────────────────────────────────────────",
        f"setpadlayer  PASTEMASK_TOP",
        f"padshape  RECT  {pl:.4f}  {pw:.4f}",
        "",
        f"# ── Save ────────────────────────────────────────────────────────────",
        f"saveas {pad_name}",
        "done",
    ]
    return "\n".join(lines)


# ──────────────────────────────────────────────────────────────────────────────
# Symbol Editor script  (.scr  —  replay format)
# ──────────────────────────────────────────────────────────────────────────────

def generate_symbol_script(
    lp:        QFPLandPattern,
    dims:      QFPDimensions,
    sym_name:  str,
    pad_name:  str,
) -> str:
    """
    Returns the content of an Allegro Symbol Editor replay script that
    builds the complete QFP package symbol.

    Steps performed by the script:
      1. Set unit to mm
      2. Place all n_total pins with correct (x, y, rotation)
      3. Draw silkscreen body outline (with pin-1 corner notch / chamfer)
      4. Draw assembly outline
      5. Draw courtyard outline
      6. Place RefDes and PartName text
      7. Set REF_DES property
    """
    lines: list[str] = []

    def c(text: str) -> None:
        lines.append(f"# {text}" if text else "#")

    def cmd(*parts) -> None:
        lines.append(" ".join(str(p) for p in parts))

    # ── Header ──────────────────────────────────────────────────────────────
    c(f"Allegro Symbol Editor 17.2 — Replay Script")
    c(f"Symbol  : {sym_name}")
    c(f"Padstack: {pad_name}")
    c(f"Pad size: {lp.pad_length:.4f} x {lp.pad_width:.4f} mm")
    c(f"Pins    : {lp.n_total}  pitch={lp.pitch:.4f} mm")
    c()
    c("── Run from Symbol Editor:  File > Script > Replay ──────────────────")
    c()

    # ── Setup ────────────────────────────────────────────────────────────────
    c("1. Set millimetre units")
    cmd("setunit", "mm")
    lines.append("")

    # ── Place pins ───────────────────────────────────────────────────────────
    c("2. Place pins (addpin  <padstack>  <x>  <y>  <rot>  <pin_number>)")
    c("   Rotation 0   = pad long axis horizontal  (East/West leads)")
    c("   Rotation 90  = pad long axis vertical    (North/South leads)")
    lines.append("")

    for pin_num, x, y, rot in lp.pin_positions():
        rot_str = f"r{int(rot)}"
        cmd("addpin", pad_name, f"{x:.4f}", f"{y:.4f}", rot_str, pin_num)

    lines.append("")

    # ── Silkscreen ───────────────────────────────────────────────────────────
    c("3. Silkscreen body outline  (PACKAGE_GEOMETRY/SILKSCREEN_TOP)")
    c("   Chamfer at pin-1 corner (top-left = -X, +Y quadrant)")
    c()

    sx = lp.silk_x
    sy = lp.silk_y
    chamfer = 1.27  # standard 1.27mm chamfer for pin-1 indicator

    silk_layer = "PACKAGE_GEOMETRY/SILKSCREEN_TOP"
    # Box: (-sx,-sy) → (+sx,+sy) with chamfer at (-sx,+sy)
    # Segments (counter-clockwise from bottom-left):
    silk_segs = [
        (-sx, -sy,   sx, -sy),   # bottom edge (S)
        ( sx, -sy,   sx,  sy),   # right edge  (E)
        ( sx,  sy,   -sx + chamfer,  sy),   # top edge    (N) — right portion
        (-sx + chamfer,  sy,   -sx,  sy - chamfer),   # chamfer cut
        (-sx,  sy - chamfer,  -sx, -sy),              # left edge  (W)
    ]
    for x1, y1, x2, y2 in silk_segs:
        cmd("line", silk_layer,
            f"{x1:.4f}", f"{y1:.4f}", f"{x2:.4f}", f"{y2:.4f}")

    lines.append("")

    # ── Assembly outline ─────────────────────────────────────────────────────
    c("4. Assembly outline  (PACKAGE_GEOMETRY/ASSEMBLY_TOP) — full rectangle")
    asm_layer = "PACKAGE_GEOMETRY/ASSEMBLY_TOP"
    asm_segs = [
        (-sx, -sy,  sx, -sy),
        ( sx, -sy,  sx,  sy),
        ( sx,  sy, -sx,  sy),
        (-sx,  sy, -sx, -sy),
    ]
    for x1, y1, x2, y2 in asm_segs:
        cmd("line", asm_layer,
            f"{x1:.4f}", f"{y1:.4f}", f"{x2:.4f}", f"{y2:.4f}")

    lines.append("")

    # ── Courtyard ────────────────────────────────────────────────────────────
    c("5. Courtyard  (PACKAGE_GEOMETRY/COURTYARD_TOP)")
    cyd_layer = "PACKAGE_GEOMETRY/COURTYARD_TOP"
    cx = lp.courtyard_x
    cy = lp.courtyard_y
    cyd_segs = [
        (-cx, -cy,  cx, -cy),
        ( cx, -cy,  cx,  cy),
        ( cx,  cy, -cx,  cy),
        (-cx,  cy, -cx, -cy),
    ]
    for x1, y1, x2, y2 in cyd_segs:
        cmd("line", cyd_layer,
            f"{x1:.4f}", f"{y1:.4f}", f"{x2:.4f}", f"{y2:.4f}")

    lines.append("")

    # ── RefDes / PartName text ───────────────────────────────────────────────
    c("6. Reference designator placeholder")
    cmd("text", "REF_DES/SILKSCREEN_TOP",
        f"0.0000", f"{sy + 1.5:.4f}", "\"&REFDES\"")

    c("7. Part name")
    cmd("text", "COMPONENT_VALUE/SILKSCREEN_TOP",
        f"0.0000", f"{-(sy + 1.5):.4f}", f"\"{sym_name}\"")

    lines.append("")

    # ── Properties ───────────────────────────────────────────────────────────
    c("8. Symbol properties")
    cmd("setprop", "PACKAGE_TYPE",   "\"QFP\"")
    cmd("setprop", "PARTNAME",       f"\"{sym_name}\"")
    cmd("setprop", "PIN_COUNT",      str(lp.n_total))
    cmd("setprop", "PITCH",          f"{lp.pitch:.4f}")
    cmd("setprop", "HEIGHT",         f"{dims.A_max or 0.0:.4f}")

    lines.append("")
    c("── Done ────────────────────────────────────────────────────────────────")
    c(f"Save as: {sym_name}.psm")

    return "\n".join(lines)


# ──────────────────────────────────────────────────────────────────────────────
# Write both files
# ──────────────────────────────────────────────────────────────────────────────

def write_allegro_files(
    lp:       QFPLandPattern,
    dims:     QFPDimensions,
    out_dir:  str | Path,
    sym_name: str,
) -> tuple[Path, Path]:
    """
    Write the padstack script and the symbol creation script.

    Returns (pad_path, scr_path).
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    pad_name = f"SMD_QFP_{lp.pad_length:.3f}x{lp.pad_width:.3f}".replace(".", "p")

    pad_path = out_dir / f"{pad_name}.pad"
    scr_path = out_dir / f"{sym_name}.scr"

    pad_path.write_text(generate_padstack_script(lp, pad_name), encoding="utf-8")
    scr_path.write_text(generate_symbol_script(lp, dims, sym_name, pad_name),
                        encoding="utf-8")

    return pad_path, scr_path
