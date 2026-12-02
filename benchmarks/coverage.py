"""Count SVG files that produce TikZ source, recording rejections file by file."""

import argparse
from collections import Counter
import csv
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from unlimited_svg_tikz.converter import convert_svg
from unlimited_svg_tikz.pipeline import normalize_svg


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="directory containing the SVG files")
    preprocessor = parser.add_mutually_exclusive_group()
    preprocessor.add_argument("--usvg", metavar="EXECUTABLE", help="normalize SVG with usvg")
    preprocessor.add_argument("--rsvg", metavar="EXECUTABLE", help="outline SVG using rsvg-convert")
    parser.add_argument("--csv", type=Path, help="write per-file results to this CSV")
    args = parser.parse_args()
    files = sorted(args.directory.glob("*.svg"))
    if not files:
        parser.error("directory does not contain .svg files")
    counts = Counter()
    rows = []
    for path in files:
        try:
            source = path.read_text(encoding="utf-8-sig")
            if args.usvg:
                source = normalize_svg(source, executable=args.usvg)
            elif args.rsvg:
                from unlimited_svg_tikz.pipeline import normalize_with_rsvg

                source = normalize_with_rsvg(source, executable=args.rsvg)
            output = convert_svg(source)
            rows.append((path.name, "generated", len(output.encode("utf-8")), ""))
        except (ValueError, RuntimeError, OSError, subprocess.CalledProcessError) as error:
            reason = str(error)
            counts[reason.split(":")[0]] += 1
            rows.append((path.name, "rejected", 0, reason))
    print(f"{len(files) - counts.total()}/{len(files)} generated TikZ source; "
          f"{counts.total()} rejected.")
    for reason, count in counts.most_common():
        print(f"  {count:3}  {reason}")
    if args.csv:
        with args.csv.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["file", "status", "tex_bytes", "reason"])
            writer.writerows(rows)


if __name__ == "__main__":
    main()
