#!/usr/bin/env python3
"""
Gridfinity MCP server.

Exposes the cqgridfinity geometry engine (CadQuery-based) as MCP tools so an
agent can generate printable Gridfinity STL/STEP files from natural-language
requests. Three tools are provided:

  - gridfinity_generate_box        : a bin (with optional dividers/scoops/labels/holes)
  - gridfinity_generate_baseplate  : a baseplate grid
  - gridfinity_generate_drawer_spacer : edge spacers that fit standard 42 mm
                                        baseplates snugly into a non-grid drawer

All Gridfinity geometry here uses the standard 42 mm grid unit (7 mm Z unit).
To make a 42 mm grid fit an arbitrary drawer, generate baseplates that cover as
many whole 42 mm cells as fit, then use the drawer-spacer tool to fill the
leftover lip around the edges.

Files are written to GRIDFINITY_OUTPUT_DIR (default: ~/Gridfinity_STL).
"""

import os
import json
import asyncio
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, ConfigDict
from mcp.server.fastmcp import FastMCP

try:
    from cqgridfinity import (
        GridfinityBox,
        GridfinityBaseplate,
        GridfinityDrawerSpacer,
    )
    # Submodules bind the grid pitch (GRU) at import; we patch them per-call to
    # support a custom square size (see _grid_pitch).
    import cqgridfinity.gf_box as _gf_box
    import cqgridfinity.gf_baseplate as _gf_baseplate
    import cqgridfinity.gf_obj as _gf_obj
    import cqgridfinity.gf_drawer as _gf_drawer
    try:
        from cqgridfinity.constants import GRHU  # 7 mm Z unit (pitch-independent)
    except Exception:
        GRHU = 7.0
    _PITCH_MODULES = (_gf_box, _gf_baseplate, _gf_obj, _gf_drawer)
    GRU = 42.0
    _IMPORT_ERROR = None
except Exception as e:  # pragma: no cover - surfaced at call time
    GridfinityBox = GridfinityBaseplate = GridfinityDrawerSpacer = None
    _PITCH_MODULES = ()
    GRU, GRHU = 42.0, 7.0
    _IMPORT_ERROR = e

import contextlib

DEFAULT_PITCH = 42.0  # standard Gridfinity square size (mm)


@contextlib.contextmanager
def _grid_pitch(grid_mm: float):
    """Temporarily set the Gridfinity square size (pitch) for the geometry engine.

    cqgridfinity bakes the 42 mm pitch into module globals at import. We override
    GRU / GRU2 / GRU_CUT across the relevant submodules for the duration of one
    build, then restore — so a custom pitch never leaks between tool calls. The
    foot profile and 7 mm Z height are independent of pitch, so a custom square
    still seats like standard Gridfinity within the same pitch family.
    """
    saved = [(m.GRU, m.GRU2, m.GRU_CUT) for m in _PITCH_MODULES]
    try:
        for m in _PITCH_MODULES:
            m.GRU = grid_mm
            m.GRU2 = grid_mm / 2.0
            m.GRU_CUT = grid_mm + 0.2
        yield
    finally:
        for m, (a, b, c) in zip(_PITCH_MODULES, saved):
            m.GRU, m.GRU2, m.GRU_CUT = a, b, c


mcp = FastMCP("gridfinity_mcp")

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _output_dir() -> str:
    """Resolve and create the output directory for generated files."""
    d = os.environ.get("GRIDFINITY_OUTPUT_DIR") or os.path.expanduser("~/Gridfinity_STL")
    os.makedirs(d, exist_ok=True)
    return d


class ExportFormat(str, Enum):
    """File format(s) to write."""
    STL = "stl"
    STEP = "step"
    BOTH = "both"


def _save(obj, fmt: ExportFormat, prefix: Optional[str]) -> list:
    """Save a Gridfinity object to disk in the requested format(s).

    Returns a list of absolute file paths written.
    """
    out = _output_dir()
    base = obj.filename(path=out, prefix=prefix)  # full path, no extension
    written = []
    if fmt in (ExportFormat.STL, ExportFormat.BOTH):
        obj.save_stl_file(filename=base)
        written.append(os.path.abspath(base + ".stl"))
    if fmt in (ExportFormat.STEP, ExportFormat.BOTH):
        obj.save_step_file(filename=base)
        written.append(os.path.abspath(base + ".step"))
    return written


def _require_engine() -> Optional[str]:
    """Return an actionable error string if the CAD engine is unavailable."""
    if GridfinityBox is None:
        return (
            "Error: the cqgridfinity engine is not importable: "
            f"{type(_IMPORT_ERROR).__name__}: {_IMPORT_ERROR}. "
            "Install it with `pip install cqgridfinity` (this also pulls a matched "
            "CadQuery + OpenCascade). Ensure CadQuery and its cadquery-ocp kernel "
            "versions are compatible."
        )
    return None


def _result(kind: str, files: list, summary: dict) -> str:
    return json.dumps(
        {"status": "ok", "type": kind, "files": files, "summary": summary},
        indent=2,
    )


# ---------------------------------------------------------------------------
# Input models
# ---------------------------------------------------------------------------

class BoxInput(BaseModel):
    """Parameters for a Gridfinity bin (box)."""
    model_config = ConfigDict(str_strip_whitespace=True, validate_assignment=True, extra="forbid")

    length_u: int = Field(..., description="Length in 42 mm grid units (X). e.g. 3 = 126 mm", ge=1, le=20)
    width_u: int = Field(..., description="Width in 42 mm grid units (Y). e.g. 2 = 84 mm", ge=1, le=20)
    height_u: float = Field(..., description="Height in 7 mm units (Z). Fractional values are allowed to match a target depth (e.g. 6.6 -> ~50 mm tall total); non-integer heights fit drawers but won't stack on standard lips. e.g. 5 = 35 mm", gt=0, le=30)
    length_div: int = Field(default=0, description="Number of internal divider walls along the length (creates length_div+1 compartments). 0 = none.", ge=0, le=15)
    width_div: int = Field(default=0, description="Number of internal divider walls along the width. 0 = none.", ge=0, le=15)
    holes: bool = Field(default=False, description="Add bottom holes for magnets/screws.")
    unsupported_holes: bool = Field(default=False, description="If holes=True, render 3D-printer-friendly (no-support) hole geometry.")
    scoops: bool = Field(default=False, description="Add a radiused scoop on the interior bottom edge to help scoop out contents.")
    labels: bool = Field(default=False, description="Add a label shelf along each compartment.")
    no_lip: bool = Field(default=False, description="Remove the top stacking lip (a plain open box).")
    solid: bool = Field(default=False, description="Make a solid block (e.g. as a base for a custom cutout) instead of a hollow bin.")
    grid_mm: float = Field(default=DEFAULT_PITCH, description="Square grid size (cell pitch) in mm. Default 42 (standard Gridfinity). Use a custom value (12-70) to fit non-42 drawer widths, e.g. 38.75 -> 2 cells = 77.5 mm. Bins/baseplates of the SAME grid_mm interoperate; they are NOT compatible with standard 42 mm parts. Height (7 mm Z) is unaffected.", ge=12.0, le=70.0)
    export_format: ExportFormat = Field(default=ExportFormat.STL, description="Output format: 'stl', 'step', or 'both'.")
    filename_prefix: Optional[str] = Field(default=None, description="Optional filename prefix. If omitted a descriptive name is generated.", max_length=60)


class BaseplateInput(BaseModel):
    """Parameters for a Gridfinity baseplate."""
    model_config = ConfigDict(str_strip_whitespace=True, validate_assignment=True, extra="forbid")

    length_u: int = Field(..., description="Length in 42 mm grid units (X).", ge=1, le=30)
    width_u: int = Field(..., description="Width in 42 mm grid units (Y).", ge=1, le=30)
    corner_screws: bool = Field(default=False, description="Add countersunk corner screw tabs to fasten the plate down.")
    ext_depth: float = Field(default=0.0, description="Extra base depth in mm for magnet/weight pockets (0 = standard thin plate; values are clamped to >=5 mm when used).", ge=0.0, le=20.0)
    grid_mm: float = Field(default=DEFAULT_PITCH, description="Square grid size (cell pitch) in mm. Default 42. Must match the grid_mm of the bins that will sit on this plate. Use 12-70 to fit non-42 drawer zones.", ge=12.0, le=70.0)
    export_format: ExportFormat = Field(default=ExportFormat.STL, description="Output format: 'stl', 'step', or 'both'.")
    filename_prefix: Optional[str] = Field(default=None, description="Optional filename prefix.", max_length=60)


class DrawerSpacerInput(BaseModel):
    """Parameters for drawer spacers that fit 42 mm baseplates into a real drawer."""
    model_config = ConfigDict(str_strip_whitespace=True, validate_assignment=True, extra="forbid")

    drawer_width_mm: float = Field(..., description="Interior drawer width in mm (the X span the baseplates + spacers must fill).", gt=42.0, le=1200.0)
    drawer_depth_mm: float = Field(..., description="Interior drawer depth in mm (the Y span).", gt=42.0, le=1200.0)
    tolerance: float = Field(default=0.15, description="Fit clearance in mm subtracted from spacer thickness so parts drop in.", ge=0.0, le=1.0)
    show_arrows: bool = Field(default=True, description="Emboss orientation arrows on the spacers.")
    export_format: ExportFormat = Field(default=ExportFormat.STL, description="Output format: 'stl', 'step', or 'both'.")
    filename_prefix: Optional[str] = Field(default=None, description="Optional filename prefix.", max_length=60)


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

@mcp.tool(
    name="gridfinity_generate_box",
    annotations={
        "title": "Generate Gridfinity Box",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def gridfinity_generate_box(params: BoxInput) -> str:
    """Generate a printable Gridfinity bin (box) and write it to disk.

    Creates a standard 42 mm-grid bin sized length_u x width_u x height_u, with
    optional internal dividers, magnet/screw holes, finger scoops, label shelves,
    and a stacking lip. Writes STL and/or STEP into GRIDFINITY_OUTPUT_DIR.

    Args:
        params (BoxInput): validated parameters. Key fields:
            - length_u, width_u (int): footprint in 42 mm units.
            - height_u (int): height in 7 mm units (excludes the ~4.4 mm lip).
            - length_div, width_div (int): internal divider counts.
            - holes, scoops, labels, no_lip, solid (bool): feature toggles.
            - export_format ('stl'|'step'|'both').

    Returns:
        str: JSON with schema:
        {
          "status": "ok",
          "type": "box",
          "files": [str, ...],          # absolute paths written
          "summary": {
             "grid_units": "LxWxH",
             "outer_mm": [x, y, z],      # approximate outer size in mm
             "compartments": int
          }
        }
        On failure returns a string beginning with "Error:".

    Examples:
        - "a 3x2 bin, 5 units tall" -> length_u=3, width_u=2, height_u=5
        - "split a 6x1 tray into 3 compartments" -> length_u=6, width_u=1, height_u=3, length_div=2
    """
    err = _require_engine()
    if err:
        return err
    try:
        def _build():
            with _grid_pitch(params.grid_mm):
                box = GridfinityBox(
                    params.length_u, params.width_u, params.height_u,
                    length_div=params.length_div,
                    width_div=params.width_div,
                    holes=params.holes,
                    unsupported_holes=params.unsupported_holes,
                    scoops=params.scoops,
                    labels=params.labels,
                    no_lip=params.no_lip,
                    solid=params.solid,
                )
                return _save(box, params.export_format, params.filename_prefix)
        files = await asyncio.to_thread(_build)
        compartments = (params.length_div + 1) * (params.width_div + 1)
        summary = {
            "grid_units": f"{params.length_u}x{params.width_u}x{params.height_u}",
            "grid_mm": params.grid_mm,
            "outer_mm": [round(params.length_u * params.grid_mm, 1), round(params.width_u * params.grid_mm, 1), round(params.height_u * GRHU + 3.8, 1)],
            "compartments": compartments,
        }
        return _result("box", files, summary)
    except Exception as e:
        return f"Error: failed to generate box ({type(e).__name__}: {e})"


@mcp.tool(
    name="gridfinity_generate_baseplate",
    annotations={
        "title": "Generate Gridfinity Baseplate",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def gridfinity_generate_baseplate(params: BaseplateInput) -> str:
    """Generate a Gridfinity baseplate and write it to disk.

    Creates a standard 42 mm-grid baseplate of length_u x width_u cells, with
    optional corner screw tabs and an extended base for magnet/weight pockets.

    Args:
        params (BaseplateInput): validated parameters. Key fields:
            - length_u, width_u (int): grid size in 42 mm cells.
            - corner_screws (bool): add countersunk corner mounting tabs.
            - ext_depth (float): mm of extra base depth for magnet/weight pockets.
            - export_format ('stl'|'step'|'both').

    Returns:
        str: JSON with schema:
        {
          "status": "ok",
          "type": "baseplate",
          "files": [str, ...],
          "summary": {"grid_units": "LxW", "outer_mm": [x, y]}
        }
        On failure returns a string beginning with "Error:".

    Examples:
        - "a 4x3 baseplate" -> length_u=4, width_u=3
        - "6x2 plate with screw tabs" -> length_u=6, width_u=2, corner_screws=True
    """
    err = _require_engine()
    if err:
        return err
    try:
        def _build():
            with _grid_pitch(params.grid_mm):
                bp = GridfinityBaseplate(
                    params.length_u, params.width_u,
                    corner_screws=params.corner_screws,
                    ext_depth=params.ext_depth,
                )
                return _save(bp, params.export_format, params.filename_prefix)
        files = await asyncio.to_thread(_build)
        summary = {
            "grid_units": f"{params.length_u}x{params.width_u}",
            "grid_mm": params.grid_mm,
            "outer_mm": [round(params.length_u * params.grid_mm, 1), round(params.width_u * params.grid_mm, 1)],
        }
        return _result("baseplate", files, summary)
    except Exception as e:
        return f"Error: failed to generate baseplate ({type(e).__name__}: {e})"


@mcp.tool(
    name="gridfinity_generate_drawer_spacer",
    annotations={
        "title": "Generate Gridfinity Drawer Spacers",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def gridfinity_generate_drawer_spacer(params: DrawerSpacerInput) -> str:
    """Generate edge spacers that lock standard 42 mm baseplates into a real drawer.

    A drawer is rarely an exact multiple of 42 mm. This tool computes the leftover
    lip around the largest whole-cell baseplate area that fits the drawer and
    produces snug-fit spacer pieces (4 corners plus front/back and left/right
    fillers when the gap is wide enough) to take up the slack. Pair this with
    baseplates sized to the whole-cell area returned in the summary.

    Args:
        params (DrawerSpacerInput): validated parameters. Key fields:
            - drawer_width_mm, drawer_depth_mm (float): interior drawer size in mm.
            - tolerance (float): fit clearance in mm (default 0.15).
            - show_arrows (bool): emboss orientation arrows.
            - export_format ('stl'|'step'|'both').

    Returns:
        str: JSON with schema:
        {
          "status": "ok",
          "type": "drawer_spacer",
          "files": [str, ...],
          "summary": {
             "drawer_mm": [w, d],
             "baseplate_cells": [length_u, width_u],   # whole 42 mm cells that fit
             "baseplate_mm": [x, y],
             "edge_gap_mm": [along_width, along_depth]  # total slack the spacers fill
          }
        }
        On failure returns a string beginning with "Error:".

    Examples:
        - "spacers for a 168 x 250 mm drawer area" -> drawer_width_mm=168, drawer_depth_mm=250
    """
    err = _require_engine()
    if err:
        return err
    try:
        def _build():
            sp = GridfinityDrawerSpacer(
                params.drawer_width_mm, params.drawer_depth_mm,
                tolerance=params.tolerance,
                show_arrows=params.show_arrows,
                verbose=False,
            )
            files = _save(sp, params.export_format, params.filename_prefix)
            # whole-cell baseplate that fits, and leftover gap
            import math
            lu = math.floor(params.drawer_width_mm / GRU)
            wu = math.floor(params.drawer_depth_mm / GRU)
            gap = [round(params.drawer_width_mm - lu * GRU, 2), round(params.drawer_depth_mm - wu * GRU, 2)]
            return files, lu, wu, gap
        files, lu, wu, gap = await asyncio.to_thread(_build)
        summary = {
            "drawer_mm": [params.drawer_width_mm, params.drawer_depth_mm],
            "baseplate_cells": [lu, wu],
            "baseplate_mm": [round(lu * GRU, 1), round(wu * GRU, 1)],
            "edge_gap_mm": gap,
        }
        return _result("drawer_spacer", files, summary)
    except Exception as e:
        return f"Error: failed to generate drawer spacer ({type(e).__name__}: {e})"


if __name__ == "__main__":
    mcp.run()
