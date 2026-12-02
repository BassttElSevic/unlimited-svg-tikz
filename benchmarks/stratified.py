"""Render the first eligible generated SVG per upstream gallery category."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import time

from compare import measure
from unlimited_svg_tikz.converter import convert_svg
from unlimited_svg_tikz.pipeline import convert_auto, normalize_svg


def category_test(category, args):
    directory = args.output / category["id"]
    directory.mkdir()
    result = {"category": category["id"], "skipped": [], "selected": None}
    for case in category["cases"]:
        name = Path(case["asset"]).name + ".svg"
        svg = args.catalog.parent / "assets" / name
        try:
            source = svg.read_text(encoding="utf-8-sig")
            if args.auto:
                document, route = convert_auto(source)
            else:
                document = convert_svg(normalize_svg(source, args.usvg))
                route = "usvg"
            tex = document.encode("utf-8")
        except (ValueError, RuntimeError, OSError, subprocess.CalledProcessError) as error:
            result["skipped"].append([name, str(error)])
            continue
        if len(tex) > args.max_bytes:
            result["skipped"].append([name, f"{len(tex)} bytes exceeds budget"])
            continue
        result["selected"] = name
        result["route"] = route
        result["title"] = case["title"]
        result["tex_bytes"] = len(tex)
        break
    else:
        return result
    (directory / "target.tex").write_bytes(tex)
    start = time.monotonic()
    commands = [
        ["rsvg-convert", "-z", "1", "-b", "white", "-o", "svg.png", str(svg)],
        ["tectonic", "--untrusted", *(["--only-cached"] if args.only_cached else []), "target.tex"],
        ["pdftoppm", "-singlefile", "-png", "-r", "96", "target.pdf", "target"],
    ]
    for cmd in commands:
        try:
            p = subprocess.run(cmd, cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               timeout=max(.001, start + args.seconds - time.monotonic()))
            (directory / (cmd[0]+".log")).write_bytes(p.stdout)
            if p.returncode:
                errors = p.stdout.decode("utf-8", errors="replace").splitlines()
                raise RuntimeError("; ".join(line for line in errors if "error" in line.lower())[-600:]
                                   or f"process returned {p.returncode}")
        except (RuntimeError, subprocess.TimeoutExpired, OSError) as error:
            result["error"] = f"{cmd[0]}: {error}"
            return result
    try:
        iou, mae = measure(directory / "svg.png", directory / "target.png")
        result.update(iou=float(iou), mae=float(mae), passed=bool(iou >= .94 and mae <= .03))
    except (OSError, ValueError) as error:
        result["error"] = str(error)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path, help="upstream case-gallery/catalog.json")
    routes = parser.add_mutually_exclusive_group(required=True)
    routes.add_argument("--auto", action="store_true", help="use the default CLI conversion pipeline")
    routes.add_argument("--usvg", help="force usvg executable (PATH or absolute path)")
    parser.add_argument("--output", type=Path, required=True, help="new directory for results")
    parser.add_argument("--max-bytes", type=int, default=500_000)
    parser.add_argument("--seconds", type=int, default=60, help="render time budget per selected SVG")
    parser.add_argument("--category", help="restrict to one upstream category ID")
    parser.add_argument("--only-cached", action="store_true")
    args = parser.parse_args()
    args.catalog = args.catalog.resolve()
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    categories = json.loads(args.catalog.read_text(encoding="utf-8"))
    if args.category:
        categories = [category for category in categories if category["id"] == args.category]
        if not categories:
            parser.error(f"unknown category: {args.category}")
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda category: category_test(category, args), categories))
    text = json.dumps(results, indent=2, ensure_ascii=False)
    (args.output / "results.json").write_text(text + "\n", encoding="utf-8")
    for row in results:
        print(row["category"], row.get("selected"), row.get("route"), row.get("iou"),
              row.get("mae"), row.get("error", ""))
    return int(not all(row.get("passed", False) for row in results))


if __name__ == "__main__":
    raise SystemExit(main())
