"""Command line entry points for existing SVGs and raster images."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
from xml.etree.ElementTree import ParseError

from .converter import convert_svg
from .pipeline import convert_auto, infer_image, normalize_svg, normalize_with_rsvg, upstream_directory, write_text


def main(argv=None):
    parser = argparse.ArgumentParser(prog="unlimited-tikz")
    commands = parser.add_subparsers(dest="mode", required=True)
    svg = commands.add_parser("svg", help="convert an existing SVG")
    image = commands.add_parser("image", help="run Unlimited-SVG then convert its output")
    for sub in (svg, image):
        sub.add_argument("input", type=Path)
        sub.add_argument("-o", "--output", type=Path, required=True, help="standalone .tex document")
        tools = sub.add_mutually_exclusive_group()
        tools.add_argument("--native", action="store_true", help="direct conversion, preserving basic text nodes")
        tools.add_argument("--usvg", metavar="EXE", help="normalize with usvg and outline text first")
        tools.add_argument("--rsvg", metavar="EXE", help="record librsvg/Cairo vector paths and glyph outlines")
    image.add_argument("--upstream", type=Path, default=upstream_directory())
    image.add_argument("--python", default=os.environ.get("UNLIMITED_SVG_PYTHON", sys.executable),
                       help="interpreter containing upstream GPU dependencies")
    image.add_argument("--save-svg", type=Path, help="keep model output even if conversion fails")
    args = parser.parse_args(argv)
    paths = [args.input.resolve(), args.output.resolve()]
    saved = getattr(args, "save_svg", None)
    if saved:
        paths.append(saved.resolve())
    if len(paths) != len(set(paths)):
        parser.error("input, output and saved intermediate need distinct paths")
    try:
        if args.mode == "image":
            source = infer_image(args.input, args.upstream, args.python)
            if saved:
                write_text(saved, source)
        else:
            source = args.input.read_text(encoding="utf-8-sig")
        if args.usvg or args.rsvg or args.native:
            if args.usvg:
                source = normalize_svg(source, args.usvg)
            elif args.rsvg:
                source = normalize_with_rsvg(source, args.rsvg)
            tex = convert_svg(source)
        else:
            tex, route = convert_auto(source)
            print(f"Vector conversion: {route}", file=sys.stderr)
        write_text(args.output, tex)
    except (ValueError, OSError, ParseError, subprocess.CalledProcessError) as error:
        print(f"unlimited-tikz: {error}", file=sys.stderr)
        return 1
    return 0
