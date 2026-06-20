#!/usr/bin/env python3
"""Local smoke test for the Gridfinity MCP engine.

Run this on your machine AFTER `pip install -r requirements.txt` to confirm the
CadQuery/OpenCascade kernel actually renders geometry (this is the step that
can't run in a restricted sandbox). It writes one of each model type.

    python3 smoke_test.py
"""
import os, sys

os.environ.setdefault("GRIDFINITY_OUTPUT_DIR", os.path.expanduser("~/Gridfinity_STL"))

try:
    from cqgridfinity import GridfinityBox, GridfinityBaseplate, GridfinityDrawerSpacer
except Exception as e:
    sys.exit(f"cqgridfinity not importable: {e}\nRun: pip install -r requirements.txt")

out = os.environ["GRIDFINITY_OUTPUT_DIR"]
os.makedirs(out, exist_ok=True)

print("Rendering box 3x2x5 (with 2 dividers)...")
b = GridfinityBox(3, 2, 5, length_div=2)
b.save_stl_file(filename=b.filename(path=out))

print("Rendering baseplate 4x3...")
GridfinityBaseplate(4, 3).save_stl_file(filename=GridfinityBaseplate(4, 3).filename(path=out))

print("Rendering drawer spacers for 168 x 250 mm...")
s = GridfinityDrawerSpacer(168.0, 250.0, verbose=True)
s.save_stl_file(filename=s.filename(path=out))

print("\nDone. Files written to:", out)
for f in sorted(os.listdir(out)):
    print("  ", f)
