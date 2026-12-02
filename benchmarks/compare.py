"""Measure compiled TikZ against an independent SVG renderer on a white page.

Run from a checkout with Pillow, NumPy, rsvg-convert, pdftoppm, and Tectonic
or pdfLaTeX installed. Pass explicit SVG paths to evaluate other drawings.
"""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from unlimited_svg_tikz.converter import convert_svg


def run(command, directory):
    result = subprocess.run(
        command, cwd=directory, capture_output=True, text=True, errors="replace"
    )
    if result.returncode:
        raise RuntimeError(result.stdout[-2000:] + result.stderr[-2000:])


def white_canvas(filename, size):
    with Image.open(filename) as image:
        canvas = Image.new("RGB", size, "white")
        canvas.paste(image.convert("RGB"), (0, 0))
    return np.asarray(canvas).astype(np.int16)


def measure(reference, compiled):
    with Image.open(reference) as left, Image.open(compiled) as right:
        sizes = left.size, right.size
    # Poppler rounds fractional page extents up. Pad only at right and bottom:
    # rescaling either raster would conceal a change to the source viewport.
    if any(abs(a - b) > 1 for a, b in zip(*sizes)):
        raise ValueError(f"viewport mismatch: SVG {sizes[0]}, TeX {sizes[1]}")
    size = tuple(max(axis) for axis in zip(*sizes))
    a = white_canvas(reference, size)
    b = white_canvas(compiled, size)
    foreground_a = a.min(axis=2) < 245
    foreground_b = b.min(axis=2) < 245
    union = foreground_a | foreground_b
    if not union.any():
        raise ValueError("both renderings are blank")
    intersection = foreground_a & foreground_b
    iou = intersection.sum() / union.sum()
    color_mae = np.abs(a - b)[union].mean() / 255
    return iou, color_mae


def compare(svg, directory, scale, engine, bundle, only_cached, usvg, rsvg):
    directory.mkdir()
    reference = directory / "svg.png"
    target = directory / "target"
    document = directory / "target.tex"
    source = svg.read_text(encoding="utf-8-sig")
    if usvg:
        from unlimited_svg_tikz.pipeline import normalize_svg

        source = normalize_svg(source, executable=usvg)
    elif rsvg:
        from unlimited_svg_tikz.pipeline import normalize_with_rsvg

        source = normalize_with_rsvg(source, executable=rsvg)
    document.write_text(convert_svg(source), encoding="utf-8")
    run(["rsvg-convert", "-z", str(scale), "-b", "white", "-o", reference, svg], directory)
    if engine == "tectonic":
        command = ["tectonic", "--untrusted"]
        if only_cached:
            command.append("--only-cached")
        if bundle:
            command.extend(["-b", bundle])
        run([*command, document], directory)
    else:
        run(["pdflatex", "-halt-on-error", "-interaction=nonstopmode",
             "-no-shell-escape", document.name], directory)
    run(["pdftoppm", "-singlefile", "-png", "-r", str(96 * scale),
         document.with_suffix(".pdf"), target], directory)
    return measure(reference, target.with_suffix(".png"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("svg", type=Path, nargs="*", help="default: all bundled fixtures")
    parser.add_argument("--scale", type=int, default=3, help="pixels per CSS px (default 3)")
    parser.add_argument("--engine", choices=["tectonic", "pdflatex"])
    parser.add_argument("--bundle", default=os.environ.get("SVG2TIKZ_TEX_BUNDLE"),
                        help="optional Tectonic resource bundle")
    parser.add_argument("--only-cached", action="store_true", help="use Tectonic offline")
    preprocessor = parser.add_mutually_exclusive_group()
    preprocessor.add_argument("--usvg", metavar="EXECUTABLE",
                              help="normalize only the converter input with usvg")
    preprocessor.add_argument("--rsvg", metavar="EXECUTABLE",
                              help="outline only the converter input with rsvg-convert")
    parser.add_argument("--min-iou", type=float, default=0.94)
    parser.add_argument("--max-mae", type=float, default=0.03)
    parser.add_argument("--keep", type=Path, help="save renders in a new directory")
    args = parser.parse_args()
    engine = args.engine or ("tectonic" if shutil.which("tectonic") else "pdflatex")
    for tool in [engine, "rsvg-convert", "pdftoppm"]:
        if not shutil.which(tool):
            parser.error(f"missing executable: {tool}")
    if args.scale < 1:
        parser.error("scale must be positive")
    if args.keep and args.keep.exists():
        parser.error("--keep directory must be new")
    files = args.svg or sorted((ROOT / "benchmarks" / "fixtures").glob("*.svg"))
    passed = True
    print(f"{'SVG':34s}  fg-IoU   fg-MAE")
    with tempfile.TemporaryDirectory() as temporary:
        output = args.keep.resolve() if args.keep else Path(temporary)
        if args.keep:
            output.mkdir(parents=True)
        for index, svg in enumerate(files):
            try:
                iou, mae = compare(svg.resolve(), output / f"{index}-{svg.stem}",
                                   args.scale, engine, args.bundle, args.only_cached,
                                   args.usvg, args.rsvg)
                good = iou >= args.min_iou and mae <= args.max_mae
                print(f"{svg.name:34s}  {iou:.4f}   {mae:.4f}   {'PASS' if good else 'FAIL'}")
                passed &= good
            except (ValueError, RuntimeError, OSError, subprocess.CalledProcessError) as error:
                passed = False
                print(f"{svg.name}: {error}", file=sys.stderr)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
