#!/usr/bin/env python3
"""
main.py — QFP Datasheet → Allegro 17.2 Footprint
══════════════════════════════════════════════════

Usage
─────
  python main.py DATASHEET.pdf [OPTIONS]

  Options:
    -p / --page   INT     Page index (0-based). Default: auto-detect.
    -n / --pins   INT     Override total pin count N.
    -o / --out    DIR     Output directory  (default: ./output)
    -l / --level  A|B|C  IPC-7351B density level  (default: B)
    --name        STR     Symbol name  (default: QFP<N>_<pitch>)
    --no-confirm          Skip the interactive confirmation step

Flow
────
  1.  Auto-detect dimension page  (or use -p)
  2.  Extract words with (x, y) coordinates via pdfplumber
  3.  Cluster stacked max/nom/min numbers spatially
  4.  Heuristic-assign clusters to parameter names
  5.  *** SEMI-AUTO CONFIRMATION ***  — show extracted values,
      let the user correct any wrong one, then add missing ones
  6.  Calculate IPC-7351B land pattern
  7.  Generate  <name>.pad  and  <name>.scr  in the output directory

Output files
────────────
  output/<sym_name>.pad   →  Allegro Pad Designer script  (create padstack)
  output/<sym_name>.scr   →  Allegro Symbol Editor replay (build footprint)
"""

from __future__ import annotations
import sys
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table
from rich import box

from pdf_parser         import extract_words, find_dimension_page, get_page_count
from dimension_extractor import extract_qfp_dimensions, QFPDimensions
from ipc_calculator     import calculate
from allegro_generator  import write_allegro_files

console = Console()


# ──────────────────────────────────────────────────────────────────────────────
# Pretty-print helpers
# ──────────────────────────────────────────────────────────────────────────────

def show_dims_table(dims: QFPDimensions, title: str = "Extracted dimensions") -> None:
    t = Table(title=title, box=box.SIMPLE_HEAD, show_header=True,
              header_style="bold cyan")
    t.add_column("Parameter", style="bold")
    t.add_column("Max",    justify="right")
    t.add_column("Nom",    justify="right")
    t.add_column("Min",    justify="right")
    t.add_column("Note")

    def row(name, mx, nom, mn, note=""):
        def fmt(v): return f"{v:.4f}" if v is not None else "[dim]—[/dim]"
        t.add_row(name, fmt(mx), fmt(nom), fmt(mn), note)

    row("D  (body length X)",  dims.D_max,   dims.D_nom,   dims.D_min)
    row("D1 (body only X)",    dims.D1_max,  dims.D1_nom,  None)
    row("E  (body width Y)",   dims.E_max,   dims.E_nom,   dims.E_min)
    row("E1 (body only Y)",    dims.E1_max,  dims.E1_nom,  None)
    row("b  (lead width)",     dims.b_max,   dims.b_nom,   dims.b_min)
    row("L  (lead length)",    dims.L_max,   dims.L_nom,   dims.L_min)
    row("e  (pitch)",          None,         dims.e,       None, "BSC")
    row("A  (height)",         dims.A_max,   None,         None, "max")
    row("A1 (standoff)",       None,         None,         dims.A1_min, "min")
    row("N  (total pins)",     None, dims.N, None)

    console.print(t)


def prompt_float(label: str, current) -> float | None:
    """Ask user to confirm or override a float value."""
    current_str = f"{current:.4f}" if current is not None else "NOT FOUND"
    ans = console.input(
        f"  [bold]{label}[/bold] = [yellow]{current_str}[/yellow]"
        "  (Enter to keep, or type new value): "
    ).strip()
    if ans == "":
        return current
    try:
        return float(ans)
    except ValueError:
        console.print(f"    [red]Invalid number, keeping {current_str}[/red]")
        return current


def prompt_int(label: str, current) -> int | None:
    ans = console.input(
        f"  [bold]{label}[/bold] = [yellow]{current or 'NOT FOUND'}[/yellow]"
        "  (Enter to keep, or type new value): "
    ).strip()
    if ans == "":
        return current
    try:
        return int(ans)
    except ValueError:
        console.print(f"    [red]Invalid integer, keeping {current}[/red]")
        return current


def confirm_dimensions(dims: QFPDimensions) -> QFPDimensions:
    """
    Interactive confirmation loop.  Shows each parameter and lets user
    correct wrong auto-extracted values before continuing.
    """
    console.rule("[bold yellow]Semi-auto Confirmation[/bold yellow]")
    console.print("[dim]Press Enter to accept each value, or type a correction.[/dim]\n")

    dims.D_nom   = prompt_float("D  nominal  (overall length X, mm)", dims.D_nom)
    dims.D_max   = prompt_float("D  max", dims.D_max)
    dims.D1_nom  = prompt_float("D1 nominal (body length X, mm)", dims.D1_nom)
    dims.E_nom   = prompt_float("E  nominal  (overall width  Y, mm)", dims.E_nom)
    dims.E_max   = prompt_float("E  max", dims.E_max)
    dims.E1_nom  = prompt_float("E1 nominal (body width  Y, mm)", dims.E1_nom)
    dims.b_nom   = prompt_float("b  nominal (lead width, mm)", dims.b_nom)
    dims.b_max   = prompt_float("b  max", dims.b_max)
    dims.L_nom   = prompt_float("L  nominal (lead length, mm)", dims.L_nom)
    dims.L_max   = prompt_float("L  max", dims.L_max)
    dims.e       = prompt_float("e  (pitch, BSC, mm)", dims.e)
    dims.A_max   = prompt_float("A  max (overall height, mm)", dims.A_max)
    dims.A1_min  = prompt_float("A1 min (standoff, mm)", dims.A1_min)
    dims.N       = prompt_int  ("N  (total pin count)", dims.N)

    console.print()
    return dims


# ──────────────────────────────────────────────────────────────────────────────
# CLI entry point
# ──────────────────────────────────────────────────────────────────────────────

@click.command()
@click.argument("pdf_path", type=click.Path(exists=True, dir_okay=False))
@click.option("-p", "--page",    default=None, type=int,
              help="Page index (0-based). Auto-detect if omitted.")
@click.option("-n", "--pins",    default=None, type=int,
              help="Override total pin count N (must be divisible by 4).")
@click.option("-o", "--out",     default="output", show_default=True,
              help="Output directory.")
@click.option("-l", "--level",   default="B", type=click.Choice(["A","B","C"]),
              show_default=True, help="IPC-7351B density level.")
@click.option("--name",          default=None,
              help="Symbol name (default: auto from N and pitch).")
@click.option("--no-confirm",    is_flag=True, default=False,
              help="Skip interactive confirmation step.")
def main(pdf_path, page, pins, out, level, name, no_confirm):
    """
    QFP Datasheet → Allegro 17.2 footprint scripts.

    PDF_PATH  Path to the datasheet PDF (text-based, not scanned image).
    """
    console.rule("[bold blue]QFP Datasheet → Allegro 17.2[/bold blue]")

    # ── 1. Locate dimension page ───────────────────────────────────────────
    total_pages = get_page_count(pdf_path)
    if page is None:
        page = find_dimension_page(pdf_path)
        console.print(f"[dim]Auto-detected dimension page: {page} "
                      f"(of {total_pages} pages)[/dim]")
    else:
        console.print(f"[dim]Using page {page} (of {total_pages})[/dim]")

    # ── 2. Extract words ───────────────────────────────────────────────────
    console.print(f"Extracting text from page {page} …")
    words = extract_words(pdf_path, page)
    console.print(f"  Found {len(words)} word-tokens")

    # ── 3+4. Cluster & heuristic assign ────────────────────────────────────
    console.print("Clustering dimension numbers …")
    dims, clusters = extract_qfp_dimensions(words)

    # Override pin count if supplied on CLI
    if pins is not None:
        dims.N = pins

    # ── 5. Show extracted values ───────────────────────────────────────────
    console.print()
    show_dims_table(dims, title="Auto-extracted dimensions")

    missing = dims.missing()
    if missing:
        console.print(f"[yellow]⚠  Missing required parameters:[/yellow] {missing}")
    else:
        console.print("[green]✓  All required parameters found.[/green]")

    # ── 5b. Semi-auto confirmation ─────────────────────────────────────────
    if not no_confirm:
        dims = confirm_dimensions(dims)
        console.print()
        show_dims_table(dims, title="Confirmed dimensions")

    # Re-check after confirmation
    still_missing = dims.missing()
    if still_missing:
        console.print(
            f"[red]✗  Still missing: {still_missing}\n"
            "   Cannot calculate land pattern.  Aborting.[/red]"
        )
        sys.exit(1)

    # ── 6. IPC-7351B calculation ───────────────────────────────────────────
    console.print(f"\nCalculating IPC-7351B land pattern (Level {level}) …")
    try:
        lp = calculate(dims, level=level)
    except ValueError as e:
        console.print(f"[red]Calculation error:[/red] {e}")
        sys.exit(1)

    console.rule("Land Pattern")
    console.print(lp.summary())

    # ── 7. Generate Allegro scripts ────────────────────────────────────────
    if name is None:
        pitch_str = f"{lp.pitch:.2f}".replace(".", "p")
        name = f"QFP{lp.n_total}_{pitch_str}"

    console.print(f"\nGenerating Allegro scripts → [bold]{out}[/bold] …")
    pad_path, scr_path = write_allegro_files(lp, dims, out, name)

    console.rule("[bold green]Done[/bold green]")
    console.print(f"  [cyan]{pad_path}[/cyan]  ← run in Pad Designer to create padstack")
    console.print(f"  [cyan]{scr_path}[/cyan]  ← run in Symbol Editor to build .psm")
    console.print()
    console.print(
        "[dim]Allegro 17.2 workflow:\n"
        "  1. Pad Designer → File ▶ Run Script → <name>.pad → Save\n"
        "  2. Symbol Editor → File ▶ Script ▶ Replay → <name>.scr → Save As → <name>.psm[/dim]"
    )


if __name__ == "__main__":
    main()
