#!/usr/bin/env python3
"""
check_fit.py — measure exported Gridfinity STLs and sanity-check fit.

Tool summaries report *nominal* sizes; this measures the actual mesh and checks:
  1. Each bin seats on its baseplate (same pitch, bin ~0.5 mm under the plate).
  2. Every part fits the print bed.
  3. Per-part dimensions, so you can total them against the drawer interior.

Pairing is by filename prefix: a zone is the text before "_bp_" or "_box_", e.g.
  catchall_bp_g50_5x2.stl   <->  catchall_box_g50_5x2x6.stl   (zone "catchall")
Pitch is read from a "_g<NN>_" tag if present (g155 -> 15.5, g4292 -> 42.92).

Usage:
  python3 check_fit.py <stl_dir>
  python3 check_fit.py <stl_dir> --bed 325 --drawer 335x500x73.5
"""
import argparse
import glob
import os
import re
import sys


def measure(path):
    """Return [dx, dy, dz] bounding box (mm) and triangle count of an STL.

    Handles ASCII STL (what cqgridfinity writes). For binary STL, falls back to
    the 80-byte header + uint32 triangle count and per-facet vertex parsing.
    """
    # ASCII attempt
    mn = [float("inf")] * 3
    mx = [float("-inf")] * 3
    tris = 0
    with open(path, "rb") as fh:
        head = fh.read(5)
    if head[:5] == b"solid":
        try:
            with open(path, "r", errors="ignore") as fh:
                for ln in fh:
                    ln = ln.strip()
                    if ln.startswith("facet normal"):
                        tris += 1
                    elif ln.startswith("vertex"):
                        p = ln.split()
                        for j in range(3):
                            v = float(p[j + 1])
                            mn[j] = min(mn[j], v)
                            mx[j] = max(mx[j], v)
            if tris and all(m != float("inf") for m in mn):
                return [round(mx[j] - mn[j], 2) for j in range(3)], tris
        except Exception:
            pass
    # Binary fallback
    import struct
    with open(path, "rb") as fh:
        fh.read(80)
        (tris,) = struct.unpack("<I", fh.read(4))
        for _ in range(tris):
            fh.read(12)  # normal
            for _ in range(3):
                x, y, z = struct.unpack("<3f", fh.read(12))
                for j, v in enumerate((x, y, z)):
                    mn[j] = min(mn[j], v)
                    mx[j] = max(mx[j], v)
            fh.read(2)
    return [round(mx[j] - mn[j], 2) for j in range(3)], tris


def pitch_of(name):
    m = re.search(r"_g(\d+)_", name)
    if not m:
        return None
    s = m.group(1)
    # interpret digit-runs: g50->50.0, g155->15.5, g4292->42.92, g19->19.0
    if len(s) <= 2:
        return float(s)
    return float(s[0:2] + "." + s[2:])


def split_zone_role(name):
    base = name[:-4] if name.lower().endswith(".stl") else name
    for tag, role in (("_bp_", "baseplate"), ("_box_", "box")):
        if tag in base:
            return base.split(tag)[0], role
    # unknown role
    return base, "?"


def main():
    ap = argparse.ArgumentParser(description="Measure Gridfinity STLs and check fit.")
    ap.add_argument("stl_dir", help="directory containing the .stl files")
    ap.add_argument("--bed", type=float, default=256.0, help="print bed size mm (default 256)")
    ap.add_argument("--drawer", default=None, help="drawer interior WxDxH mm, e.g. 335x500x73.5")
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(args.stl_dir, "*.stl")))
    if not files:
        print(f"No .stl files in {args.stl_dir}", file=sys.stderr)
        return 2

    parts = {}  # (zone, role) -> (name, dims, pitch)
    print("=== MEASURED (X x Y x Z mm) ===")
    for f in files:
        name = os.path.basename(f)
        dims, tris = measure(f)
        zone, role = split_zone_role(name)
        parts[(zone, role)] = (name, dims, pitch_of(name))
        print(f"  {name:<34} {dims}  ({tris} tri)")

    print("\n=== BIN SEATS ON BASEPLATE ===")
    zones = sorted({z for (z, _r) in parts})
    all_ok = True
    for z in zones:
        bp = parts.get((z, "baseplate"))
        bx = parts.get((z, "box"))
        if not (bp and bx):
            continue
        _, dbp, pbp = bp
        _, dbx, pbx = bx
        same_pitch = (pbp == pbx)
        gx, gy = round(dbp[0] - dbx[0], 2), round(dbp[1] - dbx[1], 2)
        seats = same_pitch and dbp[0] >= dbx[0] and dbp[1] >= dbx[1] and all(0.2 <= g <= 1.2 for g in (gx, gy))
        all_ok = all_ok and seats
        print(f"  {z:<12} pitch {pbp}=={pbx}  bin {dbx[0]}x{dbx[1]} -> plate {dbp[0]}x{dbp[1]}  gap ({gx},{gy})  {'OK' if seats else 'CHECK'}")

    print("\n=== BED ===")
    too_big = [n for (n, d, _p) in parts.values() if max(d[0], d[1]) > args.bed]
    if too_big:
        all_ok = False
        for n in too_big:
            print(f"  TOO BIG for {args.bed} mm bed: {n}")
    else:
        biggest = max(max(d[0], d[1]) for (_n, d, _p) in parts.values())
        print(f"  OK — largest part dim {biggest} mm <= {args.bed} mm bed")

    if args.drawer:
        w, d, h = (float(x) for x in args.drawer.lower().split("x"))
        print(f"\n=== DRAWER {w} x {d} x {h} mm ===")
        print("  Per-part dims are above. Sum the parts along each drawer axis")
        print("  per your layout and confirm every axis has POSITIVE clearance.")
        tallest = max(d2[2] for (_n, d2, _p) in parts.values())
        print(f"  Tallest part {tallest} mm vs height {h} mm -> clearance {h - tallest - 0.8:+.1f} mm (incl ~0.8 baseplate floor)")

    print("\n" + ("ALL CHECKS PASS" if all_ok else "SOME CHECKS NEED A LOOK"))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
